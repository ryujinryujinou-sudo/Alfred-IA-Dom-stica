from __future__ import annotations

import os
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT / ".venv" / "bin" / "python"
_TERMINAL_LAUNCH_GUARD: dict[str, Any] = {}


def start_service() -> None:
    subprocess.run(["systemctl", "--user", "start", "alfred-agent.service"], check=False)


def _preparar_env_grafico(env: dict[str, str]) -> None:
    env.setdefault("ALFRED_BASE", str(ROOT))
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    env.setdefault("DISPLAY", ":0")
    env.setdefault("XAUTHORITY", str(Path.home() / ".Xauthority"))
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path={env['XDG_RUNTIME_DIR']}/bus")


def _ativar_janela_existente() -> bool:
    wmctrl = shutil.which("wmctrl")
    if not wmctrl:
        return False
    try:
        listagem = subprocess.run(
            [wmctrl, "-lx"],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
    except Exception:
        return False
    for linha in (listagem.stdout or "").splitlines():
        if "ALFRED // NETRUNNER OS" not in linha or "VOICE LINK" in linha:
            continue
        partes = linha.split()
        if not partes:
            continue
        try:
            subprocess.run(
                [wmctrl, "-ia", partes[0]],
                capture_output=True,
                text=True,
                timeout=2.0,
                check=False,
            )
        except Exception:
            pass
        return True
    return False


def _terminal_recente_vivo() -> int | None:
    pid = _TERMINAL_LAUNCH_GUARD.get("pid")
    ts = float(_TERMINAL_LAUNCH_GUARD.get("ts") or 0.0)
    if not pid or (time.monotonic() - ts) > 20.0:
        _TERMINAL_LAUNCH_GUARD.clear()
        return None
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        _TERMINAL_LAUNCH_GUARD.clear()
        return None
    except PermissionError:
        pass
    except Exception:
        _TERMINAL_LAUNCH_GUARD.clear()
        return None
    return int(pid)


def open_terminal() -> dict[str, Any]:
    """Abre o Terminal Neural (GUI principal) sem iniciar o Voice Link."""
    start_service()
    if _ativar_janela_existente():
        return {
            "ok": True,
            "already_open": True,
            "pid": None,
            "mensagem": "O Terminal do ALFRED já está aberto.",
        }
    pid_em_abertura = _terminal_recente_vivo()
    if pid_em_abertura:
        return {
            "ok": True,
            "already_open": True,
            "pid": pid_em_abertura,
            "mensagem": "O Terminal do ALFRED já está abrindo.",
        }
    env = dict(os.environ)
    for chave in ("ALFRED_AUTO_VOICE_CALL", "ALFRED_VOICE_ONLY", "ALFRED_WAKEWORD_UI"):
        env.pop(chave, None)
    env["ALFRED_TERMINAL_LAUNCH"] = "1"
    _preparar_env_grafico(env)
    python = VENV if VENV.exists() else Path("python3")
    log_path = ROOT / "dados" / "runtime" / "logs" / "alfred_terminal.log"
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(log_path, "a", encoding="utf-8", buffering=1) as log_handle:
            log_handle.write(f"\n[{datetime.now().isoformat(timespec='seconds')}] Terminal Neural start\n")
            process = subprocess.Popen(
                [str(python), str(ROOT / "alfred.py")],
                cwd=str(ROOT),
                env=env,
                stdout=log_handle,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            log_handle.write(f"[{datetime.now().isoformat(timespec='seconds')}] Terminal Neural pid={process.pid} iniciado\n")
        _TERMINAL_LAUNCH_GUARD.update(pid=process.pid, ts=time.monotonic())
        return {
            "ok": True,
            "already_open": False,
            "pid": process.pid,
            "mensagem": "Terminal do ALFRED aberto.",
        }
    except Exception as exc:
        _TERMINAL_LAUNCH_GUARD.clear()
        return {"ok": False, "erro": f"Falha ao abrir o Terminal do ALFRED: {exc}"}


def open_gui() -> int:
    start_service()
    env = dict(os.environ)
    env.setdefault("ALFRED_BASE", str(ROOT))
    python = VENV if VENV.exists() else Path("python3")
    log_path = ROOT / "dados" / "runtime" / "logs" / "alfred_gui.log"
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(log_path, "a", encoding="utf-8", buffering=1) as log_handle:
            log_handle.write(f"\n[{datetime.now().isoformat(timespec='seconds')}] GUI start\n")
            return subprocess.call(
                [str(python), str(ROOT / "alfred.py")],
                cwd=str(ROOT),
                env=env,
                stdout=log_handle,
                stderr=subprocess.STDOUT,
            )
    except Exception as exc:
        print(f"[ALFRED] Falha ao abrir GUI: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(open_gui())
