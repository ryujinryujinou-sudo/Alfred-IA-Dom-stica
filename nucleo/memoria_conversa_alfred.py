"""Memória persistente de conversas e aprendizados do ALFRED por usuário.

Usa o mesmo banco SQLite local da memória unificada, com tabela própria de
mensagens e índice FTS5 opcional. Mantém isolamento por usuário, evita segredos
óbvios e extrai aprendizados explícitos para a memória de longo prazo.
"""
from __future__ import annotations

import os
import re
import sqlite3
import threading
import time
import unicodedata
from pathlib import Path
from typing import Any

BASE = Path(__file__).resolve().parent.parent
DB_PADRAO = BASE / "dados" / "memoria_unificada.db"

_MAX_MENSAGENS_POR_USUARIO = 400
_MAX_CHARS_USUARIO = 1800
_MAX_CHARS_RESPOSTA = 2400

_SEGREDO_RE = re.compile(
    r"(?i)\b(senha|password|passcode|token|api[ _-]?key|chave de api|secret|segredo|"
    r"cpf|cnpj|cart[aã]o|passaporte|conta banc[aá]ria|pix|iban|swift)\b"
    r"(?:\s*(?:[ée]|:|=)\s*|\s+)([^\s,;.!?]{3,})"
)
_TOKEN_LONGO_RE = re.compile(r"\b[A-Za-z0-9_\-]{32,}\b")
_URL_CRED_RE = re.compile(r"(https?://)[^/\s:@]+:[^/\s@]+@")
_STOPWORDS = {
    "que", "para", "com", "uma", "umas", "uns", "dos", "das", "por", "como",
    "voce", "vc", "seu", "sua", "seus", "suas", "sobre", "isso", "esta", "este",
    "esse", "essa", "muito", "mais", "nao", "sim", "alfred", "the", "and",
    "foi", "era", "ser", "tem", "ter", "aqui", "agora", "hoje", "ontem",
}


def _normalizar(texto: str) -> str:
    base = unicodedata.normalize("NFKD", str(texto or ""))
    base = "".join(ch for ch in base if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", base.lower()).strip()


def _tokens(texto: str, *, remover_stopwords: bool = False) -> set[str]:
    tokens = {t for t in re.findall(r"[a-z0-9_]{3,}", _normalizar(texto))}
    if remover_stopwords:
        tokens -= _STOPWORDS
    return tokens


def _sanitizar_usuario(usuario_id: str | None) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "", str(usuario_id or ""))


def _sanitizar_conteudo(texto: Any, limite: int) -> str:
    valor = str(texto or "").strip()
    if not valor:
        return ""
    valor = _URL_CRED_RE.sub(r"\1***@", valor)
    valor = _SEGREDO_RE.sub(r"\1: [oculto]", valor)
    valor = _TOKEN_LONGO_RE.sub("[token]", valor)
    valor = re.sub(r"[ \t]+", " ", valor)
    valor = re.sub(r"\n{3,}", "\n\n", valor)
    valor = valor.strip()
    if len(valor) > limite:
        valor = valor[: limite - 1].rstrip() + "…"
    return valor


def _caminho_padrao() -> Path:
    return Path(os.environ.get("ALFRED_MEMORIA_DB", str(DB_PADRAO)))


class MemoriaConversa:
    def __init__(self, caminho: Path | str | None = None):
        self.caminho = Path(caminho or _caminho_padrao())
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.caminho), check_same_thread=False, timeout=10)
        self._conn.row_factory = sqlite3.Row
        self._fts = True
        self._inicializar()

    def _inicializar(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            try:
                cur.execute("PRAGMA journal_mode=WAL")
            except sqlite3.OperationalError:
                pass
            cur.execute(
                """CREATE TABLE IF NOT EXISTS conversas (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    usuario_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    origem TEXT NOT NULL DEFAULT ''
                )"""
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_conversas_usuario_id ON conversas(usuario_id, id DESC)"
            )
            try:
                cur.execute(
                    "CREATE VIRTUAL TABLE IF NOT EXISTS conversas_fts USING fts5("
                    "mensagem_id UNINDEXED, usuario_id UNINDEXED, content)"
                )
            except sqlite3.OperationalError:
                self._fts = False
            self._conn.commit()

    def _poda(self, usuario_id: str) -> None:
        excedentes = self._conn.execute(
            "SELECT id FROM conversas WHERE usuario_id=? ORDER BY id DESC LIMIT -1 OFFSET ?",
            (usuario_id, _MAX_MENSAGENS_POR_USUARIO),
        ).fetchall()
        if not excedentes:
            return
        ids = [int(r["id"]) for r in excedentes]
        marcadores = ",".join("?" for _ in ids)
        if self._fts:
            self._conn.execute(
                f"DELETE FROM conversas_fts WHERE mensagem_id IN ({marcadores})",
                [str(i) for i in ids],
            )
        self._conn.execute(f"DELETE FROM conversas WHERE id IN ({marcadores})", ids)

    def registrar_mensagem(
        self,
        usuario_id: str,
        role: str,
        conteudo: str,
        *,
        origem: str = "",
    ) -> int | None:
        uid = _sanitizar_usuario(usuario_id)
        papel = str(role or "").strip().lower()
        if not uid or papel not in {"user", "assistant"}:
            return None
        limite = _MAX_CHARS_USUARIO if papel == "user" else _MAX_CHARS_RESPOSTA
        texto = _sanitizar_conteudo(conteudo, limite)
        if not texto:
            return None
        agora = time.time()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO conversas(ts, usuario_id, role, content, origem) VALUES (?,?,?,?,?)",
                (agora, uid, papel, texto, str(origem or "")[:80]),
            )
            mensagem_id = int(cur.lastrowid)
            if self._fts:
                try:
                    self._conn.execute(
                        "INSERT INTO conversas_fts(mensagem_id, usuario_id, content) VALUES (?,?,?)",
                        (str(mensagem_id), uid, texto),
                    )
                except sqlite3.OperationalError:
                    self._fts = False
            self._poda(uid)
            self._conn.commit()
        return mensagem_id

    def listar_recentes(self, usuario_id: str, limite: int = 8) -> list[dict[str, str]]:
        uid = _sanitizar_usuario(usuario_id)
        if not uid:
            return []
        limite = max(1, min(30, int(limite)))
        with self._lock:
            rows = self._conn.execute(
                "SELECT role, content FROM conversas WHERE usuario_id=? ORDER BY id DESC LIMIT ?",
                (uid, limite),
            ).fetchall()
        saida = [
            {"role": str(r["role"]), "content": str(r["content"])}
            for r in reversed(rows)
            if str(r["role"]) in {"user", "assistant"} and str(r["content"]).strip()
        ]
        return saida

    def buscar_relevantes(self, usuario_id: str, consulta: str, limite: int = 3) -> list[dict[str, Any]]:
        uid = _sanitizar_usuario(usuario_id)
        q = _tokens(consulta, remover_stopwords=True)
        if not uid or not q:
            return []
        limite = max(1, min(10, int(limite)))
        rows: list[sqlite3.Row] = []
        with self._lock:
            if self._fts:
                termos = sorted(q)[:10]
                match = " OR ".join(f'"{t}"' for t in termos)
                try:
                    rows = self._conn.execute(
                        """SELECT c.id, c.ts, c.role, c.content
                        FROM conversas_fts f JOIN conversas c ON c.id = CAST(f.mensagem_id AS INTEGER)
                        WHERE f.usuario_id=? AND conversas_fts MATCH ?
                        ORDER BY c.id DESC LIMIT 80""",
                        (uid, match),
                    ).fetchall()
                except sqlite3.OperationalError:
                    rows = []
            if not rows:
                rows = self._conn.execute(
                    "SELECT id, ts, role, content FROM conversas WHERE usuario_id=? ORDER BY id DESC LIMIT 200",
                    (uid,),
                ).fetchall()
        agora = time.time()
        pontuados: list[tuple[float, dict[str, Any]]] = []
        for row in rows:
            base = _tokens(str(row["content"]))
            inter = len(q & base)
            if not inter:
                continue
            idade_dias = max(0.0, (agora - float(row["ts"] or agora)) / 86400.0)
            recencia = 1.0 / (1.0 + idade_dias / 14.0)
            score = (inter / max(1, len(q))) * 0.8 + recencia * 0.2
            pontuados.append((
                score,
                {
                    "id": int(row["id"]),
                    "ts": float(row["ts"] or 0.0),
                    "role": str(row["role"]),
                    "content": str(row["content"]),
                    "score": round(score, 4),
                },
            ))
        pontuados.sort(key=lambda par: (par[0], par[1]["ts"], par[1]["id"]), reverse=True)
        return [item for _, item in pontuados[:limite]]


_LOCK_INSTANCIAS = threading.RLock()
_INSTANCIAS: dict[str, MemoriaConversa] = {}


def get_memoria_conversa(caminho: Path | str | None = None) -> MemoriaConversa:
    alvo = str(Path(caminho or _caminho_padrao()).resolve())
    with _LOCK_INSTANCIAS:
        inst = _INSTANCIAS.get(alvo)
        if inst is None:
            inst = MemoriaConversa(alvo)
            _INSTANCIAS[alvo] = inst
        return inst


def limpar_cache_memoria_conversa() -> None:
    with _LOCK_INSTANCIAS:
        for inst in _INSTANCIAS.values():
            try:
                inst._conn.close()
            except Exception:
                pass
        _INSTANCIAS.clear()


def _memoria_unificada_para(caminho: Path):
    try:
        from memoria_unificada import MemoriaUnificada
    except Exception:
        from nucleo.memoria_unificada import MemoriaUnificada
    return MemoriaUnificada(caminho)


def _extrair_aprendizados(mensagem_usuario: str) -> list[str]:
    if not str(mensagem_usuario or "").strip():
        return []
    try:
        try:
            from personalidade import extrair_aprendizados_do_prompt
        except Exception:
            from nucleo.personalidade import extrair_aprendizados_do_prompt
        return list(extrair_aprendizados_do_prompt(mensagem_usuario))
    except Exception:
        return []


def _guardar_aprendizados(caminho: Path, usuario_id: str, aprendizados: list[str]) -> None:
    if not aprendizados:
        return
    uid = _sanitizar_usuario(usuario_id)
    if not uid:
        return
    try:
        mem = _memoria_unificada_para(caminho)
    except Exception:
        return
    try:
        for item in aprendizados:
            try:
                mem.lembrar(
                    item,
                    scope=f"aprendizado:{uid}",
                    tags=["aprendizado", "conversa"],
                    importance=0.85,
                    source="conversa",
                )
            except Exception:
                continue
    finally:
        try:
            mem.fechar()
        except Exception:
            pass


def registrar_mensagem_usuario(
    texto: str,
    usuario_id: str | None = None,
    *,
    origem: str = "",
) -> int | None:
    uid = _sanitizar_usuario(usuario_id)
    if not uid:
        return None
    try:
        return get_memoria_conversa().registrar_mensagem(uid, "user", texto, origem=origem)
    except Exception:
        return None


def registrar_resposta_alfred(
    resposta: str,
    *,
    mensagem_usuario: str = "",
    usuario_id: str | None = None,
    origem: str = "",
) -> list[str]:
    uid = _sanitizar_usuario(usuario_id)
    if not uid:
        return []
    try:
        mem = get_memoria_conversa()
        mem.registrar_mensagem(uid, "assistant", resposta, origem=origem)
    except Exception:
        return []
    aprendizados = _extrair_aprendizados(mensagem_usuario)
    if aprendizados:
        try:
            _guardar_aprendizados(mem.caminho, uid, aprendizados)
        except Exception:
            pass
    return aprendizados


def registrar_turno(
    usuario_id: str | None,
    mensagem_usuario: str,
    resposta: str,
    *,
    origem: str = "",
) -> list[str]:
    uid = _sanitizar_usuario(usuario_id)
    if not uid:
        return []
    try:
        registrar_mensagem_usuario(mensagem_usuario, uid, origem=origem)
    except Exception:
        pass
    return registrar_resposta_alfred(
        resposta,
        mensagem_usuario=mensagem_usuario,
        usuario_id=uid,
        origem=origem,
    )


def historico_recente(usuario_id: str | None = None, limite: int = 8) -> list[dict[str, str]]:
    uid = _sanitizar_usuario(usuario_id)
    if not uid:
        return []
    try:
        return get_memoria_conversa().listar_recentes(uid, limite=limite)
    except Exception:
        return []


def _buscar_aprendizados(
    usuario_id: str,
    consulta: str,
    limite: int = 2,
    *,
    caminho: Path | str | None = None,
) -> list[str]:
    uid = _sanitizar_usuario(usuario_id)
    if not uid:
        return []
    try:
        mem = _memoria_unificada_para(Path(caminho or _caminho_padrao()))
    except Exception:
        return []
    try:
        achados = mem.buscar(consulta, scope=f"aprendizado:{uid}", limite=limite)
        return [str(a.get("content") or "").strip() for a in achados if str(a.get("content") or "").strip()]
    except Exception:
        return []
    finally:
        try:
            mem.fechar()
        except Exception:
            pass


def contexto_para_prompt(
    consulta: str,
    usuario_id: str | None = None,
    *,
    limite_conversas: int = 2,
    limite_aprendizados: int = 2,
) -> str:
    uid = _sanitizar_usuario(usuario_id)
    if not uid:
        return ""
    linhas: list[str] = []
    caminho_conversa: Path | None = None
    try:
        mem_conversa = get_memoria_conversa()
        caminho_conversa = mem_conversa.caminho
        relevantes = mem_conversa.buscar_relevantes(uid, consulta, limite=limite_conversas)
    except Exception:
        relevantes = []
    itens_contexto = [
        item for item in relevantes if float(item.get("score") or 0.0) >= 0.2
    ]
    if not itens_contexto and limite_conversas > 0 and caminho_conversa is not None:
        try:
            recentes = mem_conversa.listar_recentes(uid, limite=min(2, limite_conversas))
        except Exception:
            recentes = []
        agora = time.time()
        itens_contexto = [
            {"role": item.get("role"), "content": item.get("content"), "ts": agora}
            for item in recentes
        ]
    for item in itens_contexto:
        papel = "Usuário" if item.get("role") == "user" else "ALFRED"
        conteudo = re.sub(r"\s+", " ", str(item.get("content") or "")).strip()
        if len(conteudo) > 180:
            conteudo = conteudo[:177].rstrip() + "..."
        quando = time.strftime("%d/%m %H:%M", time.localtime(float(item.get("ts") or time.time())))
        linhas.append(f"- [conversa {quando}] {papel}: {conteudo}")
    for aprendizado in _buscar_aprendizados(
        uid, consulta, limite=limite_aprendizados, caminho=caminho_conversa
    ):
        conteudo = re.sub(r"\s+", " ", aprendizado).strip()
        if len(conteudo) > 160:
            conteudo = conteudo[:157].rstrip() + "..."
        linhas.append(f"- [aprendizado] {conteudo}")
    if not linhas:
        return ""
    return (
        "Memórias relevantes deste usuário (contexto recuperado; use com naturalidade, "
        "sem recitar literalmente):\n" + "\n".join(linhas)
    )
