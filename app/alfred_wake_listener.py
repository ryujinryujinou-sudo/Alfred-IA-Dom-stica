from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path
from typing import Callable

import numpy as np

_LOG = logging.getLogger("alfred.wakeword")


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

    def start(self, on_wake: Callable[[], None]) -> None:
        if not self.enabled:
            self.error = "Wake-word desativado por ALFRED_WAKEWORD_ENABLED=0."
            self._emit("DISABLED")
            return
        if self.thread and self.thread.is_alive():
            return
        self.stop_event.clear()
        self.thread = threading.Thread(
            target=self._run_loop,
            args=(on_wake,),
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

    def _run_loop(self, on_wake: Callable[[], None]) -> None:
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

        blocksize = max(320, self.blocksize)
        device = self._resolve_input_device()
        while not self.stop_event.is_set():
            try:
                if self.paused():
                    self.microphone_open = False
                    self._emit("PAUSED")
                    self.stop_event.wait(0.25)
                    continue

                self._emit("OPENING_MICROPHONE")
                triggered = False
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
                    self._emit("LISTENING")
                    last_activation = self.last_detection_at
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
                        if score >= self.threshold and (now - last_activation) >= self.cooldown_s:
                            self.last_detection_at = now
                            last_activation = now
                            triggered = True
                            self._emit("TRIGGERED")
                            break

                self.microphone_open = False
                if triggered and not self.stop_event.is_set():
                    self._emit("HANDOFF")
                    if self._wake_pending.acquire(blocking=False):
                        try:
                            _LOG.info("Wake-word detectada (score=%.4f); stream fechado; iniciando Voice Core.", self.last_score)
                            on_wake()
                        except Exception as exc:
                            self.error = f"Falha ao iniciar Voice Core após wake-word: {exc}"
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
        self.ready = False
        self._emit("STOPPED")
