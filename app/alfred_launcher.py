from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT / ".venv" / "bin" / "python"


def start_service() -> None:
    subprocess.run(["systemctl", "--user", "start", "alfred-agent.service"], check=False)


def open_gui() -> int:
    start_service()
    env = dict(os.environ)
    env.setdefault("ALFRED_BASE", str(ROOT))
    return subprocess.call([str(VENV), str(ROOT / "alfred.py")], cwd=str(ROOT), env=env)


if __name__ == "__main__":
    raise SystemExit(open_gui())
