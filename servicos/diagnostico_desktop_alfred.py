from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


def _desktop_entry_plataforma() -> Path:
    if os.name == "nt":
        appdata = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
        return appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "ALFRED.lnk"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "LaunchAgents" / "com.alfred.agent.plist"
    return Path.home() / ".local" / "share" / "applications" / "alfred.desktop"


def _systemd_service_path() -> Path:
    return Path.home() / ".config" / "systemd" / "user" / "alfred-agent.service"


def _venv_python_path(base: Path) -> Path:
    if os.name == "nt":
        return base / ".venv" / "Scripts" / "python.exe"
    return base / ".venv" / "bin" / "python"


def diagnostico_desktop(root: str | Path | None = None) -> dict[str, Any]:
    base = Path(root or os.environ.get("ALFRED_BASE", Path(__file__).resolve().parent.parent)).expanduser().resolve()
    model = base / "dados" / "voz" / "wakeword" / "alfred.tflite"
    linux = sys.platform.startswith("linux")
    return {
        "plataforma": sys.platform,
        "desktop_entry": _desktop_entry_plataforma().exists(),
        "systemd_service": _systemd_service_path().exists() if linux else False,
        "service_active": _active_service() if linux else False,
        "wakeword_model": model.exists(),
        "wakeword_model_path": str(model),
        "ollama": shutil.which("ollama") is not None,
        "notify_send": shutil.which("notify-send") is not None,
        "zenity": shutil.which("zenity") is not None,
        "venv_python": _venv_python_path(base).exists(),
    }


def _active_service() -> bool:
    if not sys.platform.startswith("linux") or not shutil.which("systemctl"):
        return False
    try:
        r = subprocess.run(["systemctl", "--user", "is-active", "--quiet", "alfred-agent.service"], timeout=3)
        return r.returncode == 0
    except Exception:
        return False
