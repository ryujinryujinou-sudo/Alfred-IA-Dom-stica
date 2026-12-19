"""Memória contextual 2.0, local e sem banco vetorial obrigatório."""
from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path
from typing import Any

ARQUIVO_MEMORIA2 = Path(__file__).resolve().parent.parent / "dados" / "memoria_contextual_v2.json"


def _tokens(texto: str) -> set[str]:
    return {x for x in re.findall(r"[a-zA-ZÀ-ÿ0-9_]{3,}", (texto or "").lower())}


class MemoriaContextual:
    def __init__(self, caminho: Path | None = None):
        self.caminho = Path(caminho or ARQUIVO_MEMORIA2)
        self._dados = self._carregar()

    def _carregar(self) -> list[dict[str, Any]]:
        try:
            return json.loads(self.caminho.read_text(encoding="utf-8"))
        except Exception:
            return []

    def _salvar(self) -> None:
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        self.caminho.write_text(json.dumps(self._dados[-2000:], ensure_ascii=False, indent=2), encoding="utf-8")

    def lembrar(self, conteudo: str, scope: str = "session", tags: list[str] | None = None,
               importance: float = 0.5, source: str = "user") -> dict[str, Any]:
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

    def context_string(self, consulta: str, limite: int = 5) -> str:
        achados = self.buscar(consulta, limite=limite)
        if not achados:
            return ""
        linhas = ["Memória contextual relevante:"]
        for item in achados:
            linhas.append(f"- [{item.get('scope')}] {item.get('content')}")
        return "\n".join(linhas)

    def status(self) -> dict[str, Any]:
        por_scope: dict[str, int] = {}
        for item in self._dados:
            key = str(item.get("scope", "unknown"))
            por_scope[key] = por_scope.get(key, 0) + 1
        return {"total": len(self._dados), "por_scope": por_scope, "arquivo": str(self.caminho)}


_MEMORIA = MemoriaContextual()


def get_memoria_contextual() -> MemoriaContextual:
    return _MEMORIA
