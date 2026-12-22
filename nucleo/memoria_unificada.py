"""Memória e conhecimento unificados do ALFRED em SQLite + FTS5.

Substitui o armazenamento JSON padrão por um banco local com escopos,
confiança, validade, deduplicação, esquecimento e indexação de documentos.
Mantém fallback lexical e embeddings opcionais (Ollama) quando habilitados.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import threading
import time
import unicodedata
import uuid
from pathlib import Path
from typing import Any, Iterable

BASE = Path(__file__).resolve().parent.parent
DB_PADRAO = BASE / "dados" / "memoria_unificada.db"

_EXTENSOES_TEXTO = {".txt", ".md", ".rst", ".py", ".js", ".ts", ".tsx", ".jsx", ".json", ".toml", ".yaml", ".yml", ".csv", ".html", ".css", ".sql", ".sh", ".pdf"}
_NOMES_SENSIVEIS = {
    ".env", "token.json", "google_client_secret.json", "credentials.json", "id_rsa", "id_ed25519",
    "authorized_keys", ".netrc", ".git-credentials", "secrets.yaml", "secrets.json",
}
_SUFIXOS_SENSIVEIS = (".pem", ".key", ".p12", ".pfx", ".kdbx")
_DIRS_IGNORADOS = {"venv", ".venv", "node_modules", "__pycache__", ".git", "backups", ".backups_alfred", "dist", "build", ".cache"}


def _normalizar(texto: str) -> str:
    base = unicodedata.normalize("NFKD", str(texto or ""))
    base = "".join(ch for ch in base if not unicodedata.combining(ch)).lower()
    return re.sub(r"\s+", " ", base).strip()


def _tokens(texto: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9_]{3,}", _normalizar(texto))}


def _hash_texto(texto: str) -> str:
    return hashlib.sha256(_normalizar(texto).encode("utf-8")).hexdigest()


class MemoriaUnificada:
    def __init__(self, caminho: Path | str | None = None):
        self.caminho = Path(caminho or DB_PADRAO)
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.caminho), check_same_thread=False, timeout=10)
        self._conn.row_factory = sqlite3.Row
        self._fts = True
        self._inicializar()

    def _inicializar(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute(
                """CREATE TABLE IF NOT EXISTS memorias (
                    id TEXT PRIMARY KEY,
                    ts REAL NOT NULL,
                    atualizado_em REAL NOT NULL,
                    scope TEXT NOT NULL DEFAULT 'session',
                    tags TEXT NOT NULL DEFAULT '[]',
                    importance REAL NOT NULL DEFAULT 0.5,
                    confidence REAL NOT NULL DEFAULT 1.0,
                    validade_ate REAL,
                    source TEXT NOT NULL DEFAULT 'user',
                    content TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    ativo INTEGER NOT NULL DEFAULT 1
                )"""
            )
            cur.execute("CREATE INDEX IF NOT EXISTS idx_memorias_scope ON memorias(scope, ativo)")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_memorias_hash ON memorias(content_hash, scope, ativo)")
            cur.execute(
                """CREATE TABLE IF NOT EXISTS documentos (
                    id TEXT PRIMARY KEY,
                    caminho TEXT NOT NULL UNIQUE,
                    titulo TEXT NOT NULL DEFAULT '',
                    hash TEXT NOT NULL,
                    mtime REAL NOT NULL DEFAULT 0,
                    tamanho INTEGER NOT NULL DEFAULT 0,
                    indexado_em REAL NOT NULL
                )"""
            )
            cur.execute(
                """CREATE TABLE IF NOT EXISTS chunks (
                    id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL,
                    ordem INTEGER NOT NULL,
                    texto TEXT NOT NULL,
                    FOREIGN KEY(doc_id) REFERENCES documentos(id) ON DELETE CASCADE
                )"""
            )
            cur.execute("CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(doc_id)")
            cur.execute(
                """CREATE TABLE IF NOT EXISTS embeddings (
                    ref_tipo TEXT NOT NULL,
                    ref_id TEXT NOT NULL,
                    modelo TEXT NOT NULL,
                    vetor TEXT NOT NULL,
                    criado_em REAL NOT NULL,
                    PRIMARY KEY(ref_tipo, ref_id, modelo)
                )"""
            )
            try:
                cur.execute("CREATE VIRTUAL TABLE IF NOT EXISTS memorias_fts USING fts5(memoria_id UNINDEXED, content, tags)")
                cur.execute("CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(chunk_id UNINDEXED, doc_id UNINDEXED, content)")
            except sqlite3.OperationalError:
                self._fts = False
            self._conn.commit()

    # ------------------------------------------------------------------ #
    # Memórias
    # ------------------------------------------------------------------ #
    def _linha_para_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        try:
            tags = json.loads(row["tags"] or "[]")
        except Exception:
            tags = []
        return {
            "id": row["id"],
            "ts": row["ts"],
            "atualizado_em": row["atualizado_em"],
            "scope": row["scope"],
            "tags": tags,
            "importance": row["importance"],
            "confidence": row["confidence"],
            "validade_ate": row["validade_ate"],
            "source": row["source"],
            "content": row["content"],
        }

    def lembrar(
        self,
        conteudo: str,
        scope: str = "session",
        tags: list[str] | None = None,
        importance: float = 0.5,
        source: str = "user",
        confidence: float = 1.0,
        validade_ate: float | None = None,
    ) -> dict[str, Any]:
        texto = str(conteudo or "").strip()
        if not texto:
            raise ValueError("Memória vazia não pode ser armazenada.")
        scope = str(scope or "session").strip() or "session"
        tags_norm = sorted({str(t).strip().lower() for t in (tags or []) if str(t).strip()})
        importance = max(0.0, min(1.0, float(importance)))
        confidence = max(0.0, min(1.0, float(confidence)))
        h = _hash_texto(texto)
        agora = time.time()
        with self._lock:
            existente = self._conn.execute(
                "SELECT * FROM memorias WHERE content_hash=? AND scope=? AND ativo=1 LIMIT 1",
                (h, scope),
            ).fetchone()
            if existente:
                item = self._linha_para_dict(existente)
                tags_unidas = sorted(set(item["tags"]) | set(tags_norm))
                nova_imp = max(item["importance"], importance)
                nova_conf = max(item["confidence"], confidence)
                validade = item["validade_ate"] if validade_ate is None else validade_ate
                self._conn.execute(
                    "UPDATE memorias SET tags=?, importance=?, confidence=?, validade_ate=?, atualizado_em=? WHERE id=?",
                    (json.dumps(tags_unidas), nova_imp, nova_conf, validade, agora, item["id"]),
                )
                if self._fts:
                    self._conn.execute("DELETE FROM memorias_fts WHERE memoria_id=?", (item["id"],))
                    self._conn.execute(
                        "INSERT INTO memorias_fts(memoria_id, content, tags) VALUES (?,?,?)",
                        (item["id"], item["content"], " ".join(tags_unidas)),
                    )
                self._conn.commit()
                item.update({"tags": tags_unidas, "importance": nova_imp, "confidence": nova_conf,
                             "validade_ate": validade, "atualizado_em": agora, "deduplicado": True})
                return item
            item_id = uuid.uuid4().hex
            self._conn.execute(
                """INSERT INTO memorias
                (id, ts, atualizado_em, scope, tags, importance, confidence, validade_ate, source, content, content_hash, ativo)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,1)""",
                (item_id, agora, agora, scope, json.dumps(tags_norm), importance, confidence,
                 validade_ate, str(source or "user"), texto, h),
            )
            if self._fts:
                self._conn.execute(
                    "INSERT INTO memorias_fts(memoria_id, content, tags) VALUES (?,?,?)",
                    (item_id, texto, " ".join(tags_norm)),
                )
            self._conn.commit()
        return {
            "id": item_id, "ts": agora, "atualizado_em": agora, "scope": scope, "tags": tags_norm,
            "importance": importance, "confidence": confidence, "validade_ate": validade_ate,
            "source": str(source or "user"), "content": texto,
        }

    def _candidatos_fts(self, consulta: str, scope: str | None, limite: int) -> list[sqlite3.Row]:
        if not self._fts:
            return []
        termos = [t for t in re.findall(r"[a-z0-9_]{3,}", _normalizar(consulta))][:12]
        if not termos:
            return []
        query = " OR ".join(f'"{t}"' for t in termos)
        try:
            if scope:
                rows = self._conn.execute(
                    """SELECT m.* FROM memorias_fts f JOIN memorias m ON m.id=f.memoria_id
                    WHERE memorias_fts MATCH ? AND m.ativo=1 AND m.scope=? LIMIT ?""",
                    (query, scope, max(limite * 8, 40)),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """SELECT m.* FROM memorias_fts f JOIN memorias m ON m.id=f.memoria_id
                    WHERE memorias_fts MATCH ? AND m.ativo=1 LIMIT ?""",
                    (query, max(limite * 8, 40)),
                ).fetchall()
            return list(rows)
        except sqlite3.OperationalError:
            return []

    def buscar(self, consulta: str, scope: str | None = None, limite: int = 8) -> list[dict[str, Any]]:
        q = _tokens(consulta)
        if not q:
            return []
        agora = time.time()
        with self._lock:
            rows = self._candidatos_fts(consulta, scope, limite)
            if not rows:
                if scope:
                    rows = self._conn.execute(
                        "SELECT * FROM memorias WHERE ativo=1 AND scope=? ORDER BY ts DESC LIMIT 400", (scope,)
                    ).fetchall()
                else:
                    rows = self._conn.execute(
                        "SELECT * FROM memorias WHERE ativo=1 ORDER BY ts DESC LIMIT 600"
                    ).fetchall()
        resultados: list[tuple[float, dict[str, Any]]] = []
        for row in rows:
            item = self._linha_para_dict(row)
            if item.get("validade_ate") is not None and float(item["validade_ate"]) < agora:
                continue
            base = _tokens(item["content"]) | {t.lower() for t in item["tags"]}
            inter = len(q & base)
            if not inter:
                continue
            score = (inter / max(1, len(q))) * 0.75 + float(item.get("importance", 0.5)) * 0.20 + float(item.get("confidence", 1.0)) * 0.05
            resultados.append((score, item))
        resultados.sort(key=lambda par: (par[0], par[1].get("ts", 0)), reverse=True)
        return [item | {"score": round(score, 4)} for score, item in resultados[: max(1, int(limite))]]

    def listar(self, scope: str | None = None, incluir_inativas: bool = False, limite: int = 200) -> list[dict[str, Any]]:
        clausulas = []
        params: list[Any] = []
        if not incluir_inativas:
            clausulas.append("ativo=1")
        if scope:
            clausulas.append("scope=?")
            params.append(scope)
        where = ("WHERE " + " AND ".join(clausulas)) if clausulas else ""
        params.append(max(1, int(limite)))
        with self._lock:
            rows = self._conn.execute(f"SELECT * FROM memorias {where} ORDER BY ts DESC LIMIT ?", params).fetchall()
        return [self._linha_para_dict(r) for r in rows]

    def esquecer(self, *, id: str | None = None, consulta: str | None = None, scope: str | None = None, tudo: bool = False) -> int:
        """Desativa memórias por id, consulta ou escopo (esquecimento reversível no banco)."""
        alvos: list[str] = []
        with self._lock:
            if id:
                alvos = [id]
            elif tudo:
                clausulas = ["ativo=1"]
                params: list[Any] = []
                if scope:
                    clausulas.append("scope=?")
                    params.append(scope)
                alvos = [r["id"] for r in self._conn.execute(f"SELECT id FROM memorias WHERE {' AND '.join(clausulas)}", params)]
            elif consulta:
                achados = self.buscar(consulta, scope=scope, limite=50)
                alvos = [a["id"] for a in achados]
            elif scope:
                alvos = [r["id"] for r in self._conn.execute("SELECT id FROM memorias WHERE ativo=1 AND scope=?", (scope,))]
            if not alvos:
                return 0
            marcadores = ",".join("?" for _ in alvos)
            self._conn.execute(f"UPDATE memorias SET ativo=0, atualizado_em=? WHERE id IN ({marcadores})", [time.time(), *alvos])
            if self._fts:
                self._conn.execute(f"DELETE FROM memorias_fts WHERE memoria_id IN ({marcadores})", alvos)
            self._conn.commit()
        return len(alvos)

    def consolidar(self) -> dict[str, Any]:
        """Remove expiradas, deduplica memórias antigas e compacta o índice."""
        agora = time.time()
        with self._lock:
            expiradas = self._conn.execute(
                "SELECT id FROM memorias WHERE ativo=1 AND validade_ate IS NOT NULL AND validade_ate < ?", (agora,)
            ).fetchall()
            for row in expiradas:
                self._conn.execute("UPDATE memorias SET ativo=0, atualizado_em=? WHERE id=?", (agora, row["id"]))
                if self._fts:
                    self._conn.execute("DELETE FROM memorias_fts WHERE memoria_id=?", (row["id"],))
            duplicadas = 0
            grupos = self._conn.execute(
                """SELECT content_hash, scope, COUNT(*) as n, GROUP_CONCAT(id) as ids FROM memorias
                WHERE ativo=1 GROUP BY content_hash, scope HAVING n > 1"""
            ).fetchall()
            for g in grupos:
                ids = str(g["ids"]).split(",")
                manter = ids[0]
                for duplicado in ids[1:]:
                    self._conn.execute("UPDATE memorias SET ativo=0, atualizado_em=? WHERE id=?", (agora, duplicado))
                    if self._fts:
                        self._conn.execute("DELETE FROM memorias_fts WHERE memoria_id=?", (duplicado,))
                    duplicadas += 1
                del manter
            self._conn.commit()
            total_ativas = self._conn.execute("SELECT COUNT(*) FROM memorias WHERE ativo=1").fetchone()[0]
        return {"expiradas": len(expiradas), "duplicadas": duplicadas, "ativas": int(total_ativas)}

    # ------------------------------------------------------------------ #
    # Documentos / conhecimento
    # ------------------------------------------------------------------ #
    @staticmethod
    def _validar_caminho(caminho: Path) -> tuple[bool, str]:
        try:
            real = caminho.resolve()
        except Exception as exc:
            return False, f"caminho inválido: {exc}"
        nome = real.name.lower()
        if nome in _NOMES_SENSIVEIS or nome.endswith(_SUFIXOS_SENSIVEIS) or nome.startswith(".env"):
            return False, f"arquivo sensível bloqueado: {real.name}"
        if any(part in _DIRS_IGNORADOS for part in real.parts):
            return False, "diretório ignorado pela política de indexação"
        return True, str(real)

    @staticmethod
    def _dividir_chunks(texto: str, max_chars: int = 900, overlap: int = 120) -> list[str]:
        limpo = re.sub(r"[ \t]+", " ", str(texto or "")).strip()
        if not limpo:
            return []
        if len(limpo) <= max_chars:
            return [limpo]
        chunks: list[str] = []
        inicio = 0
        while inicio < len(limpo):
            fim = min(len(limpo), inicio + max_chars)
            if fim < len(limpo):
                corte = limpo.rfind("\n", inicio + max_chars // 2, fim)
                if corte <= inicio:
                    corte = limpo.rfind(" ", inicio + max_chars // 2, fim)
                if corte > inicio:
                    fim = corte
            pedaco = limpo[inicio:fim].strip()
            if pedaco:
                chunks.append(pedaco)
            if fim >= len(limpo):
                break
            inicio = max(inicio + 1, fim - overlap)
        return chunks

    def indexar_documento(self, caminho: Path | str, conteudo: str | None = None, titulo: str | None = None) -> dict[str, Any]:
        p = Path(caminho).expanduser()
        ok, motivo = self._validar_caminho(p)
        if not ok:
            return {"ok": False, "erro": motivo, "caminho": str(p)}
        p = Path(motivo)
        try:
            if conteudo is None:
                tamanho = p.stat().st_size
                if tamanho > 2_000_000:
                    return {"ok": False, "erro": "arquivo excede 2 MB", "caminho": str(p)}
                conteudo = p.read_text(encoding="utf-8", errors="ignore")
            else:
                conteudo = str(conteudo)
        except Exception as exc:
            return {"ok": False, "erro": f"falha ao ler arquivo: {exc}", "caminho": str(p)}
        h = hashlib.sha256(str(conteudo).encode("utf-8", errors="ignore")).hexdigest()
        mtime = p.stat().st_mtime if p.exists() else time.time()
        tamanho = p.stat().st_size if p.exists() else len(str(conteudo).encode("utf-8"))
        chunks = self._dividir_chunks(conteudo)
        with self._lock:
            existente = self._conn.execute("SELECT * FROM documentos WHERE caminho=?", (str(p),)).fetchone()
            if existente and existente["hash"] == h:
                return {"ok": True, "caminho": str(p), "chunks": int(self._conn.execute("SELECT COUNT(*) FROM chunks WHERE doc_id=?", (existente["id"],)).fetchone()[0]), "inalterado": True, "doc_id": existente["id"]}
            doc_id = existente["id"] if existente else uuid.uuid4().hex
            if existente:
                if self._fts:
                    self._conn.execute("DELETE FROM chunks_fts WHERE doc_id=?", (doc_id,))
                self._conn.execute("DELETE FROM chunks WHERE doc_id=?", (doc_id,))
                self._conn.execute(
                    "UPDATE documentos SET titulo=?, hash=?, mtime=?, tamanho=?, indexado_em=? WHERE id=?",
                    (titulo or p.stem, h, mtime, tamanho, time.time(), doc_id),
                )
            else:
                self._conn.execute(
                    "INSERT INTO documentos(id, caminho, titulo, hash, mtime, tamanho, indexado_em) VALUES (?,?,?,?,?,?,?)",
                    (doc_id, str(p), titulo or p.stem, h, mtime, tamanho, time.time()),
                )
            for ordem, chunk in enumerate(chunks):
                cid = uuid.uuid4().hex
                self._conn.execute("INSERT INTO chunks(id, doc_id, ordem, texto) VALUES (?,?,?,?)", (cid, doc_id, ordem, chunk))
                if self._fts:
                    self._conn.execute("INSERT INTO chunks_fts(chunk_id, doc_id, content) VALUES (?,?,?)", (cid, doc_id, chunk))
            self._conn.commit()
        return {"ok": True, "caminho": str(p), "doc_id": doc_id, "chunks": len(chunks), "inalterado": False}

    def indexar_diretorio(self, caminho: Path | str, extensoes: Iterable[str] | None = None, max_arquivos: int = 200) -> dict[str, Any]:
        raiz = Path(caminho).expanduser()
        if not raiz.exists() or not raiz.is_dir():
            return {"ok": False, "erro": f"diretório inválido: {raiz}", "indexados": 0}
        exts = {e.lower() if e.startswith(".") else "." + e.lower() for e in (extensoes or _EXTENSOES_TEXTO)}
        indexados = inalterados = ignorados = erros = 0
        arquivos = 0
        for p in sorted(raiz.rglob("*")):
            if arquivos >= max_arquivos:
                break
            if not p.is_file() or any(part in _DIRS_IGNORADOS for part in p.parts):
                continue
            if p.suffix.lower() not in exts:
                continue
            arquivos += 1
            res = self.indexar_documento(p)
            if not res.get("ok"):
                ignorados += 1
                if "sensível" not in str(res.get("erro")) and "excede" not in str(res.get("erro")):
                    erros += 1
            elif res.get("inalterado"):
                inalterados += 1
            else:
                indexados += 1
        return {"ok": True, "raiz": str(raiz), "indexados": indexados, "inalterados": inalterados, "ignorados": ignorados, "erros": erros, "candidatos": arquivos}

    def listar_documentos(self, limite: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """SELECT d.*, (SELECT COUNT(*) FROM chunks c WHERE c.doc_id=d.id) AS chunks
                FROM documentos d ORDER BY indexado_em DESC LIMIT ?""", (max(1, int(limite)),)
            ).fetchall()
        return [dict(r) for r in rows]

    def buscar_conhecimento(self, consulta: str, limite: int = 6, caminho: str | None = None) -> list[dict[str, Any]]:
        q = _tokens(consulta)
        if not q:
            return []
        with self._lock:
            rows = []
            if self._fts:
                termos = [t for t in re.findall(r"[a-z0-9_]{3,}", _normalizar(consulta))][:12]
                query = " OR ".join(f'"{t}"' for t in termos)
                try:
                    rows = self._conn.execute(
                        """SELECT c.id, c.doc_id, c.ordem, c.texto, d.caminho, d.titulo
                        FROM chunks_fts f JOIN chunks c ON c.id=f.chunk_id JOIN documentos d ON d.id=c.doc_id
                        WHERE chunks_fts MATCH ? LIMIT ?""",
                        (query, max(limite * 10, 60)),
                    ).fetchall()
                except sqlite3.OperationalError:
                    rows = []
            if not rows:
                rows = self._conn.execute(
                    """SELECT c.id, c.doc_id, c.ordem, c.texto, d.caminho, d.titulo
                    FROM chunks c JOIN documentos d ON d.id=c.doc_id LIMIT 500"""
                ).fetchall()
        resultados: list[tuple[float, dict[str, Any]]] = []
        for row in rows:
            item = dict(row)
            if caminho and not str(item["caminho"]).startswith(str(caminho)):
                continue
            base = _tokens(item["texto"]) | _tokens(item["titulo"])
            inter = len(q & base)
            if not inter:
                continue
            score = inter / max(1, len(q))
            item.pop("texto", None) if False else None
            resultados.append((score, {**item, "trecho": item["texto"][:700], "score": round(score, 4)}))
        resultados.sort(key=lambda par: par[0], reverse=True)
        saida = []
        for _, item in resultados[: max(1, int(limite))]:
            item.pop("texto", None)
            saida.append(item)
        return saida

    # ------------------------------------------------------------------ #
    # Embeddings opcionais (Ollama) com fallback lexical
    # ------------------------------------------------------------------ #
    def _gerar_embedding(self, texto: str) -> list[float] | None:
        if os.environ.get("ALFRED_EMBEDDINGS", "0") != "1":
            return None
        try:
            import ollama
            modelo = os.environ.get("ALFRED_OLLAMA_EMBED_MODEL", "nomic-embed-text")
            resp = ollama.embeddings(model=modelo, prompt=str(texto)[:4000])
            vetor = resp.get("embedding") if isinstance(resp, dict) else getattr(resp, "embedding", None)
            if isinstance(vetor, list) and vetor:
                return [float(x) for x in vetor]
        except Exception:
            return None
        return None

    @staticmethod
    def _cosine(a: list[float], b: list[float]) -> float:
        if not a or not b or len(a) != len(b):
            return 0.0
        num = sum(x * y for x, y in zip(a, b))
        den = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
        return num / den if den else 0.0

    def buscar_semantica(self, consulta: str, scope: str | None = None, limite: int = 8) -> list[dict[str, Any]]:
        """Busca vetorial quando embeddings estão habilitados; senão usa busca lexical."""
        vetor_q = self._gerar_embedding(consulta)
        lexical = self.buscar(consulta, scope=scope, limite=limite)
        if not vetor_q:
            return lexical
        try:
            modelo = os.environ.get("ALFRED_OLLAMA_EMBED_MODEL", "nomic-embed-text")
            with self._lock:
                rows = self._conn.execute(
                    "SELECT ref_id, vetor FROM embeddings WHERE ref_tipo='memoria' AND modelo=?", (modelo,)
                ).fetchall()
            notas: dict[str, float] = {}
            for row in rows:
                try:
                    notas[row["ref_id"]] = self._cosine(vetor_q, json.loads(row["vetor"]))
                except Exception:
                    continue
            if not notas:
                return lexical
            ids = set(notas)
            with self._lock:
                marcadores = ",".join("?" for _ in ids)
                rows_m = self._conn.execute(
                    f"SELECT * FROM memorias WHERE ativo=1 AND id IN ({marcadores})", list(ids)
                ).fetchall()
            itens = []
            for row in rows_m:
                item = self._linha_para_dict(row)
                if scope and item["scope"] != scope:
                    continue
                item["score"] = round(notas.get(item["id"], 0.0), 4)
                itens.append(item)
            itens.sort(key=lambda x: x["score"], reverse=True)
            return itens[: max(1, int(limite))] or lexical
        except Exception:
            return lexical

    # ------------------------------------------------------------------ #
    # Compatibilidade e utilitários
    # ------------------------------------------------------------------ #
    def context_string(self, consulta: str, limite: int = 5) -> str:
        achados = self.buscar(consulta, limite=limite)
        if not achados:
            return ""
        linhas = ["Memória contextual relevante:"]
        for item in achados:
            linhas.append(f"- [{item.get('scope')}] {item.get('content')}")
        return "\n".join(linhas)

    def status(self) -> dict[str, Any]:
        with self._lock:
            rows = self._conn.execute("SELECT scope, COUNT(*) AS n FROM memorias WHERE ativo=1 GROUP BY scope").fetchall()
            total = sum(int(r["n"]) for r in rows)
            inativas = self._conn.execute("SELECT COUNT(*) FROM memorias WHERE ativo=0").fetchone()[0]
            docs = self._conn.execute("SELECT COUNT(*) FROM documentos").fetchone()[0]
            chunks = self._conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        return {
            "backend": "sqlite_fts5" if self._fts else "sqlite",
            "total": total,
            "inativas": int(inativas),
            "por_scope": {r["scope"]: int(r["n"]) for r in rows},
            "documentos": int(docs),
            "chunks": int(chunks),
            "arquivo": str(self.caminho),
            "embeddings": os.environ.get("ALFRED_EMBEDDINGS", "0") == "1",
        }

    def migrar_legado(self, caminho_json: Path | str) -> int:
        try:
            dados = json.loads(Path(caminho_json).read_text(encoding="utf-8"))
        except Exception:
            return 0
        if not isinstance(dados, list):
            return 0
        migradas = 0
        for item in dados:
            if not isinstance(item, dict) or not str(item.get("content", "")).strip():
                continue
            try:
                self.lembrar(
                    item["content"],
                    scope=item.get("scope", "session"),
                    tags=item.get("tags", []),
                    importance=item.get("importance", 0.5),
                    source=item.get("source", "legado_json"),
                )
                migradas += 1
            except Exception:
                continue
        return migradas

    def fechar(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass


def status_memoria_unificada() -> dict[str, Any]:
    mem = MemoriaUnificada()
    try:
        return mem.status()
    finally:
        mem.fechar()
