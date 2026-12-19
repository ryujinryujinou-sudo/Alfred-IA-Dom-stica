"""Wake-word do ALFRED: semantic fallback + detector acústico opcional.

O detector acústico usa openWakeWord quando instalado e quando o usuário aponta
ALFRED_WAKEWORD_MODEL para um modelo compatível. Sem isso, a camada semântica
continua funcionando sobre a transcrição do faster-whisper.
"""
from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import numpy as np

DEFAULT_WAKE_PHRASES = (
    "alfred",
    "olá alfred",
    "ola alfred",
    "a l f r e d",
    "a.l.f.r.e.d",
)


def _normal(texto: str) -> str:
    base = unicodedata.normalize("NFKD", texto or "")
    base = "".join(ch for ch in base if not unicodedata.combining(ch)).lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9.]+", " ", base)).strip()


@dataclass(frozen=True)
class WakeMatch:
    detected: bool
    score: float
    wake: str
    command: str
    raw: str
    source: str = "semantic"


class AcousticWakeWord:
    """Integra openWakeWord sem torná-lo dependência obrigatória."""

    def __init__(self, model_path: str | None = None, threshold: float | None = None):
        self.model_path = str(model_path or os.environ.get("ALFRED_WAKEWORD_MODEL", "")).strip()
        self.threshold = float(threshold if threshold is not None else os.environ.get("ALFRED_WAKEWORD_THRESHOLD", "0.55"))
        self._model = None
        self._keyword = Path(self.model_path).stem if self.model_path else ""
        self._error = ""
        self._loaded = False

    @property
    def enabled(self) -> bool:
        return bool(self.model_path)

    def load(self) -> bool:
        if self._loaded:
            return self._model is not None
        self._loaded = True
        if not self.enabled:
            self._error = "Nenhum modelo acústico configurado."
            return False
        try:
            from openwakeword.model import Model
            self._model = Model(wakeword_models=[self.model_path])
            self._error = ""
            return True
        except Exception as exc:
            self._model = None
            self._error = f"Falha ao carregar openWakeWord: {exc}"
            return False

    def predict(self, pcm16: bytes) -> tuple[bool, float]:
        if not self.load():
            return False, 0.0
        if not pcm16:
            return False, 0.0
        audio = np.frombuffer(pcm16, dtype=np.int16)
        if audio.size == 0:
            return False, 0.0
        try:
            prediction = self._model.predict(audio)
            if not prediction:
                return False, 0.0
            # Modelos customizados normalmente usam seu próprio nome como chave.
            key, score = max(prediction.items(), key=lambda item: float(item[1]))
            value = float(score)
            return value >= self.threshold, value
        except Exception as exc:
            self._error = f"Falha na inferência do wake-word: {exc}"
            return False, 0.0

    def status(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "loaded": self._model is not None,
            "model": self.model_path or None,
            "threshold": self.threshold,
            "error": self._error,
        }


class WakeWordController:
    def __init__(
        self,
        phrases: tuple[str, ...] = DEFAULT_WAKE_PHRASES,
        threshold: float = 0.80,
        acoustic: AcousticWakeWord | None = None,
    ):
        self.phrases = phrases
        self.threshold = threshold
        self.acoustic = acoustic or AcousticWakeWord()

    def detect(self, texto: str) -> WakeMatch:
        bruto = (texto or "").strip()
        normal = _normal(bruto)
        if not normal:
            return WakeMatch(False, 0.0, "", "", bruto)
        for frase in sorted(self.phrases, key=len, reverse=True):
            alvo = _normal(frase)
            if normal == alvo or normal.startswith(alvo + " "):
                command = normal[len(alvo):].strip(" ,.;:!?-")
                return WakeMatch(True, 1.0, frase, command, bruto)
        prefix = " ".join(normal.split()[:4])
        best = max(((SequenceMatcher(None, prefix, _normal(f)).ratio(), f) for f in self.phrases), default=(0.0, ""))
        if best[0] >= self.threshold:
            tokens = len(_normal(best[1]).split())
            command = " ".join(normal.split()[tokens:]).strip(" ,.;:!?-")
            return WakeMatch(True, best[0], best[1], command, bruto)
        return WakeMatch(False, best[0], best[1], bruto, bruto)

    def detect_audio_frame(self, pcm16: bytes) -> dict[str, Any]:
        detected, score = self.acoustic.predict(pcm16)
        return {
            "detected": detected,
            "score": score,
            "source": "acoustic",
            "model": self.acoustic.model_path or None,
        }

    def aceitar(self, texto: str, exigir_wake: bool = False) -> WakeMatch:
        resultado = self.detect(texto)
        if not exigir_wake:
            return WakeMatch(True, max(resultado.score, 1.0), resultado.wake, resultado.command or texto.strip(), texto.strip(), resultado.source)
        return resultado

    def status(self) -> dict[str, Any]:
        return {
            "semantic": {"enabled": True, "phrases": list(self.phrases), "threshold": self.threshold},
            "acoustic": self.acoustic.status(),
        }
