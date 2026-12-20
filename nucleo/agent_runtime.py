"""Runtime de agente v7: percepção -> memória -> planejamento -> eventos -> ferramentas."""
from __future__ import annotations

import time
from typing import Any

from automacao_eventos import get_automation_engine
from event_bus import get_event_bus
from memoria_2 import get_memoria_contextual
from memoria_agente import get_memoria_agente
from observabilidade_alfred import registrar_metrica, snapshot_sistema
from tool_registry import get_tool_registry


class AlfredAgentRuntime:
    def __init__(self):
        self.events = get_event_bus()
        self.memory = get_memoria_contextual()
        self.memory_agent = get_memoria_agente()
        self.tools = get_tool_registry()
        self.automation = get_automation_engine()
        self._bootstrapped = False
        self._bootstrap()

    def _bootstrap(self) -> None:
        if self._bootstrapped:
            return
        try:
            from ferramentas_alfred import MAPA_FERRAMENTAS
            self.tools.register_map(MAPA_FERRAMENTAS, source="legacy")
        except Exception:
            pass
        try:
            from v6_tools import MAPA_FERRAMENTAS_V6
            self.tools.register_map(MAPA_FERRAMENTAS_V6, source="v6")
        except Exception:
            pass
        try:
            from v7_tools import MAPA_FERRAMENTAS_V7
            self.tools.register_map(MAPA_FERRAMENTAS_V7, source="v7")
        except Exception:
            pass
        try:
            from v8_tools import MAPA_FERRAMENTAS_V8
            self.tools.register_map(MAPA_FERRAMENTAS_V8, source="v8")
        except Exception:
            pass
        self.automation.start()
        self._bootstrapped = True
        self.events.publish("AgentRuntimeReady", origem="agent_runtime", version="8.0", tools=len(self.tools.list_specs()))

    def state(self, estado: str, **details: Any) -> dict[str, Any]:
        return self.events.publish("AgentStateChanged", origem="agent_runtime", estado=estado, **details)

    def receive(self, texto: str, origem: str = "user") -> dict[str, Any]:
        inicio = time.perf_counter()
        item = self.events.publish("UserIntentReceived", origem=origem, texto=texto)
        contexto = self.memory_agent.contexto_inteligente(texto, limite=6)
        registrar_metrica("agent_receive", time.perf_counter() - inicio, True, origem=origem)
        return {"evento": item, "contexto": contexto}

    def complete(self, resposta: str, origem: str = "agent") -> dict[str, Any]:
        return self.events.publish("ResponseCompleted", origem=origem, resposta=resposta[:2000])

    def create_plan(self, texto: str) -> dict[str, Any]:
        t = (texto or "").lower()
        passos: list[dict[str, Any]] = []
        if any(p in t for p in ("pesquise", "pesquisar", "buscar", "procure")):
            passos.append({"tool": "pesquisar_e_aprofundar", "risk": "safe", "reason": "pesquisa solicitada"})
        if any(p in t for p in ("anote", "anotação", "salve na memória", "lembre", "lembra que")):
            passos.append({"tool": "memorizar_contexto", "risk": "safe", "reason": "persistência contextual solicitada"})
        if any(p in t for p in ("diagnóstico", "diagnostico", "status", "como está o sistema")):
            passos.append({"tool": "status_netrunner_os", "risk": "safe", "reason": "diagnóstico solicitado"})
        if any(p in t for p in ("luz", "tomada", "casa inteligente", "home assistant")):
            passos.append({"tool": "status_domotica", "risk": "safe", "reason": "consulta doméstica detectada"})
        if any(p in t for p in ("automação", "automatize", "quando acontecer", "quando terminar")):
            passos.append({"tool": "listar_automacoes", "risk": "safe", "reason": "intenção orientada por evento"})
        return {
            "objetivo": texto,
            "passos": passos,
            "modo": "autonomia_controlada",
            "memoria": self.memory_agent.contexto_inteligente(texto, limite=4),
            "observacao": "Ações críticas continuam condicionadas a aprovação explícita.",
        }

    def status(self) -> dict[str, Any]:
        return {
            "runtime": "ALFRED Agent Runtime v8",
            "tools": self.tools.list_specs(),
            "memoria": self.memory_agent.status(),
            "automacoes": self.automation.status(),
            "eventos": self.events.snapshot(),
            "sistema": snapshot_sistema(),
        }


_RUNTIME: AlfredAgentRuntime | None = None


def get_agent_runtime() -> AlfredAgentRuntime:
    global _RUNTIME
    if _RUNTIME is None:
        _RUNTIME = AlfredAgentRuntime()
    return _RUNTIME
