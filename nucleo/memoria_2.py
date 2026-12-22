"""Memória contextual 2.0, local e sem banco vetorial obrigatório."""
from __future__ import annotations

import json
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any

ARQUIVO_MEMORIA2 = Path(__file__).resolve().parent.parent / "dados" / "memoria_contextual_v2.json"
DB_MEMORIA_UNIFICADA = Path(__file__).resolve().parent.parent / "dados" / "memoria_unificada.db"


def _tokens(texto: str) -> set[str]:
    return {x for x in re.findall(r"[a-zA-ZÀ-ÿ0-9_]{3,}", (texto or "").lower())}


class MemoriaContextual:
    """Memória 2.0 com backend unificado (SQLite/FTS5) por padrão.

    Caminhos explícitos continuam usando o armazenamento JSON legado, o que
    preserva compatibilidade com integrações e testes existentes.
    """

    def __init__(self, caminho: Path | None = None):
        self._usar_unificada = (
            caminho is None and os.environ.get("ALFRED_MEMORIA_LEGADA", "0") != "1"
        )
        self._unificada = None
        if self._usar_unificada:
            self.caminho = Path(os.environ.get("ALFRED_MEMORIA_DB", DB_MEMORIA_UNIFICADA))
            self._dados = []
        else:
            self.caminho = Path(caminho or ARQUIVO_MEMORIA2)
            self._dados = self._carregar()

    @property
    def backend(self) -> str:
        return "unificada" if self._usar_unificada else "json_legado"

    def _mem(self):
        if self._unificada is None:
            from memoria_unificada import MemoriaUnificada
            self._unificada = MemoriaUnificada(self.caminho)
            try:
                if self._unificada.status().get("total", 0) == 0 and ARQUIVO_MEMORIA2.exists() and ARQUIVO_MEMORIA2 != self.caminho:
                    self._unificada.migrar_legado(ARQUIVO_MEMORIA2)
            except Exception:
                pass
        return self._unificada

    def _carregar(self) -> list[dict[str, Any]]:
        try:
            return json.loads(self.caminho.read_text(encoding="utf-8"))
        except Exception:
            return []

    def _salvar(self) -> None:
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        self.caminho.write_text(json.dumps(self._dados[-2000:], ensure_ascii=False, indent=2), encoding="utf-8")

    def lembrar(self, conteudo: str, scope: str = "session", tags: list[str] | None = None,
               importance: float = 0.5, source: str = "user", confidence: float = 1.0,
               validade_ate: float | None = None) -> dict[str, Any]:
        if self._usar_unificada:
            return self._mem().lembrar(
                conteudo, scope=scope, tags=tags, importance=importance, source=source,
                confidence=confidence, validade_ate=validade_ate,
            )
        item = {
            "id": uuid.uuid4().hex,
            "ts": time.time(),
            "scope": scope,
            "tags": tags or [],
            "importance": max(0.0, min(1.0, float(importance))),
            "source": source,
            "content": str(conteudo).strip(),
        }
        if not item["content"]:
            raise ValueError("Memória vazia não pode ser armazenada.")
        self._dados.append(item)
        self._salvar()
        return item

    def buscar(self, consulta: str, scope: str | None = None, limite: int = 8) -> list[dict[str, Any]]:
        if self._usar_unificada:
            return self._mem().buscar(consulta, scope=scope, limite=limite)
        q = _tokens(consulta)
        if not q:
            return []
        resultados = []
        for item in self._dados:
            if scope and item.get("scope") != scope:
                continue
            base = _tokens(str(item.get("content", ""))) | {str(t).lower() for t in item.get("tags", [])}
            inter = len(q & base)
            if inter:
                score = (inter / max(1, len(q))) * 0.75 + float(item.get("importance", 0.5)) * 0.25
                resultados.append((score, item))
        resultados.sort(key=lambda pair: (pair[0], pair[1].get("ts", 0)), reverse=True)
        return [item | {"score": round(score, 4)} for score, item in resultados[:max(1, limite)]]

    def esquecer(self, **kwargs: Any) -> int:
        if not self._usar_unificada:
            return 0
        return self._mem().esquecer(**kwargs)

    def consolidar(self) -> dict[str, Any]:
        if not self._usar_unificada:
            return {"backend": "json_legado", "expiradas": 0, "duplicadas": 0, "ativas": len(self._dados)}
        return self._mem().consolidar()

    def context_string(self, consulta: str, limite: int = 5) -> str:
        achados = self.buscar(consulta, limite=limite)
        if not achados:
            return ""
        linhas = ["Memória contextual relevante:"]
        for item in achados:
            linhas.append(f"- [{item.get('scope')}] {item.get('content')}")
        return "\n".join(linhas)

    def status(self) -> dict[str, Any]:
        if self._usar_unificada:
            return {**self._mem().status(), "camada": "memoria_2_unificada"}
        por_scope: dict[str, int] = {}
        for item in self._dados:
            key = str(item.get("scope", "unknown"))
            por_scope[key] = por_scope.get(key, 0) + 1
        return {"total": len(self._dados), "por_scope": por_scope, "arquivo": str(self.caminho), "backend": "json_legado"}


_MEMORIA = MemoriaContextual()


def get_memoria_contextual() -> MemoriaContextual:
    return _MEMORIA
