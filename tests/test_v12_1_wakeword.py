from __future__ import annotations

import importlib.util
import os
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_oom_reaper_not_detected_as_game(monkeypatch):
    monkeypatch.delenv("ALFRED_GAME_PROCESSES", raising=False)
    mod = load_module("perf_v121", ROOT / "servicos" / "perfil_desempenho_alfred.py")

    class FakeProc:
        def __init__(self, name):
            self.info = {"name": name, "exe": f"/usr/lib/{name}"}

    monkeypatch.setattr(mod.psutil, "process_iter", lambda *_a, **_k: [FakeProc("oom_reaper")])
    manager = mod.PerformanceManager()
    assert manager.detect_gaming() is None


def test_gamescope_exact_match_is_detected(monkeypatch):
    monkeypatch.delenv("ALFRED_GAME_PROCESSES", raising=False)
    mod = load_module("perf_v121_gamescope", ROOT / "servicos" / "perfil_desempenho_alfred.py")

    class FakeProc:
        def __init__(self, name):
            self.info = {"name": name, "exe": f"/usr/bin/{name}"}

    monkeypatch.setattr(mod.psutil, "process_iter", lambda *_a, **_k: [FakeProc("gamescope")])
    manager = mod.PerformanceManager()
    assert manager.detect_gaming() == "gamescope"


def test_listener_reports_feature_assets_and_mic_fields():
    # Verifica a estrutura do status sem precisar abrir hardware de áudio.
    listener_path = ROOT / "app" / "alfred_wake_listener.py"
    text = listener_path.read_text(encoding="utf-8")
    assert '"microphone_open": self.microphone_open' in text
    assert '"feature_assets"' in text
    assert "on_wake()" in text
    stream_pos = text.index("with sd.RawInputStream")
    handoff_pos = text.index("if triggered and not self.stop_event.is_set()")
    callback_pos = text.index("on_wake()", handoff_pos)
    assert stream_pos < handoff_pos < callback_pos


def test_performance_uses_exact_process_matching():
    text = (ROOT / "servicos" / "perfil_desempenho_alfred.py").read_text(encoding="utf-8")
    assert 'DEFAULT_GAME_PROCESSES = {\n    "gamescope",\n    "wine",\n    "wine64",\n    "proton",\n    "proton-preloader",\n    "wine-preloader",\n}' in text
    assert "return stem in self.game_processes" in text
    assert "any(game in stem" not in text
