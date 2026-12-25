from __future__ import annotations

import importlib
import json
import plistlib
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
for pasta in (ROOT, SCRIPTS):
    if str(pasta) not in sys.path:
        sys.path.insert(0, str(pasta))


def _mod(nome: str):
    return importlib.import_module(f"instalador_alfred.{nome}")


def test_requisitos_minimos_bloqueiam_ram_disco_e_python(monkeypatch):
    req = _mod("requisitos")
    monkeypatch.setattr(req, "memoria_total_gb", lambda: 31.5)
    monkeypatch.setattr(req, "disco_livre_gb", lambda base: 80.0)
    ok = req.verificar_requisitos(ROOT)
    assert ok["ok"] is True and not ok["bloqueios"]
    memoria = next(c for c in ok["checks"] if c["nome"] == "memoria_ram")
    assert memoria["ok"] is True and "16" in memoria["detalhe"]
    texto = req.formatar_requisitos(ok)
    assert "OK" in texto and "memoria_ram" in texto

    monkeypatch.setattr(req, "memoria_total_gb", lambda: 8.0)
    monkeypatch.setattr(req, "disco_livre_gb", lambda base: 2.0)
    ruim = req.verificar_requisitos(ROOT)
    assert ruim["ok"] is False
    assert len(ruim["bloqueios"]) >= 2
    assert any("GB detectados" in b for b in ruim["bloqueios"])
    assert any("GB livres" in b for b in ruim["bloqueios"])

    monkeypatch.setattr(req, "memoria_total_gb", lambda: 16.0)
    monkeypatch.setattr(req, "disco_livre_gb", lambda base: 10.0)
    limite = req.verificar_requisitos(ROOT)
    assert limite["ok"] is True


def test_tutorial_explica_wakeword_servidor_tailscale_e_requisitos(capsys):
    tut = _mod("tutorial")
    texto = tut.texto_tutorial()
    for termo in (
        "16 GB de RAM", "Python 3.12", "wakeword", "openWakeWord", "Voice Link",
        "NÃO iniciam o servidor", "Manager do Servidor", "alfredctl server",
        "Tailscale", "token", "Linux", "Windows", "macOS",
    ):
        assert termo in texto, termo
    tut.mostrar_tutorial()
    saida = capsys.readouterr().out
    assert "Como a wakeword funciona" in saida and "Celular via Tailscale" in saida


def test_cli_tutorial_e_parser(tmp_path, capsys, monkeypatch):
    cli = _mod("cli")
    parser = cli.criar_parser()
    args = parser.parse_args(["--tutorial", "--root", str(tmp_path)])
    assert args.tutorial is True
    assert cli.executar_instalacao(args) == 0
    assert "Requisitos mínimos" in capsys.readouterr().out
    assert cli.executar_instalacao(parser.parse_args(["--root", str(tmp_path / "nao_existe")])) == 2

    monkeypatch.setattr(cli, "verificar_requisitos", lambda root: {
        "ok": False, "checks": [], "bloqueios": ["RAM insuficiente"], "avisos": [],
    })
    assert cli.executar_instalacao(parser.parse_args(["--root", str(tmp_path)])) == 3


def test_dependencias_detecta_venv_por_sistema():
    dep = _mod("dependencias")
    p = dep.executavel_venv(Path("/projeto/alfred"))
    if __import__("os").name == "nt":
        assert p.as_posix().endswith(".venv/Scripts/python.exe")
    else:
        assert p.as_posix().endswith(".venv/bin/python")
    src = (SCRIPTS / "instalador_alfred" / "dependencias.py").read_text(encoding="utf-8")
    assert "Scripts" in src and "python.exe" in src
    assert "install" in src and "requirements.txt" in src
    assert "baixar_wakeword_alfred.py" in src


def test_integracao_gera_systemd_plist_e_cmd_sem_caminhos_fixos(tmp_path):
    integ = _mod("integracao")
    raiz = tmp_path / "Alfred com espaco"
    (raiz / "systemd").mkdir(parents=True)
    shutil.copy(ROOT / "systemd" / "alfred-agent.service", raiz / "systemd" / "alfred-agent.service")
    venv_py = raiz / ".venv" / "bin" / "python"
    unit = integ._systemd_unit(raiz, venv_py)
    assert str(raiz) in unit
    assert str(venv_py) in unit
    assert "%h/Documentos/Alfred" not in unit
    assert "ALFRED_WAKEWORD_FRAMEWORK=auto" in unit
    assert "alfred_daemon.py" in unit

    payload = plistlib.loads(integ._plist_macos(raiz, venv_py))
    assert payload["Label"] == "com.alfred.agent"
    assert payload["RunAtLoad"] is True and payload["KeepAlive"] is True
    assert payload["ProgramArguments"] == [str(venv_py), str(raiz / "app" / "alfred_daemon.py")]
    assert payload["EnvironmentVariables"]["ALFRED_BASE"] == str(raiz)

    res = integ.integracao_windows(raiz, raiz / ".venv" / "Scripts" / "python.exe", autostart=False)
    assert len(res["criados"]) == 2
    iniciar = (raiz / "iniciar_alfred.cmd").read_text(encoding="utf-8")
    manager = (raiz / "abrir_manager.cmd").read_text(encoding="utf-8")
    assert "app.alfred_launcher" in iniciar and str(raiz) in iniciar
    assert "app.alfredctl server" in manager and str(raiz) in manager

    codigo = (SCRIPTS / "instalador_alfred" / "integracao.py").read_text(encoding="utf-8")
    for termo in ("systemctl", "LaunchAgents", "com.alfred.agent.plist", "WScript.Shell", "iniciar_alfred.cmd"):
        assert termo in codigo


def test_modulos_instalador_sao_pequenos_e_desacoplados():
    base = SCRIPTS / "instalador_alfred"
    esperados = {"__init__.py", "cli.py", "dependencias.py", "integracao.py", "obscura.py", "requisitos.py", "tutorial.py"}
    assert {p.name for p in base.glob("*.py")} == esperados
    for p in base.glob("*.py"):
        assert p.stat().st_size < 25_000, p.name
    assert (SCRIPTS / "instalar_alfred.py").exists()
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "scripts/instalar_alfred.py" in readme
    assert "py -3 scripts\\instalar_alfred.py" in readme
