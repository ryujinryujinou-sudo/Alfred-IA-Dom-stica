"""Ferramentas novas do NETRUNNER OS v6, mantendo compatibilidade com v5."""
from __future__ import annotations

from typing import Any


def status_netrunner_os() -> dict[str, Any]:
    from agent_runtime import get_agent_runtime
    return get_agent_runtime().status()


def listar_capacidades_v6() -> list[dict[str, Any]]:
    from agent_runtime import get_agent_runtime
    return get_agent_runtime().tools.list_specs()


def criar_plano_intencao(texto: str) -> dict[str, Any]:
    from agent_runtime import get_agent_runtime
    return get_agent_runtime().create_plan(texto)


def memorizar_contexto(conteudo: str, scope: str = "personal", tags: list[str] | None = None,
                       importance: float = 0.7) -> dict[str, Any]:
    from memoria_2 import get_memoria_contextual
    return get_memoria_contextual().lembrar(conteudo, scope=scope, tags=tags, importance=importance)


def buscar_memoria_contextual(consulta: str, scope: str = "") -> list[dict[str, Any]]:
    from memoria_2 import get_memoria_contextual
    return get_memoria_contextual().buscar(consulta, scope=scope or None)


def publicar_evento_netrunner(evento: str, origem: str = "tool", dados: dict[str, Any] | None = None) -> dict[str, Any]:
    from event_bus import get_event_bus
    return get_event_bus().publish(evento, origem=origem, **(dados or {}))


def status_observabilidade() -> dict[str, Any]:
    from observabilidade_alfred import status_observabilidade
    return status_observabilidade()


def diagnostico_voz_v6(carregar_modelos: bool = False) -> dict[str, Any]:
    from voz_alfred import AlfredVoice
    return AlfredVoice().diagnosticar(carregar_modelos=bool(carregar_modelos))


def status_domotica() -> dict[str, Any]:
    from domotica_alfred import status_domotica
    return status_domotica()


def listar_estados_domotica() -> Any:
    from domotica_alfred import listar_estados_domotica
    return listar_estados_domotica()


def executar_servico_domotica(
    dominio: str,
    servico: str,
    dados: dict[str, Any] | None = None,
    confirm: bool = False,
) -> Any:
    from domotica_alfred import HomeAssistantAdapter
    return HomeAssistantAdapter().executar_servico(
        dominio=dominio, servico=servico, dados=dados, confirm=bool(confirm)
    )


MAPA_FERRAMENTAS_V6 = {
    "status_netrunner_os": status_netrunner_os,
    "listar_capacidades_v6": listar_capacidades_v6,
    "criar_plano_intencao": criar_plano_intencao,
    "memorizar_contexto": memorizar_contexto,
    "buscar_memoria_contextual": buscar_memoria_contextual,
    "publicar_evento_netrunner": publicar_evento_netrunner,
    "status_observabilidade": status_observabilidade,
    "diagnostico_voz_v6": diagnostico_voz_v6,
    "status_domotica": status_domotica,
    "listar_estados_domotica": listar_estados_domotica,
    "executar_servico_domotica": executar_servico_domotica,
}
