"""Criação do ambiente virtual e instalação dos requirements do ALFRED."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from .obscura import instalar_obscura


def executavel_venv(root: Path) -> Path:
    if os.name == "nt":
        return Path(root) / ".venv" / "Scripts" / "python.exe"
    return Path(root) / ".venv" / "bin" / "python"


def criar_venv(root: Path, python_exec: str | None = None) -> Path:
    root = Path(root).expanduser().resolve()
    venv_python = executavel_venv(root)
    if venv_python.exists():
        return venv_python
    python = python_exec or sys.executable
    print(f"[INSTALADOR] Criando ambiente virtual em {root / '.venv'} com {python}")
    subprocess.run([python, "-m", "venv", str(root / ".venv")], check=True)
    if not venv_python.exists():
        raise RuntimeError(f"Ambiente virtual criado, mas o Python não foi encontrado em {venv_python}.")
    return venv_python


def _pip(venv_python: Path, *args: str) -> None:
    cmd = [str(venv_python), "-m", "pip", "--disable-pip-version-check", *args]
    print("[INSTALADOR] +", " ".join(cmd))
    subprocess.run(cmd, check=True)


def instalar_requirements(root: Path, venv_python: Path) -> None:
    requirements = Path(root) / "requirements.txt"
    if not requirements.exists():
        raise RuntimeError(f"requirements.txt não encontrado em {root}.")
    _pip(venv_python, "install", "--upgrade", "pip")
    _pip(venv_python, "install", "--upgrade", "-r", str(requirements))


def baixar_modelo_wakeword(root: Path, venv_python: Path, * , quiet: bool = True) -> tuple[bool, str]:
    script = Path(root) / "scripts" / "baixar_wakeword_alfred.py"
    if not script.exists():
        return False, "Script de download do modelo wakeword não encontrado."
    cmd = [str(venv_python), str(script), "--root", str(root)]
    if quiet:
        cmd.append("--quiet")
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180, check=False)
    except Exception as exc:
        return False, f"Falha ao baixar o modelo wakeword: {exc}"
    saida = (proc.stdout + proc.stderr).strip()
    if proc.returncode != 0:
        return False, saida or f"Download do modelo retornou código {proc.returncode}."
    return True, saida or "Modelo wakeword pronto."


def instalar_dependencias(
    root: Path,
    *,
    criar_ambiente: bool = True,
    baixar_wakeword: bool = True,
    baixar_obscura: bool = True,
) -> dict[str, Any]:
    root = Path(root).expanduser().resolve()
    resultado: dict[str, Any] = {
        "ok": False,
        "venv_python": "",
        "wakeword": False,
        "obscura": False,
        "mensagens": [],
    }
    if criar_ambiente:
        venv_python = criar_venv(root)
    else:
        venv_python = executavel_venv(root)
        if not venv_python.exists():
            resultado["mensagens"].append(f"Ambiente virtual ausente em {venv_python}.")
            return resultado
    resultado["venv_python"] = str(venv_python)
    instalar_requirements(root, venv_python)
    resultado["ok"] = True
    if baixar_wakeword:
        ok_wake, detalhe = baixar_modelo_wakeword(root, venv_python)
        resultado["wakeword"] = ok_wake
        resultado["mensagens"].append(f"Wakeword: {detalhe}")
    if baixar_obscura:
        ok_obs, detalhe_obs = instalar_obscura(root)
        resultado["obscura"] = ok_obs
        resultado["mensagens"].append(f"Obscura: {detalhe_obs}")
    return resultado
