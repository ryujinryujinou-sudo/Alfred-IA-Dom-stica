"""Registro de ferramentas do ALFRED, com schemas Ollama e governança.

Mantém a API legada (ToolRegistry(mapping), names(), all_descriptions()) e
expõe as ferramentas ao modelo Ollama com JSON Schema derivado das assinaturas.
A execução respeita a política central de seguranca_alfred.
"""
from __future__ import annotations

import inspect
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Mapping, get_args, get_origin, get_type_hints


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


def _json_type(annotation: Any) -> str:
    """Converte anotações Python comuns para tipos JSON Schema."""
    if annotation is inspect.Signature.empty or annotation is Any:
        return "string"
    origin = get_origin(annotation)
    if origin is not None:
        args = [arg for arg in get_args(annotation) if arg is not type(None)]
        if origin in (list, tuple, set):
            return "array"
        if origin is dict:
            return "object"
        if len(args) == 1:
            return _json_type(args[0])
        return "string"
    if annotation is str:
        return "string"
    if annotation is bool:
        return "boolean"
    if annotation is int:
        return "integer"
    if annotation is float:
        return "number"
    if annotation in (list, tuple, set):
        return "array"
    if annotation is dict:
        return "object"
    return "string"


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
            description=description or first_line or f"Executa a ferramenta {name}.",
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
            "executar_comando_terminal_alfred",
            "criar_rascunho_email_alfred",
        }
        caution = {
            "criar_arquivo",
            "editar_arquivo",
            "corrigir_codigo_com_ia",
            "escrever_arquivo",
            "excluir_arquivo",
            "aplicar_patch",
            "reverter_patch",
            "abrir_aplicativo_sistema",
            "abrir_url_sistema",
            "controlar_volume",
            "capturar_tela",
            "analisar_tela",
            "capturar_tela_obscura",
            "criar_documento_alfred",
            "criar_planilha_alfred",
            "esquecer_memoria",
            "executar_testes_projeto",
            "capturar_tela_anotada_alfred",
            "definir_area_transferencia_alfred",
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
                "name": spec.name,
                "risk": spec.risk.value,
                "description": spec.description,
                "source": spec.source,
            }
            for spec in sorted(self._tools.values(), key=lambda item: item.name)
        ]

    def ollama_tools(self, nomes: list[str] | None = None) -> list[dict[str, Any]]:
        """Retorna as funções no formato tools aceito por ollama.chat()."""
        saida: list[dict[str, Any]] = []
        filtro = set(nomes) if nomes else None
        for spec in sorted(self._tools.values(), key=lambda item: item.name):
            if filtro is not None and spec.name not in filtro:
                continue
            try:
                assinatura = inspect.signature(spec.handler)
            except (TypeError, ValueError):
                assinatura = None
            try:
                hints = get_type_hints(spec.handler)
            except Exception:
                hints = {}

            properties: dict[str, Any] = {}
            required: list[str] = []
            if assinatura is not None:
                for param in assinatura.parameters.values():
                    if param.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
                        continue
                    if param.name in {"self", "cls"}:
                        continue
                    properties[param.name] = {"type": _json_type(hints.get(param.name, param.annotation))}
                    if param.default is inspect.Parameter.empty:
                        required.append(param.name)

            parameters: dict[str, Any] = {
                "type": "object",
                "properties": properties,
            }
            if required:
                parameters["required"] = required
            parameters["additionalProperties"] = False
            saida.append({
                "type": "function",
                "function": {
                    "name": spec.name,
                    "description": spec.description,
                    "parameters": parameters,
                },
            })
        return saida

    def call(
        self,
        name: str,
        params: dict[str, Any] | None = None,
        *,
        autonomia: int | None = None,
        aprovado: bool | None = None,
        approved: bool | None = None,
    ) -> Any:
        """Executa ferramenta com suporte aos dois nomes históricos de aprovação.

        ``aprovado`` é a forma usada pelo orquestrador PT-BR; ``approved`` mantém
        compatibilidade com integrações mais recentes.
        """
        spec = self.get(name)
        explicit_approval = bool(aprovado if aprovado is not None else approved)

        try:
            from seguranca_alfred import NIVEL_AUTONOMIA_PADRAO, ToolPermissionError
        except Exception:  # pragma: no cover - import fallback
            NIVEL_AUTONOMIA_PADRAO = 2
            class ToolPermissionError(PermissionError):
                pass

        # Uma ferramenta marcada CRITICAL nunca é liberada apenas por autonomia.
        if spec.risk == RiskLevel.CRITICAL and not explicit_approval:
            raise ToolPermissionError(f"Ferramenta crítica exige aprovação explícita: {name}")

        nivel_efetivo = NIVEL_AUTONOMIA_PADRAO if autonomia is None else int(autonomia)
        if spec.risk == RiskLevel.CAUTION and nivel_efetivo < 2 and not explicit_approval:
            raise ToolPermissionError(f"Ferramenta requer autonomia 2 ou aprovação explícita: {name}")

        # Reutiliza a governança oficial do Alfred (níveis e matriz de riscos).
        from seguranca_alfred import executar_ferramenta
        return executar_ferramenta(
            name,
            {name: spec.handler},
            params if isinstance(params, dict) else {},
            autonomia=autonomia,
            aprovado=explicit_approval,
        )


_REGISTRY = ToolRegistry()


def get_tool_registry() -> ToolRegistry:
    return _REGISTRY
