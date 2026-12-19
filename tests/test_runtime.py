import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NUCLEO = ROOT / "nucleo"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(NUCLEO) not in sys.path:
    sys.path.insert(0, str(NUCLEO))

from event_bus import EventBus
from runtime_alfred import AlfredRuntime
from seguranca_alfred import ToolPermissionError, executar_ferramenta, pode_executar


def test_event_bus_publish_and_unsubscribe():
    bus = EventBus()
    recebidos = []
    unsub = bus.subscribe("TaskCompleted", lambda event: recebidos.append(event.payload["id"]))
    bus.publish("TaskCompleted", id="T1")
    assert recebidos == ["T1"]
    unsub()
    bus.publish("TaskCompleted", id="T2")
    assert recebidos == ["T1"]


def test_runtime_lifecycle():
    runtime = AlfredRuntime()
    assert runtime.started is False
    runtime.start()
    assert runtime.started is True
    snap = runtime.snapshot()
    assert snap["state"] == "running"
    runtime.stop()
    assert runtime.snapshot()["state"] == "stopped"


def test_critical_tool_requires_approval():
    permitido, _ = pode_executar("executar_codigo_universal", autonomia=3, aprovado=False)
    assert permitido is False

    try:
        executar_ferramenta("executar_codigo_universal", {"executar_codigo_universal": lambda **_: "ok"}, {}, autonomia=3)
    except ToolPermissionError:
        pass
    else:
        raise AssertionError("ferramenta crítica deveria exigir aprovação explícita")


def test_approved_tool_is_allowed():
    result = executar_ferramenta(
        "executar_codigo_universal",
        {"executar_codigo_universal": lambda **_: "ok"},
        {},
        autonomia=0,
        aprovado=True,
    )
    assert result == "ok"
