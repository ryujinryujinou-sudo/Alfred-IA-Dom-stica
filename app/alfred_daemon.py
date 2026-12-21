from __future__ import annotations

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
from nucleo.roteador_desktop_alfred import interpretar_comando_rapido
from servicos.app_launcher_alfred import abrir_aplicativo, abrir_url, listar_aplicativos
from servicos.email_alfred import ler_emails, status_email
from servicos.perfil_desempenho_alfred import PerformanceManager

try:
    from ferramentas_alfred import chat_ollama_seguro, montar_prompt_sistema
except Exception:
    from nucleo.ferramentas_alfred import chat_ollama_seguro, montar_prompt_sistema

try:
    from personalidade import obter_prompt_personalidade
except Exception:
    obter_prompt_personalidade = lambda: "Seja o A.L.F.R.E.D., assistente local, objetivo e transparente."


def _notify(title: str, body: str) -> None:
    try:
        subprocess.Popen(
            ["notify-send", "--app-name=ALFRED", title, body],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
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
        self.performance = PerformanceManager()
        self.performance.start()
        self.voice = None
        self.wake_listener = None
        self.wake_state = "DISABLED"
        self._server: socket.socket | None = None
        self._voice_lock = threading.Lock()
        self._voice_ui_lock = threading.Lock()
        self._voice_ui_active = False
        self._voice_ui_pid: int | None = None
        self._lazy_voice = os.environ.get("ALFRED_DAEMON_VOICE", "1") == "1"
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
                paused=lambda: self.performance.state.gaming or self._voice_ui_active or self.state in {
                    "LISTENING", "TRANSCRIBING", "PROCESSING", "SPEAKING", "WAKE_TRIGGERED", "VOICE_UI"
                },
                on_state=self._wake_state_changed,
            )
            self.wake_listener.start(self._on_wake_word)
        except Exception as exc:
            self.last_error = f"Wake-word desativado: {exc}"
            self.wake_listener = None

    # NETRUNNER OS v12.3 :: wake-word -> desktop voice UI
    def _on_wake_word(self) -> None:
        """Wake-word callback: hand the voice session to the desktop UI process.

        The resident daemon intentionally does not run STT/TTS itself here.
        It launches the existing Cyberpunk-style Voice Call UI so the daemon
        remains lightweight and the UI owns the microphone after the wake
        listener releases its stream.
        """
        if self.performance.state.gaming:
            _notify("ALFRED", "Voice Link pausado durante modo jogo.")
            return
        with self._voice_ui_lock:
            if self._voice_ui_active:
                _notify("ALFRED", "Voice Link já está aberto.")
                return
            self._voice_ui_active = True
            self.state = "WAKE_TRIGGERED"
            _notify("ALFRED", "Estou ouvindo…")
            env = os.environ.copy()
            env["ALFRED_AUTO_VOICE_CALL"] = "1"
            env["ALFRED_VOICE_ONLY"] = "1"
            env.setdefault("ALFRED_VOICE_START_DELAY_MS", "450")
            env.setdefault("ALFRED_WAKEWORD_UI", "1")
            python_ui = ROOT / ".venv" / "bin" / "python"
            if not python_ui.exists():
                python_ui = Path(sys.executable)
            launcher = ROOT / "app" / "alfred_launcher.py"
            if not launcher.exists():
                self._voice_ui_active = False
                self.state = "ERROR"
                self.last_error = f"Launcher de GUI não encontrado: {launcher}"
                _notify("ALFRED", "Não encontrei o launcher da interface de voz.")
                return
            try:
                log_dir = ROOT / "dados" / "runtime" / "logs"
                log_dir.mkdir(parents=True, exist_ok=True)
                log_path = log_dir / "voice_link_ui.log"
                env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
                env.setdefault("DISPLAY", ":0")
                env.setdefault("XAUTHORITY", str(Path.home() / ".Xauthority"))
                env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path={env['XDG_RUNTIME_DIR']}/bus")
                env["ALFRED_VOICE_UI_LOG"] = str(log_path)
                log_handle = open(log_path, "a", encoding="utf-8", buffering=1)
                log_handle.write(f"\n[{datetime.now().isoformat(timespec='seconds')}] Voice Link spawn pid=?\n")
                process = subprocess.Popen(
                    [str(python_ui), str(launcher)],
                    cwd=str(ROOT),
                    env=env,
                    stdout=log_handle,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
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
                    if return_code != 0 and not self.last_error:
                        self.last_error = f"Voice Link encerrou com código {return_code}."

            threading.Thread(target=_watch_ui, daemon=True, name="AlfredVoiceUIWatcher").start()

    def _get_voice(self):
        if self.voice is None:
            from voz_alfred import AlfredVoice
            self.voice = AlfredVoice()
        return self.voice

    def status(self) -> dict[str, Any]:
        try:
            from elevacao_alfred import status_elevacao
            admin_status = status_elevacao()
        except Exception as exc:
            admin_status = {"disponivel": False, "erro": str(exc)}
        return {
            "ok": True,
            "agente": "ALFRED",
            "versao": "v12.4-functional-routing",
            "estado": self.state,
            "wake_estado": self.wake_state,
            "uptime_s": round(time.time() - self.started_at, 1),
            "last_error": self.last_error,
            "last_command": self.last_command,
            "performance": self.performance.snapshot(),
            "email": status_email(),
            "admin": admin_status,
            "pid": os.getpid(),
            "voice_loaded": self.voice is not None,
            "voice_ui_active": self._voice_ui_active,
            "voice_ui_pid": self._voice_ui_pid,
            "wakeword": self.wake_listener.status() if self.wake_listener is not None else {"enabled": False},
        }

    def _fast_chat(self, texto: str) -> str:
        model = os.environ.get("ALFRED_FAST_MODEL", "qwen2.5:3b")
        system = montar_prompt_sistema(modo_rapido=True)
        system_text = str(system.get("content", "")) if isinstance(system, dict) else str(system)
        system_text = f"{system_text}\n\n{obter_prompt_personalidade()}\n\nSeja conciso. Para conversa cotidiana, responda em poucas frases."
        kwargs = {
            "messages": [{"role": "system", "content": system_text}, {"role": "user", "content": texto}],
            "options": {
                "temperature": float(os.environ.get("ALFRED_FAST_TEMPERATURE", "0.2")),
                "num_ctx": int(os.environ.get("ALFRED_FAST_CTX", "768")),
                "num_predict": int(os.environ.get("ALFRED_FAST_PREDICT", "96")),
            },
            "keep_alive": os.environ.get("ALFRED_FAST_KEEP_ALIVE", "10m"),
        }
        try:
            resp = chat_ollama_seguro(modelo=model, **kwargs)
        except Exception:
            fallback_model = os.environ.get("ALFRED_MODELO_TEXTO", "qwen2.5-coder:7b")
            if fallback_model == model:
                raise
            resp = chat_ollama_seguro(modelo=fallback_model, **kwargs)
        return (resp.message.content if hasattr(resp, "message") else resp["message"]["content"]).strip()

    def _complex_chat(self, texto: str) -> str:
        from alfred import responder_alfred
        return responder_alfred(texto, timeout_segundos=float(os.environ.get("ALFRED_DAEMON_CHAT_TIMEOUT", "45")))

    def command(self, texto: str, origem: str = "desktop") -> dict[str, Any]:
        try:
            from idioma_alfred import normalizar_comando_ptbr
            texto = normalizar_comando_ptbr(texto or "", remover_wake=True)
        except Exception:
            texto = (texto or "").strip()
        if not texto:
            return {"ok": False, "erro": "Comando vazio."}
        self.last_command = texto
        self.state = "PROCESSING"
        self.last_error = ""
        try:
            from nucleo.roteador_capacidades import resolver_capacidade, executar_capacidade
            capacidade = resolver_capacidade(texto)
            if capacidade:
                resultado_capacidade = executar_capacidade(texto, capacidade)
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
            parsed = interpretar_comando_rapido(texto)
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
                            self.wake_listener.start(self._on_wake_word)
                            reply = "Wake-word ativado."
                        else:
                            self.wake_listener.stop()
                            reply = "Wake-word desativado."
                else:
                    reply = "Comando reconhecido, mas ainda sem executor."
                self.state = "IDLE"
                self.last_response = reply
                return {"ok": True, "resposta": reply, "roteamento": action}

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
                self.wake_listener.start(self._on_wake_word)
            return {"ok": True, **self.wake_listener.status()}
        if action == "voice_ui":
            self._on_wake_word()
            return {"ok": True, "voice_ui_active": self._voice_ui_active, "voice_ui_pid": self._voice_ui_pid}
        if action == "stop":
            self.running = False
            return {"ok": True, "stopping": True}
        return {"ok": False, "erro": f"Ação desconhecida: {action}"}

    def serve(self) -> None:
        path = socket_path()
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        self._server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._server.bind(str(path))
        os.chmod(path, 0o600)
        self._server.listen(5)
        self._server.settimeout(1.0)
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
