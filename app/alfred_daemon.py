from __future__ import annotations

from contextlib import nullcontext
from datetime import datetime
# NETRUNNER OS v12.5.2 :: capability-router-api-fix
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

# NETRUNNER OS v12.5.1 :: daemon-import-fix
# app/alfred_daemon.py é executado como script; garantir que a raiz do projeto
# esteja no sys.path para importar o roteador localizado em nucleo/.
from pathlib import Path as _AlfredPath
_ALFRED_ROOT = _AlfredPath(__file__).resolve().parents[1]
if str(_ALFRED_ROOT) not in sys.path:
    sys.path.insert(0, str(_ALFRED_ROOT))
from nucleo.roteador_capacidades import executar_capacidade
ROOT = Path(__file__).resolve().parents[1]
for _path in (ROOT, ROOT / "nucleo", ROOT / "servicos"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from app.alfred_socket import socket_path
from nucleo.roteador_desktop_alfred import interpretar_comando_rapido, executar_acao_rapida
from servicos.app_launcher_alfred import abrir_aplicativo, abrir_url, listar_aplicativos
from servicos.email_alfred import ler_emails, status_email
from servicos.perfil_desempenho_alfred import PerformanceManager

try:
    from ferramentas_alfred import chat_ollama_seguro, montar_prompt_sistema
except Exception:
    from nucleo.ferramentas_alfred import chat_ollama_seguro, montar_prompt_sistema

try:
    from personalidade import (
        contexto_entrada_externa,
        contexto_usuario,
        obter_prompt_personalidade,
        saudacao_usuario,
    )
except Exception:
    contexto_usuario = lambda *_a, **_k: nullcontext()
    contexto_entrada_externa = lambda *_a, **_k: nullcontext()
    obter_prompt_personalidade = lambda *_a, **_k: "Seja o A.L.F.R.E.D., assistente local, objetivo e transparente."
    saudacao_usuario = lambda *_a, **_k: "Olá"


def _usuario_sessao_ativa_id() -> str:
    try:
        from sessao_desktop_alfred import usuario_ativo_id

        return str(usuario_ativo_id() or "")
    except Exception:
        return ""


def _opcoes_popen_destacado() -> dict[str, Any]:
    if os.name == "nt":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        return {"creationflags": flags} if flags else {}
    return {"start_new_session": True}


def _python_venv_alfred(raiz: Path | None = None) -> Path:
    root = Path(raiz or ROOT)
    candidatos = (
        root / ".venv" / "Scripts" / "python.exe",
        root / ".venv" / "bin" / "python",
    )
    for candidato in candidatos:
        if candidato.exists():
            return candidato
    return Path(sys.executable)


def _notify(title: str, body: str) -> None:
    if sys.platform.startswith("linux"):
        try:
            subprocess.Popen(
                ["notify-send", "--app-name=ALFRED", title, body],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return
        except Exception:
            pass
    try:
        from notificacao_alfred import enviar_notificacao_pc
        enviar_notificacao_pc(title, body)
    except Exception:
        pass


class AlfredDaemon:
    def __init__(self) -> None:
        self.running = True
        self.started_at = time.time()
        self.state = "IDLE"
        self.last_error = ""
        self.last_command = ""
        self.last_response = ""
        self._watchdog_interval_s = max(1.0, float(os.environ.get("ALFRED_WATCHDOG_INTERVAL_S", "5")))
        self._watchdog_stop = threading.Event()
        self._watchdog_thread: threading.Thread | None = None
        self._watchdog_restarts = 0
        self._watchdog_restart_requests = 0
        self._watchdog_checks = 0
        self._watchdog_last_check = 0.0
        self._watchdog_last_error = ""
        self._watchdog_last_wake_restart_at = 0.0
        self._servindo = False
        self.performance = PerformanceManager()
        if os.environ.get("ALFRED_DAEMON_PERF", "1") == "1":
            self.performance.start()
        self.voice = None
        self.wake_listener = None
        self.wake_state = "DISABLED"
        self._server: socket.socket | None = None
        self._voice_lock = threading.Lock()
        self._voice_ui_lock = threading.Lock()
        self._voice_ui_active = False
        self._voice_ui_pid: int | None = None
        self._terminal_ui_lock = threading.Lock()
        self._terminal_ui_pid: int | None = None
        self._server_ui_lock = threading.Lock()
        self._server_ui_pid: int | None = None
        self._wake_ui_last_trigger_mono = 0.0
        self._terminal_last_trigger_mono = 0.0
        self._server_last_trigger_mono = 0.0
        self._lazy_voice = os.environ.get("ALFRED_DAEMON_VOICE", "1") == "1"
        self._agenda_bg = None
        self._monitores_bg = None
        self._bg_started = False
        self._start_optional_wakeword()

    def _wake_state_changed(self, state: str) -> None:
        self.wake_state = state

    def _start_optional_wakeword(self) -> None:
        if not self._lazy_voice or os.environ.get("ALFRED_WAKEWORD_ENABLED", "1") != "1":
            return
        try:
            from app.alfred_wake_listener import WakeWordListener
            self.wake_listener = WakeWordListener(
                model_path=os.environ.get("ALFRED_WAKEWORD_MODEL", ""),
                threshold=float(os.environ.get("ALFRED_WAKEWORD_THRESHOLD", "0.52")),
                cooldown_s=float(os.environ.get("ALFRED_WAKEWORD_COOLDOWN", "2.0")),
                paused=lambda: (
                    self.performance.state.gaming
                    or self._voice_ui_active
                    or self._voice_link_externo_ativo()
                    or self.state in {
                        "LISTENING", "TRANSCRIBING", "PROCESSING", "SPEAKING", "WAKE_TRIGGERED", "VOICE_UI"
                    }
                ),
                on_state=self._wake_state_changed,
            )
            self.wake_listener.on_server_trigger = self._on_server_trigger
            self.wake_listener.start(self._on_wake_word, self._on_terminal_trigger)
        except Exception as exc:
            self.last_error = f"Wake-word desativado: {exc}"
            self.wake_listener = None

    @staticmethod
    def _voice_link_externo_ativo() -> bool:
        flag = ROOT / "dados" / "runtime" / "voice_active.flag"
        try:
            from recursos_alfred import voice_link_ativo
            return bool(voice_link_ativo(flag))
        except Exception:
            try:
                return flag.exists()
            except Exception:
                return False

    # NETRUNNER OS v12.3 :: wake-word -> desktop voice UI
    def _on_wake_word(self) -> None:
        """Wake-word callback: abre somente o Voice Link dedicado.

        O daemon não executa STT/TTS neste fluxo: ele inicia o processo
        leve do Voice Link, sem abrir o Terminal Neural, e a UI assume o
        microfone depois que o listener libera o stream. A saudação falada
        é reproduzida pela UI via ALFRED_VOICE_GREETING.
        """
        if self.performance.state.gaming:
            _notify("ALFRED", "Voice Link pausado durante modo jogo.")
            return
        try:
            cooldown = max(0.0, float(os.environ.get("ALFRED_WAKE_UI_COOLDOWN_S", "2.0")))
        except (TypeError, ValueError):
            cooldown = 2.0
        with self._voice_ui_lock:
            if self._voice_ui_active:
                return
            agora = time.monotonic()
            if (agora - getattr(self, "_wake_ui_last_trigger_mono", 0.0)) < cooldown:
                return
            self._wake_ui_last_trigger_mono = agora
            self._voice_ui_active = True
            self.state = "WAKE_TRIGGERED"
            env = os.environ.copy()
            env.pop("ALFRED_AUTO_VOICE_CALL", None)
            env.pop("ALFRED_TERMINAL_LAUNCH", None)
            env["ALFRED_VOICE_ONLY"] = "1"
            env["ALFRED_VOICE_GREETING"] = saudacao_usuario(usar_sessao_desktop=True)
            env.setdefault("ALFRED_WAKEWORD_UI", "1")
            python_ui = _python_venv_alfred()
            voice_ui = ROOT / "app" / "alfred_voice_ui.py"
            if not voice_ui.exists():
                self._voice_ui_active = False
                self.state = "ERROR"
                self.last_error = f"Voice Link dedicado não encontrado: {voice_ui}"
                _notify("ALFRED", "Não encontrei a interface de voz do ALFRED.")
                return
            try:
                log_dir = ROOT / "dados" / "runtime" / "logs"
                log_dir.mkdir(parents=True, exist_ok=True)
                log_path = log_dir / "voice_link_ui.log"
                if sys.platform.startswith("linux"):
                    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
                    env.setdefault("DISPLAY", ":0")
                    env.setdefault("XAUTHORITY", str(Path.home() / ".Xauthority"))
                    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path={env['XDG_RUNTIME_DIR']}/bus")
                env["ALFRED_VOICE_UI_LOG"] = str(log_path)
                log_handle = open(log_path, "a", encoding="utf-8", buffering=1)
                log_handle.write(f"\n[{datetime.now().isoformat(timespec='seconds')}] Voice Link spawn pid=?\n")
                opcoes = _opcoes_popen_destacado()
                process = subprocess.Popen(
                    [str(python_ui), str(voice_ui)],
                    cwd=str(ROOT),
                    env=env,
                    stdout=log_handle,
                    stderr=subprocess.STDOUT,
                    **opcoes,
                )
                log_handle.write(f"[{datetime.now().isoformat(timespec='seconds')}] Voice Link pid={process.pid} iniciado\n")
                log_handle.close()
            except Exception as exc:
                self._voice_ui_active = False
                self.state = "ERROR"
                self.last_error = f"Falha ao abrir Voice Link: {exc}"
                _notify("ALFRED", f"Falha ao abrir Voice Link: {exc}")
                return
            self._voice_ui_pid = process.pid
            self.state = "VOICE_UI"
            self.last_error = ""

            def _watch_ui() -> None:
                try:
                    return_code = process.wait()
                except Exception as exc:
                    return_code = -1
                    self.last_error = f"Falha aguardando Voice Link: {exc}"
                with self._voice_ui_lock:
                    self._voice_ui_active = False
                    self._voice_ui_pid = None
                    self.state = "IDLE" if return_code == 0 else "ERROR"
                    if return_code == 0:
                        self.last_error = ""
                    elif not self.last_error:
                        self.last_error = f"Voice Link encerrou com código {return_code}."

            threading.Thread(target=_watch_ui, daemon=True, name="AlfredVoiceUIWatcher").start()

    def _on_terminal_trigger(self) -> None:
        """Trigger residente 'Abrir Terminal': abre o Terminal Neural sem Voice Link."""
        if self.performance.state.gaming:
            _notify("ALFRED", "Terminal do ALFRED pausado durante modo jogo.")
            return
        if not self._terminal_ui_lock.acquire(blocking=False):
            return
        try:
            try:
                cooldown = max(0.0, float(os.environ.get("ALFRED_TERMINAL_UI_COOLDOWN_S", "6.0")))
            except (TypeError, ValueError):
                cooldown = 6.0
            agora = time.monotonic()
            if (agora - getattr(self, "_terminal_last_trigger_mono", 0.0)) < cooldown:
                return
            self._terminal_last_trigger_mono = agora
            from app.alfred_launcher import open_terminal

            resultado = open_terminal()
            if resultado.get("ok"):
                self._terminal_ui_pid = resultado.get("pid")
                mensagem = str(resultado.get("mensagem") or "Terminal do ALFRED aberto.")
                self.last_command = "Abrir Terminal"
                self.last_response = mensagem
                self.last_error = ""
                if not resultado.get("already_open"):
                    _notify("ALFRED", mensagem)
            else:
                mensagem = str(resultado.get("erro") or "Não consegui abrir o Terminal do ALFRED.")
                self.last_error = mensagem
                self.last_response = mensagem
                _notify("ALFRED", mensagem)
        except Exception as exc:
            mensagem = f"Falha ao abrir o Terminal do ALFRED: {exc}"
            self.last_error = mensagem
            self.last_response = mensagem
            _notify("ALFRED", mensagem)
        finally:
            self._terminal_ui_lock.release()

    def _on_server_trigger(self) -> None:
        """Trigger residente 'Abrir Servidor': abre o Manager e liga o servidor."""
        performance = getattr(self, "performance", None)
        if getattr(getattr(performance, "state", None), "gaming", False):
            _notify("ALFRED", "Manager do Servidor pausado durante modo jogo.")
            return
        lock = getattr(self, "_server_ui_lock", None)
        if lock is None:
            lock = threading.Lock()
            self._server_ui_lock = lock
        if not lock.acquire(blocking=False):
            return
        try:
            try:
                cooldown = max(0.0, float(os.environ.get("ALFRED_SERVER_UI_COOLDOWN_S", "8.0")))
            except (TypeError, ValueError):
                cooldown = 8.0
            agora = time.monotonic()
            if (agora - getattr(self, "_server_last_trigger_mono", 0.0)) < cooldown:
                return
            self._server_last_trigger_mono = agora
            from app.alfred_launcher import open_server_manager

            resultado = open_server_manager()
            if resultado.get("ok"):
                self._server_ui_pid = resultado.get("pid")
                mensagem = str(resultado.get("mensagem") or "Manager do Servidor aberto.")
                self.last_command = "Abrir Servidor"
                self.last_response = mensagem
                self.last_error = ""
                if not resultado.get("already_open"):
                    _notify("ALFRED", mensagem)
            else:
                mensagem = str(resultado.get("erro") or "Não consegui abrir o Manager do Servidor.")
                self.last_error = mensagem
                self.last_response = mensagem
                _notify("ALFRED", mensagem)
        except Exception as exc:
            mensagem = f"Falha ao abrir o Manager do Servidor: {exc}"
            self.last_error = mensagem
            self.last_response = mensagem
            _notify("ALFRED", mensagem)
        finally:
            lock.release()

    def _get_voice(self):
        if self.voice is None:
            from voz_alfred import AlfredVoice
            self.voice = AlfredVoice()
        return self.voice

    def _background_pausado(self) -> bool:
        return bool(
            self.performance.state.gaming
            or self.state in {"SPEAKING", "TRANSCRIBING", "PROCESSING"}
        )

    def _inspecionar_componentes(self) -> dict[str, dict[str, Any]]:
        componentes: dict[str, dict[str, Any]] = {}
        perf = getattr(self, "performance", None)
        perf_ok = False
        perf_ativo = True
        perf_detalhe = "ausente"
        if perf is not None:
            try:
                snap = perf.snapshot()
                if hasattr(perf, "_thread"):
                    thread = getattr(perf, "_thread", None)
                    esperado = os.environ.get("ALFRED_DAEMON_PERF", "1") == "1"
                    perf_ativo = bool(thread and thread.is_alive()) if esperado else True
                    perf_detalhe = "thread ativa" if thread and thread.is_alive() else ("desativado por ambiente" if not esperado else "thread inativa")
                else:
                    perf_detalhe = "snapshot ok"
                perf_ok = isinstance(snap, dict) and perf_ativo
            except Exception as exc:
                perf_ok = False
                perf_ativo = False
                perf_detalhe = str(exc)
        componentes["performance"] = {"ok": perf_ok, "ativo": perf_ativo, "detalhe": perf_detalhe}

        bg_esperado = os.environ.get("ALFRED_DAEMON_BG_JOBS", "1") == "1" and bool(getattr(self, "_bg_started", False))
        for nome, attr in (("agenda_background", "_agenda_bg"), ("monitores_background", "_monitores_bg")):
            ger = getattr(self, attr, None)
            ativo = False
            detalhe = "desligado por ambiente" if not bg_esperado else "gerenciador ausente"
            ok = not bg_esperado
            if ger is not None:
                try:
                    st = ger.status() if hasattr(ger, "status") else {}
                    ativo = bool(st.get("ativo"))
                    detalhe = f"ativo={ativo} intervalo={st.get('intervalo_s', '')}".strip()
                    ok = ativo or not bg_esperado
                except Exception as exc:
                    detalhe = f"erro no status: {exc}"
                    ok = not bg_esperado
                    ativo = False
            componentes[nome] = {"ok": ok, "ativo": ativo, "detalhe": detalhe}

        wake = getattr(self, "wake_listener", None)
        wake_esperado = bool(getattr(self, "_lazy_voice", False)) and os.environ.get("ALFRED_WAKEWORD_ENABLED", "1") == "1"
        if wake is None:
            componentes["wakeword"] = {
                "ok": not wake_esperado,
                "ativo": False,
                "detalhe": "desativado" if not wake_esperado else "listener ausente",
            }
        else:
            try:
                st = wake.status() if hasattr(wake, "status") else {}
                rodando = bool(st.get("running"))
                habilitado = bool(st.get("enabled", True))
                estado = str(st.get("state") or "")
                modelo_ok = bool(st.get("model_exists", True))
                ok = rodando or not wake_esperado or not habilitado or estado == "DISABLED"
                detalhe = f"running={rodando} estado={estado or '?'} modelo={'ok' if modelo_ok else 'ausente'} habilitado={habilitado}"
                componentes["wakeword"] = {
                    "ok": ok,
                    "ativo": rodando,
                    "detalhe": detalhe,
                    "estado": estado,
                    "modelo_ok": modelo_ok,
                    "habilitado": habilitado,
                }
            except Exception as exc:
                componentes["wakeword"] = {"ok": not wake_esperado, "ativo": False, "detalhe": str(exc)}
        return componentes

    def _socket_daemon_ok(self, timeout: float = 0.8) -> tuple[bool, str]:
        try:
            path = socket_path()
        except Exception as exc:
            return False, f"falha ao resolver socket: {exc}"
        if not path.exists():
            return False, f"socket ausente: {path}"
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(timeout)
                sock.connect(str(path))
            return True, f"ativo: {path}"
        except Exception as exc:
            return False, f"socket inacessível ({exc}): {path}"

    def _recuperar_componentes(self, componentes: dict[str, dict[str, Any]]) -> tuple[list[str], list[str]]:
        recuperacoes: list[str] = []
        erros: list[str] = []
        perf = getattr(self, "performance", None)
        if componentes.get("performance", {}).get("ativo") is False and perf is not None and hasattr(perf, "start") and hasattr(perf, "_thread"):
            try:
                perf.start()
                recuperacoes.append("performance")
            except Exception as exc:
                erros.append(f"performance: {exc}")
        if os.environ.get("ALFRED_DAEMON_BG_JOBS", "1") == "1" and getattr(self, "_bg_started", False):
            if not componentes.get("agenda_background", {}).get("ok", True):
                try:
                    ger = getattr(self, "_agenda_bg", None)
                    if ger is None:
                        from agenda_alfred import GerenciadorAgendaBackground
                        ger = GerenciadorAgendaBackground()
                        self._agenda_bg = ger
                    ger.start()
                    recuperacoes.append("agenda_background")
                except Exception as exc:
                    erros.append(f"agenda_background: {exc}")
            if not componentes.get("monitores_background", {}).get("ok", True):
                try:
                    ger = getattr(self, "_monitores_bg", None)
                    if ger is None:
                        from monitoramento_alfred import GerenciadorMonitoresBackground
                        ger = GerenciadorMonitoresBackground(pausado_fn=self._background_pausado)
                        self._monitores_bg = ger
                    ger.start()
                    recuperacoes.append("monitores_background")
                except Exception as exc:
                    erros.append(f"monitores_background: {exc}")
        cw = componentes.get("wakeword", {})
        if not cw.get("ok", True):
            wake = getattr(self, "wake_listener", None)
            if wake is not None and cw.get("modelo_ok") and cw.get("habilitado", True) and cw.get("estado") not in {"ERROR", "DISABLED"}:
                agora = time.monotonic()
                ultimo = float(getattr(self, "_watchdog_last_wake_restart_at", 0.0))
                cooldown = max(5.0, float(os.environ.get("ALFRED_WATCHDOG_WAKE_COOLDOWN_S", "30")))
                if agora - ultimo >= cooldown:
                    try:
                        self._watchdog_last_wake_restart_at = agora
                        wake.on_server_trigger = self._on_server_trigger
                        wake.start(self._on_wake_word, self._on_terminal_trigger)
                        recuperacoes.append("wakeword")
                    except Exception as exc:
                        erros.append(f"wakeword: {exc}")
        return recuperacoes, erros

    def verificar_saude(self, recuperar: bool = False) -> dict[str, Any]:
        agora = time.time()
        checks = int(getattr(self, "_watchdog_checks", 0)) + 1
        self._watchdog_checks = checks
        self._watchdog_last_check = agora
        componentes = self._inspecionar_componentes()
        recuperacoes: list[str] = []
        erros: list[str] = []
        if recuperar:
            recuperacoes, erros = self._recuperar_componentes(componentes)
            if recuperacoes:
                self._watchdog_restarts = int(getattr(self, "_watchdog_restarts", 0)) + len(recuperacoes)
                componentes = self._inspecionar_componentes()
        servindo = bool(getattr(self, "_servindo", False))
        if servindo:
            sock_ok, sock_detalhe = self._socket_daemon_ok()
            componentes["socket"] = {"ok": sock_ok, "ativo": sock_ok, "detalhe": sock_detalhe}
            if not sock_ok and recuperar:
                self._watchdog_restart_requests = int(getattr(self, "_watchdog_restart_requests", 0)) + 1
                self._watchdog_restarts = int(getattr(self, "_watchdog_restarts", 0)) + 1
                erros.append(f"socket: {sock_detalhe}")
                self.running = False
                recuperacoes.append("reinicio_controlado_solicitado")
        else:
            componentes["socket"] = {"ok": True, "ativo": False, "detalhe": "daemon fora do loop de serviço"}
        falhas = [f"{nome}: {info.get('detalhe', 'falha')}" for nome, info in componentes.items() if not info.get("ok", True)]
        if erros:
            falhas.extend(erros)
        ultimo_erro = "; ".join(falhas)
        self._watchdog_last_error = ultimo_erro
        if ultimo_erro and recuperar:
            self.last_error = ultimo_erro
        return {
            "ok": all(info.get("ok", True) for info in componentes.values()),
            "servindo": servindo,
            "ultima_verificacao": datetime.fromtimestamp(agora).isoformat(timespec="seconds"),
            "intervalo_s": float(getattr(self, "_watchdog_interval_s", 5.0)),
            "verificacoes": checks,
            "reinicios": int(getattr(self, "_watchdog_restarts", 0)),
            "reinicios_solicitados": int(getattr(self, "_watchdog_restart_requests", 0)),
            "ultimo_erro": ultimo_erro,
            "recuperacoes": recuperacoes,
            "componentes": componentes,
        }

    def watchdog_status(self) -> dict[str, Any]:
        thread = getattr(self, "_watchdog_thread", None)
        ativo = bool(thread and thread.is_alive())
        ultimo_ts = float(getattr(self, "_watchdog_last_check", 0.0))
        servindo = bool(getattr(self, "_servindo", False))
        componentes = self._inspecionar_componentes()
        if servindo:
            componentes["socket"] = {"ok": True, "ativo": True, "detalhe": "servindo"}
        else:
            componentes["socket"] = {"ok": True, "ativo": False, "detalhe": "daemon fora do loop de serviço"}
        return {
            "ok": all(info.get("ok", True) for info in componentes.values()),
            "ativo": ativo,
            "servindo": servindo,
            "intervalo_s": float(getattr(self, "_watchdog_interval_s", 5.0)),
            "ultima_verificacao": datetime.fromtimestamp(ultimo_ts).isoformat(timespec="seconds") if ultimo_ts > 0 else "",
            "verificacoes": int(getattr(self, "_watchdog_checks", 0)),
            "reinicios": int(getattr(self, "_watchdog_restarts", 0)),
            "reinicios_solicitados": int(getattr(self, "_watchdog_restart_requests", 0)),
            "ultimo_erro": str(getattr(self, "_watchdog_last_error", "")),
            "componentes": componentes,
        }

    def _start_watchdog(self) -> None:
        stop = getattr(self, "_watchdog_stop", None)
        if stop is None:
            stop = threading.Event()
            self._watchdog_stop = stop
            self._watchdog_interval_s = max(1.0, float(os.environ.get("ALFRED_WATCHDOG_INTERVAL_S", "5")))
        thread = getattr(self, "_watchdog_thread", None)
        if thread is not None and thread.is_alive():
            return
        stop.clear()
        self._watchdog_thread = threading.Thread(target=self._watchdog_loop, daemon=True, name="AlfredWatchdog")
        self._watchdog_thread.start()

    def _watchdog_loop(self) -> None:
        stop = getattr(self, "_watchdog_stop", None)
        while (stop is None or not stop.is_set()) and getattr(self, "running", False):
            intervalo = max(0.2, float(getattr(self, "_watchdog_interval_s", 5.0)))
            if stop is not None:
                stop.wait(intervalo)
            else:
                time.sleep(intervalo)
            if (stop is not None and stop.is_set()) or not getattr(self, "running", False):
                break
            try:
                self.verificar_saude(recuperar=True)
            except Exception as exc:
                self._watchdog_last_error = f"watchdog: {exc}"

    def _parar_watchdog(self) -> None:
        stop = getattr(self, "_watchdog_stop", None)
        if stop is not None:
            stop.set()
        thread = getattr(self, "_watchdog_thread", None)
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        self._watchdog_thread = None

    def _start_background_managers(self) -> None:
        if self._bg_started:
            return
        self._bg_started = True
        try:
            from diagnostico_alfred import rotacionar_logs
            rotacionar_logs()
        except Exception:
            pass
        if os.environ.get("ALFRED_DAEMON_BG_JOBS", "1") != "1":
            return
        try:
            from agenda_alfred import GerenciadorAgendaBackground
            self._agenda_bg = GerenciadorAgendaBackground()
            self._agenda_bg.start()
        except Exception as exc:
            self.last_error = f"Agenda em background desativada: {exc}"
        try:
            from monitoramento_alfred import GerenciadorMonitoresBackground
            self._monitores_bg = GerenciadorMonitoresBackground(pausado_fn=self._background_pausado)
            self._monitores_bg.start()
        except Exception as exc:
            self.last_error = f"Monitores em background desativados: {exc}"

    def status(self) -> dict[str, Any]:
        try:
            from elevacao_alfred import status_elevacao
            admin_status = status_elevacao()
        except Exception as exc:
            admin_status = {"disponivel": False, "erro": str(exc)}
        try:
            from budgets_alfred import obter_perfil
            perfil = obter_perfil()
        except Exception:
            perfil = os.environ.get("ALFRED_PERFIL", "padrao")
        agenda_status = self._agenda_bg.status() if self._agenda_bg is not None else {"ativo": False}
        monitores_status = self._monitores_bg.status() if self._monitores_bg is not None else {"ativo": False}
        return {
            "ok": True,
            "agente": "ALFRED",
            "versao": "v13.0",
            "plataforma": sys.platform,
            "estado": self.state,
            "wake_estado": self.wake_state,
            "uptime_s": round(time.time() - self.started_at, 1),
            "last_error": self.last_error,
            "last_command": self.last_command,
            "performance": self.performance.snapshot(),
            "perfil": perfil,
            "email": status_email(),
            "admin": admin_status,
            "agenda_background": agenda_status,
            "monitores_background": monitores_status,
            "pid": os.getpid(),
            "voice_loaded": self.voice is not None,
            "voice_ui_active": self._voice_ui_active,
            "voice_ui_pid": self._voice_ui_pid,
            "terminal_ui_pid": self._terminal_ui_pid,
            "server_ui_pid": getattr(self, "_server_ui_pid", None),
            "wakeword": self.wake_listener.status() if self.wake_listener is not None else {"enabled": False},
            "watchdog": self.watchdog_status(),
        }

    def _fast_chat(self, texto: str) -> str:
        uid_ativo = _usuario_sessao_ativa_id()
        try:
            from personalidade import resposta_pessoal_local

            resposta_perfil = resposta_pessoal_local(texto, uid_ativo)
            if resposta_perfil:
                try:
                    from memoria_conversa_alfred import registrar_turno
                    registrar_turno(uid_ativo or None, texto, resposta_perfil, origem="daemon_perfil")
                except Exception:
                    pass
                return resposta_perfil
        except Exception:
            pass
        contexto_memoria = ""
        try:
            if uid_ativo:
                from memoria_conversa_alfred import contexto_para_prompt
                contexto_memoria = contexto_para_prompt(texto, uid_ativo)
        except Exception:
            contexto_memoria = ""
        try:
            if uid_ativo:
                from rotina_alfred import contexto_rotina_para_prompt
                contexto_rotina = contexto_rotina_para_prompt(uid_ativo)
                if contexto_rotina:
                    contexto_memoria = f"{contexto_memoria}\n\n{contexto_rotina}".strip()
        except Exception:
            pass
        try:
            from latencia_alfred import _resolver_modelo_rapido
            model = _resolver_modelo_rapido()
        except Exception:
            model = os.environ.get("ALFRED_MODELO_TEXTO", "qwen2.5-coder:7b")
        system = montar_prompt_sistema(modo_rapido=True)
        system_text = str(system.get("content", "")) if isinstance(system, dict) else str(system)
        try:
            personalidade_txt = obter_prompt_personalidade(uid_ativo) if uid_ativo else obter_prompt_personalidade()
        except TypeError:
            personalidade_txt = obter_prompt_personalidade()
        system_text = f"{system_text}\n\n{personalidade_txt}"
        if contexto_memoria:
            system_text += f"\n\n{contexto_memoria}"
        system_text += "\n\nSeja conciso. Para conversa cotidiana, responda em poucas frases."
        kwargs = {
            "messages": [{"role": "system", "content": system_text}, {"role": "user", "content": texto}],
            "options": {
                "temperature": float(os.environ.get("ALFRED_FAST_TEMPERATURE", "0.2")),
                "num_ctx": int(os.environ.get("ALFRED_FAST_CTX", os.environ.get("ALFRED_NUM_CTX", "2048"))),
                "num_predict": int(os.environ.get("ALFRED_FAST_PREDICT", "96")),
            },
            "keep_alive": os.environ.get("ALFRED_FAST_KEEP_ALIVE", "30m"),
        }
        try:
            resp = chat_ollama_seguro(modelo=model, **kwargs)
        except Exception:
            fallback_model = os.environ.get("ALFRED_MODELO_TEXTO", "qwen2.5-coder:7b")
            if fallback_model == model:
                raise
            resp = chat_ollama_seguro(modelo=fallback_model, **kwargs)
        resposta = (resp.message.content if hasattr(resp, "message") else resp["message"]["content"]).strip()
        try:
            from memoria_conversa_alfred import registrar_turno
            registrar_turno(uid_ativo or None, texto, resposta, origem="daemon_fast")
        except Exception:
            pass
        return resposta

    def _complex_chat(self, texto: str) -> str:
        from alfred import responder_alfred
        uid_ativo = _usuario_sessao_ativa_id()
        timeout = float(os.environ.get("ALFRED_DAEMON_CHAT_TIMEOUT", "45"))
        if uid_ativo:
            with contexto_usuario(uid_ativo), contexto_entrada_externa(uid_ativo, texto):
                return responder_alfred(texto, timeout_segundos=timeout)
        with contexto_entrada_externa(None, texto):
            return responder_alfred(texto, timeout_segundos=timeout)

    def command(self, texto: str, origem: str = "desktop") -> dict[str, Any]:
        try:
            from idioma_alfred import normalizar_comando_ptbr
            texto = normalizar_comando_ptbr(texto or "", remover_wake=True)
        except Exception:
            texto = (texto or "").strip()
        if not texto:
            return {"ok": False, "erro": "Comando vazio."}
        try:
            from personalidade import processar_mensagem_personalidade
            processar_mensagem_personalidade(texto, _usuario_sessao_ativa_id() or None)
        except Exception:
            pass
        self.last_command = texto
        self.state = "PROCESSING"
        self.last_error = ""
        try:
            parsed = interpretar_comando_rapido(texto)
            acoes_legadas = {"abrir_aplicativo", "abrir_url", "ler_emails", "gaming", "status", "wake"}
            if parsed and parsed.get("acao") not in acoes_legadas:
                reply_rapida = executar_acao_rapida(parsed, origem=origem)
                if reply_rapida is not None:
                    reply_rapida = str(reply_rapida).strip()
                    self.state = "IDLE"
                    self.last_response = reply_rapida
                    return {"ok": True, "resposta": reply_rapida, "roteamento": parsed.get("acao", "acao_rapida")}
            if not parsed or parsed.get("acao") not in acoes_legadas:
                try:
                    from tela_alfred import precisa_contexto_tela, responder_sobre_tela
                    if precisa_contexto_tela(texto, origem=origem):
                        reply_tela = str(responder_sobre_tela(texto, origem=origem) or "").strip()
                        if reply_tela:
                            self.state = "IDLE"
                            self.last_response = reply_tela
                            return {"ok": True, "resposta": reply_tela, "roteamento": "tela"}
                except Exception:
                    pass

            # Rotas determinísticas v9 (agenda, memória, monitores, pesquisa
            # profunda, e-mail, perfil, diagnóstico).
            try:
                from roteador_v9_alfred import processar_comando_v9
                v9 = processar_comando_v9(texto, origem=origem)
            except Exception:
                v9 = {"handled": False}
            if v9.get("handled"):
                reply = str(v9.get("resposta") or "")
                self.state = "IDLE" if v9.get("ok", True) else "ERROR"
                self.last_response = reply
                if not v9.get("ok", True):
                    self.last_error = reply
                return {
                    "ok": bool(v9.get("ok", True)),
                    "resposta": reply,
                    "roteamento": v9.get("roteamento", "v9"),
                }

            from nucleo.roteador_capacidades import resolver_capacidade, executar_capacidade
            capacidade = resolver_capacidade(texto)
            if capacidade:
                resultado_capacidade = executar_capacidade(texto, {**capacidade, "origem": origem})
                if resultado_capacidade.get("ok"):
                    reply = str(resultado_capacidade.get("resposta") or "")
                else:
                    reply = str(resultado_capacidade.get("erro") or "Não consegui executar a capacidade solicitada.")
                self.state = "IDLE" if resultado_capacidade.get("ok") else "ERROR"
                self.last_response = reply
                if not resultado_capacidade.get("ok"):
                    self.last_error = reply
                return {
                    "ok": bool(resultado_capacidade.get("ok")),
                    "resposta": reply,
                    "roteamento": resultado_capacidade.get("capacidade", "capacidade"),
                    "consulta": resultado_capacidade.get("consulta", ""),
                }

            # NETRUNNER OS v12.5 :: capability-routing-hotfix :: command
            try:
                capability = executar_capacidade(texto, origem=origem)
            except Exception as exc:
                capability = {"handled": False, "erro": str(exc)}
            if capability.get("handled"):
                reply = str(capability.get("resposta") or capability.get("erro") or "Operação concluída.").strip()
                self.last_response = reply
                if capability.get("ok", False):
                    self.state = "IDLE"
                    return {"ok": True, "resposta": reply, "capacidade": capability.get("capacidade")}
                self.last_error = str(capability.get("erro") or "Falha na capacidade.")
                self.state = "IDLE"
                return {"ok": False, "resposta": reply, "erro": self.last_error, "capacidade": capability.get("capacidade")}
            if parsed:
                action = parsed["acao"]
                if action == "abrir_aplicativo":
                    result = abrir_aplicativo(parsed["nome"])
                    reply = f"Abrindo {parsed['nome']}." if result.get("ok") else result.get("erro", "Não consegui abrir o aplicativo.")
                elif action == "abrir_url":
                    result = abrir_url(parsed["url"])
                    reply = f"Abrindo {parsed['url']}." if result.get("ok") else result.get("erro", "Não consegui abrir a URL.")
                elif action == "ler_emails":
                    result = ler_emails(query="in:inbox newer_than:7d", limite=5, incluir_corpo=False)
                    if result.get("ok"):
                        emails = result.get("emails", [])
                        if not emails:
                            reply = "Não encontrei mensagens recentes na caixa de entrada."
                        else:
                            linhas = [f"Encontrei {len(emails)} mensagens recentes:"]
                            for e in emails:
                                linhas.append(f"• {e.get('from','')} — {e.get('subject') or '(sem assunto)'}")
                            reply = "\n".join(linhas)
                    else:
                        reply = result.get("erro", "Não consegui consultar seus e-mails.")
                elif action == "gaming":
                    self.performance.set_gaming(bool(parsed["enabled"]), "manual")
                    reply = "Modo jogo ativado; reduzi a prioridade do ALFRED e descarreguei modelos." if parsed["enabled"] else "Modo jogo desativado; desempenho normal restaurado."
                elif action == "status":
                    s = self.status()
                    reply = f"ALFRED está {s['estado']}. CPU {s['performance']['cpu_percent']:.0f}%, RAM {s['performance']['ram_percent']:.0f}%, modo jogo {'ativo' if s['performance']['gaming'] else 'inativo'}."
                elif action == "wake":
                    enabled = bool(parsed.get("enabled", True))
                    if self.wake_listener is None:
                        reply = "O wake-word não está disponível neste momento."
                    else:
                        self.wake_listener.enabled = enabled
                        if enabled:
                            self.wake_listener.on_server_trigger = self._on_server_trigger
                            self.wake_listener.start(self._on_wake_word, self._on_terminal_trigger)
                            reply = "Wake-word ativado."
                        else:
                            self.wake_listener.stop()
                            reply = "Wake-word desativado."
                else:
                    reply = "Comando reconhecido, mas ainda sem executor."
                self.state = "IDLE"
                self.last_response = reply
                return {"ok": True, "resposta": reply, "roteamento": action}

            uid_ativo = _usuario_sessao_ativa_id()
            try:
                from personalidade import resposta_pessoal_local

                resposta_perfil = resposta_pessoal_local(texto, uid_ativo)
                if resposta_perfil:
                    self.state = "IDLE"
                    self.last_response = resposta_perfil
                    return {"ok": True, "resposta": resposta_perfil, "roteamento": "perfil_local"}
            except Exception:
                pass

            lowered = texto.casefold()
            simple = len(texto.split()) <= int(os.environ.get("ALFRED_FAST_MAX_WORDS", "18")) and not any(
                k in lowered for k in (
                    "pesquise", "pesquisa", "estude", "analise meu projeto", "execute o código", "mude", "delete", "apague"
                )
            )
            if simple:
                reply = self._fast_chat(texto)
                route = "fast_llm"
            else:
                reply = self._complex_chat(texto)
                route = "agent_runtime"
            self.state = "IDLE"
            self.last_response = reply
            return {"ok": True, "resposta": reply, "roteamento": route}
        except Exception as exc:
            self.state = "ERROR"
            self.last_error = str(exc)
            return {"ok": False, "erro": str(exc)}
        finally:
            if self.state not in {"ERROR", "SPEAKING"}:
                self.state = "IDLE"

    def listen_once(self) -> dict[str, Any]:
        if self.performance.state.gaming:
            return {"ok": False, "erro": "Voice Link pausado durante modo jogo para preservar desempenho."}
        with self._voice_lock:
            self.state = "WAKE_TRIGGERED"
            _notify("ALFRED", "Estou ouvindo…")
            voice = self._get_voice()
            self.state = "LISTENING"
            try:
                audio = voice.gravar_ate_silencio(
                    max_segundos=float(os.environ.get("ALFRED_VOICE_MAX_TURN_S", "15")),
                    inicio_silencio_ms=int(os.environ.get("ALFRED_VOICE_END_SILENCE_MS", "700")),
                    min_fala_ms=int(os.environ.get("ALFRED_VOICE_MIN_SPEECH_MS", "180")),
                )
                if not audio:
                    self.state = "IDLE"
                    return {"ok": False, "erro": "Nenhuma fala detectada após a wake-word."}
                self.state = "TRANSCRIBING"
                _notify("ALFRED", "Entendi. Estou analisando…")
                stt = voice.transcrever_audio(audio)
                texto = stt.get("texto", "").strip()
                if not texto:
                    self.state = "IDLE"
                    return {"ok": False, "erro": "Não consegui transcrever a fala.", "stt": stt}
                result = self.command(texto, origem="voice")
                if result.get("ok"):
                    self.state = "SPEAKING"
                    audio_out = voice.sintetizar(result["resposta"])
                    voice.reproduzir_audio(audio_out, bloquear=True)
                self.state = "IDLE"
                return {**result, "stt": stt}
            except Exception as exc:
                self.state = "ERROR"
                self.last_error = str(exc)
                return {"ok": False, "erro": str(exc)}
            finally:
                self.state = "IDLE"

    def dispatch(self, payload: dict[str, Any]) -> dict[str, Any]:
        action = str(payload.get("action", "status"))
        if action == "status":
            return self.status()
        if action == "say":
            return self.command(str(payload.get("text", "")), origem="cli")
        if action == "listen":
            return self.listen_once()
        if action == "open":
            return self.command(f"abra {payload.get('name','')}", origem="cli")
        if action == "list_apps":
            return {"ok": True, "aplicativos": listar_aplicativos(str(payload.get("filter", "")))}
        if action == "gaming":
            enabled = bool(payload.get("enabled", True))
            self.performance.set_gaming(enabled, "manual")
            return {"ok": True, **self.performance.snapshot()}
        if action == "wake":
            enabled = bool(payload.get("enabled", True))
            if self.wake_listener is None:
                return {"ok": False, "erro": "Wake-word não está disponível neste processo."}
            self.wake_listener.enabled = enabled
            if not enabled:
                self.wake_listener.stop()
                self.wake_state = "DISABLED"
            else:
                self.wake_listener.on_server_trigger = self._on_server_trigger
                self.wake_listener.start(self._on_wake_word, self._on_terminal_trigger)
            return {"ok": True, **self.wake_listener.status()}
        if action == "voice_ui":
            self._on_wake_word()
            return {"ok": True, "voice_ui_active": self._voice_ui_active, "voice_ui_pid": self._voice_ui_pid}
        if action == "terminal_ui":
            self._on_terminal_trigger()
            return {"ok": not bool(self.last_error), "terminal_ui_pid": self._terminal_ui_pid, "mensagem": self.last_response}
        if action == "server_ui":
            self._on_server_trigger()
            return {"ok": not bool(self.last_error), "server_ui_pid": getattr(self, "_server_ui_pid", None), "mensagem": self.last_response}
        if action == "stop":
            self.running = False
            return {"ok": True, "stopping": True}
        if action == "doctor":
            from diagnostico_alfred import executar_diagnostico
            return executar_diagnostico(
                incluir_voz=bool(payload.get("incluir_voz", True)),
                incluir_ollama=bool(payload.get("incluir_ollama", True)),
            )
        if action == "benchmark":
            from diagnostico_alfred import executar_benchmark, rotacionar_logs
            rotacionar_logs()
            return {"ok": True, **executar_benchmark(rapido=bool(payload.get("rapido", True)))}
        if action == "eval":
            from avaliacao_alfred import avaliar_offline
            return avaliar_offline()
        if action in {"profile", "perfil"}:
            from budgets_alfred import aplicar_perfil, obter_perfil
            if payload.get("nome") or payload.get("perfil"):
                res = aplicar_perfil(str(payload.get("nome") or payload.get("perfil")))
                return {"ok": bool(res.get("ok")), **res}
            return {"ok": True, "perfil": obter_perfil()}
        if action in {"memory", "memoria"}:
            from v9_tools import (
                buscar_memoria, esquecer_memoria, indexar_conhecimento,
                memorizar_contexto, status_memoria,
            )
            op = str(payload.get("operacao") or payload.get("op") or "status").lower()
            if op in {"status", "estado"}:
                return {"ok": True, "resultado": status_memoria()}
            if op in {"search", "buscar"}:
                return {"ok": True, "resultado": buscar_memoria(str(payload.get("consulta") or ""), limite=int(payload.get("limite", 5)))}
            if op in {"remember", "lembrar", "salvar"}:
                return {"ok": True, "resultado": memorizar_contexto(str(payload.get("conteudo") or ""), escopo=str(payload.get("escopo") or "long_term"))}
            if op in {"forget", "esquecer"}:
                res = esquecer_memoria(consulta=str(payload.get("consulta") or ""), escopo=str(payload.get("escopo") or ""), id=str(payload.get("id") or ""))
                return {"ok": not res.startswith("0 "), "resultado": res}
            if op in {"index", "indexar"}:
                res = indexar_conhecimento(str(payload.get("caminho") or ""), str(payload.get("extensoes") or ""))
                return {"ok": not res.startswith("ERRO"), "resultado": res}
            return {"ok": False, "erro": f"Operação de memória desconhecida: {op}"}
        if action in {"research", "pesquisa"}:
            from v9_tools import continuar_pesquisa_profunda, listar_sessoes_pesquisa, pesquisar_profundo
            op = str(payload.get("operacao") or payload.get("op") or "sessions").lower()
            if op in {"sessions", "list", "listar"}:
                return {"ok": True, "resultado": listar_sessoes_pesquisa()}
            if op in {"deep", "profunda", "pesquisar"}:
                res = pesquisar_profundo(str(payload.get("consulta") or ""), exportar_pdf=bool(payload.get("exportar_pdf", True)))
                return {"ok": not res.startswith(("ERRO", "Não consegui")), "resultado": res}
            if op in {"continue", "continuar"}:
                res = continuar_pesquisa_profunda(str(payload.get("consulta") or "continuar"), str(payload.get("sessao_id") or ""))
                return {"ok": not res.startswith(("ERRO", "Não consegui")), "resultado": res}
            return {"ok": False, "erro": f"Operação de pesquisa desconhecida: {op}"}
        if action in {"monitor", "monitores"}:
            from v9_tools import (
                adicionar_monitor_topico, listar_monitores_topicos,
                remover_monitor_topico, verificar_monitores_agora,
            )
            op = str(payload.get("operacao") or payload.get("op") or "list").lower()
            if op in {"list", "listar"}:
                return {"ok": True, "resultado": listar_monitores_topicos()}
            if op in {"add", "adicionar"}:
                res = adicionar_monitor_topico(
                    str(payload.get("topico") or ""),
                    intervalo_min=int(payload.get("intervalo_min", 120)),
                    palavras_chave=str(payload.get("palavras_chave") or ""),
                )
                return {"ok": True, "resultado": res}
            if op in {"remove", "remover"}:
                res = remover_monitor_topico(str(payload.get("identificador") or payload.get("id") or payload.get("topico") or ""))
                return {"ok": "encontrado" not in res.lower(), "resultado": res}
            if op in {"check", "verificar"}:
                return {"ok": True, "resultado": verificar_monitores_agora(bool(payload.get("forcar", True)))}
            return {"ok": False, "erro": f"Operação de monitor desconhecida: {op}"}
        if action in {"agenda", "lembretes"}:
            from v9_tools import (
                adicionar_lembrete_agenda, concluir_lembrete_agenda,
                listar_agenda_alfred, remover_lembrete_agenda,
            )
            op = str(payload.get("operacao") or payload.get("op") or "list").lower()
            if op in {"list", "listar"}:
                return {"ok": True, "resultado": listar_agenda_alfred()}
            if op in {"add", "adicionar"}:
                res = adicionar_lembrete_agenda(
                    str(payload.get("texto") or ""),
                    str(payload.get("quando") or ""),
                    str(payload.get("recorrencia") or ""),
                )
                return {"ok": True, "resultado": res}
            if op in {"complete", "concluir"}:
                res = concluir_lembrete_agenda(str(payload.get("identificador") or payload.get("id") or ""))
                return {"ok": "não encontrado" not in res.lower(), "resultado": res}
            if op in {"remove", "remover"}:
                res = remover_lembrete_agenda(str(payload.get("identificador") or payload.get("id") or ""))
                return {"ok": "não encontrado" not in res.lower(), "resultado": res}
            if op in {"check", "verificar"}:
                from agenda_alfred import verificar_vencidos
                return {"ok": True, "disparados": verificar_vencidos()}
            return {"ok": False, "erro": f"Operação de agenda desconhecida: {op}"}
        return {"ok": False, "erro": f"Ação desconhecida: {action}"}

    def _preaquecer_llm_background(self) -> None:
        if os.environ.get("ALFRED_PREWARM_LLM", "1") != "1" or os.environ.get("ALFRED_DAEMON_PREWARM_LLM", "1") != "1":
            return
        try:
            atraso = max(0.0, min(float(os.environ.get("ALFRED_DAEMON_PREWARM_DELAY_S", "2.0")), 30.0))
        except Exception:
            atraso = 2.0

        def _aquecer() -> None:
            if atraso:
                time.sleep(atraso)
            if not self.running:
                return
            try:
                from latencia_alfred import preaquecer_modelo
                preaquecer_modelo()
            except Exception:
                pass

        threading.Thread(target=_aquecer, daemon=True, name="AlfredLLMPrewarm").start()

    def serve(self) -> None:
        if not hasattr(socket, "AF_UNIX"):
            raise RuntimeError("Socket local (AF_UNIX) não é suportado nesta plataforma.")
        self._start_background_managers()
        self._preaquecer_llm_background()
        path = socket_path()
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        self._server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._server.bind(str(path))
        try:
            os.chmod(path, 0o600)
        except Exception:
            pass
        self._server.listen(5)
        self._server.settimeout(1.0)
        self._servindo = True
        self._start_watchdog()
        while self.running:
            try:
                conn, _ = self._server.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()
        self.shutdown()

    def _handle(self, conn: socket.socket) -> None:
        with conn:
            try:
                data = b""
                while b"\n" not in data:
                    chunk = conn.recv(65536)
                    if not chunk:
                        return
                    data += chunk
                payload = json.loads(data.split(b"\n", 1)[0].decode("utf-8"))
                result = self.dispatch(payload if isinstance(payload, dict) else {})
            except Exception as exc:
                result = {"ok": False, "erro": str(exc)}
            conn.sendall((json.dumps(result, ensure_ascii=False, default=str) + "\n").encode("utf-8"))

    def shutdown(self) -> None:
        self.running = False
        self._servindo = False
        self._parar_watchdog()
        for gerenciador in (self._agenda_bg, self._monitores_bg):
            if gerenciador is not None:
                try:
                    gerenciador.stop()
                except Exception:
                    pass
        self.performance.stop()
        if self.wake_listener is not None:
            try:
                self.wake_listener.stop()
            except Exception:
                pass
        try:
            if self._server is not None:
                self._server.close()
        except Exception:
            pass
        try:
            socket_path().unlink()
        except OSError:
            pass


def main() -> None:
    daemon = AlfredDaemon()

    def _stop(*_args: Any) -> None:
        daemon.shutdown()

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGHUP, _stop)
    signal.signal(signal.SIGTERM, _stop)
    daemon.serve()


if __name__ == "__main__":
    main()
