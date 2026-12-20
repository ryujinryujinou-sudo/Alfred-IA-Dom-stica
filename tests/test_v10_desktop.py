from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_fast_router_open_app():
    spec = importlib.util.spec_from_file_location("router", ROOT / "nucleo" / "roteador_desktop_alfred.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    result = mod.interpretar_comando_rapido("Alfred, abra o Firefox")
    assert result == {"acao": "abrir_aplicativo", "nome": "firefox"}


def test_fast_router_email():
    spec = importlib.util.spec_from_file_location("router", ROOT / "nucleo" / "roteador_desktop_alfred.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    result = mod.interpretar_comando_rapido("leia meus e-mails")
    assert result == {"acao": "ler_emails"}


def test_fast_router_gaming():
    spec = importlib.util.spec_from_file_location("router", ROOT / "nucleo" / "roteador_desktop_alfred.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    assert mod.interpretar_comando_rapido("ativar modo jogo") == {"acao": "gaming", "enabled": True}


def test_service_limits_and_snapshot():
    spec = importlib.util.spec_from_file_location("perf", ROOT / "servicos" / "perfil_desempenho_alfred.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    manager = mod.PerformanceManager()
    snap = manager.snapshot()
    assert "gaming" in snap and "cpu_percent" in snap and "ram_percent" in snap
