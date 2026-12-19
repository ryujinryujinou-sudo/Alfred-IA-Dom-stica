"""Tool Registry formal com governança por risco.

Compatível com o contrato histórico do servidor (ToolRegistry(mapping),
names() e all_descriptions()) e, ao mesmo tempo, oferece metadados de risco,
origem e aprovação explícita para ações críticas.
"""
from __future__ import annotations

import inspect
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Mapping


class RiskLevel(str, Enum):
    SAFE = "safe"
    CAUTION = "caution"
    CRITICAL = "critical"


@dataclass(frozen=True)
class ToolSpec:
    name: str
    handler: Callable[..., Any]
    risk: RiskLevel = RiskLevel.SAFE
    description: str = ""
    source: str = "core"


class ToolRegistry:
    def __init__(self, mapping: Mapping[str, Callable[..., Any]] | None = None) -> None:
        self._tools: dict[str, ToolSpec] = {}
        if mapping:
            self.register_map(mapping)

    def register(
        self,
        name: str,
        handler: Callable[..., Any],
        risk: RiskLevel = RiskLevel.SAFE,
        description: str = "",
        source: str = "core",
    ) -> ToolSpec:
        if not name or not callable(handler):
            raise ValueError("Ferramenta inválida: nome e handler são obrigatórios.")
        doc = inspect.getdoc(handler) or ""
        first_line = doc.splitlines()[0][:220] if doc.splitlines() else ""
        spec = ToolSpec(
            name=str(name),
            handler=handler,
            risk=RiskLevel(risk),
            description=description or first_line,
            source=source,
        )
        self._tools[spec.name] = spec
        return spec

    def register_map(
        self,
        mapping: Mapping[str, Callable[..., Any]],
        source: str = "legacy",
    ) -> None:
        critical = {
            "executar_acao_administrativa",
            "executar_codigo_universal",
            "executar_comando_sistema",
            "executar_servico_domotica",
        }
        caution = {
            "criar_arquivo",
            "corrigir_codigo_com_ia",
            "escrever_arquivo",
            "excluir_arquivo",
        }
        for name, fn in mapping.items():
            risk = (
                RiskLevel.CRITICAL if name in critical
                else RiskLevel.CAUTION if name in caution
                else RiskLevel.SAFE
            )
            self.register(name, fn, risk=risk, source=source)

    def get(self, name: str) -> ToolSpec:
        if name not in self._tools:
            raise KeyError(f"Ferramenta não registrada: {name}")
        return self._tools[name]

    def names(self) -> list[str]:
        """Contrato legado usado por /api/tools."""
        return sorted(self._tools)

    def all_descriptions(self) -> list[dict[str, Any]]:
        """Contrato legado usado por /api/tools, agora enriquecido com risco."""
        return self.list_specs()

    def list_specs(self) -> list[dict[str, Any]]:
        return [
            {
                "name": s.name,
                "risk": s.risk.value,
                "description": s.description,
                "source": s.source,
            }
            for s in sorted(self._tools.values(), key=lambda item: item.name)
        ]

    def call(
        self,
        name: str,
        params: dict[str, Any] | None = None,
        approved: bool = False,
    ) -> Any:
        spec = self.get(name)
        if spec.risk == RiskLevel.CRITICAL and not approved:
            raise PermissionError(f"Ação crítica bloqueada sem aprovação: {name}")
        return spec.handler(**(params or {}))


_REGISTRY = ToolRegistry()


def get_tool_registry() -> ToolRegistry:
    return _REGISTRY
