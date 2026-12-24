from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _ler(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_versao_ativa_consistente_em_v13():
    versao = _ler("VERSION").strip()
    assert versao.startswith("13.")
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
    assert "NETRUNNER FRONTEND :: v4" not in app_src
    assert "MONITOR MULTITAREFA v4" not in app_src

    assert f"DATABASE NEURAL SQLITE v{rotulo}" in _ler("interface/database_ui_alfred.py")
    assert f"ALFRED Agent Runtime v{rotulo}" in _ler("nucleo/agent_runtime.py")
    assert f'version="{versao}"' in _ler("nucleo/agent_runtime.py")

    manifesto = json.loads(_ler("web/manifest.json"))
    assert f"v{rotulo}" in manifesto["description"]

    for rel in (
        "README.md",
        "systemd/alfred-agent.service",
        "desktop/alfred.desktop.in",
        "desktop/alfred-setup.desktop.in",
    ):
        assert f"v{rotulo}" in _ler(rel), rel


def test_readme_unico_e_instalador_universal_v13():
    readmes = [p for p in ROOT.glob("README*.md")]
    assert readmes == [ROOT / "README.md"]
    legais = sorted(p.name for p in (ROOT / "docs").glob("*.md"))
    assert legais == ["POLITICA_DE_PRIVACIDADE.md", "TERMOS_DE_USO.md"]
    readme = _ler("README.md")
    assert "16 GB de RAM" in readme
    assert "scripts/instalar_alfred.py" in readme
    assert "tailscale" in readme.lower()
    assert "wakeword" in readme.lower()
    assert "scripts/instalador_alfred" in readme
    assert (ROOT / "scripts" / "instalador_alfred" / "requisitos.py").exists()
    assert (ROOT / "scripts" / "instalador_alfred" / "dependencias.py").exists()
    assert (ROOT / "scripts" / "instalador_alfred" / "integracao.py").exists()
    assert (ROOT / "scripts" / "instalador_alfred" / "tutorial.py").exists()
    assert (ROOT / "scripts" / "instalar_alfred.py").exists()
