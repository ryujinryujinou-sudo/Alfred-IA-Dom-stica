#!/usr/bin/env python3
from pathlib import Path
import re
import shutil
import time

ROOT = Path(__file__).resolve().parents[1]
DAEMON = ROOT / "app" / "alfred_daemon.py"
WAKE = ROOT / "app" / "alfred_wake_listener.py"
ALFRED = ROOT / "alfred.py"

print("==============================================")
print(" ALFRED // NETRUNNER OS :: VOICE WAKE v12.3")
print("==============================================")
print(f"ROOT   : {ROOT}")
print(f"DAEMON : {DAEMON}")
print(f"WAKE   : {WAKE}")
print(f"GUI    : {ALFRED}")
print()

for p in (DAEMON, WAKE, ALFRED):
    if not p.exists():
        raise SystemExit(f"[ERRO] Arquivo esperado não encontrado: {p}")

timestamp = time.strftime("%Y%m%d_%H%M%S")

for p in (DAEMON, WAKE, ALFRED):
    backup = p.with_suffix(p.suffix + f".v12_3.bak_{timestamp}")
    shutil.copy2(p, backup)
    print(f"[BACKUP] {backup.name}")

daemon_text = DAEMON.read_text(encoding="utf-8")

required = [
    "def listen_once",
    "self.wake_listener.start",
    "ALFRED_VOICE_END_SILENCE_MS",
]

for item in required:
    if item not in daemon_text:
        raise SystemExit(
            f"[ERRO] Estrutura esperada não encontrada no daemon: {item}"
        )

print()
print("[OK] Estrutura atual do daemon reconhecida.")
print("[OK] Backup criado.")
print()
print("A próxima etapa de alteração será aplicada somente depois")
print("de confirmarmos o mecanismo existente de abertura da GUI.")
print()
print("Não foi feita nenhuma alteração funcional ainda.")
print()
print("Diagnóstico:")
print(" - wake-word: presente")
print(" - listener: presente")
print(" - listen_once(): presente")
print(" - GUI alfred.py: presente")
print(" - integração automática: ainda pendente")
print()
print("==============================================")
