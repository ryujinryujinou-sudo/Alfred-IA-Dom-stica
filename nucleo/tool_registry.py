"""Registro formal de ferramentas do ALFRED.

Mantém compatibilidade com MAPA_FERRAMENTAS, mas fornece descrições e JSON Schema
no formato esperado por APIs de tool-calling.
"""
from __future__ import annotations

import inspect
import types
from dataclasses import asdict
from typing import Any, Callable, Dict, Mapping, Optional, Union, get_args, get_origin

from seguranca_alfred import NivelRisco, RISCO_FERRAMENTAS, ToolPermissionError, ToolSpec, pode_executar

DESCRICOES: dict[str, str] = {
    "pesquisar_e_aprofundar": "Pesquisa a web e lê as principais fontes públicas encontradas.",
    "ler_pagina_web": "Lê uma página pública e extrai o conteúdo principal.",
    "extrair_texto_html": "Extrai texto e metadados de HTML fornecido.",
    "pesquisar_noticias_web": "Pesquisa notícias públicas recentes sobre um tema.",
    "realizar_estudo_autonomo": "Executa uma etapa de estudo e pesquisa autônoma sobre um tema.",
    "criar_arquivo": "Cria um arquivo dentro do projeto ALFRED.",
    "executar_codigo_universal": "Executa código com a camada de sandbox/govenação do ALFRED.",
    "executar_acao_administrativa": "Solicita uma ação administrativa usando UAC/pkexec/sudo.",
    "status_elevacao_sistema": "Retorna o estado de elevação do sistema operacional.",
    "preparar_voice_call_sessao": "Retorna o estado do pipeline local de voz.",
    "inspecionar_arquitetura_sistema": "Inspeciona a arquitetura e módulos conhecidos do projeto.",
}


def _schema_para_anotacao(annotation: Any) -> dict[str, Any]:
    if annotation in (inspect._empty, Any):
        return {"type": "string"}
    origin = get_origin(annotation)
    args = get_args(annotation)
    if origin in (Union, types.UnionType):
        nao_none = [a for a in args if a is not type(None)]
        return _schema_para_anotacao(nao_none[0]) if len(nao_none) == 1 else {"type": "string"}
    if origin in (list, tuple, set):
        item = _schema_para_anotacao(args[0] if args else Any)
        return {"type": "array", "items": item}
    if origin is dict:
        return {"type": "object", "additionalProperties": True}
    if annotation is bool:
        return {"type": "boolean"}
    if annotation is int:
        return {"type": "integer"}
    if annotation is float:
        return {"type": "number"}
    if annotation in (dict,):
        return {"type": "object", "additionalProperties": True}
    if annotation in (list, tuple, set):
        return {"type": "array", "items": {"type": "string"}}
    return {"type": "string"}


def _json_schema_funcao(nome: str, handler: Callable[..., Any]) -> dict[str, Any]:
    try:
        sig = inspect.signature(handler)
    except (TypeError, ValueError):
        return {"type": "object", "properties": {}}
    properties: dict[str, Any] = {}
    required: list[str] = []
    for param_name, param in sig.parameters.items():
        if param.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
            continue
        properties[param_name] = _schema_para_anotacao(param.annotation)
        if param.default is inspect._empty:
            required.append(param_name)
    schema: dict[str, Any] = {"type": "object", "properties": properties, "additionalProperties": False}
    if required:
        schema["required"] = required
    return schema


class ToolRegistry:
    def __init__(self, tools: Mapping[str, Callable[..., Any]]):
        self._tools: Dict[str, ToolSpec] = {
            str(name): ToolSpec(
                name=str(name),
                handler=handler,
                risk=RISCO_FERRAMENTAS.get(str(name), NivelRisco.MEDIO),
                description=DESCRICOES.get(str(name), inspect.getdoc(handler) or "Ferramenta do ALFRED."),
            )
            for name, handler in tools.items()
        }
        self._schemas: Dict[str, dict[str, Any]] = {
            name: _json_schema_funcao(name, spec.handler) for name, spec in self._tools.items()
        }

    def names(self) -> list[str]:
        return sorted(self._tools)

    def get(self, name: str) -> ToolSpec:
        if name not in self._tools:
            raise KeyError(f"Ferramenta não encontrada: {name}")
        return self._tools[name]

    def describe(self, name: str) -> dict[str, Any]:
        spec = self.get(name)
        return {
            "name": spec.name,
            "description": spec.description,
            "risk": int(spec.risk),
            "risk_name": spec.risk.name,
            "autonomous": spec.autonomous,
            "parameters": self._schemas[name],
        }

    def all_descriptions(self) -> list[dict[str, Any]]:
        return [self.describe(name) for name in self.names()]

    def ollama_tools(self) -> list[dict[str, Any]]:
        """Retorna o catálogo no formato de function tools usado pelo Ollama."""
        return [
            {
                "type": "function",
                "function": {
                    "name": spec.name,
                    "description": spec.description,
                    "parameters": self._schemas[spec.name],
                },
            }
            for spec in (self._tools[n] for n in self.names())
        ]

    def call(
        self,
        name: str,
        argumentos: Optional[dict[str, Any]] = None,
        *,
        autonomia: int | None = None,
        aprovado: bool = False,
    ) -> Any:
        spec = self.get(name)
        permitido, motivo = pode_executar(spec.name, autonomia=autonomia, aprovado=aprovado)
        if not permitido:
            raise ToolPermissionError(motivo)
        args = argumentos if isinstance(argumentos, dict) else {}
        return spec.handler(**args)

    def risk_map(self) -> dict[str, int]:
        return {name: int(spec.risk) for name, spec in self._tools.items()}
