from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Callable

import numpy as np


class WakeWordListener:
    """Listener acústico opcional. O modelo deve ser customizado para a palavra/expressão desejada."""

    def __init__(
        self,
        model_path: str,
        threshold: float = 0.5,
        cooldown_s: float = 2.0,
        paused: Callable[[], bool] | None = None,
    ) -> None:
        self.model_path = Path(model_path).expanduser().resolve()
        self.threshold = float(threshold)
        self.cooldown_s = max(0.5, float(cooldown_s))
        self.paused = paused or (lambda: False)
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.error = ""
        self.ready = False

    def start(self, on_wake: Callable[[], None]) -> None:
        if self.thread and self.thread.is_alive():
            return
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._run, args=(on_wake,), name="alfred-wakeword", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()

    def status(self) -> dict[str, object]:
        return {
            "enabled": self.model_path.exists(),
            "model": str(self.model_path),
            "threshold": self.threshold,
            "ready": self.ready,
            "error": self.error,
        }

    def _run(self, on_wake: Callable[[], None]) -> None:
        if not self.model_path.exists():
            self.error = "Modelo wake-word não encontrado."
            return
        try:
            import sounddevice as sd
            from openwakeword.model import Model

            inference_framework = os.environ.get("ALFRED_WAKEWORD_FRAMEWORK", "tflite")
            model = Model(
                wakeword_models=[str(self.model_path)],
                inference_framework=inference_framework,
            )
            self.ready = True
            last_activation = 0.0
            blocksize = 1280  # 80 ms @ 16 kHz, recomendado pelo openWakeWord.
            with sd.RawInputStream(
                samplerate=16000,
                blocksize=blocksize,
                channels=1,
                dtype="int16",
            ) as stream:
                while not self.stop_event.is_set():
                    data, overflowed = stream.read(blocksize)
                    if overflowed:
                        continue
                    if self.paused():
                        time.sleep(0.08)
                        continue
                    frame = np.frombuffer(data, dtype=np.int16)
                    predictions = model.predict(frame)
                    score = max((float(v) for v in predictions.values()), default=0.0)
                    now = time.monotonic()
                    if score >= self.threshold and (now - last_activation) >= self.cooldown_s:
                        last_activation = now
                        threading.Thread(target=on_wake, name="alfred-wake-action", daemon=True).start()
        except Exception as exc:
            self.ready = False
            self.error = str(exc)
