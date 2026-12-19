import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "servidor") not in sys.path:
    sys.path.insert(0, str(ROOT / "servidor"))


def test_server_defaults_are_loopback(monkeypatch):
    monkeypatch.delenv("ALFRED_HOST", raising=False)
    monkeypatch.delenv("ALFRED_API_TOKEN", raising=False)
    import importlib
    import server_alfred
    mod = importlib.reload(server_alfred)
    assert mod.SERVER_HOST == "127.0.0.1"
    assert mod.API_TOKEN == ""


def test_tool_policy_blocks_critical_without_approval():
    from seguranca_alfred import NivelRisco, RISCO_FERRAMENTAS, pode_executar
    assert RISCO_FERRAMENTAS["executar_codigo_universal"] == NivelRisco.CRITICO
    ok, _ = pode_executar("executar_codigo_universal", autonomia=3)
    assert not ok
