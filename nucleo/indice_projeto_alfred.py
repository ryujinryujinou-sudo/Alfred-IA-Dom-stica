"""Índice local (SQLite + FTS5) do projeto para busca semântica/estrutural rápida.

Indexa arquivos de texto em blocos e símbolos Python (classes/funções) de forma
incremental por mtime/tamanho. Não substitui leitura de arquivos: serve para o
ALFRED localizar rapidamente onde algo está definido ou mencionado.
"""
from __future__ import annotations

import ast
import os
import re
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

import caminhos_alfred as _cam

DB_INDICE = Path(
    os.environ.get("ALFRED_INDICE_DB", str(_cam.PASTA_DADOS / "indice_projeto.db"))
)
_DIRS_IGNORADOS = {
    "__pycache__", ".git", ".venv", "venv", "node_modules", ".mypy_cache",
    ".pytest_cache", "backups", ".backups_alfred", "dist", "build", "dados",
    "logs", ".idea", ".vscode", ".qoder", "recursos",
}
_EXTENSOES = {
    ".py", ".pyw", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".json",
    ".md", ".txt", ".sh", ".bash", ".css", ".scss", ".sass", ".less", ".html", ".htm",
    ".vue", ".svelte", ".yml", ".yaml", ".toml", ".ini", ".cfg", ".sql",
    ".rs", ".go", ".c", ".h", ".cpp", ".cc", ".cxx", ".hpp", ".java", ".kt", ".kts",
    ".cs", ".php", ".rb", ".swift", ".lua", ".dart", ".scala", ".ex", ".exs",
    ".r", ".pl", ".pm", ".hs", ".clj", ".fs", ".fsx", ".zig", ".nim", ".proto",
    ".graphql", ".gql",
}
_MAX_BYTES = int(os.environ.get("ALFRED_INDICE_MAX_BYTES", "700000"))
_LINHAS_BLOCO = 40
_LOCK = threading.Lock()


def _conectar() -> sqlite3.Connection:
    DB_INDICE.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_INDICE), timeout=15)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS arquivos ("
        "caminho TEXT PRIMARY KEY, mtime REAL, tamanho INTEGER, "
        "linguagem TEXT, indexado_em TEXT)"
    )
    conn.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS busca_fts USING fts5("
        "caminho UNINDEXED, linha UNINDEXED, tipo UNINDEXED, conteudo, "
        "tokenize='unicode61 remove_diacritics 2')"
    )
    return conn


def _agora() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _simbolos_python(texto: str) -> list[tuple[int, str, str]]:
    try:
        arvore = ast.parse(texto)
    except Exception:
        return []
    saida: list[tuple[int, str, str]] = []
    for node in ast.walk(arvore):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if isinstance(node, ast.ClassDef):
                tipo = "classe"
                assinatura = ""
            else:
                tipo = "funcao"
                try:
                    args = [a.arg for a in node.args.args]
                    if node.args.vararg:
                        args.append("*" + node.args.vararg.arg)
                    if node.args.kwarg:
                        args.append("**" + node.args.kwarg.arg)
                    assinatura = "(" + ", ".join(args) + ")"
                except Exception:
                    assinatura = "()"
            doc = ""
            try:
                doc = ast.get_docstring(node) or ""
            except Exception:
                doc = ""
            linha = int(getattr(node, "lineno", 1) or 1)
            conteudo = f"{tipo} {node.name}{assinatura} {doc[:240]}".strip()
            saida.append((linha, tipo, conteudo))
    return saida


def _blocos(texto: str, tamanho: int = _LINHAS_BLOCO) -> list[tuple[int, str]]:
    linhas = texto.splitlines()
    blocos: list[tuple[int, str]] = []
    for i in range(0, len(linhas), tamanho):
        bloco = "\n".join(linhas[i:i + tamanho]).strip()
        if bloco:
            blocos.append((i + 1, bloco))
    return blocos


def _indexar_conteudo(conn: sqlite3.Connection, alvo: Path, texto: str, mtime: float, tamanho: int) -> int:
    caminho = str(alvo)
    conn.execute("DELETE FROM busca_fts WHERE caminho = ?", (caminho,))
    linhas: list[tuple[str, int, str, str]] = []
    for linha, bloco in _blocos(texto):
        linhas.append((caminho, linha, "codigo", bloco))
    if alvo.suffix.lower() in {".py", ".pyw"}:
        for linha, tipo, conteudo in _simbolos_python(texto):
            linhas.append((caminho, linha, "simbolo", conteudo))
    if linhas:
        conn.executemany(
            "INSERT INTO busca_fts (caminho, linha, tipo, conteudo) VALUES (?, ?, ?, ?)",
            linhas,
        )
    conn.execute(
        "INSERT INTO arquivos (caminho, mtime, tamanho, linguagem, indexado_em) "
        "VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(caminho) DO UPDATE SET mtime=excluded.mtime, tamanho=excluded.tamanho, "
        "linguagem=excluded.linguagem, indexado_em=excluded.indexado_em",
        (caminho, mtime, tamanho, alvo.suffix.lower().lstrip("."), _agora()),
    )
    return len(linhas)


def indexar_arquivo(caminho: str) -> bool:
    """Indexa (ou reindexa) um único arquivo de texto. Falhas são silenciosas."""
    try:
        alvo = Path(caminho).expanduser().resolve()
        if not alvo.is_file() or alvo.suffix.lower() not in _EXTENSOES:
            return False
        st = alvo.stat()
        if st.st_size > _MAX_BYTES:
            return False
        dados = alvo.read_bytes()
        if b"\x00" in dados[:2048]:
            return False
        texto = dados.decode("utf-8", errors="replace")
        with _LOCK:
            conn = _conectar()
            try:
                _indexar_conteudo(conn, alvo, texto, st.st_mtime, st.st_size)
                conn.commit()
            finally:
                conn.close()
        return True
    except Exception:
        return False


def _coletar_arquivos(raiz: Path) -> list[Path]:
    if raiz.is_file():
        return [raiz] if raiz.suffix.lower() in _EXTENSOES else []
    arquivos: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(raiz, followlinks=False):
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in _DIRS_IGNORADOS and not d.startswith(".")
        )
        for nome in sorted(filenames):
            if nome.startswith("."):
                continue
            p = Path(dirpath) / nome
            if p.suffix.lower() in _EXTENSOES:
                arquivos.append(p)
    return arquivos


def indexar_projeto(caminho: str = ".", forcar: bool = False) -> str:
    """Varre o projeto e atualiza o índice FTS5 incrementalmente."""
    bruto = (caminho or ".").strip() or "."
    if bruto in {".", "./"}:
        raiz = Path(_cam.PASTA_BASE)
    else:
        raiz = Path(os.path.expanduser(bruto))
        if not raiz.is_absolute():
            try:
                raiz = Path(_cam.resolver_caminho_projeto(bruto))
            except Exception:
                raiz = Path(_cam.PASTA_BASE) / bruto
    try:
        raiz = raiz.resolve()
    except Exception as exc:
        return f"ERRO: caminho inválido: {exc}"
    if not raiz.exists():
        return f"ERRO: caminho não existe: {raiz}"

    arquivos = _coletar_arquivos(raiz)
    novos = pulados = erros = trechos = simbolos = ignorados = remover = 0
    with _LOCK:
        conn = _conectar()
        try:
            existentes = {
                row[0]: (float(row[1]), int(row[2]))
                for row in conn.execute("SELECT caminho, mtime, tamanho FROM arquivos")
            }
            for p in arquivos:
                caminho = str(p)
                try:
                    st = p.stat()
                except OSError:
                    erros += 1
                    continue
                if st.st_size > _MAX_BYTES:
                    ignorados += 1
                    continue
                if not forcar and existentes.get(caminho) == (st.st_mtime, st.st_size):
                    pulados += 1
                    continue
                try:
                    dados = p.read_bytes()
                    if b"\x00" in dados[:2048]:
                        ignorados += 1
                        continue
                    texto = dados.decode("utf-8", errors="replace")
                    qtd = _indexar_conteudo(conn, p, texto, st.st_mtime, st.st_size)
                    trechos += qtd
                    if p.suffix.lower() in {".py", ".pyw"}:
                        simbolos += len(_simbolos_python(texto))
                    novos += 1
                except Exception:
                    erros += 1
            presentes = {str(p) for p in arquivos}
            obsoletos = [c for c in existentes if c not in presentes]
            for c in obsoletos:
                conn.execute("DELETE FROM busca_fts WHERE caminho = ?", (c,))
                conn.execute("DELETE FROM arquivos WHERE caminho = ?", (c,))
            remover = len(obsoletos)
            conn.commit()
        finally:
            conn.close()

    return (
        f"Índice atualizado em {raiz}: {len(arquivos)} arquivo(s) varrido(s), "
        f"{novos} indexado(s), {pulados} inalterado(s), {trechos} trecho(s), "
        f"{simbolos} símbolo(s) Python, {ignorados} ignorado(s), {erros} erro(s), "
        f"{remover} removido(s). Banco: {DB_INDICE}"
    )


def _consulta_fts(consulta: str) -> str:
    tokens = re.findall(r"[0-9A-Za-zÀ-ÿ_]+", consulta or "")
    tokens = [t for t in tokens if t][:10]
    consulta_limpa = " ".join(tokens)
    if not consulta_limpa:
        return ""
    if len(tokens) == 1:
        return f"{tokens[0]}*"
    # AND entre termos com prefixo; mais previsível que depender do parser livre.
    return " AND ".join(f"{t}*" for t in tokens)


def buscar_no_indice(consulta: str, limite: int = 20) -> str:
    """Busca por símbolos e trechos de código já indexados."""
    termo = (consulta or "").strip()
    if not termo:
        return "ERRO: consulta de busca vazia."
    query = _consulta_fts(termo)
    if not query:
        return "ERRO: consulta sem termos indexáveis."
    limite = max(1, min(int(limite or 20), 80))
    try:
        with _LOCK:
            conn = _conectar()
            try:
                total_arquivos = conn.execute("SELECT COUNT(*) FROM arquivos").fetchone()[0]
                if not total_arquivos:
                    return "Índice vazio. Execute indexar_projeto antes de buscar."
                rows = conn.execute(
                    "SELECT caminho, linha, tipo, "
                    "snippet(busca_fts, 3, '[', ']', '...', 12), bm25(busca_fts) "
                    "FROM busca_fts WHERE busca_fts MATCH ? "
                    "ORDER BY bm25(busca_fts) LIMIT ?",
                    (query, limite),
                ).fetchall()
            finally:
                conn.close()
    except sqlite3.OperationalError as exc:
        return (
            f"ERRO no índice FTS5 ({exc}). "
            "Execute indexar_projeto com forcar=True para reconstruir."
        )
    except Exception as exc:
        return f"ERRO ao buscar no índice: {exc}"

    if not rows:
        return f"Nenhum resultado para '{consulta}' no índice ({total_arquivos} arquivo(s) indexado(s))."
    linhas = [f"Índice: {len(rows)} resultado(s) para '{consulta}'"]
    for caminho, linha, tipo, trecho, _score in rows:
        limpo = re.sub(r"\s+", " ", str(trecho or "")).strip()
        if len(limpo) > 220:
            limpo = limpo[:220] + "..."
        linhas.append(f"{caminho}:{linha} [{tipo}] {limpo}")
    return "\n".join(linhas)



def buscar_hits_no_indice(consulta: str, limite: int = 20, raiz: str | None = None) -> list[dict[str, Any]]:
    """Retorna resultados estruturados do índice, opcionalmente restritos a uma raiz."""
    termo = (consulta or "").strip()
    if not termo:
        return []
    query = _consulta_fts(termo)
    if not query:
        return []
    limite = max(1, min(int(limite or 20), 80))
    raiz_path: Path | None = None
    if raiz:
        try:
            raiz_path = Path(raiz).expanduser().resolve()
        except Exception:
            raiz_path = None
    try:
        with _LOCK:
            conn = _conectar()
            try:
                total_arquivos = conn.execute("SELECT COUNT(*) FROM arquivos").fetchone()[0]
                if not total_arquivos:
                    return []
                if raiz_path is not None:
                    prefixo = str(raiz_path).rstrip(os.sep) + os.sep
                    like = prefixo.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
                    rows = conn.execute(
                        "SELECT caminho, linha, tipo, "
                        "snippet(busca_fts, 3, '[', ']', '...', 12), bm25(busca_fts) "
                        "FROM busca_fts WHERE busca_fts MATCH ? AND caminho LIKE ? ESCAPE '\\' "
                        "ORDER BY bm25(busca_fts) LIMIT ?",
                        (query, like, limite),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT caminho, linha, tipo, "
                        "snippet(busca_fts, 3, '[', ']', '...', 12), bm25(busca_fts) "
                        "FROM busca_fts WHERE busca_fts MATCH ? "
                        "ORDER BY bm25(busca_fts) LIMIT ?",
                        (query, limite),
                    ).fetchall()
            finally:
                conn.close()
    except Exception:
        return []
    hits: list[dict[str, Any]] = []
    for caminho, linha, tipo, trecho, score in rows:
        absoluto = Path(str(caminho))
        exibicao = str(caminho)
        if raiz_path is not None:
            try:
                exibicao = absoluto.resolve().relative_to(raiz_path).as_posix()
            except Exception:
                continue
        limpo = re.sub(r"\s+", " ", str(trecho or "")).strip()
        if len(limpo) > 220:
            limpo = limpo[:220] + "..."
        hits.append({
            "caminho": exibicao,
            "caminho_absoluto": str(absoluto),
            "linha": int(linha or 0),
            "tipo": str(tipo or ""),
            "trecho": limpo,
            "score": float(score or 0.0),
        })
    return hits


def status_indice() -> str:
    """Retorna estatísticas do índice local do projeto."""
    try:
        with _LOCK:
            conn = _conectar()
            try:
                arqs = conn.execute("SELECT COUNT(*) FROM arquivos").fetchone()[0]
                chunks = conn.execute("SELECT COUNT(*) FROM busca_fts").fetchone()[0]
                sims = conn.execute("SELECT COUNT(*) FROM busca_fts WHERE tipo='simbolo'").fetchone()[0]
                ultimo = conn.execute("SELECT MAX(indexado_em) FROM arquivos").fetchone()[0]
            finally:
                conn.close()
        tam = DB_INDICE.stat().st_size if DB_INDICE.exists() else 0
        return (
            f"Índice do projeto: {arqs} arquivo(s), {chunks} trecho(s), "
            f"{sims} símbolo(s) Python, banco {tam} bytes em {DB_INDICE}, "
            f"última indexação: {ultimo or 'nunca'}."
        )
    except Exception as exc:
        return f"ERRO ao consultar status do índice: {exc}"
