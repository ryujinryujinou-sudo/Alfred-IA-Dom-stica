from __future__ import annotations

import logging
import os
import queue
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable

import numpy as np

_LOG = logging.getLogger("alfred.wakeword")


def _modulo_trigger_terminal():
    root = Path(__file__).resolve().parents[1]
    for pasta in (root, root / "nucleo", root / "servicos"):
        if str(pasta) not in sys.path:
            sys.path.insert(0, str(pasta))
    import trigger_terminal_alfred as trigger
    return trigger


class WakeWordListener:
    """Listener de wake-word residente.

    O stream do microfone é fechado ANTES de chamar on_wake(), para que o Voice
    Core possa abrir seu próprio stream sem disputar o dispositivo.
    Os modelos auxiliares do openWakeWord (melspectrogram/embedding) precisam
    ser preparados uma vez por scripts/reparar_wakeword_assets.py.
    """

    def __init__(
        self,
        model_path: str | None = None,
        threshold: float = 0.52,
        cooldown_s: float = 2.0,
        paused: Callable[[], bool] | None = None,
        on_state: Callable[[str], None] | None = None,
    ) -> None:
        root = Path(__file__).resolve().parents[1]
        default_model = root / "dados" / "voz" / "wakeword" / "alfred.tflite"
        raw_model = (model_path or os.environ.get("ALFRED_WAKEWORD_MODEL", "")).strip()
        self.model_path = Path(raw_model).expanduser().resolve() if raw_model else default_model
        self.threshold = float(os.environ.get("ALFRED_WAKEWORD_THRESHOLD", str(threshold)))
        self.framework = os.environ.get("ALFRED_WAKEWORD_FRAMEWORK", "auto").strip().lower()
        self.cooldown_s = max(0.8, float(os.environ.get("ALFRED_WAKEWORD_COOLDOWN", str(cooldown_s))))
        try:
            self.min_hits = max(1, int(os.environ.get("ALFRED_WAKEWORD_MIN_HITS", "2")))
        except (TypeError, ValueError):
            self.min_hits = 2
        try:
            self.confirm_window_s = max(0.16, float(os.environ.get("ALFRED_WAKEWORD_CONFIRM_WINDOW_S", "0.9")))
        except (TypeError, ValueError):
            self.confirm_window_s = 0.9
        try:
            self.strong_threshold = float(
                os.environ.get("ALFRED_WAKEWORD_STRONG_THRESHOLD", str(max(0.78, self.threshold + 0.18)))
            )
        except (TypeError, ValueError):
            self.strong_threshold = max(0.78, self.threshold + 0.18)
        self.adjacent_threshold = max(0.22, self.threshold * 0.70)
        self.adjacent_window_s = min(0.32, max(0.16, self.confirm_window_s * 0.35))
        self._last_wake_activation_mono = 0.0
        self.sample_rate = int(os.environ.get("ALFRED_WAKEWORD_SAMPLE_RATE", "16000"))
        self.blocksize = int(os.environ.get("ALFRED_WAKEWORD_BLOCKSIZE", "1280"))
        self.input_device = os.environ.get("ALFRED_WAKEWORD_INPUT_DEVICE", "").strip()
        self.paused = paused or (lambda: False)
        self.on_state = on_state or (lambda _state: None)
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.error = ""
        self.ready = False              # Modelo carregado e inferência inicializada.
        self.microphone_open = False    # Stream real de captura aberto.
        self.enabled = os.environ.get("ALFRED_WAKEWORD_ENABLED", "1") == "1"
        self.last_score = 0.0
        self.last_detection_at = 0.0
        self.last_frame_at = 0.0
        self.state = "DISABLED" if not self.enabled else "STOPPED"
        self._wake_pending = threading.Lock()
        self.command_trigger_enabled = os.environ.get("ALFRED_TERMINAL_TRIGGER_ENABLED", "1") == "1"
        self.terminal_trigger_model = (os.environ.get("ALFRED_TERMINAL_TRIGGER_MODEL", "tiny").strip() or "tiny")
        self.last_terminal_transcript = ""
        self.last_terminal_score = 0.0
        self.last_terminal_reason = ""
        self.terminal_trigger_hits = 0
        self.terminal_trigger_rejected = 0
        self._terminal_trigger_error = ""
        self._terminal_trigger_active = False
        self._terminal_hit_lock = threading.Lock()
        self._terminal_hit_cycle: object | None = None
        try:
            self._terminal_cooldown_s = max(0.0, float(os.environ.get("ALFRED_TERMINAL_TRIGGER_COOLDOWN", "8.0")))
        except (TypeError, ValueError):
            self._terminal_cooldown_s = 8.0
        self._last_terminal_activation_mono = 0.0
        self.server_trigger_enabled = os.environ.get("ALFRED_SERVER_TRIGGER_ENABLED", "1") == "1"
        self.last_server_transcript = ""
        self.last_server_score = 0.0
        self.last_server_reason = ""
        self.server_trigger_hits = 0
        self.server_trigger_rejected = 0
        self._server_trigger_error = ""
        self._server_trigger_active = False
        self._server_hit_lock = threading.Lock()
        self._server_hit_cycle: object | None = None
        try:
            self._server_cooldown_s = max(0.0, float(os.environ.get("ALFRED_SERVER_TRIGGER_COOLDOWN", "8.0")))
        except (TypeError, ValueError):
            self._server_cooldown_s = 8.0
        self._last_server_activation_mono = 0.0
        self.on_server_trigger: Callable[[], None] | None = None

    @staticmethod
    def _feature_model_dir() -> Path | None:
        try:
            import openwakeword
            return Path(openwakeword.__file__).resolve().parent / "resources" / "models"
        except Exception:
            return None

    def _required_feature_assets(self) -> list[Path]:
        directory = self._feature_model_dir()
        if directory is None:
            return []
        suffix = ".onnx" if self.framework == "onnx" else ".tflite"
        return [directory / f"melspectrogram{suffix}", directory / f"embedding_model{suffix}"]

    def _emit(self, state: str) -> None:
        self.state = state
        try:
            self.on_state(state)
        except Exception:
            _LOG.exception("Falha ao atualizar estado do wake-word (%s)", state)
        _LOG.info("Wake-word state=%s", state)

    def start(
        self,
        on_wake: Callable[[], None],
        on_terminal_trigger: Callable[[], None] | None = None,
        on_server_trigger: Callable[[], None] | None = None,
    ) -> None:
        if not self.enabled:
            self.error = "Wake-word desativado por ALFRED_WAKEWORD_ENABLED=0."
            self._emit("DISABLED")
            return
        if self.thread and self.thread.is_alive():
            return
        if on_server_trigger is not None:
            self.on_server_trigger = on_server_trigger
        self.stop_event.clear()
        self.thread = threading.Thread(
            target=self._run_loop,
            args=(on_wake, on_terminal_trigger, self.on_server_trigger),
            name="alfred-wakeword",
            daemon=True,
        )
        self.thread.start()
        _LOG.info("Wake-word listener solicitado; modelo=%s", self.model_path)

    def stop(self) -> None:
        self.stop_event.set()
        thread = self.thread
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        self.microphone_open = False
        self.ready = False
        self._emit("STOPPED")

    def status(self) -> dict[str, object]:
        assets = self._required_feature_assets()
        return {
            "enabled": self.enabled,
            "model": str(self.model_path),
            "model_exists": self.model_path.exists(),
            "threshold": self.threshold,
            "min_hits": self.min_hits,
            "confirm_window_s": self.confirm_window_s,
            "strong_threshold": self.strong_threshold,
            "adjacent_threshold": round(self.adjacent_threshold, 4),
            "adjacent_window_s": round(self.adjacent_window_s, 4),
            "framework": self.framework,
            "ready": self.ready,
            "microphone_open": self.microphone_open,
            "feature_assets": {p.name: p.exists() and p.stat().st_size > 1024 for p in assets},
            "state": self.state,
            "error": self.error,
            "last_score": round(self.last_score, 4),
            "last_detection_at": self.last_detection_at,
            "last_frame_at": self.last_frame_at,
            "running": bool(self.thread and self.thread.is_alive()),
            "terminal_trigger": {
                "enabled": self.command_trigger_enabled,
                "active": self._terminal_trigger_active,
                "model": self.terminal_trigger_model,
                "last_transcript": self.last_terminal_transcript,
                "last_score": round(self.last_terminal_score, 4),
                "last_reason": self.last_terminal_reason,
                "hits": self.terminal_trigger_hits,
                "rejected": self.terminal_trigger_rejected,
                "cooldown_s": self._terminal_cooldown_s,
                "error": self._terminal_trigger_error,
            },
            "server_trigger": {
                "enabled": self.command_trigger_enabled and self.server_trigger_enabled,
                "active": self._server_trigger_active,
                "model": self.terminal_trigger_model,
                "last_transcript": self.last_server_transcript,
                "last_score": round(self.last_server_score, 4),
                "last_reason": self.last_server_reason,
                "hits": self.server_trigger_hits,
                "rejected": self.server_trigger_rejected,
                "cooldown_s": self._server_cooldown_s,
                "error": self._server_trigger_error,
            },
        }

    def _load_model(self):
        if not self.model_path.exists():
            raise FileNotFoundError(
                f"Modelo wake-word não encontrado: {self.model_path}. "
                "Verifique dados/voz/wakeword/alfred.tflite."
            )
        import sounddevice as sd  # noqa: F401 - validar backend de captura antes do loop
        from openwakeword.model import Model

        framework = self.framework
        if framework == "auto":
            framework = "onnx" if self.model_path.suffix.lower() == ".onnx" else "tflite"
        if framework == "tflite":
            import ai_edge_litert.interpreter  # noqa: F401
        elif framework == "onnx":
            import onnxruntime  # noqa: F401
        else:
            raise RuntimeError(f"Framework de wake-word inválido: {framework}")

        self.framework = framework
        missing = [p for p in self._required_feature_assets() if not p.exists() or p.stat().st_size <= 1024]
        if missing:
            names = ", ".join(str(p) for p in missing)
            raise RuntimeError(
                "Modelos auxiliares do openWakeWord ausentes ou incompletos: " + names + ". "
                "Execute: .venv/bin/python scripts/reparar_wakeword_assets.py --root "
                + str(Path(__file__).resolve().parents[1])
            )

        model = Model(wakeword_models=[str(self.model_path)], inference_framework=framework)
        # Inferência de aquecimento pequena: detecta arquivos truncados/incompatíveis antes
        # de abrir o microfone e permite que o journal mostre a falha correta.
        model.predict(np.zeros(self.blocksize, dtype=np.int16))
        return sd, model

    def _resolve_input_device(self):
        if not self.input_device:
            return None
        try:
            return int(self.input_device)
        except ValueError:
            return self.input_device

    def _confirmar_wake(self, historico: deque, score: float, agora: float) -> bool:
        limite = agora - self.confirm_window_s
        while historico and historico[0][0] < limite:
            historico.popleft()
        score = float(score)
        if score >= self.strong_threshold:
            historico.append((agora, score))
            return True
        if score < self.adjacent_threshold:
            return len([s for _, s in historico if s >= self.threshold]) >= self.min_hits
        historico.append((agora, score))
        hits = sum(1 for _, s in historico if s >= self.threshold)
        if hits >= self.min_hits:
            return True
        if len(historico) >= 2:
            t_ant, s_ant = historico[-2]
            if (agora - t_ant) <= self.adjacent_window_s and max(s_ant, score) >= self.threshold:
                return True
        return False

    def _processar_utterance_terminal(self, cycle: object, audio_pcm: bytes) -> bool:
        trigger = _modulo_trigger_terminal()
        agora_mono = time.monotonic()
        if (agora_mono - self._last_terminal_activation_mono) < self._terminal_cooldown_s:
            self.last_terminal_reason = "cooldown"
            self.terminal_trigger_rejected += 1
            return False
        if hasattr(trigger, "avaliar_trigger_terminal"):
            avaliacao = trigger.avaliar_trigger_terminal(
                audio_pcm,
                sample_rate=self.sample_rate,
                model_name=self.terminal_trigger_model,
            )
            texto = str(avaliacao.get("texto") or "")
            score = float(avaliacao.get("score") or 0.0)
            aceito = bool(avaliacao.get("aceito"))
            motivo = str(avaliacao.get("motivo") or "")
        else:
            texto = trigger.transcrever_trigger_terminal(
                audio_pcm,
                sample_rate=self.sample_rate,
                model_name=self.terminal_trigger_model,
            )
            aceito = bool(trigger.eh_trigger_terminal(texto))
            score_fn = getattr(trigger, "score_trigger_terminal", None)
            score = float(score_fn(texto)) if callable(score_fn) else (1.0 if aceito else 0.0)
            motivo = "ok" if aceito else "score_baixo"
        self.last_terminal_transcript = str(texto or "")
        self.last_terminal_score = score
        self.last_terminal_reason = motivo
        self._terminal_trigger_error = ""
        if not aceito:
            self.terminal_trigger_rejected += 1
            if self.last_terminal_transcript or score >= 0.55:
                _LOG.info(
                    "Candidato a 'Abrir Terminal' rejeitado (%s): transcrição=%r score=%.3f",
                    motivo, self.last_terminal_transcript, score,
                )
            return False
        self._last_terminal_activation_mono = time.monotonic()
        with self._terminal_hit_lock:
            self._terminal_hit_cycle = cycle
        self.terminal_trigger_hits += 1
        _LOG.info(
            "Trigger residente 'Abrir Terminal' detectado: transcrição=%r score=%.3f",
            self.last_terminal_transcript, score,
        )
        return True

    def _processar_utterance_servidor(self, cycle: object, audio_pcm: bytes) -> bool:
        trigger = _modulo_trigger_terminal()
        agora_mono = time.monotonic()
        if (agora_mono - self._last_server_activation_mono) < self._server_cooldown_s:
            self.last_server_reason = "cooldown"
            self.server_trigger_rejected += 1
            return False
        if hasattr(trigger, "avaliar_trigger_servidor"):
            avaliacao = trigger.avaliar_trigger_servidor(
                audio_pcm,
                sample_rate=self.sample_rate,
                model_name=self.terminal_trigger_model,
            )
            texto = str(avaliacao.get("texto") or "")
            score = float(avaliacao.get("score") or 0.0)
            aceito = bool(avaliacao.get("aceito"))
            motivo = str(avaliacao.get("motivo") or "")
        else:
            transcrever = getattr(trigger, "transcrever_trigger_terminal", None)
            texto = str(transcrever(
                audio_pcm,
                sample_rate=self.sample_rate,
                model_name=self.terminal_trigger_model,
            ) or "") if callable(transcrever) else ""
            eh_servidor = getattr(trigger, "eh_trigger_servidor", None)
            aceito = bool(eh_servidor(texto)) if callable(eh_servidor) else False
            score_fn = getattr(trigger, "score_trigger_servidor", None)
            score = float(score_fn(texto)) if callable(score_fn) else (1.0 if aceito else 0.0)
            motivo = "ok" if aceito else "score_baixo"
        self.last_server_transcript = texto
        self.last_server_score = score
        self.last_server_reason = motivo
        self._server_trigger_error = ""
        if not aceito:
            self.server_trigger_rejected += 1
            if self.last_server_transcript or score >= 0.55:
                _LOG.info(
                    "Candidato a 'Abrir Servidor' rejeitado (%s): transcrição=%r score=%.3f",
                    motivo, self.last_server_transcript, score,
                )
            return False
        self._last_server_activation_mono = time.monotonic()
        with self._server_hit_lock:
            self._server_hit_cycle = cycle
        self.server_trigger_hits += 1
        _LOG.info(
            "Trigger residente 'Abrir Servidor' detectado: transcrição=%r score=%.3f",
            self.last_server_transcript, score,
        )
        return True

    def _processar_utterance_comando(self, cycle: object, audio_pcm: bytes) -> str:
        trigger = _modulo_trigger_terminal()
        avaliar_comando = getattr(trigger, "avaliar_trigger_comando", None)
        if not callable(avaliar_comando):
            if self._processar_utterance_terminal(cycle, audio_pcm):
                return "terminal"
            if self.server_trigger_enabled and self._processar_utterance_servidor(cycle, audio_pcm):
                return "servidor"
            return ""
        avaliacao = avaliar_comando(
            audio_pcm,
            sample_rate=self.sample_rate,
            model_name=self.terminal_trigger_model,
        )
        texto = str(avaliacao.get("texto") or "")
        score = float(avaliacao.get("score") or 0.0)
        aceito = bool(avaliacao.get("aceito"))
        motivo = str(avaliacao.get("motivo") or "")
        candidato = str(avaliacao.get("comando_candidato") or avaliacao.get("comando") or "")
        if candidato not in {"terminal", "servidor"}:
            score_t = float(avaliacao.get("score_terminal") or 0.0)
            score_s = float(avaliacao.get("score_servidor") or 0.0)
            candidato = "servidor" if score_s > score_t else "terminal"
        if candidato == "servidor":
            self.last_server_transcript = texto
            self.last_server_score = score
            self.last_server_reason = motivo
            self._server_trigger_error = ""
            if not self.server_trigger_enabled:
                self.last_server_reason = "desativado"
                self.server_trigger_rejected += 1
                return ""
            if aceito and (time.monotonic() - self._last_server_activation_mono) < self._server_cooldown_s:
                self.last_server_reason = "cooldown"
                self.server_trigger_rejected += 1
                return ""
            if not aceito:
                self.server_trigger_rejected += 1
                if texto or score >= 0.55:
                    _LOG.info(
                        "Candidato a 'Abrir Servidor' rejeitado (%s): transcrição=%r score=%.3f",
                        motivo, texto, score,
                    )
                return ""
            self._last_server_activation_mono = time.monotonic()
            with self._server_hit_lock:
                self._server_hit_cycle = cycle
            self.server_trigger_hits += 1
            _LOG.info("Trigger residente 'Abrir Servidor' detectado: transcrição=%r score=%.3f", texto, score)
            return "servidor"
        self.last_terminal_transcript = texto
        self.last_terminal_score = score
        self.last_terminal_reason = motivo
        self._terminal_trigger_error = ""
        if aceito and (time.monotonic() - self._last_terminal_activation_mono) < self._terminal_cooldown_s:
            self.last_terminal_reason = "cooldown"
            self.terminal_trigger_rejected += 1
            return ""
        if not aceito:
            self.terminal_trigger_rejected += 1
            if texto or score >= 0.55:
                _LOG.info(
                    "Candidato a 'Abrir Terminal' rejeitado (%s): transcrição=%r score=%.3f",
                    motivo, texto, score,
                )
            return ""
        self._last_terminal_activation_mono = time.monotonic()
        with self._terminal_hit_lock:
            self._terminal_hit_cycle = cycle
        self.terminal_trigger_hits += 1
        _LOG.info("Trigger residente 'Abrir Terminal' detectado: transcrição=%r score=%.3f", texto, score)
        return "terminal"

    def _worker_trigger_terminal(self, fila: queue.Queue) -> None:
        while not self.stop_event.is_set():
            try:
                item = fila.get(timeout=0.2)
            except queue.Empty:
                continue
            if item is None:
                return
            cycle, audio_pcm = item
            try:
                self._processar_utterance_comando(cycle, audio_pcm)
            except Exception as exc:
                mensagem = str(exc)
                if mensagem != self._terminal_trigger_error:
                    _LOG.warning("Falha ao transcrever trigger de voz residente: %s", mensagem)
                self._terminal_trigger_error = mensagem
                self._server_trigger_error = mensagem

    def _run_loop(
        self,
        on_wake: Callable[[], None],
        on_terminal_trigger: Callable[[], None] | None = None,
        on_server_trigger: Callable[[], None] | None = None,
    ) -> None:
        try:
            sd, model = self._load_model()
            self.ready = True
            self.error = ""
            self._emit("MODEL_READY")
        except Exception as exc:
            self.ready = False
            self.microphone_open = False
            self.error = str(exc)
            self._emit("ERROR")
            _LOG.exception("Falha ao preparar modelo de wake-word: %s", exc)
            return

        fila_trigger: queue.Queue = queue.Queue(maxsize=1)
        if on_server_trigger is None:
            on_server_trigger = self.on_server_trigger
        terminal_ativo = bool(self.command_trigger_enabled and callable(on_terminal_trigger))
        server_ativo = bool(self.command_trigger_enabled and self.server_trigger_enabled and callable(on_server_trigger))
        comando_ativo = terminal_ativo or server_ativo
        if comando_ativo:
            threading.Thread(
                target=self._worker_trigger_terminal,
                args=(fila_trigger,),
                name="alfred-terminal-trigger",
                daemon=True,
            ).start()

        blocksize = max(320, self.blocksize)
        device = self._resolve_input_device()
        while not self.stop_event.is_set():
            try:
                if self.paused():
                    self.microphone_open = False
                    self._terminal_trigger_active = False
                    self._server_trigger_active = False
                    self._emit("PAUSED")
                    self.stop_event.wait(0.25)
                    continue

                segmentador = None
                if comando_ativo:
                    try:
                        segmentador = _modulo_trigger_terminal().SegmentadorFalaTrigger(sample_rate=self.sample_rate)
                    except Exception as exc:
                        self._terminal_trigger_error = str(exc)
                        self._server_trigger_error = str(exc)
                        _LOG.warning("Segmentador dos triggers de voz indisponível: %s", exc)
                cycle = object()
                with self._terminal_hit_lock:
                    self._terminal_hit_cycle = None
                with self._server_hit_lock:
                    self._server_hit_cycle = None
                while True:
                    try:
                        fila_trigger.get_nowait()
                    except queue.Empty:
                        break

                self._emit("OPENING_MICROPHONE")
                triggered = False
                trigger_kind = ""
                historico_wake: deque = deque()
                stream_kwargs = {
                    "samplerate": self.sample_rate,
                    "blocksize": blocksize,
                    "channels": 1,
                    "dtype": "int16",
                }
                if device is not None:
                    stream_kwargs["device"] = device

                # O callback on_wake é executado somente DEPOIS deste with terminar.
                with sd.RawInputStream(**stream_kwargs) as stream:
                    self.microphone_open = True
                    self._terminal_trigger_active = segmentador is not None
                    self._server_trigger_active = segmentador is not None
                    self._emit("LISTENING")
                    last_activation = self._last_wake_activation_mono
                    while not self.stop_event.is_set() and not self.paused():
                        data, overflowed = stream.read(blocksize)
                        if overflowed:
                            _LOG.warning("Overflow na captura do wake-word; frame descartado.")
                            continue
                        frame = np.frombuffer(data, dtype=np.int16)
                        predictions = model.predict(frame)
                        score = max((float(v) for v in predictions.values()), default=0.0)
                        self.last_score = score
                        self.last_frame_at = time.time()
                        now = time.monotonic()
                        if self._confirmar_wake(historico_wake, score, now) and (now - last_activation) >= self.cooldown_s:
                            self.last_detection_at = time.time()
                            self._last_wake_activation_mono = now
                            last_activation = now
                            triggered = True
                            trigger_kind = "wake"
                            self._emit("TRIGGERED")
                            break
                        if segmentador is not None:
                            try:
                                for utterance in segmentador.alimentar(data):
                                    try:
                                        fila_trigger.put_nowait((cycle, utterance))
                                    except queue.Full:
                                        pass
                            except Exception as exc:
                                mensagem = str(exc)
                                if mensagem != self._terminal_trigger_error:
                                    _LOG.warning("Falha no segmentador dos triggers de voz: %s", mensagem)
                                self._terminal_trigger_error = mensagem
                                self._server_trigger_error = mensagem
                            with self._terminal_hit_lock:
                                hit_terminal = self._terminal_hit_cycle is cycle
                            with self._server_hit_lock:
                                hit_server = self._server_hit_cycle is cycle
                            if hit_terminal or hit_server:
                                self.last_detection_at = time.time()
                                self._last_wake_activation_mono = now
                                last_activation = now
                                triggered = True
                                trigger_kind = "servidor" if hit_server else "terminal"
                                self._emit("TRIGGERED")
                                break

                self.microphone_open = False
                self._terminal_trigger_active = False
                self._server_trigger_active = False
                if triggered and not self.stop_event.is_set():
                    self._emit("HANDOFF")
                    if self._wake_pending.acquire(blocking=False):
                        try:
                            if trigger_kind == "terminal" and callable(on_terminal_trigger):
                                _LOG.info(
                                    "Trigger de voz 'Abrir Terminal' confirmado (score=%.4f); stream fechado; abrindo Terminal Neural.",
                                    self.last_score,
                                )
                                on_terminal_trigger()
                            elif trigger_kind == "servidor" and callable(on_server_trigger):
                                _LOG.info(
                                    "Trigger de voz 'Abrir Servidor' confirmado (score=%.4f); stream fechado; abrindo Manager do Servidor.",
                                    self.last_score,
                                )
                                on_server_trigger()
                            else:
                                _LOG.info(
                                    "Wake-word confirmada (score=%.4f, min_hits=%d, janela=%.2fs); stream fechado; iniciando Voice Core.",
                                    self.last_score, self.min_hits, self.confirm_window_s,
                                )
                                on_wake()
                        except Exception as exc:
                            alvo = (
                                "terminal do ALFRED" if trigger_kind == "terminal"
                                else "servidor do ALFRED" if trigger_kind == "servidor"
                                else "Voice Core após wake-word"
                            )
                            self.error = f"Falha ao iniciar {alvo}: {exc}"
                            _LOG.exception(self.error)
                        finally:
                            self._wake_pending.release()
                    if not self.stop_event.is_set():
                        self._emit("COOLDOWN")
                        self.stop_event.wait(min(0.5, self.cooldown_s))
                elif not self.stop_event.is_set():
                    self._emit("PAUSED" if self.paused() else "COOLDOWN")
                    self.stop_event.wait(0.15 if self.paused() else 0.25)

            except Exception as exc:
                self.microphone_open = False
                self._terminal_trigger_active = False
                self._server_trigger_active = False
                self.ready = False
                self.error = f"Falha na captura do microfone/wake-word: {exc}"
                self._emit("ERROR")
                _LOG.exception(self.error)
                self.stop_event.wait(1.0)
                if self.stop_event.is_set():
                    break
                # Tenta recuperar o stream sem reiniciar todo o daemon.
                try:
                    sd, model = self._load_model()
                    self.ready = True
                    self.error = ""
                    self._emit("MODEL_READY")
                except Exception as reload_exc:
                    self.ready = False
                    self.error = f"Falha ao recuperar wake-word: {reload_exc}"
                    _LOG.exception(self.error)

        self.microphone_open = False
        self._terminal_trigger_active = False
        self._server_trigger_active = False
        self.ready = False
        self._emit("STOPPED")
