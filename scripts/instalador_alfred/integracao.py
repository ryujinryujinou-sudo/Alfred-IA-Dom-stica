"""Integração opcional do ALFRED com cada sistema operacional."""
from __future__ import annotations

import os
import plistlib
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any


def _escrever(caminho: Path, conteudo: str, *, executavel: bool = False) -> Path:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(conteudo, encoding="utf-8")
    if executavel:
        try:
            os.chmod(caminho, 0o755)
        except OSError:
            pass
    return caminho


def _systemd_unit(root: Path, venv_python: Path) -> str:
    template = (root / "systemd" / "alfred-agent.service").read_text(encoding="utf-8")
    linhas: list[str] = []
    for linha in template.splitlines():
        antiga_raiz = "%h/Documentos/Alfred"
        if linha.startswith("WorkingDirectory="):
            linhas.append(f'WorkingDirectory="{root}"')
        elif linha.startswith("ExecStart="):
            linhas.append(f'ExecStart="{venv_python}" "{root / "app" / "alfred_daemon.py"}"')
        elif linha.startswith("Environment=ALFRED_PIPER_MODEL="):
            linhas.append(f'Environment="ALFRED_PIPER_MODEL={root / "dados" / "voz" / "pt_BR-cadu-medium.onnx"}"')
        elif linha.startswith("EnvironmentFile="):
            linhas.append(f'EnvironmentFile=-"{root / ".env"}"')
        else:
            linhas.append(linha.replace(antiga_raiz, str(root)))
    return "\n".join(linhas) + "\n"


def integracao_linux(root: Path, venv_python: Path, *, autostart: bool = True) -> dict[str, Any]:
    root, venv_python = Path(root), Path(venv_python)
    criados: list[str] = []
    avisos: list[str] = []
    unit = Path.home() / ".config" / "systemd" / "user" / "alfred-agent.service"
    _escrever(unit, _systemd_unit(root, venv_python))
    criados.append(str(unit))
    desktop_in = root / "desktop" / "alfred.desktop.in"
    if desktop_in.exists():
        desktop = Path.home() / ".local" / "share" / "applications" / "alfred.desktop"
        _escrever(desktop, desktop_in.read_text(encoding="utf-8").replace("@ROOT@", str(root)))
        criados.append(str(desktop))
    if autostart and sys.platform.startswith("linux"):
        if os.environ.get("ALFRED_INSTALADOR_SEM_SYSTEMCTL") != "1":
            try:
                subprocess.run(["systemctl", "--user", "daemon-reload"], check=False, timeout=15)
                subprocess.run(["systemctl", "--user", "enable", "--now", "alfred-agent.service"], check=False, timeout=15)
            except Exception as exc:
                avisos.append(f"systemd não configurado automaticamente: {exc}")
        else:
            avisos.append("Ativação do systemd ignorada por ambiente de instalação.")
    return {"criados": criados, "avisos": avisos}


def _plist_macos(root: Path, venv_python: Path) -> bytes:
    payload = {
        "Label": "com.alfred.agent",
        "ProgramArguments": [str(venv_python), str(root / "app" / "alfred_daemon.py")],
        "WorkingDirectory": str(root),
        "RunAtLoad": True,
        "KeepAlive": True,
        "EnvironmentVariables": {
            "ALFRED_BASE": str(root),
            "ALFRED_LANGUAGE": "pt-BR",
            "ALFRED_LOCALE": "pt_BR",
            "ALFRED_WAKEWORD_ENABLED": "1",
            "ALFRED_WAKEWORD_FRAMEWORK": "auto",
        },
        "StandardOutPath": str(root / "logs" / "alfred_daemon_macos.log"),
        "StandardErrorPath": str(root / "logs" / "alfred_daemon_macos.log"),
    }
    return plistlib.dumps(payload)


def integracao_macos(root: Path, venv_python: Path, *, autostart: bool = True) -> dict[str, Any]:
    root, venv_python = Path(root), Path(venv_python)
    criados: list[str] = []
    avisos: list[str] = []
    launcher = root / "iniciar_alfred.command"
    _escrever(launcher, f'#!/bin/bash\ncd {shlex.quote(str(root))}\nexec {shlex.quote(str(venv_python))} -m app.alfred_launcher\n', executavel=True)
    criados.append(str(launcher))
    manager = root / "abrir_manager.command"
    _escrever(manager, f'#!/bin/bash\ncd {shlex.quote(str(root))}\nexec {shlex.quote(str(venv_python))} -m app.alfredctl server\n', executavel=True)
    criados.append(str(manager))
    if autostart:
        agente = Path.home() / "Library" / "LaunchAgents" / "com.alfred.agent.plist"
        agente.parent.mkdir(parents=True, exist_ok=True)
        agente.write_bytes(_plist_macos(root, venv_python))
        criados.append(str(agente))
        if os.environ.get("ALFRED_INSTALADOR_SEM_LAUNCHCTL") != "1":
            try:
                subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(agente)], check=False, capture_output=True, timeout=15)
            except Exception as exc:
                avisos.append(f"LaunchAgent não carregado automaticamente: {exc}")
    return {"criados": criados, "avisos": avisos}


def integracao_windows(root: Path, venv_python: Path, *, autostart: bool = True) -> dict[str, Any]:
    root, venv_python = Path(root), Path(venv_python)
    criados: list[str] = []
    avisos: list[str] = []
    iniciar = root / "iniciar_alfred.cmd"
    _escrever(iniciar, f'@echo off\r\ncd /d "{root}"\r\n"{venv_python}" -m app.alfred_launcher\r\n')
    criados.append(str(iniciar))
    manager = root / "abrir_manager.cmd"
    _escrever(manager, f'@echo off\r\ncd /d "{root}"\r\n"{venv_python}" -m app.alfredctl server\r\n')
    criados.append(str(manager))
    if autostart and os.name == "nt":
        try:
            atalho = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "ALFRED.lnk"
            atalho.parent.mkdir(parents=True, exist_ok=True)
            destino = str(iniciar).replace("'", "''")
            script = (
                "$ws = New-Object -ComObject WScript.Shell; "
                f"$s = $ws.CreateShortcut('{str(atalho).replace(chr(39), chr(39)*2)}'); "
                f"$s.TargetPath = '{destino}'; "
                f"$s.WorkingDirectory = '{str(root).replace(chr(39), chr(39)*2)}'; "
                "$s.Save()"
            )
            subprocess.run(["powershell", "-NoProfile", "-Command", script], check=False, capture_output=True, timeout=20)
            criados.append(str(atalho))
        except Exception as exc:
            avisos.append(f"Atalho do Windows não criado automaticamente: {exc}")
    return {"criados": criados, "avisos": avisos}


def configurar_integracao(root: Path, venv_python: Path, *, autostart: bool = True) -> dict[str, Any]:
    if sys.platform.startswith("linux"):
        return integracao_linux(root, venv_python, autostart=autostart)
    if sys.platform == "darwin":
        return integracao_macos(root, venv_python, autostart=autostart)
    if os.name == "nt":
        return integracao_windows(root, venv_python, autostart=autostart)
    return {"criados": [], "avisos": [f"Sistema não reconhecido para integração automática: {sys.platform}"]}
