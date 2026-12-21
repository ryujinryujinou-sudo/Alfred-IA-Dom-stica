from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any


def diagnostico_desktop(root: str | Path | None = None) -> dict[str, Any]:
    base = Path(root or os.environ.get("ALFRED_BASE", Path(__file__).resolve().parent.parent)).expanduser().resolve()
    model = base / "dados" / "voz" / "wakeword" / "alfred.tflite"
    return {
        "desktop_entry": (Path.home() / ".local/share/applications/alfred.desktop").exists(),
        "systemd_service": (Path.home() / ".config/systemd/user/alfred-agent.service").exists(),
        "service_active": _active_service(),
        "wakeword_model": model.exists(),
        "wakeword_model_path": str(model),
        "ollama": shutil.which("ollama") is not None,
        "notify_send": shutil.which("notify-send") is not None,
        "zenity": shutil.which("zenity") is not None,
        "venv_python": (base / ".venv/bin/python").exists(),
    }


def _active_service() -> bool:
    try:
        r = subprocess.run(["systemctl", "--user", "is-active", "--quiet", "alfred-agent.service"], timeout=3)
        return r.returncode == 0
    except Exception:
        return False
