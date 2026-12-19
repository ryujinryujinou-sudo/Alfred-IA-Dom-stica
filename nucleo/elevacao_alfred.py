"""Execução administrativa explícita e auditável do ALFRED.

Não tenta contornar UAC/sudo. A elevação sempre passa pelo mecanismo nativo
 do sistema operacional e exige aprovação explícita na camada de governança.
"""
from __future__ import annotations

import os
import platform
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Sequence

from ferramentas_alfred import registrar_log


def is_admin() -> bool:
    if os.name == "nt":
        try:
            import ctypes
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    try:
        return os.geteuid() == 0
    except AttributeError:
        return False


def _normalizar_comando(comando: str | Sequence[str]) -> list[str]:
    if isinstance(comando, str):
        texto = comando.strip()
        if not texto:
            raise ValueError("Comando administrativo vazio.")
        return shlex.split(texto, posix=os.name != "nt")
    partes = [str(p) for p in comando if str(p).strip()]
    if not partes:
        raise ValueError("Comando administrativo vazio.")
    return partes


def executar_admin(comando: str | Sequence[str], *, cwd: str | None = None) -> dict:
    """Executa uma ação administrativa usando UAC/pkexec/sudo.

    A função é propositalmente bloqueada para execução sem aprovação no nível
    de ferramenta. Não há bypass de credenciais ou elevação silenciosa.
    """
    partes = _normalizar_comando(comando)
    diretorio = str(Path(cwd).resolve()) if cwd else None

    if is_admin():
        proc = subprocess.run(partes, cwd=diretorio, capture_output=True, text=True, timeout=120)
        return {
            "ok": proc.returncode == 0,
            "elevado": True,
            "returncode": proc.returncode,
            "stdout": (proc.stdout or "")[-8000:],
            "stderr": (proc.stderr or "")[-8000:],
        }

    if os.name == "nt":
        # UAC nativo: o Windows exibirá o consentimento ao usuário.
        import ctypes
        import json

        programa = partes[0]
        argumentos = subprocess.list2cmdline(partes[1:])
        rc = ctypes.windll.shell32.ShellExecuteW(
            None,
            "runas",
            programa,
            argumentos,
            diretorio or None,
            1,
        )
        if rc <= 32:
            raise RuntimeError(f"UAC recusado ou falhou (código {rc}).")
        registrar_log(f"Ação administrativa iniciada via UAC: {programa}", "WARN")
        return {"ok": True, "elevado": True, "solicitacao": "UAC", "programa": programa}

    # Linux: pkexec é preferível porque abre o diálogo de autenticação do desktop.
    if shutil.which("pkexec"):
        proc = subprocess.run(["pkexec", *partes], cwd=diretorio, capture_output=True, text=True, timeout=120)
        return {
            "ok": proc.returncode == 0,
            "elevado": True,
            "solicitacao": "pkexec",
            "returncode": proc.returncode,
            "stdout": (proc.stdout or "")[-8000:],
            "stderr": (proc.stderr or "")[-8000:],
        }

    if shutil.which("sudo"):
        proc = subprocess.run(["sudo", "-H", *partes], cwd=diretorio, capture_output=True, text=True, timeout=120)
        return {
            "ok": proc.returncode == 0,
            "elevado": True,
            "solicitacao": "sudo",
            "returncode": proc.returncode,
            "stdout": (proc.stdout or "")[-8000:],
            "stderr": (proc.stderr or "")[-8000:],
        }

    raise RuntimeError("Nenhum mecanismo nativo de elevação encontrado (UAC/pkexec/sudo).")


def status_elevacao() -> dict:
    return {
        "ok": True,
        "admin_atual": is_admin(),
        "plataforma": platform.platform(),
        "mecanismo": "UAC" if os.name == "nt" else ("pkexec" if shutil.which("pkexec") else ("sudo" if shutil.which("sudo") else None)),
    }
