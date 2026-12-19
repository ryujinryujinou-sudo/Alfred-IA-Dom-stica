"""Pipeline local de voz do ALFRED: VAD -> STT -> Ollama -> TTS.

Dependências opcionais: sounddevice, numpy, webrtcvad, faster-whisper e piper-tts.
O módulo degrada de forma limpa quando algum componente não está instalado.
"""
from __future__ import annotations

import base64
import io
import os
import tempfile
import time
import wave
from pathlib import Path
from typing import Any

import numpy as np

PASTA_VOZ = Path(__file__).resolve().parent.parent / "dados" / "voz"
MODELO_STT = os.environ.get("ALFRED_STT_MODEL", "tiny")
IDIOMA_STT = os.environ.get("ALFRED_STT_LANGUAGE", "pt")
PIPER_MODEL = os.environ.get(
    "ALFRED_PIPER_MODEL",
    str(PASTA_VOZ / "pt_BR-faber-medium.onnx"),
)


def status_voz() -> dict[str, Any]:
    mods = {}
    for nome, modulo in {
        "sounddevice": "sounddevice",
        "numpy": "numpy",
        "webrtcvad": "webrtcvad",
        "faster_whisper": "faster_whisper",
        "piper": "piper",
    }.items():
        try:
            __import__(modulo)
            mods[nome] = True
        except Exception:
            mods[nome] = False
    return {
        "ok": True,
        "stt": mods.get("faster_whisper", False),
        "tts": mods.get("piper", False) and Path(PIPER_MODEL).exists(),
        "vad": mods.get("webrtcvad", False),
        "microfone": mods.get("sounddevice", False),
        "modelo_stt": MODELO_STT,
        "modelo_tts": PIPER_MODEL,
        "dependencias": mods,
    }


class AlfredVoice:
    def __init__(self, model_name: str = MODELO_STT, language: str = IDIOMA_STT):
        self.model_name = model_name
        self.language = language
        self._stt = None
        self._tts = None

    def _load_stt(self):
        if self._stt is None:
            from faster_whisper import WhisperModel
            device = os.environ.get("ALFRED_STT_DEVICE", "cpu")
            compute = os.environ.get("ALFRED_STT_COMPUTE", "int8" if device == "cpu" else "float16")
            self._stt = WhisperModel(self.model_name, device=device, compute_type=compute)
        return self._stt

    def transcrever_audio(self, audio_bytes: bytes, suffix: str = ".wav") -> dict[str, Any]:
        if not audio_bytes:
            raise ValueError("Áudio vazio.")
        with tempfile.NamedTemporaryFile(suffix=suffix if suffix.startswith(".") else ".wav", delete=False) as tmp:
            tmp.write(audio_bytes)
            path = tmp.name
        t0 = time.perf_counter()
        try:
            model = self._load_stt()
            segments, info = model.transcribe(
                path,
                language=self.language,
                beam_size=1,
                best_of=1,
                temperature=0.0,
                vad_filter=True,
                condition_on_previous_text=False,
            )
            texto = " ".join(s.text.strip() for s in segments if s.text.strip()).strip()
            return {
                "ok": True,
                "texto": texto,
                "idioma": getattr(info, "language", self.language),
                "duracao": round(time.perf_counter() - t0, 3),
            }
        finally:
            try:
                os.remove(path)
            except OSError:
                pass

    def sintetizar(self, texto: str) -> bytes:
        frase = (texto or "").strip()
        if not frase:
            return b""
        if self._tts is None:
            from piper import PiperVoice
            self._tts = PiperVoice.load(PIPER_MODEL)
        out = io.BytesIO()
        # Piper escreve PCM/WAV diretamente no stream.
        self._tts.synthesize_wav(frase, out)
        return out.getvalue()

    def sintetizar_base64(self, texto: str) -> str:
        return base64.b64encode(self.sintetizar(texto)).decode("ascii")

    def gravar_ate_silencio(
        self,
        max_segundos: float = 15.0,
        inicio_silencio_ms: int = 700,
        sample_rate: int = 16000,
    ) -> bytes:
        """Grava do microfone e para após fala + silêncio.

        O WebRTC VAD usa frames de 20 ms e evita esperar um tempo fixo longo.
        """
        import sounddevice as sd
        import webrtcvad

        vad = webrtcvad.Vad(int(os.environ.get("ALFRED_VAD_AGRESSIVIDADE", "2")))
        frame_ms = 20
        frame_samples = sample_rate * frame_ms // 1000
        frames = []
        falando = False
        silencio = 0
        inicio = time.monotonic()
        with sd.RawInputStream(samplerate=sample_rate, blocksize=frame_samples, channels=1, dtype="int16") as stream:
            while time.monotonic() - inicio < max_segundos:
                frame, _ = stream.read(frame_samples)
                raw = bytes(frame)
                speech = vad.is_speech(raw, sample_rate)
                if speech:
                    falando = True
                    silencio = 0
                    frames.append(raw)
                elif falando:
                    frames.append(raw)
                    silencio += frame_ms
                    if silencio >= inicio_silencio_ms:
                        break
        pcm = b"".join(frames)
        out = io.BytesIO()
        with wave.open(out, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(sample_rate)
            wav.writeframes(pcm)
        return out.getvalue()
