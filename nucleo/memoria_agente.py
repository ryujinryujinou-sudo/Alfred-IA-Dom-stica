"""Camada de memória operacional do ALFRED v13.0 sobre a Memória 2.0."""
from __future__ import annotations

import time
from typing import Any

from memoria_2 import get_memoria_contextual


class MemoriaAgente:
    def __init__(self):
        self.base = get_memoria_contextual()

    def lembrar_preferencia(self, texto: str, tags: list[str] | None = None) -> dict[str, Any]:
        return self.base.lembrar(
            texto,
            scope="preference",
            tags=tags or ["preferencia"],
            importance=0.9,
            source="agent",
        )

    def lembrar_projeto(self, texto: str, projeto: str, importance: float = 0.85) -> dict[str, Any]:
        tags = ["projeto", projeto]
        return self.base.lembrar(texto, scope="project", tags=tags, importance=importance, source="agent")

    def contexto_inteligente(self, consulta: str, limite: int = 8) -> list[dict[str, Any]]:
        itens = self.base.buscar(consulta, limite=max(limite * 2, 8))
        agora = time.time()
        for item in itens:
            idade_dias = max(0.0, (agora - float(item.get("ts", agora))) / 86400.0)
            recencia = 1.0 / (1.0 + idade_dias / 7.0)
            item["relevancia_v7"] = round(float(item.get("score", 0.0)) * 0.75 + recencia * 0.25, 4)
        itens.sort(key=lambda x: x.get("relevancia_v7", 0.0), reverse=True)
        return itens[:limite]

    def status(self) -> dict[str, Any]:
        return {"base": self.base.status(), "camada": "agent_memory_v7"}


_MEMORIA = MemoriaAgente()


def get_memoria_agente() -> MemoriaAgente:
    return _MEMORIA
