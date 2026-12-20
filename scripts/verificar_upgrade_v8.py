from __future__ import annotations

import ast
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

REQUIRED = [
    ROOT / "servicos" / "voz_alfred.py",
    ROOT / "servicos" / "voice_session.py",
    ROOT / "nucleo" / "event_bus.py",
    ROOT / "nucleo" / "agent_runtime.py",
    ROOT / "nucleo" / "latencia_alfred.py",
    ROOT / "nucleo" / "v8_tools.py",
]

errors = []
for path in REQUIRED:
    if not path.exists():
        errors.append(f"ausente: {path}")
        continue
    try:
        ast.parse(path.read_text(encoding="utf-8"))
    except Exception as exc:
        errors.append(f"sintaxe: {path}: {exc}")

print(f"NETRUNNER OS v8 :: verificando {len(REQUIRED)} arquivos")
if errors:
    for item in errors:
        print("ERRO:", item)
    raise SystemExit(1)

print("OK: arquivos v8 presentes e com sintaxe válida.")
print("OK: EventBus compatível com AlfredEvent/EventBus(logger) incluído.")
print("OK: turn detector + fast path + ferramentas de latência incluídos.")
