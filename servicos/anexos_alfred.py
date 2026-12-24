"""Anexos genéricos do ALFRED: arquivos, pastas, imagens, vídeos, textos e binários.

Produz um resumo estruturado e um contexto compacto para o modelo, aplicando
limites de tamanho/profundidade e bloqueando arquivos sensíveis conhecidos.
"""
from __future__ import annotations

import os
import re
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

_DIRS_BLOQUEADOS = {
    ".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__",
    "backups", ".backups_alfred", ".ssh", ".gnupg", ".aws", ".kube", ".docker",
    ".config", ".local",
}
_NOMES_SENSIVEIS = {
    "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "credentials.json", "token.json",
    "secrets.json", ".netrc", ".npmrc", ".pypirc",
}
_SUFIXOS_SENSIVEIS = (".pem", ".key", ".p12", ".pfx", ".crt", ".jks", ".keystore")
_EXT_IMAGEM = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tiff", ".tif", ".ico", ".svg"}
_EXT_VIDEO = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".gifv", ".mpg", ".mpeg", ".wmv", ".flv", ".3gp", ".ogv", ".ts", ".mts", ".m2ts"}
_EXT_AUDIO = {".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac", ".opus", ".wma", ".aiff"}
_EXT_DOCUMENTO = {".pdf", ".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp", ".rtf", ".epub"}
_EXT_TEXTO = {
    ".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".xml", ".html", ".htm", ".css",
    ".scss", ".sass", ".less", ".yml", ".yaml", ".toml", ".ini", ".cfg", ".conf", ".properties",
    ".log", ".sql", ".sh", ".bash", ".zsh", ".bat", ".cmd", ".ps1", ".py", ".pyw", ".js",
    ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".vue", ".svelte", ".c", ".h", ".cpp", ".cc",
    ".cxx", ".hpp", ".java", ".kt", ".kts", ".cs", ".php", ".rb", ".swift", ".lua", ".dart",
    ".scala", ".ex", ".exs", ".r", ".pl", ".pm", ".hs", ".clj", ".fs", ".fsx", ".zig", ".nim",
    ".proto", ".graphql", ".gql", ".gitignore", ".env", ".rst", ".tex",
}
_EXT_CODIGO = {
    ".py", ".pyw", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".sh", ".bash", ".zsh",
    ".css", ".scss", ".html", ".htm", ".sql", ".rs", ".go", ".c", ".h", ".cpp", ".cc",
    ".cxx", ".hpp", ".java", ".kt", ".kts", ".cs", ".php", ".rb", ".swift", ".lua", ".dart",
    ".scala", ".ex", ".exs", ".r", ".pl", ".hs", ".clj", ".fs", ".zig", ".nim", ".proto",
    ".graphql", ".gql", ".json", ".yml", ".yaml", ".toml", ".ini", ".cfg", ".bat", ".ps1",
}
_EXT_ARQUIVO = {".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar", ".jar"}
_ANEXO_MAX_MB = 512
_MAX_ARQUIVOS_PASTA = 200
_MAX_PROFUNDIDADE = 4
_MAX_TEXTO_POR_ARQUIVO = 24_000
_MAX_CONTEXTO_CHARS = 12_000


def _limite_mb() -> int:
    try:
        return max(1, int(os.environ.get("ALFRED_ANEXO_MAX_MB", str(_ANEXO_MAX_MB)) or _ANEXO_MAX_MB))
    except Exception:
        return _ANEXO_MAX_MB


def _tamanho_legivel(tamanho: int) -> str:
    valor = float(max(0, int(tamanho or 0)))
    for unidade in ("B", "KB", "MB", "GB"):
        if valor < 1024 or unidade == "GB":
            return f"{int(valor)} B" if unidade == "B" else f"{valor:.1f} {unidade}"
        valor /= 1024.0
    return f"{valor:.1f} GB"


def _nome_sensivel(caminho: Path) -> bool:
    partes = [p.lower() for p in PurePosixPath(caminho.name).parts]
    nome = partes[-1] if partes else caminho.name.lower()
    if nome in _DIRS_BLOQUEADOS or nome in _NOMES_SENSIVEIS or nome == ".env" or nome.startswith(".env."):
        return True
    if nome.endswith(_SUFIXOS_SENSIVEIS):
        return True
    for parte in caminho.parts[:-1]:
        if parte.lower() in _DIRS_BLOQUEADOS:
            return True
    return False


def _dir_bloqueado(caminho: Path) -> bool:
    return caminho.name.lower() in _DIRS_BLOQUEADOS


def categoria_anexo(caminho: str | Path) -> str:
    ext = Path(caminho).suffix.lower()
    if ext in _EXT_IMAGEM:
        return "imagem"
    if ext in _EXT_VIDEO:
        return "vídeo"
    if ext in _EXT_AUDIO:
        return "áudio"
    if ext in _EXT_DOCUMENTO:
        return "documento"
    if ext in _EXT_CODIGO:
        return "código"
    if ext in _EXT_TEXTO:
        return "texto"
    if ext in _EXT_ARQUIVO:
        return "arquivo compactado"
    return "binário/outro"


def _ler_texto(caminho: Path, tamanho: int, limite: int) -> tuple[bool, str]:
    try:
        with caminho.open("rb") as fh:
            amostra = fh.read(min(tamanho, max(limite * 4, 8192)))
        if b"\x00" in amostra[:4096]:
            return False, ""
        return True, amostra.decode("utf-8", errors="replace")[:limite]
    except Exception:
        return False, ""


def _resumir_zip(caminho: Path) -> str:
    try:
        with zipfile.ZipFile(caminho) as zf:
            nomes = zf.namelist()
        if not nomes:
            return "arquivo compactado vazio"
        amostra = ", ".join(nomes[:30])
        extra = f" ... (+{len(nomes) - 30})" if len(nomes) > 30 else ""
        return f"arquivo compactado com {len(nomes)} item(ns): {amostra}{extra}"
    except Exception as exc:
        return f"arquivo compactado (não foi possível listar: {exc})"


def _analisar_item(caminho: Path, *, analisar_midias: bool, max_mb: int, limite_texto: int) -> dict[str, Any]:
    ext = caminho.suffix.lower()
    categoria = categoria_anexo(caminho)
    try:
        tamanho = caminho.stat().st_size
    except Exception as exc:
        return {
            "nome": caminho.name, "caminho": str(caminho), "tipo": "arquivo",
            "categoria": categoria, "tamanho": 0, "tamanho_legivel": "0 B",
            "erro": f"não foi possível ler o tamanho ({exc})",
        }
    item: dict[str, Any] = {
        "nome": caminho.name,
        "caminho": str(caminho),
        "tipo": "arquivo",
        "categoria": categoria,
        "extensao": ext,
        "tamanho": tamanho,
        "tamanho_legivel": _tamanho_legivel(tamanho),
        "conteudo": "",
        "analise": "",
        "resumo": "",
    }
    if tamanho > max_mb * 1024 * 1024:
        item["aviso"] = f"excede o limite de {max_mb} MB para leitura/análise"
        item["resumo"] = f"{categoria} ({item['tamanho_legivel']})"
        return item

    if categoria in ("texto", "código"):
        ok, texto = _ler_texto(caminho, tamanho, limite_texto)
        if ok:
            item["conteudo"] = texto
            item["resumo"] = f"{categoria}, {len(texto)} caractere(s) lidos"
        else:
            item["categoria"] = "binário/outro"
            item["resumo"] = "arquivo binário sem texto UTF-8 legível"
        return item

    if categoria == "documento":
        try:
            try:
                from documentos_alfred import ler_documento
            except Exception:
                from servicos.documentos_alfred import ler_documento  # type: ignore
            res = ler_documento(str(caminho), max_chars=limite_texto)
            if res.get("ok"):
                item["conteudo"] = str(res.get("texto") or "")[:limite_texto]
                item["formato"] = res.get("formato", ext.lstrip("."))
                item["resumo"] = f"documento {item['formato']}, texto extraído"
            else:
                item["resumo"] = f"documento não extraído: {res.get('erro') or 'formato não suportado'}"
        except Exception as exc:
            item["resumo"] = f"documento não extraído: {exc}"
        return item

    if categoria == "imagem":
        if ext == ".svg":
            ok, texto = _ler_texto(caminho, tamanho, min(limite_texto, 8_000))
            if ok:
                item["conteudo"] = texto
            item["resumo"] = "imagem vetorial SVG"
            return item
        if analisar_midias:
            try:
                try:
                    from visao_alfred import analisar_imagem
                except Exception:
                    from servicos.visao_alfred import analisar_imagem  # type: ignore
                analise = analisar_imagem(str(caminho))
                if analise.startswith("Erro") or analise.startswith("Erro:"):
                    item["aviso_visao"] = analise[:300]
                else:
                    item["analise"] = analise[:limite_texto]
            except Exception as exc:
                item["aviso_visao"] = str(exc)[:300]
        item["resumo"] = f"imagem ({item['tamanho_legivel']})" + (" com análise visual" if item["analise"] else "")
        return item

    if categoria == "vídeo":
        if analisar_midias:
            try:
                try:
                    from visao_alfred import analisar_video
                except Exception:
                    from servicos.visao_alfred import analisar_video  # type: ignore
                analise = analisar_video(str(caminho))
                if analise.startswith("Erro") or analise.startswith("Erro:"):
                    item["aviso_visao"] = analise[:400]
                else:
                    item["analise"] = analise[:limite_texto]
            except Exception as exc:
                item["aviso_visao"] = str(exc)[:400]
        item["resumo"] = f"vídeo ({item['tamanho_legivel']})" + (" com análise visual" if item["analise"] else "")
        return item

    if categoria == "áudio":
        item["resumo"] = f"áudio ({item['tamanho_legivel']}); transcrição automática não disponível"
        return item

    if categoria == "arquivo compactado":
        item["resumo"] = _resumir_zip(caminho)
        return item

    item["resumo"] = f"arquivo binário/outro ({item['tamanho_legivel']})"
    return item


def _coletar_pasta(raiz: Path, *, max_arquivos: int, max_profundidade: int) -> tuple[list[Path], list[str], bool]:
    arquivos: list[Path] = []
    erros: list[str] = []
    truncado = False
    for atual, dirs, nomes in os.walk(raiz, followlinks=False):
        atual_path = Path(atual)
        try:
            profundidade = len(atual_path.relative_to(raiz).parts)
        except ValueError:
            profundidade = 0
        dirs[:] = sorted(d for d in dirs if not _dir_bloqueado(atual_path / d) and not (atual_path / d).is_symlink())
        if profundidade >= max_profundidade:
            dirs[:] = []
        for nome in sorted(nomes):
            caminho = atual_path / nome
            if caminho.is_symlink():
                continue
            if _nome_sensivel(caminho):
                continue
            arquivos.append(caminho)
            if len(arquivos) >= max_arquivos:
                truncado = True
                break
        if truncado:
            break
    if truncado:
        erros.append(f"pasta '{raiz.name}': limite de {max_arquivos} arquivos atingido; listagem truncada")
    return arquivos, erros, truncado


def _bloco_item(item: dict[str, Any]) -> str:
    cabecalho = f"- {item['nome']} [{item.get('categoria', '?')}, {item.get('tamanho_legivel', '?')}]"
    if item.get("conteudo"):
        texto = str(item["conteudo"]).rstrip()
        return f"{cabecalho}:\n```\n{texto}\n```"
    if item.get("analise"):
        return f"{cabecalho}:\n{str(item['analise']).rstrip()}"
    if item.get("resumo"):
        return f"{cabecalho}: {item['resumo']}"
    if item.get("erro"):
        return f"{cabecalho}: ERRO - {item['erro']}"
    if item.get("aviso"):
        return f"{cabecalho}: {item['aviso']}"
    return cabecalho


def processar_anexos(
    caminhos: list[str] | tuple[str, ...] | str,
    pergunta: str = "",
    *,
    analisar_midias: bool = True,
    max_arquivos: int = _MAX_ARQUIVOS_PASTA,
    max_profundidade: int = _MAX_PROFUNDIDADE,
    max_contexto_chars: int = _MAX_CONTEXTO_CHARS,
) -> dict[str, Any]:
    """Processa arquivos e/ou pastas e devolve resumo, itens, erros e contexto para o modelo."""
    if isinstance(caminhos, (str, Path)):
        lista = [str(caminhos)]
    else:
        lista = [str(c or "") for c in (caminhos or [])]
    max_mb = _limite_mb()
    itens: list[dict[str, Any]] = []
    erros: list[str] = []
    blocos: list[str] = []
    vistos: set[str] = set()
    total_bytes = 0
    categorias: dict[str, int] = {}
    arquivos_analisados = 0

    for bruto in lista:
        texto_bruto = bruto.strip()
        if not texto_bruto:
            continue
        try:
            caminho = Path(texto_bruto).expanduser().resolve()
        except Exception as exc:
            erros.append(f"{texto_bruto}: caminho inválido ({exc})")
            continue
        chave = str(caminho)
        if chave in vistos:
            continue
        vistos.add(chave)
        if not caminho.exists():
            erros.append(f"{caminho.name or texto_bruto}: não encontrado")
            continue
        if _nome_sensivel(caminho):
            erros.append(f"{caminho.name}: arquivo/pasta sensível bloqueado pela política de segurança")
            continue

        if caminho.is_dir():
            arquivos, erros_pasta, truncado = _coletar_pasta(
                caminho, max_arquivos=max_arquivos, max_profundidade=max_profundidade,
            )
            erros.extend(erros_pasta)
            pasta_info: dict[str, Any] = {
                "nome": caminho.name,
                "caminho": str(caminho),
                "tipo": "pasta",
                "categoria": "pasta",
                "tamanho": 0,
                "tamanho_legivel": "0 B",
                "quantidade_arquivos": len(arquivos),
                "truncada": truncado,
                "resumo": f"pasta com {len(arquivos)} arquivo(s) analisado(s)",
            }
            itens.append(pasta_info)
            linhas_pasta = [f"PASTA: {caminho.name} ({len(arquivos)} arquivo(s))"]
            for arquivo in arquivos:
                rel = arquivo.relative_to(caminho).as_posix()
                item = _analisar_item(
                    arquivo, analisar_midias=analisar_midias, max_mb=max_mb,
                    limite_texto=min(_MAX_TEXTO_POR_ARQUIVO, max(1000, max_contexto_chars)),
                )
                item["nome"] = rel
                itens.append(item)
                categoria = str(item.get("categoria") or "?")
                categorias[categoria] = categorias.get(categoria, 0) + 1
                tamanho = int(item.get("tamanho") or 0)
                pasta_info["tamanho"] += tamanho
                total_bytes += tamanho
                arquivos_analisados += 1
                linhas_pasta.append(f"  * {rel} [{categoria}, {item.get('tamanho_legivel', '?')}]")
                if item.get("conteudo") or item.get("analise"):
                    blocos.append(f"[{caminho.name}/{rel}]\n{_bloco_item(item)}")
                elif item.get("erro"):
                    erros.append(f"{caminho.name}/{rel}: {item['erro']}")
            pasta_info["tamanho_legivel"] = _tamanho_legivel(pasta_info["tamanho"])
            pasta_info["resumo"] = f"pasta com {len(arquivos)} arquivo(s), {pasta_info['tamanho_legivel']}"
            blocos.insert(0, "\n".join(linhas_pasta))
            continue

        if not caminho.is_file():
            erros.append(f"{caminho.name}: não é arquivo nem pasta")
            continue
        item = _analisar_item(
            caminho, analisar_midias=analisar_midias, max_mb=max_mb,
            limite_texto=min(_MAX_TEXTO_POR_ARQUIVO, max(1000, max_contexto_chars)),
        )
        itens.append(item)
        categoria = str(item.get("categoria") or "?")
        categorias[categoria] = categorias.get(categoria, 0) + 1
        total_bytes += int(item.get("tamanho") or 0)
        arquivos_analisados += 1
        if item.get("erro"):
            erros.append(f"{caminho.name}: {item['erro']}")
        blocos.append(_bloco_item(item))

    contexto = "--- ANEXOS ENVIADOS PELO USUÁRIO ---\n" + "\n".join(blocos) if blocos else ""
    if len(contexto) > max_contexto_chars:
        contexto = contexto[: max(0, max_contexto_chars - 60)].rstrip() + "\n[contexto de anexos truncado]"
    resumo_partes = [f"{qtd} {cat}" for cat, qtd in sorted(categorias.items())]
    resumo = (
        f"{arquivos_analisados} arquivo(s) processado(s), {_tamanho_legivel(total_bytes)}"
        + (f" ({', '.join(resumo_partes)})" if resumo_partes else "")
    )
    pergunta_limpa = (pergunta or "").strip()
    return {
        "ok": bool(itens) or (not erros),
        "resumo": resumo,
        "itens": itens,
        "erros": erros,
        "contexto": contexto,
        "pergunta": pergunta_limpa,
        "total_arquivos": arquivos_analisados,
        "total_bytes": total_bytes,
        "categorias": categorias,
    }


def formatar_resultado_anexos(resultado: dict[str, Any]) -> str:
    """Formata o resultado de processar_anexos para o chat ou ferramenta."""
    if not isinstance(resultado, dict):
        return "ERRO: resultado de anexos inválido."
    linhas: list[str] = []
    for item in resultado.get("itens") or []:
        if not isinstance(item, dict):
            continue
        tipo = item.get("tipo", "arquivo")
        nome = item.get("nome", "?")
        if tipo == "pasta":
            linhas.append(f"PASTA {nome}: {item.get('resumo', '')}")
        else:
            rotulo = item.get("resumo") or item.get("erro") or item.get("aviso") or item.get("categoria", "")
            linhas.append(f"ARQUIVO {nome} [{item.get('categoria', '?')}, {item.get('tamanho_legivel', '?')}]: {rotulo}")
        if item.get("analise"):
            linhas.append(f"  ANÁLISE: {str(item['analise'])[:2000]}")
    for erro in resultado.get("erros") or []:
        linhas.append(f"AVISO: {erro}")
    if not linhas:
        return "Nenhum anexo processado."
    return "\n".join(linhas)


def analisar_anexos(caminhos: list[str] | str, pergunta: str = "") -> str:
    """Ferramenta de chat: inspeciona arquivos/pastas e resume ou interpreta o conteúdo."""
    res = processar_anexos(caminhos, pergunta=pergunta, analisar_midias=True)
    if not res.get("ok") and not res.get("itens"):
        return "ERRO ao processar anexos: " + "; ".join(res.get("erros") or ["não foi possível ler os anexos"])
    partes = [res.get("resumo", ""), formatar_resultado_anexos(res)]
    contexto = str(res.get("contexto") or "").strip()
    if contexto:
        partes.append(contexto[:8000])
    if pergunta and any(item.get("analise") or item.get("conteudo") for item in res.get("itens") or []):
        partes.append("(Conteúdo dos anexos preparado para interpretação pelo modelo.)")
    return "\n".join(p for p in partes if p).strip()
