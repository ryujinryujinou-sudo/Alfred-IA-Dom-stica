from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
NUCLEO = ROOT / "nucleo"
sys.path.insert(0, str(NUCLEO))

from event_bus import AlfredEvent, EventBus  # noqa: E402

bus = EventBus(ROOT / "dados" / "eventos_alfred_hotfix.jsonl")
received = []
bus.subscribe("HotfixCheck", lambda event: received.append(event))
event = bus.publish(AlfredEvent("HotfixCheck", origem="selftest", payload={"ok": True}))

assert event.evento == "HotfixCheck"
assert event.tipo == "HotfixCheck"
assert event.name == "HotfixCheck"
assert event.payload["ok"] is True
assert received and received[0].evento == "HotfixCheck"

print("OK: AlfredEvent e EventBus estão compatíveis.")
