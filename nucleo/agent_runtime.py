"""Runtime de agente v12: percepção -> memória -> planejamento -> eventos -> ferramentas."""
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
            from registro_ferramentas_alfred import registrar_ferramentas_padrao
            registrar_ferramentas_padrao(self.tools)
        except Exception:
            pass
        self.automation.start()
        self._bootstrapped = True
        self.events.publish("AgentRuntimeReady", origem="agent_runtime", version="13.0.0", tools=len(self.tools.list_specs()))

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
        if any(p in t for p in ("pesquisa profunda", "pesquise profundo", "pesquisar profundo", "aprofunde", "compare ", "comparar ")):
            passos.append({"tool": "pesquisar_profundo", "risk": "caution", "reason": "pesquisa profunda/comparativa solicitada"})
        if any(p in t for p in ("anote", "anotação", "salve na memória", "lembre", "lembra que")):
            passos.append({"tool": "memorizar_contexto", "risk": "safe", "reason": "persistência contextual solicitada"})
        if any(p in t for p in ("meus lembretes", "minha agenda", "liste os lembretes", "lembrete")):
            passos.append({"tool": "listar_agenda_alfred", "risk": "safe", "reason": "consulta de agenda"})
        if any(p in t for p in ("monitor", "me avise quando", "acompanhe ")):
            passos.append({"tool": "listar_monitores_topicos", "risk": "safe", "reason": "consulta de monitores"})
        if any(p in t for p in ("e-mail", "email", "gmail", "caixa de entrada")):
            passos.append({"tool": "resumir_emails_alfred", "risk": "caution", "reason": "triagem de e-mail solicitada"})
        if any(p in t for p in ("documento", "docx", "planilha", "xlsx", "pdf")):
            passos.append({"tool": "ler_documento_alfred", "risk": "caution", "reason": "leitura/geração de documento"})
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

    def executar_plano(
        self,
        plano: dict[str, Any],
        *,
        origem: str = "agent",
        autonomia: int | None = None,
        aprovado: bool = False,
        max_tentativas: int = 2,
    ) -> dict[str, Any]:
        """Executa os passos de um plano com contrato, verificação e auditoria."""
        from agente_contratos import executar_com_verificacao
        resultados: list[dict[str, Any]] = []
        for passo in plano.get("passos") or []:
            nome = str(passo.get("tool") or "")
            if not nome:
                continue
            params = passo.get("params") or passo.get("argumentos") or {}
            contrato = passo.get("contrato")
            def _executar(n: str, p: dict[str, Any]) -> Any:
                return self.tools.call(
                    n, p if isinstance(p, dict) else {}, autonomia=autonomia, aprovado=aprovado
                )
            def _publicar(evento: str, dados: Any) -> None:
                payload = dados if isinstance(dados, dict) else {"dados": dados}
                self.events.publish(evento, **{**payload, "origem": "agent_runtime"})

            res = executar_com_verificacao(
                nome,
                _executar,
                params if isinstance(params, dict) else {},
                max_tentativas=max_tentativas,
                origem=origem,
                publicar=_publicar,
                contrato=contrato,
            )
            resultados.append({"tool": nome, **res})
        ok = all((r.get("ok") or r.get("bloqueado")) for r in resultados) if resultados else True
        return {
            "ok": ok,
            "objetivo": plano.get("objetivo", ""),
            "resultados": resultados,
            "executadas": len(resultados),
            "falhas": sum(1 for r in resultados if not r.get("ok") and not r.get("bloqueado")),
            "bloqueadas": sum(1 for r in resultados if r.get("bloqueado")),
        }

    def status(self) -> dict[str, Any]:
        return {
            "runtime": "ALFRED Agent Runtime v13.0",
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
