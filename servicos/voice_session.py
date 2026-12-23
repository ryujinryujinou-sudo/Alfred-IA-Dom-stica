"""Sessão de voz conversacional do NETRUNNER OS.

v12.8: captura por turno com detecção explícita de início/fim da fala,
janela máxima configurável, e barge-in durante TTS.
"""
from __future__ import annotations

import io
import os
import threading
import time
import wave
from collections import deque
from typing import Callable

import numpy as np


class VoiceSession:
    def __init__(self, engine, stop_event: threading.Event, sample_rate: int = 16000):
        self.engine = engine
        self.stop_event = stop_event
        self.sample_rate = sample_rate
        self._interrupt_event = threading.Event()
        self._monitor_thread: threading.Thread | None = None
        self._playing = False

    @staticmethod
    def _pcm_to_wav(pcm: bytes, sample_rate: int) -> bytes:
        out = io.BytesIO()
        with wave.open(out, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(sample_rate)
            wav.writeframes(pcm)
        return out.getvalue()

    def record_turn(self, **kwargs) -> bytes:
        return self.engine.gravar_ate_silencio(sample_rate=self.sample_rate, **kwargs)

    def wait_for_wake_or_speech(self, wake_controller=None, require_wake: bool = False,
                                max_segundos: float = 15.0, inicio_silencio_ms: int = 700) -> bytes:
        """Aguarda uma fala real e fecha o turno após silêncio sustentado.

        ``max_segundos`` é o limite TOTAL do turno; não é um atraso após a pessoa
        terminar de falar. O fim normal ocorre em ~0,7–1,0 s de silêncio e o
        limite de 15 s evita que ruídos mantenham o canal preso indefinidamente.
        """
        if not (require_wake and wake_controller and wake_controller.acoustic.enabled):
            return self.record_turn(
                max_segundos=max_segundos,
                inicio_silencio_ms=inicio_silencio_ms,
                sample_rate=self.sample_rate,
            )

        import sounddevice as sd
        import webrtcvad

        if not wake_controller.acoustic.load():
            return self.record_turn(
                max_segundos=max_segundos,
                inicio_silencio_ms=inicio_silencio_ms,
                sample_rate=self.sample_rate,
            )

        vad = webrtcvad.Vad(int(os.environ.get("ALFRED_VAD_AGRESSIVIDADE", "2")))
        frame_ms = 20
        frame_samples = self.sample_rate * frame_ms // 1000
        wake_frame_ms = 80
        wake_frame_samples = self.sample_rate * wake_frame_ms // 1000
        pre_roll = deque(maxlen=12)
        frames: list[bytes] = []
        falando = False
        silencio = 0
        fala_ms = 0
        consecutive_speech = 0
        wake_buffer = bytearray()
        inicio = time.monotonic()
        with sd.RawInputStream(samplerate=self.sample_rate, blocksize=frame_samples, channels=1, dtype="int16") as stream:
            while time.monotonic() - inicio < max_segundos and not self.stop_event.is_set():
                frame, _ = stream.read(frame_samples)
                raw = bytes(frame)
                pre_roll.append(raw)
                wake_buffer.extend(raw)
                if len(wake_buffer) >= wake_frame_samples * 2:
                    janela = bytes(wake_buffer[-wake_frame_samples * 2:])
                    hit, _score = wake_controller.acoustic.predict(janela)
                    if hit:
                        frames.extend(pre_roll)
                        falando = True
                        silencio = 0
                if not falando:
                    continue
                speech = vad.is_speech(raw, self.sample_rate)
                if speech:
                    consecutive_speech += 1
                    fala_ms += frame_ms
                    silencio = 0
                    if consecutive_speech >= 2:
                        frames.append(raw)
                else:
                    consecutive_speech = 0
                    frames.append(raw)
                    silencio += frame_ms
                    if silencio >= inicio_silencio_ms and fala_ms >= 180:
                        break
        if fala_ms < 180:
            return b""
        return self._pcm_to_wav(b"".join(frames), self.sample_rate)

    def _monitor_barge_in(self, min_speech_ms: int, rms_threshold: float, frame_ms: int,
                          ativo: threading.Event | None = None) -> None:
        try:
            import sounddevice as sd
            import webrtcvad
            vad = webrtcvad.Vad(int(os.environ.get("ALFRED_VAD_AGRESSIVIDADE", "2")))
            frame_samples = self.sample_rate * frame_ms // 1000
            needed = max(1, int(min_speech_ms / frame_ms))
            count = 0
            with sd.RawInputStream(samplerate=self.sample_rate, blocksize=frame_samples, channels=1, dtype="int16") as stream:
                while (ativo.is_set() if ativo is not None else self._playing) and not self.stop_event.is_set() and not self._interrupt_event.is_set():
                    frame, _ = stream.read(frame_samples)
                    raw = bytes(frame)
                    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
                    rms = float(np.sqrt(np.mean(np.square(samples))) if samples.size else 0.0)
                    if rms >= rms_threshold and vad.is_speech(raw, self.sample_rate):
                        count += 1
                        if count >= needed:
                            self._interrupt_event.set()
                            break
                    else:
                        count = 0
        except Exception:
            return

    def play_interruptible(self, audio_wav: bytes, on_interrupt: Callable[[], None] | None = None,
                           min_speech_ms: int = 180, frame_ms: int = 20,
                           rms_threshold: float | None = None,
                           ao_progredir: Callable[[float, float], None] | None = None,
                           cancelar: Callable[[], bool] | None = None) -> bool:
        import sounddevice as sd
        if not audio_wav:
            return False
        if rms_threshold is None:
            rms_threshold = float(os.environ.get("ALFRED_BARGEIN_RMS", "900"))
        with wave.open(io.BytesIO(audio_wav), "rb") as wav:
            channels = wav.getnchannels()
            rate = wav.getframerate()
            width = wav.getsampwidth()
            frames = wav.readframes(wav.getnframes())
        if width != 2:
            raise ValueError(f"Formato WAV não suportado: {width * 8} bits.")
        samples = np.frombuffer(frames, dtype=np.int16)
        if channels > 1:
            samples = samples.reshape(-1, channels)
        self._interrupt_event.clear()
        self._playing = True
        ativo = threading.Event()
        ativo.set()
        self._monitor_thread = threading.Thread(
            target=self._monitor_barge_in,
            args=(min_speech_ms, rms_threshold, frame_ms, ativo),
            daemon=True,
        )
        self._monitor_thread.start()
        interrupted = False
        try:
            chunk_frames = max(1, int(rate * 0.04))
            total = max(1, len(samples))
            ultimo_aviso = 0.0
            with sd.OutputStream(samplerate=rate, channels=channels, dtype="int16") as stream:
                for start in range(0, len(samples), chunk_frames):
                    if self.stop_event.is_set() or self._interrupt_event.is_set():
                        break
                    if callable(cancelar) and cancelar():
                        break
                    bloco = samples[start:start + chunk_frames]
                    stream.write(bloco)
                    if callable(ao_progredir):
                        agora = time.monotonic()
                        if agora - ultimo_aviso >= 0.07 or start == 0:
                            progresso = max(0.0, min(1.0, (start + len(bloco)) / float(total)))
                            try:
                                bloco_f = bloco.reshape(-1, channels).astype(np.float32)
                                energia = float(min(1.0, max(0.0, np.sqrt(np.mean(np.square(bloco_f))) / 12000.0)))
                            except Exception:
                                energia = 0.5
                            try:
                                ao_progredir(energia, progresso)
                            except Exception:
                                pass
                            ultimo_aviso = agora
            interrupted = self._interrupt_event.is_set()
        finally:
            self._playing = False
            ativo.clear()
            if self._monitor_thread and self._monitor_thread.is_alive():
                self._monitor_thread.join(timeout=0.4)
            self._monitor_thread = None
            if interrupted and on_interrupt:
                try:
                    on_interrupt()
                except Exception:
                    pass
        return interrupted

    def speak_blocks(self, texto: str, on_interrupt: Callable[[], None] | None = None) -> bool:
        # Blocos menores reduzem o tempo até a primeira fala do ALFRED.
        max_chars = max(120, int(os.environ.get("ALFRED_TTS_MAX_CHARS", "180")))
        blocos = self.engine.dividir_texto_tts(texto, max_chars=max_chars)
        for bloco in blocos:
            if self.stop_event.is_set():
                return False
            audio = self.engine.sintetizar(bloco)
            if self.play_interruptible(audio, on_interrupt=on_interrupt):
                return True
        return False
