"""Leitura e geração de documentos DOCX, XLSX e PDF sem dependências externas."""
from __future__ import annotations

import csv
import io
import json
import os
import re
import tempfile
import zipfile
import zlib
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable
from xml.sax.saxutils import escape as xml_escape

_BLOQUEADOS = {".env", "token.json", "google_client_secret.json", "credentials.json", "id_rsa", "id_ed25519"}


def _validar(caminho: Path, escrita: bool = False) -> tuple[bool, str]:
    try:
        real = caminho.expanduser().resolve()
    except Exception as exc:
        return False, f"caminho inválido: {exc}"
    nome = real.name.lower()
    if nome in _BLOQUEADOS or nome.startswith(".env") or nome.endswith((".pem", ".key")):
        return False, f"arquivo sensível bloqueado: {real.name}"
    permitidas = [Path.home().resolve(), Path(__file__).resolve().parent.parent.resolve(), Path(tempfile.gettempdir()).resolve()]
    if not any(real == base or base in real.parents for base in permitidas):
        return False, "caminho fora das áreas permitidas"
    if escrita and not real.parent.exists():
        try:
            real.parent.mkdir(parents=True, exist_ok=True)
        except Exception as exc:
            return False, f"não foi possível criar a pasta: {exc}"
    return True, str(real)


def _ler_txt(caminho: Path) -> str:
    for enc in ("utf-8", "latin-1"):
        try:
            return caminho.read_text(encoding=enc)
        except UnicodeDecodeError:
            continue
    return caminho.read_text(encoding="utf-8", errors="ignore")


def _ler_docx(caminho: Path) -> str:
    with zipfile.ZipFile(caminho) as z:
        xml = z.read("word/document.xml").decode("utf-8", errors="ignore")
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:tab[^>]*/>", "\t", xml)
    xml = re.sub(r"<w:br[^>]*/>", "\n", xml)
    partes = re.findall(r"<w:t[^>]*>(.*?)</w:t>|(\n)|(\t)", xml, flags=re.S)
    saida = []
    for txt, nl, tab in partes:
        if nl:
            saida.append("\n")
        elif tab:
            saida.append("\t")
        else:
            saida.append(xml_unescape(txt))
    return "".join(saida).strip()


def xml_unescape(texto: str) -> str:
    return (
        str(texto or "").replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
        .replace("&apos;", "'").replace("&amp;", "&")
    )


def _col_letra(indice: int) -> str:
    letra = ""
    indice += 1
    while indice:
        indice, resto = divmod(indice - 1, 26)
        letra = chr(65 + resto) + letra
    return letra


def _ler_xlsx(caminho: Path) -> str:
    with zipfile.ZipFile(caminho) as z:
        nomes = z.namelist()
        shared: list[str] = []
        if "xl/sharedStrings.xml" in nomes:
            sx = z.read("xl/sharedStrings.xml").decode("utf-8", errors="ignore")
            for item in re.findall(r"<si[^>]*>(.*?)</si>", sx, flags=re.S):
                shared.append("".join(re.findall(r"<t[^>]*>(.*?)</t>", item, flags=re.S)))
        planilhas = sorted(n for n in nomes if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
        blocos = []
        for nome in planilhas:
            xml = z.read(nome).decode("utf-8", errors="ignore")
            linhas = []
            for row in re.findall(r"<row[^>]*>(.*?)</row>", xml, flags=re.S):
                celulas: list[str] = []
                for cel in re.findall(r"<c([^>]*)>(.*?)</c>|<c([^>]*)/>", row, flags=re.S):
                    attrs = cel[0] or cel[2]
                    corpo = cel[1] or ""
                    tipo = re.search(r't="([^"]+)"', attrs)
                    valor = ""
                    if tipo and tipo.group(1) == "inlineStr":
                        valor = "".join(re.findall(r"<t[^>]*>(.*?)</t>", corpo, flags=re.S))
                    elif tipo and tipo.group(1) == "s":
                        vm = re.search(r"<v>(.*?)</v>", corpo, flags=re.S)
                        idx = int(vm.group(1)) if vm else -1
                        valor = shared[idx] if 0 <= idx < len(shared) else ""
                    else:
                        vm = re.search(r"<v>(.*?)</v>", corpo, flags=re.S)
                        valor = vm.group(1) if vm else ""
                    celulas.append(xml_unescape(valor).strip())
                while celulas and celulas[-1] == "":
                    celulas.pop()
                if celulas:
                    linhas.append("\t".join(celulas))
            blocos.append(f"[Planilha: {Path(nome).stem}]\n" + "\n".join(linhas))
        return "\n\n".join(blocos).strip()


def _ler_pdf(caminho: Path) -> str:
    dados = caminho.read_bytes()
    if not dados.startswith(b"%PDF"):
        return ""
    textos: list[str] = []
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", dados, flags=re.S):
        bruto = match.group(1)
        try:
            conteudo = zlib.decompress(bruto)
        except Exception:
            conteudo = bruto
        texto_stream = conteudo.decode("latin-1", errors="ignore")
        partes = re.findall(r"\((?:\\.|[^()\\])*\)\s*Tj|\[(.*?)\]\s*TJ", texto_stream, flags=re.S)
        linhas = []
        for parte in re.finditer(r"\(((?:\\.|[^()\\])*)\)", texto_stream):
            frag = parte.group(1)
            frag = frag.replace(r"\(", "(").replace(r"\)", ")").replace(r"\\", "\\")
            frag = re.sub(r"\\[0-7]{1,3}", " ", frag)
            linhas.append(frag)
        if linhas:
            textos.append(" ".join(linhas).strip())
    if not textos:
        # Fallback: texto literal entre parênteses em PDFs sem compressão.
        brutos = re.findall(rb"\(([^()]{3,})\)", dados)
        textos = [b.decode("latin-1", errors="ignore") for b in brutos]
    return re.sub(r"[ \t]+", " ", "\n".join(t for t in textos if t)).strip()


def ler_documento(caminho: str | Path, max_chars: int = 200_000) -> dict[str, Any]:
    p = Path(caminho)
    ok, motivo = _validar(p, escrita=False)
    if not ok:
        return {"ok": False, "caminho": str(caminho), "formato": "", "texto": "", "erro": motivo}
    p = Path(motivo)
    if not p.exists() or not p.is_file():
        return {"ok": False, "caminho": str(p), "formato": "", "texto": "", "erro": "arquivo não encontrado"}
    if p.stat().st_size > 25_000_000:
        return {"ok": False, "caminho": str(p), "formato": p.suffix.lower(), "texto": "", "erro": "arquivo excede 25 MB"}
    ext = p.suffix.lower()
    try:
        if ext in {".docx", ".doc"} and ext == ".docx":
            texto, formato = _ler_docx(p), "docx"
        elif ext in {".xlsx", ".xlsm"}:
            texto, formato = _ler_xlsx(p), "xlsx"
        elif ext == ".pdf":
            texto, formato = _ler_pdf(p), "pdf"
        elif ext in {".csv", ".tsv"}:
            texto = _ler_txt(p)
            formato = "csv"
            try:
                linhas = list(csv.reader(io.StringIO(texto)))
                texto = "\n".join(" | ".join(c.strip() for c in linha) for linha in linhas)
            except Exception:
                pass
        elif ext in {".json", ".jsonl"}:
            texto = _ler_txt(p)
            formato = "json"
            try:
                obj = json.loads(texto)
                texto = json.dumps(obj, ensure_ascii=False, indent=2)
            except Exception:
                pass
        elif ext in {".md", ".txt", ".rst", ".log", ".xml", ".html", ".htm", ".yaml", ".yml", ".toml", ".ini", ".cfg"}:
            texto, formato = _ler_txt(p), ext.lstrip(".")
        else:
            return {"ok": False, "caminho": str(p), "formato": ext.lstrip("."), "texto": "", "erro": f"formato não suportado: {ext or 'sem extensão'}"}
        texto = str(texto or "")[:max_chars]
        return {
            "ok": True, "caminho": str(p), "formato": formato, "texto": texto,
            "metadados": {"tamanho": p.stat().st_size, "modificado_em": datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds")},
            "erro": "",
        }
    except zipfile.BadZipFile:
        return {"ok": False, "caminho": str(p), "formato": ext.lstrip("."), "texto": "", "erro": "arquivo corrompido ou não é um ZIP válido"}
    except Exception as exc:
        return {"ok": False, "caminho": str(p), "formato": ext.lstrip("."), "texto": "", "erro": str(exc)}


def _bloco_docx(linha: str, indice: int) -> str:
    texto = xml_escape(str(linha))
    if indice == 0 and texto.strip():
        return (
            '<w:p><w:pPr><w:pStyle w:val="Title"/></w:pPr>'
            f'<w:r><w:rPr><w:b/><w:sz w:val="36"/></w:rPr><w:t xml:space="preserve">{texto}</w:t></w:r></w:p>'
        )
    return f'<w:p><w:r><w:t xml:space="preserve">{texto}</w:t></w:r></w:p>'


def criar_documento_docx(caminho: str | Path, titulo: str = "", conteudo: str = "") -> dict[str, Any]:
    p = Path(caminho)
    ok, motivo = _validar(p, escrita=True)
    if not ok:
        return {"ok": False, "erro": motivo, "caminho": str(caminho)}
    p = Path(motivo)
    if p.suffix.lower() != ".docx":
        p = p.with_suffix(".docx")
    linhas = [titulo.strip()] if titulo.strip() else []
    linhas.extend(str(conteudo or "").splitlines() or [""])
    paragrafos = "".join(_bloco_docx(linha, i) for i, linha in enumerate(linhas))
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{paragrafos}<w:sectPr><w:pgSz w:w=\"11906\" w:h=\"16838\"/></w:sectPr></w:body></w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '</Relationships>'
    )
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", document_xml)
    return {"ok": True, "caminho": str(p), "formato": "docx", "paragrafos": len(linhas)}


def _normalizar_linhas(dados: Any) -> list[list[Any]]:
    if isinstance(dados, str):
        texto = dados.strip()
        if not texto:
            return []
        try:
            if texto.lstrip().startswith("["):
                obj = json.loads(texto)
                if isinstance(obj, list):
                    return _normalizar_linhas(obj)
        except Exception:
            pass
        linhas = []
        for linha in texto.splitlines():
            if "\t" in linha:
                linhas.append(linha.split("\t"))
            elif ";" in linha:
                linhas.append([c.strip() for c in linha.split(";")])
            else:
                linhas.append([c.strip() for c in next(csv.reader([linha]))])
        return linhas
    if isinstance(dados, (list, tuple)):
        saida = []
        for linha in dados:
            if isinstance(linha, (list, tuple)):
                saida.append(list(linha))
            else:
                saida.append([linha])
        return saida
    return [[dados]]


def criar_planilha_xlsx(caminho: str | Path, dados: Any, nome_aba: str = "Planilha") -> dict[str, Any]:
    p = Path(caminho)
    ok, motivo = _validar(p, escrita=True)
    if not ok:
        return {"ok": False, "erro": motivo, "caminho": str(caminho)}
    p = Path(motivo)
    if p.suffix.lower() not in {".xlsx", ".xlsm"}:
        p = p.with_suffix(".xlsx")
    linhas = _normalizar_linhas(dados)
    if not linhas:
        linhas = [[""]]
    linhas_xml = []
    for r_idx, linha in enumerate(linhas, 1):
        celulas = []
        for c_idx, valor in enumerate(linha):
            ref = f"{_col_letra(c_idx)}{r_idx}"
            if isinstance(valor, bool):
                celulas.append(f'<c r="{ref}" t="b"><v>{1 if valor else 0}</v></c>')
            elif isinstance(valor, (int, float)) and not isinstance(valor, bool):
                celulas.append(f'<c r="{ref}"><v>{valor}</v></c>')
            else:
                texto = xml_escape(str(valor if valor is not None else ""))
                celulas.append(f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{texto}</t></is></c>')
        linhas_xml.append(f'<row r="{r_idx}">{"".join(celulas)}</row>')
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(linhas_xml)}</sheetData></worksheet>'
    )
    aba_segura = re.sub(r"[\\/*?:\[\]]", "_", str(nome_aba or "Planilha"))[:31] or "Planilha"
    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets><sheet name="{xml_escape(aba_segura)}" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '</Relationships>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '</Types>'
    )
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("xl/workbook.xml", workbook)
        z.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        z.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return {"ok": True, "caminho": str(p), "formato": "xlsx", "linhas": len(linhas), "colunas": max(len(l) for l in linhas)}


def gerar_documento(caminho: str | Path, conteudo: str, titulo: str = "") -> dict[str, Any]:
    p = Path(caminho)
    ext = p.suffix.lower()
    if ext == ".docx":
        return criar_documento_docx(p, titulo=titulo, conteudo=conteudo)
    if ext in {".xlsx", ".xlsm"}:
        return criar_planilha_xlsx(p, conteudo, nome_aba=titulo or "Planilha")
    if ext == ".pdf":
        ok, motivo = _validar(p, escrita=True)
        if not ok:
            return {"ok": False, "erro": motivo, "caminho": str(caminho)}
        try:
            from pesquisa_profunda_alfred import exportar_relatorio_pdf
            texto_md = f"# {titulo}\n\n{conteudo}" if titulo else conteudo
            destino = exportar_relatorio_pdf(titulo or p.stem, texto_md, Path(motivo))
            return {"ok": True, "caminho": destino, "formato": "pdf"}
        except Exception as exc:
            return {"ok": False, "erro": str(exc), "caminho": str(caminho)}
    if ext == ".json":
        ok, motivo = _validar(p, escrita=True)
        if not ok:
            return {"ok": False, "erro": motivo, "caminho": str(caminho)}
        Path(motivo).write_text(str(conteudo), encoding="utf-8")
        return {"ok": True, "caminho": motivo, "formato": "json"}
    if ext in {".md", ".txt", ""}:
        p = p if ext else p.with_suffix(".md")
        ok, motivo = _validar(p, escrita=True)
        if not ok:
            return {"ok": False, "erro": motivo, "caminho": str(caminho)}
        texto = f"# {titulo}\n\n{conteudo}\n" if titulo else str(conteudo)
        Path(motivo).write_text(texto, encoding="utf-8")
        return {"ok": True, "caminho": motivo, "formato": "md"}
    return {"ok": False, "erro": f"formato não suportado para geração: {ext}", "caminho": str(caminho)}
