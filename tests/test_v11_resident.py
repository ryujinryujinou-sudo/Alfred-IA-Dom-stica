from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def test_wake_listener_default_model():
    mod = load("wake", ROOT / "app" / "alfred_wake_listener.py")
    listener = mod.WakeWordListener()
    assert listener.model_path.name == "alfred.tflite"
    assert "wakeword" in str(listener.model_path)


def test_wake_listener_status_without_model():
    mod = load("wake2", ROOT / "app" / "alfred_wake_listener.py")
    listener = mod.WakeWordListener(model_path=str(ROOT / "does-not-exist.tflite"))
    status = listener.status()
    assert status["model_exists"] is False


def test_service_contains_user_agent_limits():
    unit = (ROOT / "systemd" / "alfred-agent.service").read_text(encoding="utf-8")
    assert "CPUWeight=15" in unit
    assert "MemoryMax=1536M" in unit
    assert "ALFRED_WAKEWORD_ENABLED=1" in unit


def test_desktop_entry_is_not_terminal():
    desktop = (ROOT / "desktop" / "alfred.desktop.in").read_text(encoding="utf-8")
    assert "Terminal=false" in desktop
    assert "@ROOT@/desktop/alfred-launch.sh" in desktop
