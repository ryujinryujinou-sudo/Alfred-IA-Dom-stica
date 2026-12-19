from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

from automacao_eventos import AutomationEngine
from event_bus import EventBus
from memoria_agente import MemoriaAgente
from tool_registry import RiskLevel, ToolRegistry
from wakeword_alfred import WakeWordController


def test_wake_semantico():
    m = WakeWordController().detect("Olá, Alfred, abra o painel")
    assert m.detected is True
    assert "abr" in m.command


def test_automacao_bloqueia_ferramenta_critical():
    registry = ToolRegistry()
    registry.register("perigosa", lambda: "ok", risk=RiskLevel.CRITICAL)
    import automacao_eventos
    old = automacao_eventos.get_tool_registry
    automacao_eventos.get_tool_registry = lambda: registry
    try:
        with pytest.raises(PermissionError):
            AutomationEngine(Path(tempfile.mkdtemp()) / "a.json").add_rule("x", "perigosa")
    finally:
        automacao_eventos.get_tool_registry = old


def test_automacao_executa_safe_e_publica_evento(tmp_path):
    registry = ToolRegistry()
    state = {"runs": 0}
    registry.register("safe", lambda: state.__setitem__("runs", state["runs"] + 1) or "ok", risk=RiskLevel.SAFE)
    import automacao_eventos
    old_reg = automacao_eventos.get_tool_registry
    old_bus = automacao_eventos.get_event_bus
    bus = EventBus(tmp_path / "events.jsonl")
    automacao_eventos.get_tool_registry = lambda: registry
    automacao_eventos.get_event_bus = lambda: bus
    try:
        engine = AutomationEngine(tmp_path / "rules.json")
        engine.add_rule("Ping", "safe", max_runs=1)
        engine._on_event({"evento": "Ping"})
        assert state["runs"] == 1
        assert any(x["evento"] == "AutomationExecuted" for x in bus.recent(10))
    finally:
        automacao_eventos.get_tool_registry = old_reg
        automacao_eventos.get_event_bus = old_bus


def test_memoria_agente_ranking(tmp_path):
    import memoria_2
    old = memoria_2.ARQUIVO_MEMORIA2
    memoria_2.ARQUIVO_MEMORIA2 = tmp_path / "memory.json"
    try:
        mem = memoria_2.MemoriaContextual(tmp_path / "memory.json")
        memoria_2._MEMORIA = mem
        agent = MemoriaAgente()
        agent.base = mem
        agent.lembrar_preferencia("Prefiro respostas curtas", ["voz"])
        out = agent.contexto_inteligente("respostas curtas", limite=3)
        assert out
        assert out[0]["relevancia_v7"] > 0
    finally:
        memoria_2.ARQUIVO_MEMORIA2 = old
