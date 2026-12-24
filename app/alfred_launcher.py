from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT / ".venv" / ("Scripts" if os.name == "nt" else "bin") / ("python.exe" if os.name == "nt" else "python")
_TERMINAL_LAUNCH_GUARD: dict[str, Any] = {}
_SERVER_LAUNCH_GUARD: dict[str, Any] = {}


def _opcoes_popen_destacado() -> dict[str, Any]:
    if os.name == "nt":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        return {"creationflags": flags} if flags else {}
    return {"start_new_session": True}


def start_service() -> None:
    if not sys.platform.startswith("linux") or not shutil.which("systemctl"):
        return
    subprocess.run(["systemctl", "--user", "start", "alfred-agent.service"], check=False)


def _preparar_env_grafico(env: dict[str, str]) -> None:
    env.setdefault("ALFRED_BASE", str(ROOT))
    if sys.platform.startswith("linux"):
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


def _ativar_janela_server_existente() -> bool:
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
        if "ALFRED // DESKTOP SERVER MANAGER" not in linha:
            continue
        partes = linha.split()
        if partes:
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


def _recente_vivo(guard: dict[str, Any]) -> int | None:
    pid = guard.get("pid")
    ts = float(guard.get("ts") or 0.0)
    if not pid or (time.monotonic() - ts) > 20.0:
        guard.clear()
        return None
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        guard.clear()
        return None
    except PermissionError:
        pass
    except Exception:
        guard.clear()
        return None
    return int(pid)


def _terminal_recente_vivo() -> int | None:
    return _recente_vivo(_TERMINAL_LAUNCH_GUARD)


def _server_recente_vivo() -> int | None:
    return _recente_vivo(_SERVER_LAUNCH_GUARD)


def _iniciar_servidor_local() -> dict[str, Any]:
    import sys

    for pasta in (str(ROOT), str(ROOT / "servidor")):
        if pasta not in sys.path:
            sys.path.insert(0, pasta)
    try:
        import server_controller

        resultado = server_controller.start_server()
        return dict(resultado) if isinstance(resultado, dict) else {"ok": bool(resultado)}
    except Exception as exc:
        return {"ok": False, "message": f"Falha ao iniciar o servidor: {exc}"}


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
    python = VENV if VENV.exists() else Path(sys.executable)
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
                **_opcoes_popen_destacado(),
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


def open_server_manager() -> dict[str, Any]:
    """Abre o Manager do Servidor e garante o servidor local ligado."""
    start_service()
    servidor = _iniciar_servidor_local()
    servidor_ok = bool(servidor.get("ok"))
    if _ativar_janela_server_existente():
        return {
            "ok": True,
            "already_open": True,
            "pid": None,
            "server_started": servidor_ok,
            "servidor": servidor,
            "mensagem": "O Manager do Servidor já está aberto.",
        }
    pid_em_abertura = _server_recente_vivo()
    if pid_em_abertura:
        return {
            "ok": True,
            "already_open": True,
            "pid": pid_em_abertura,
            "server_started": servidor_ok,
            "servidor": servidor,
            "mensagem": "O Manager do Servidor já está abrindo.",
        }
    env = dict(os.environ)
    for chave in ("ALFRED_AUTO_VOICE_CALL", "ALFRED_VOICE_ONLY", "ALFRED_WAKEWORD_UI"):
        env.pop(chave, None)
    _preparar_env_grafico(env)
    python = VENV if VENV.exists() else Path(sys.executable)
    log_path = ROOT / "dados" / "runtime" / "logs" / "alfred_server_manager.log"
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(log_path, "a", encoding="utf-8", buffering=1) as log_handle:
            log_handle.write(f"\n[{datetime.now().isoformat(timespec='seconds')}] Server Manager start\n")
            process = subprocess.Popen(
                [str(python), str(ROOT / "servidor" / "manager_desktop.py")],
                cwd=str(ROOT),
                env=env,
                stdout=log_handle,
                stderr=subprocess.STDOUT,
                **_opcoes_popen_destacado(),
            )
            log_handle.write(f"[{datetime.now().isoformat(timespec='seconds')}] Server Manager pid={process.pid} iniciado\n")
        _SERVER_LAUNCH_GUARD.update(pid=process.pid, ts=time.monotonic())
        mensagem = "Manager do Servidor aberto."
        if servidor_ok:
            mensagem += " Servidor ligado."
        else:
            mensagem += f" Atenção: {servidor.get('message') or 'não foi possível ligar o servidor.'}"
        return {
            "ok": True,
            "already_open": False,
            "pid": process.pid,
            "server_started": servidor_ok,
            "servidor": servidor,
            "mensagem": mensagem,
        }
    except Exception as exc:
        _SERVER_LAUNCH_GUARD.clear()
        return {
            "ok": False,
            "erro": f"Falha ao abrir o Manager do Servidor: {exc}",
            "server_started": servidor_ok,
            "servidor": servidor,
        }


def open_gui() -> int:
    start_service()
    env = dict(os.environ)
    env.setdefault("ALFRED_BASE", str(ROOT))
    python = VENV if VENV.exists() else Path(sys.executable)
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
