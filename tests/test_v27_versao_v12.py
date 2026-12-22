from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _ler(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_versao_ativa_consistente_em_v12():
    versao = _ler("VERSION").strip()
    assert versao.startswith("12.")
    rotulo = ".".join(versao.split(".")[:2])

    assert f"v{rotulo}" in _ler("README.md").splitlines()[0]
    assert f"`{versao}`" in _ler("README.md")

    html = _ler("web/index.html")
    assert f"LIVE SYNC v{rotulo}" in html
    assert "LIVE SYNC v5.0" not in html

    server = _ler("servidor/server_alfred.py")
    assert f'version="{versao}"' in server
    assert f'"versao": "A.L.F.R.E.D. v{rotulo}"' in server
    assert "A.L.F.R.E.D. 5.0" not in server
    assert "NETRUNNER OS v5" not in server

    daemon = _ler("app/alfred_daemon.py")
    assert f'"versao": "v{rotulo}"' in daemon
    assert "v20-resilience" not in daemon

    app_src = _ler("alfred.py")
    assert f"NETRUNNER FRONTEND :: v{rotulo}" in app_src
    assert f"MONITOR MULTITAREFA v{rotulo}" in app_src
    assert "NETRUNNER FRONTEND :: v13" not in app_src
    assert "MONITOR MULTITAREFA v4" not in app_src

    assert f"DATABASE NEURAL SQLITE v{rotulo}" in _ler("interface/database_ui_alfred.py")
    assert f"ALFRED Agent Runtime v{rotulo}" in _ler("nucleo/agent_runtime.py")
    assert f"version=\"{versao}\"" in _ler("nucleo/agent_runtime.py")

    manifesto = json.loads(_ler("web/manifest.json"))
    assert f"v{rotulo}" in manifesto["description"]

    for rel in (
        "docs/SEGURANCA_5.md",
        "docs/ARQUITETURA_5.md",
        "docs/INSTALACAO_VOZ.md",
        "systemd/alfred-agent.service",
    ):
        assert f"v{rotulo}" in _ler(rel), rel
