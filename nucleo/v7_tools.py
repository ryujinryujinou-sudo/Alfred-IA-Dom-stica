"""Ferramentas de compatibilidade do NETRUNNER OS v13.0."""
from __future__ import annotations

from typing import Any


def resumo_observabilidade(limite: int = 500) -> dict[str, Any]:
    from observabilidade_alfred import resumo_metricas
    return resumo_metricas(limite=limite)


def diagnostico_wakeword() -> dict[str, Any]:
    from wakeword_alfred import WakeWordController
    return WakeWordController().status()


def listar_automacoes() -> list[dict[str, Any]]:
    from automacao_eventos import get_automation_engine
    return get_automation_engine().list_rules()


def status_automacoes() -> dict[str, Any]:
    from automacao_eventos import get_automation_engine
    return get_automation_engine().status()


def criar_automacao_evento(evento: str, tool: str, params: dict[str, Any] | None = None,
                            max_runs: int | None = None) -> dict[str, Any]:
    from automacao_eventos import get_automation_engine
    return get_automation_engine().add_rule(evento, tool, params=params, max_runs=max_runs)


def ativar_automacao(rule_id: str) -> dict[str, Any]:
    from automacao_eventos import get_automation_engine
    return get_automation_engine().set_enabled(rule_id, True)


def pausar_automacao(rule_id: str) -> dict[str, Any]:
    from automacao_eventos import get_automation_engine
    return get_automation_engine().set_enabled(rule_id, False)


def lembrar_preferencia(texto: str, tags: list[str] | None = None) -> dict[str, Any]:
    from memoria_agente import get_memoria_agente
    return get_memoria_agente().lembrar_preferencia(texto, tags=tags)


def lembrar_projeto(texto: str, projeto: str, importance: float = 0.85) -> dict[str, Any]:
    from memoria_agente import get_memoria_agente
    return get_memoria_agente().lembrar_projeto(texto, projeto=projeto, importance=importance)


def recuperar_memoria_inteligente(consulta: str, limite: int = 8) -> list[dict[str, Any]]:
    from memoria_agente import get_memoria_agente
    return get_memoria_agente().contexto_inteligente(consulta, limite=limite)


MAPA_FERRAMENTAS_V7 = {
    "resumo_observabilidade": resumo_observabilidade,
    "diagnostico_wakeword": diagnostico_wakeword,
    "listar_automacoes": listar_automacoes,
    "status_automacoes": status_automacoes,
    "criar_automacao_evento": criar_automacao_evento,
    "ativar_automacao": ativar_automacao,
    "pausar_automacao": pausar_automacao,
    "lembrar_preferencia": lembrar_preferencia,
    "lembrar_projeto": lembrar_projeto,
    "recuperar_memoria_inteligente": recuperar_memoria_inteligente,
}
