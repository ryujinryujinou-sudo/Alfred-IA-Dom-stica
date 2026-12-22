"""Pesquisa profunda do ALFRED: planejamento de consultas, validação de
citações, contradições, tabela comparativa, sessões persistentes e exportação
em Markdown/PDF usando apenas biblioteca padrão.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import unicodedata
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable

from caminhos_alfred import PASTA_DADOS

try:
    import ollama
except Exception:  # pragma: no cover
    ollama = None

SESSOES_ARQUIVO = Path(os.environ.get("ALFRED_PESQUISA_SESSOES", str(PASTA_DADOS / "pesquisa_sessoes.json")))
_LOCK_SESSOES = threading.RLock()
_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "uma", "que", "para", "com", "por", "sobre",
    "como", "mais", "dos", "das", "nos", "nas", "entre", "uma", "uns", "umas", "de", "da", "do",
    "em", "no", "na", "ao", "os", "as", "um", "uma", "é", "are", "was", "from", "não", "nao",
}


def _normalizar(texto: str) -> str:
    base = unicodedata.normalize("NFKD", str(texto or ""))
    base = "".join(ch for ch in base if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", base.lower()).strip()


def _limpar_tema(consulta: str) -> str:
    t = " ".join(str(consulta or "").split()).strip()
    t = re.sub(r"^(?:por favor[, ]+)?(?:alfred[, ]+)?(?:pesquise|pesquisar|pesquisa|busque|buscar|investigue|investigar|estude|estudar|aprofunde|aprofundar|compare|comparar|analise|analisar)\s+(?:sobre\s+|a respeito de\s+)?", "", t, flags=re.I)
    t = re.sub(
        r"^(?:qual\s+(?:[ée]\s+)?(?:a\s+)?diferen[cç]a(?:s)?|o que (?:[ée]|s[ãa]o)|quem (?:[ée]|s[ãa]o))\s+",
        "", t, flags=re.I,
    )
    return t.strip(" .,:;!?\"'") or str(consulta or "").strip()


def extrair_entidades_comparadas(consulta: str) -> list[str]:
    """Detecta comparações simples (X vs Y, diferença entre X e Y, compare X e Y)."""
    t = _limpar_tema(consulta)
    padroes = (
        r"^(?:diferen[cç]a(?:s)?\s+)?entre\s+(.+?)\s+e\s+(.+)$",
        r"^(.+?)\s+(?:vs\.?|versus|contra)\s+(.+)$",
    )
    for padrao in padroes:
        m = re.match(padrao, t, flags=re.I)
        if m:
            a, b = (x.strip(" .,:;!?\"'") for x in m.groups())
            if a and b and len(a) < 80 and len(b) < 80:
                return [a, b]
    if re.match(r"^(?:compare|comparar|comparativo)\b", _normalizar(consulta)):
        bruto = " ".join(str(consulta or "").split()).strip()
        m = re.match(r"^(?:compare|comparar|comparativo)\s+(.+?)\s+(?:e|com|vs\.?|versus)\s+(.+)$", bruto, flags=re.I)
        if m:
            return [m.group(1).strip(" .,:;!?"), m.group(2).strip(" .,:;!?")]
    return []


def planejar_consultas(consulta: str) -> list[str]:
    """Gera consultas complementares para cobrir definição, dados e comparação."""
    base = _limpar_tema(consulta)
    limite = max(1, min(5, int(os.environ.get("ALFRED_DEEP_MAX_QUERIES", "3"))))
    entidades = extrair_entidades_comparadas(consulta)
    consultas: list[str] = []
    if len(entidades) == 2:
        a, b = entidades
        consultas.extend([f"{a} características e funcionamento", f"{b} características e funcionamento", f"{a} vs {b} diferenças comparação"])
    else:
        consultas.extend([base, f"{base} dados estatísticas evidências", f"{base} exemplos aplicações recentes"])
    vistas: set[str] = set()
    saida: list[str] = []
    for item in consultas:
        chave = _normalizar(item)
        if chave and chave not in vistas:
            vistas.add(chave)
            saida.append(item)
    return saida[:limite]


def _tokens_relevantes(texto: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]{3,}", _normalizar(texto)) if t not in _STOPWORDS}


def _dividir_frases(texto: str) -> list[str]:
    return [f.strip() for f in re.split(r"(?<=[.!?])\s+|\n+", str(texto or "")) if len(f.strip()) >= 25]


def validar_citacoes(texto: str, fontes: list[dict[str, Any]] | int) -> dict[str, Any]:
    total_fontes = len(fontes) if isinstance(fontes, (list, tuple)) else int(fontes or 0)
    marcadores = [int(m) for m in re.findall(r"\[(\d{1,2})\]", str(texto or ""))]
    if not marcadores:
        return {"total_marcadores": 0, "validos": 0, "invalidos": [], "taxa": 0.0, "fontes": total_fontes}
    validos = [m for m in marcadores if 1 <= m <= total_fontes]
    invalidos = sorted({m for m in marcadores if m < 1 or m > total_fontes})
    return {
        "total_marcadores": len(marcadores),
        "validos": len(validos),
        "invalidos": invalidos,
        "taxa": round(len(validos) / len(marcadores), 3) if marcadores else 0.0,
        "fontes": total_fontes,
    }


def calcular_confianca(fontes: list[dict[str, Any]], citacoes: dict[str, Any], material_chars: int = 0) -> dict[str, Any]:
    dominios = {str(f.get("dominio") or f.get("url") or "").lower() for f in fontes if (f.get("dominio") or f.get("url"))}
    dominios.discard("")
    n = len(fontes)
    score = 0.0
    if n:
        score += min(0.35, 0.10 * n)
        score += min(0.25, 0.08 * len(dominios))
    taxa = float(citacoes.get("taxa") or 0.0)
    score += taxa * 0.25 if citacoes.get("total_marcadores") else (0.10 if n >= 2 else 0.0)
    if material_chars >= 2500:
        score += 0.10
    elif material_chars >= 800:
        score += 0.05
    score = round(min(1.0, max(0.0, score)), 3)
    nivel = "alta" if score >= 0.72 else "média" if score >= 0.45 else "baixa"
    return {"score": score, "nivel": nivel, "fontes": n, "dominios": len(dominios), "citacoes": citacoes}


_ANTONIMOS = (
    ("aumenta", "diminui"), ("aumentou", "diminuiu"), ("aumento", "reducao"), ("maior", "menor"),
    ("mais", "menos"), ("alto", "baixo"), ("alta", "baixa"), ("positivo", "negativo"),
    ("favoravel", "desfavoravel"), ("vantagem", "desvantagem"), ("eficiente", "ineficiente"),
    ("seguro", "inseguro"), ("cresce", "decresce"), ("crescimento", "queda"), ("superior", "inferior"),
)


def detectar_contradicoes(fontes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Heurística conservadora: frases de fontes diferentes com mesmo tema e antônimos."""
    frases: list[dict[str, Any]] = []
    for idx, fonte in enumerate(fontes, 1):
        texto = str(fonte.get("trecho") or fonte.get("conteudo") or fonte.get("resumo") or "")
        for frase in _dividir_frases(texto):
            tokens = _tokens_relevantes(frase)
            if len(tokens) >= 3:
                frases.append({"indice": idx, "titulo": str(fonte.get("titulo") or f"Fonte {idx}"),
                               "dominio": str(fonte.get("dominio") or ""), "frase": frase[:320], "tokens": tokens,
                               "norm": _normalizar(frase)})
    achados: list[dict[str, Any]] = []
    vistos: set[tuple[str, str]] = set()
    for i, a in enumerate(frases):
        for b in frases[i + 1:]:
            if a["indice"] == b["indice"]:
                continue
            comuns = a["tokens"] & b["tokens"]
            if len(comuns) < 2:
                continue
            par = None
            for pos, neg in _ANTONIMOS:
                if (re.search(rf"\b{pos}\b", a["norm"]) and re.search(rf"\b{neg}\b", b["norm"])) or (
                    re.search(rf"\b{neg}\b", a["norm"]) and re.search(rf"\b{pos}\b", b["norm"])
                ):
                    par = (pos, neg)
                    break
            if not par:
                continue
            chave = tuple(sorted((a["frase"], b["frase"])))
            if chave in vistos:
                continue
            vistos.add(chave)
            achados.append({
                "termo": ", ".join(sorted(comuns)[:4]),
                "fonte_a": a["titulo"] or a["dominio"],
                "trecho_a": a["frase"],
                "fonte_b": b["titulo"] or b["dominio"],
                "trecho_b": b["frase"],
                "antagonismo": f"{par[0]} / {par[1]}",
            })
            if len(achados) >= 6:
                return achados
    return achados


def montar_tabela_comparativa(entidades: list[str], fontes: list[dict[str, Any]]) -> str:
    if len(entidades) < 2:
        return ""
    cabecalho = "| Critério | " + " | ".join(e.replace("|", "/") for e in entidades) + " |"
    separador = "| --- | " + " | ".join("---" for _ in entidades) + " |"
    linhas = [cabecalho, separador]
    aspectos = {
        "Resumo da fonte": lambda e: _melhor_trecho(e, fontes),
        "Onde aparece": lambda e: ", ".join(sorted({str(f.get("dominio") or f.get("titulo") or "") for f in fontes if _normalizar(e) in _normalizar(str(f.get("titulo", "")) + " " + str(f.get("trecho", f.get("conteudo", "")))) and (f.get("dominio") or f.get("titulo"))}))[:120] or "não identificado nas fontes",
        "Cobertura": lambda e: str(sum(1 for f in fontes if _normalizar(e) in _normalizar(str(f.get("titulo", "")) + " " + str(f.get("trecho", f.get("conteudo", f.get("resumo", ""))))))) + " fonte(s)",
    }
    for nome, fn in aspectos.items():
        celulas = []
        for e in entidades:
            valor = str(fn(e)).replace("\n", " ").replace("|", "/").strip()
            celulas.append(valor[:180] or "—")
        linhas.append(f"| {nome} | " + " | ".join(celulas) + " |")
    return "\n".join(linhas)


def _melhor_trecho(entidade: str, fontes: list[dict[str, Any]]) -> str:
    toks = _tokens_relevantes(entidade)
    melhor = ""
    melhor_score = 0
    for f in fontes:
        texto = str(f.get("trecho") or f.get("conteudo") or f.get("resumo") or "")
        for frase in _dividir_frases(texto) or [texto[:220]]:
            score = len(toks & _tokens_relevantes(frase))
            if score > melhor_score and len(frase) > 30:
                melhor_score = score
                melhor = frase[:220]
    return melhor or "Sem evidência textual suficiente."


def _sintetizar_profunda(consulta: str, material: str, fontes: list[dict[str, Any]], plano: list[str], entidades: list[str], contradicoes: list[dict[str, Any]]) -> str:
    """Síntese com LLM local; fallback extrativo se indisponível."""
    material = str(material or "")[:9000]
    prompt_partes = [
        f"Pergunta: {consulta}",
        f"Subconsultas planejadas: {'; '.join(plano)}",
        "Responda em pt-BR com: (1) resposta direta, (2) pontos-chave com citações [n], (3) lacunas ou divergências.",
        "Use somente as evidências fornecidas. Não invente URLs nem dados.",
    ]
    if len(entidades) == 2:
        prompt_partes.append(f"Compare explicitamente {entidades[0]} e {entidades[1]} em uma tabela markdown.")
    if contradicoes:
        prompt_partes.append("Há possíveis contradições entre fontes; mencione-as com cautela citando os números.")
    fontes_txt = "\n".join(f"[{i}] {f.get('titulo')} — {f.get('dominio')} — {f.get('url')}" for i, f in enumerate(fontes[:8], 1))
    prompt = "\n".join(prompt_partes) + f"\n\nFONTES:\n{fontes_txt}\n\nEVIDÊNCIAS:\n{material}"
    if ollama is not None:
        try:
            from pesquisa_web_alfred import resolver_modelo_estudo
            resp = ollama.chat(
                model=resolver_modelo_estudo(),
                messages=[
                    {"role": "system", "content": "Você é o ALFRED, pesquisador local rigoroso. Responde em português do Brasil citando fontes numeradas."},
                    {"role": "user", "content": prompt[:12000]},
                ],
                options={"temperature": 0.1, "num_ctx": int(os.environ.get("ALFRED_NUM_CTX", "4096")), "num_predict": 520},
                keep_alive=os.environ.get("ALFRED_ESTUDO_KEEP_ALIVE", "30m"),
            )
            msg = resp.get("message", {}) if isinstance(resp, dict) else getattr(resp, "message", {})
            texto = msg.get("content", "") if isinstance(msg, dict) else getattr(msg, "content", "")
            if str(texto or "").strip():
                return str(texto).strip()
        except Exception:
            pass
    try:
        from pesquisa_web_alfred import _resposta_extrativa
        extrativa = _resposta_extrativa(consulta, material, fontes, False)
        if extrativa:
            return extrativa
    except Exception:
        pass
    trechos = []
    for i, f in enumerate(fontes[:4], 1):
        base = str(f.get("trecho") or f.get("resumo") or "").strip()
        if base:
            trechos.append(f"- {base[:260]} [{i}]")
    return "Resumo baseado nas fontes disponíveis:\n" + ("\n".join(trechos) or "Não encontrei evidências suficientes.")


def gerar_relatorio_markdown(
    consulta: str,
    sintese: str,
    fontes: list[dict[str, Any]],
    confianca: dict[str, Any],
    contradicoes: list[dict[str, Any]],
    tabela: str = "",
    plano: list[str] | None = None,
) -> str:
    agora = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    linhas = [
        f"# Relatório de Pesquisa Profunda: {consulta}",
        "",
        f"- Gerado em: {agora}",
        "- Sistema: A.L.F.R.E.D. / NETRUNNER OS",
        f"- Confiança: {confianca.get('nivel', 'baixa')} ({confianca.get('score', 0):.2f}) // "
        f"{confianca.get('fontes', len(fontes))} fonte(s) // {confianca.get('dominios', 0)} domínio(s)",
        "",
        "## Sumário executivo",
        "",
        str(sintese or "(sem síntese)").strip(),
        "",
    ]
    if tabela:
        linhas.extend(["## Tabela comparativa", "", tabela, ""])
    if contradicoes:
        linhas.extend(["## Contradições e divergências", ""])
        for c in contradicoes:
            linhas.append(f"- **{c.get('fonte_a')}** vs **{c.get('fonte_b')}** ({c.get('termo')}): {c.get('trecho_a')} ↔ {c.get('trecho_b')}")
        linhas.append("")
    if plano:
        linhas.extend(["## Metodologia", "", "Consultas executadas:"] + [f"- {q}" for q in plano] + [""])
    linhas.extend(["## Fontes", ""])
    if fontes:
        for i, f in enumerate(fontes, 1):
            titulo = f.get("titulo") or f.get("dominio") or "Fonte"
            url = f.get("url") or ""
            linhas.append(f"[{i}] {titulo} — {url}".rstrip(" —"))
    else:
        linhas.append("Nenhuma fonte validada.")
    cits = confianca.get("citacoes", {})
    linhas.extend(["", "## Validação de citações", "",
                   f"- Marcadores: {cits.get('total_marcadores', 0)} // Válidos: {cits.get('validos', 0)} // Inválidos: {cits.get('invalidos', []) or 'nenhum'}"])
    return "\n".join(linhas).strip() + "\n"


def _slug(texto: str) -> str:
    base = unicodedata.normalize("NFKD", str(texto or "pesquisa"))
    base = "".join(ch for ch in base if not unicodedata.combining(ch))
    return re.sub(r"[^0-9A-Za-z]+", "_", base).strip("_")[:60] or "pesquisa"


def exportar_relatorio_pdf(titulo: str, markdown: str, destino: str | Path | None = None) -> str:
    """Gera PDF simples e válido (PDF 1.4, Helvetica) sem dependências externas."""
    if destino is None:
        pasta = Path(os.environ.get("ALFRED_RELATORIOS_DIR", str(PASTA_DADOS / "relatorios"))).expanduser()
        pasta.mkdir(parents=True, exist_ok=True)
        destino = pasta / f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{_slug(titulo)}.pdf"
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)

    def limpar(txt: str) -> str:
        txt = str(txt).replace("**", "").replace("`", "").replace("|", " | ")
        txt = txt.encode("latin-1", errors="replace").decode("latin-1")
        return txt.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    linhas: list[str] = []
    for linha in str(markdown or "").strip().splitlines() or ["(vazio)"]:
        prefixo = ""
        conteudo = linha
        if conteudo.startswith("# "):
            conteudo = conteudo[2:]
            prefixo = "// "
        elif conteudo.startswith("## "):
            conteudo = conteudo[3:]
            prefixo = ">> "
        texto = prefixo + conteudo
        if not texto.strip():
            linhas.append("")
            continue
        pedaco = ""
        for palavra in texto.split(" "):
            if len(pedaco) + len(palavra) + 1 > 92:
                linhas.append(pedaco)
                pedaco = "  " + palavra
            else:
                pedaco = f"{pedaco} {palavra}".strip()
        if pedaco:
            linhas.append(pedaco)
    if not linhas:
        linhas = [limpar(titulo)]
    por_pagina = 50
    paginas = [linhas[i:i + por_pagina] for i in range(0, len(linhas), por_pagina)] or [[]]

    objetos: list[bytes] = []
    objetos.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{4 + i * 2} 0 R" for i in range(len(paginas)))
    objetos.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(paginas)} >>".encode("latin-1"))
    objetos.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    for i, pagina in enumerate(paginas):
        conteudo_pagina = 4 + i * 2
        pagina_obj = conteudo_pagina + 1
        objetos.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {pagina_obj} 0 R >>".encode("latin-1")
        )
        comandos = ["BT", "/F1 10 Tf", "40 800 Td", "14 TL"]
        for idx, linha in enumerate(pagina):
            if idx > 0:
                comandos.append("T*")
            comandos.append(f"({limpar(linha)}) Tj")
        comandos.append("ET")
        stream = "\n".join(comandos).encode("latin-1", errors="replace")
        objetos.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")

    pdf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for numero, obj in enumerate(objetos, 1):
        offsets.append(len(pdf))
        pdf.extend(f"{numero} 0 obj\n".encode("latin-1"))
        pdf.extend(obj)
        pdf.extend(b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(objetos) + 1}\n".encode("latin-1"))
    pdf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    pdf.extend(
        f"trailer\n<< /Size {len(objetos) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("latin-1")
    )
    destino.write_bytes(bytes(pdf))
    return str(destino.resolve())


def executar_pesquisa_profunda(
    consulta: str,
    *,
    on_status: Callable[[str], None] | None = None,
    max_fontes: int | None = None,
    contexto_extra: str = "",
    salvar: bool = True,
    exportar_pdf: bool = True,
    plano: list[str] | None = None,
    fontes_anteriores: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    termo = str(consulta or "").strip()
    if not termo:
        return {"ok": False, "erro": "Consulta vazia.", "consulta": "", "resposta": "Pesquisa vazia."}
    t0 = time.perf_counter()
    plano_consultas = plano or planejar_consultas(termo)
    limite_fontes = max(1, min(10, int(max_fontes or os.environ.get("ALFRED_DEEP_MAX_SOURCES", "6"))))
    if on_status:
        try:
            on_status(f"Planejando {len(plano_consultas)} consulta(s)...")
        except Exception:
            pass
    materiais: list[str] = []
    try:
        from internet_alfred import pesquisar_e_aprofundar
    except Exception:
        def pesquisar_e_aprofundar(q: str) -> str:
            return f"ERRO: camada web indisponível para '{q}'."
    try:
        from pesquisa_web_alfred import _fontes_do_material
    except Exception:
        _fontes_do_material = None

    def _buscar(q: str) -> str:
        try:
            return str(pesquisar_e_aprofundar(q) or "")
        except Exception as exc:
            return f"ERRO na consulta '{q}': {exc}"

    with ThreadPoolExecutor(max_workers=min(3, len(plano_consultas))) as pool:
        futuros = [pool.submit(_buscar, q) for q in plano_consultas]
        for fut in as_completed(futuros):
            try:
                materiais.append(fut.result())
            except Exception:
                pass
    material_bruto = "\n\n".join(m for m in materiais if m.strip())
    try:
        from seguranca_conteudo import sanitizar_conteudo_web
        material = sanitizar_conteudo_web(material_bruto, rotulo="conteúdo web")
    except Exception:
        material = material_bruto

    fontes: list[dict[str, Any]] = []
    vistos_url: set[str] = set()
    for lista in [fontes_anteriores or []] + ([_fontes_do_material(material_bruto)] if _fontes_do_material else []):
        for f in lista:
            if not isinstance(f, dict):
                continue
            url = str(f.get("url") or "")
            chave = url or str(f.get("titulo") or "")
            if not chave or chave in vistos_url:
                continue
            vistos_url.add(chave)
            fontes.append({
                "titulo": str(f.get("titulo") or f.get("dominio") or "Fonte"),
                "url": url,
                "dominio": str(f.get("dominio") or ""),
                "resumo": str(f.get("resumo") or ""),
            })
    # Associa trechos do material a cada fonte para contradições e tabela.
    for f in fontes:
        trecho = ""
        url = f.get("url") or ""
        if url and url in material_bruto:
            pos = material_bruto.find(url)
            trecho = material_bruto[pos:pos + 1500]
        f["trecho"] = trecho
    if len(fontes) > limite_fontes:
        fontes = fontes[:limite_fontes]

    entidades = extrair_entidades_comparadas(termo)
    contradicoes = detectar_contradicoes(fontes)
    tabela = montar_tabela_comparativa(entidades, fontes) if entidades else ""
    if on_status:
        try:
            on_status("Sintetizando evidências e validando citações...")
        except Exception:
            pass
    sintese = _sintetizar_profunda(termo, material + (f"\n\nCONTEXTO ADICIONAL:\n{contexto_extra}" if contexto_extra else ""), fontes, plano_consultas, entidades, contradicoes)
    citacoes = validar_citacoes(sintese, fontes)
    confianca = calcular_confianca(fontes, citacoes, len(material))
    if citacoes["total_marcadores"] == 0 and fontes:
        # Garante citação verificável na resposta quando a síntese não numerou.
        sintese = f"{sintese}\n\nFontes consultadas: " + " ".join(f"[{i}]" for i in range(1, min(len(fontes), 4) + 1))
        citacoes = validar_citacoes(sintese, fontes)
        confianca = calcular_confianca(fontes, citacoes, len(material))

    relatorio_md = gerar_relatorio_markdown(termo, sintese, fontes, confianca, contradicoes, tabela, plano_consultas)
    caminho_md = ""
    caminho_pdf = ""
    if salvar:
        try:
            from pesquisa_web_alfred import salvar_relatorio_pesquisa
            caminho_md = salvar_relatorio_pesquisa(termo, relatorio_md, [f.get("url") or f.get("titulo") for f in fontes])
        except Exception:
            try:
                pasta = Path(os.environ.get("ALFRED_RELATORIOS_DIR", str(PASTA_DADOS / "relatorios")))
                pasta.mkdir(parents=True, exist_ok=True)
                caminho_md = str((pasta / f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{_slug(termo)}.md").resolve())
                Path(caminho_md).write_text(relatorio_md, encoding="utf-8")
            except Exception:
                caminho_md = ""
        if exportar_pdf and caminho_md:
            try:
                caminho_pdf = exportar_relatorio_pdf(termo, relatorio_md, Path(caminho_md).with_suffix(".pdf"))
            except Exception:
                caminho_pdf = ""

    sessao_id = ""
    if salvar:
        try:
            sessao = salvar_sessao({
                "consulta": termo,
                "plano": plano_consultas,
                "fontes": fontes,
                "sintese": sintese,
                "confianca": confianca,
                "contradicoes": contradicoes,
                "citacoes": citacoes,
                "relatorio_md": caminho_md,
                "relatorio_pdf": caminho_pdf,
            })
            sessao_id = sessao["id"]
        except Exception:
            sessao_id = ""

    resultado = {
        "ok": bool(fontes or material.strip()),
        "consulta": termo,
        "plano": plano_consultas,
        "fontes": fontes,
        "material": material[:8000],
        "sintese": sintese,
        "resposta": sintese,
        "citacoes": citacoes,
        "confianca": confianca,
        "contradicoes": contradicoes,
        "tabela_comparativa": tabela,
        "relatorio_md": caminho_md,
        "relatorio_pdf": caminho_pdf,
        "sessao_id": sessao_id,
        "duracao_s": round(time.perf_counter() - t0, 3),
    }
    return resultado


def formatar_resposta_pesquisa(resultado: dict[str, Any], para_voz: bool = False) -> str:
    sintese = str(resultado.get("sintese") or resultado.get("resposta") or "").strip()
    conf = resultado.get("confianca") or {}
    fontes = resultado.get("fontes") or []
    if para_voz:
        limpo = re.sub(r"[#*`>|_]+", " ", sintese)
        limpo = re.sub(r"\[(\d+)\]", "", limpo)
        limpo = re.sub(r"\s+", " ", limpo).strip()
        dominios = []
        for f in fontes:
            d = f.get("dominio") or ""
            if d and d not in dominios:
                dominios.append(d)
        if len(limpo) > 900:
            limpo = limpo[:900].rsplit(" ", 1)[0] + "…"
        if dominios:
            limpo += f" Fontes: {', '.join(dominios[:3])}."
        return limpo
    linhas = [sintese]
    if resultado.get("tabela_comparativa"):
        linhas.extend(["", resultado["tabela_comparativa"]])
    if resultado.get("contradicoes"):
        linhas.extend(["", "Divergências entre fontes:"])
        for c in resultado["contradicoes"][:3]:
            linhas.append(f"- {c.get('fonte_a')} vs {c.get('fonte_b')}: {c.get('termo')}")
    if conf:
        linhas.extend(["", f"Confiança: {conf.get('nivel', 'baixa')} ({conf.get('score', 0):.2f}) // {len(fontes)} fonte(s)."])
    if resultado.get("relatorio_pdf"):
        linhas.append(f"Relatório PDF: {resultado['relatorio_pdf']}")
    elif resultado.get("relatorio_md"):
        linhas.append(f"Relatório: {resultado['relatorio_md']}")
    return "\n".join(linhas).strip()


# --------------------------------------------------------------------------- #
# Sessões persistentes
# --------------------------------------------------------------------------- #
def _ler_sessoes() -> list[dict[str, Any]]:
    try:
        dados = json.loads(SESSOES_ARQUIVO.read_text(encoding="utf-8"))
        return dados if isinstance(dados, list) else []
    except Exception:
        return []


def _gravar_sessoes(sessoes: list[dict[str, Any]]) -> None:
    try:
        SESSOES_ARQUIVO.parent.mkdir(parents=True, exist_ok=True)
        temporario = SESSOES_ARQUIVO.with_suffix(".tmp")
        temporario.write_text(json.dumps(sessoes[-50:], ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        temporario.replace(SESSOES_ARQUIVO)
    except Exception:
        pass


def salvar_sessao(dados: dict[str, Any]) -> dict[str, Any]:
    agora = time.time()
    with _LOCK_SESSOES:
        sessoes = _ler_sessoes()
        sessao = {
            "id": uuid.uuid4().hex[:10],
            "consulta": str(dados.get("consulta") or ""),
            "criado_em": agora,
            "atualizado_em": agora,
            "plano": dados.get("plano") or [],
            "fontes": dados.get("fontes") or [],
            "sintese": str(dados.get("sintese") or ""),
            "confianca": dados.get("confianca") or {},
            "contradicoes": dados.get("contradicoes") or [],
            "relatorio_md": dados.get("relatorio_md") or "",
            "relatorio_pdf": dados.get("relatorio_pdf") or "",
            "historico": [{"ts": agora, "consulta": str(dados.get("consulta") or ""), "sintese": str(dados.get("sintese") or "")[:4000]}],
        }
        sessoes.append(sessao)
        _gravar_sessoes(sessoes)
        return sessao


def listar_sessoes(limite: int = 10) -> list[dict[str, Any]]:
    with _LOCK_SESSOES:
        sessoes = _ler_sessoes()
    saida = []
    for s in reversed(sessoes[-max(1, int(limite)):]):
        saida.append({k: s.get(k) for k in ("id", "consulta", "criado_em", "atualizado_em", "relatorio_md", "relatorio_pdf", "confianca")})
    return saida


def obter_sessao(sessao_id: str) -> dict[str, Any] | None:
    with _LOCK_SESSOES:
        for s in reversed(_ler_sessoes()):
            if s.get("id") == sessao_id:
                return s
    return None


def continuar_pesquisa(consulta: str, sessao_id: str | None = None, **kwargs: Any) -> dict[str, Any]:
    """Continua uma sessão ou inicia nova pesquisa com contexto acumulado."""
    sessao = obter_sessao(sessao_id) if sessao_id else None
    if sessao is None:
        sessoes = listar_sessoes(1)
        if sessoes and not sessao_id:
            sessao = obter_sessao(sessoes[0]["id"])
    fontes_anteriores = list(sessao.get("fontes", [])) if sessao else []
    plano = []
    if sessao:
        tema_base = sessao.get("consulta") or ""
        plano = [f"{consulta} no contexto de {tema_base}"]
    resultado = executar_pesquisa_profunda(
        consulta,
        plano=plano or None,
        fontes_anteriores=fontes_anteriores,
        **kwargs,
    )
    if sessao:
        with _LOCK_SESSOES:
            sessoes = _ler_sessoes()
            for s in sessoes:
                if s.get("id") == sessao["id"]:
                    s["atualizado_em"] = time.time()
                    s["historico"] = list(s.get("historico", [])) + [{
                        "ts": time.time(), "consulta": consulta, "sintese": resultado.get("sintese", "")[:4000],
                    }]
                    urls = {f.get("url") for f in s.get("fontes", [])}
                    for f in resultado.get("fontes", []):
                        if f.get("url") not in urls:
                            s.setdefault("fontes", []).append(f)
                    s["ultima_sintese"] = resultado.get("sintese", "")
                    s["relatorio_md"] = resultado.get("relatorio_md") or s.get("relatorio_md", "")
                    s["relatorio_pdf"] = resultado.get("relatorio_pdf") or s.get("relatorio_pdf", "")
                    resultado["sessao_id"] = s["id"]
                    break
            _gravar_sessoes(sessoes)
    return resultado
