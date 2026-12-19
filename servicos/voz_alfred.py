"""Pipeline local de voz do ALFRED: VAD -> STT -> Ollama -> TTS.

Dependências opcionais: sounddevice, numpy, webrtcvad, av, faster-whisper e piper-tts.
O módulo degrada de forma limpa quando algum componente não está instalado.
"""
from __future__ import annotations

import base64
import io
import os
import tempfile
import time
import wave
from collections import deque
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
    versoes = {}
    for nome, modulo in {
        "sounddevice": "sounddevice",
        "numpy": "numpy",
        "webrtcvad": "webrtcvad",
        "av": "av",
        "faster_whisper": "faster_whisper",
        "piper": "piper",
    }.items():
        try:
            mod = __import__(modulo)
            mods[nome] = True
            versoes[nome] = str(getattr(mod, "__version__", "desconhecida"))
        except Exception:
            mods[nome] = False

    av_compativel = False
    av_versao = versoes.get("av", "")
    av_erro = ""
    if mods.get("av"):
        try:
            av_compativel = int(av_versao.split(".", 1)[0]) < 19
            if not av_compativel:
                av_erro = (
                    f"PyAV {av_versao} é incompatível com faster-whisper 1.2.1; "
                    "instale av==18.1.1."
                )
        except (ValueError, AttributeError):
            av_erro = f"Versão do PyAV inválida ou desconhecida: {av_versao!r}."
    else:
        av_erro = "PyAV (módulo 'av') não está instalado."

    stt_pronto = bool(mods.get("faster_whisper") and av_compativel)
    stt_erro = av_erro
    if not mods.get("faster_whisper"):
        stt_erro = "faster-whisper não está instalado."
    elif not av_compativel and not stt_erro:
        stt_erro = "PyAV incompatível com faster-whisper 1.2.1."

    return {
        "ok": True,
        "stt": stt_pronto,
        "stt_pronto": stt_pronto,
        "stt_erro": stt_erro,
        "tts": mods.get("piper", False) and Path(PIPER_MODEL).exists(),
        "vad": mods.get("webrtcvad", False),
        "microfone": mods.get("sounddevice", False),
        "modelo_stt": MODELO_STT,
        "modelo_tts": PIPER_MODEL,
        "dependencias": mods,
        "versoes": versoes,
        "av_compativel": av_compativel,
        "av_versao": av_versao,
    }


class AlfredVoice:
    def __init__(self, model_name: str = MODELO_STT, language: str = IDIOMA_STT):
        self.model_name = model_name
        self.language = language
        self._stt = None
        self._tts = None

    def _load_stt(self):
        if self._stt is None:
            try:
                import av
                major_av = int(str(getattr(av, "__version__", "0")).split(".", 1)[0])
            except Exception as exc:
                raise RuntimeError(
                    "PyAV não está instalado ou não pôde ser carregado. "
                    "Execute scripts/instalar_voz.py ou instale av==18.1.1."
                ) from exc

            if major_av >= 19:
                av_versao = str(getattr(av, "__version__", "desconhecida"))
                raise RuntimeError(
                    f"PyAV {av_versao} é incompatível com faster-whisper 1.2.1: "
                    "essa versão chama av.open(..., metadata_errors=...). "
                    "Execute scripts/instalar_voz.py ou instale av==18.1.1 no ambiente do ALFRED."
                )

            from faster_whisper import WhisperModel
            device = os.environ.get("ALFRED_STT_DEVICE", "cpu")
            compute = os.environ.get(
                "ALFRED_STT_COMPUTE",
                "int8" if device == "cpu" else "float16",
            )
            self._stt = WhisperModel(
                self.model_name,
                device=device,
                compute_type=compute,
            )
        return self._stt

    def _load_tts(self):
        if self._tts is None:
            from piper import PiperVoice
            model_path = Path(PIPER_MODEL)
            if not model_path.exists():
                raise FileNotFoundError(
                    f"Modelo Piper não encontrado: {model_path}. Execute scripts/instalar_voz.py."
                )
            self._tts = PiperVoice.load(str(model_path))
        return self._tts

    def precarregar(self) -> None:
        """Carrega STT/TTS uma vez para reduzir a latência do primeiro turno da chamada."""
        self._load_stt()
        self._load_tts()

    def transcrever_audio(self, audio_bytes: bytes, suffix: str = ".wav") -> dict[str, Any]:
        if not audio_bytes:
            raise ValueError("Áudio vazio.")
        with tempfile.NamedTemporaryFile(
            suffix=suffix if suffix.startswith(".") else ".wav",
            delete=False,
        ) as tmp:
            tmp.write(audio_bytes)
            path = tmp.name
        t0 = time.perf_counter()
        try:
            try:
                import av
                major_av = int(str(getattr(av, "__version__", "0")).split(".", 1)[0])
            except Exception as exc:
                raise RuntimeError(
                    "PyAV não está instalado ou não pôde ser carregado. "
                    "Execute scripts/instalar_voz.py ou instale av==18.1.1."
                ) from exc

            if major_av >= 19:
                av_versao = str(getattr(av, "__version__", "desconhecida"))
                raise RuntimeError(
                    f"PyAV {av_versao} é incompatível com faster-whisper 1.2.1: "
                    "essa versão chama av.open(..., metadata_errors=...). "
                    "Execute scripts/instalar_voz.py ou instale av==18.1.1 no ambiente do ALFRED."
                )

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
        tts = self._load_tts()
        out = io.BytesIO()
        # Piper escreve PCM/WAV diretamente no stream.
        tts.synthesize_wav(frase, out)
        return out.getvalue()

    def sintetizar_base64(self, texto: str) -> str:
        return base64.b64encode(self.sintetizar(texto)).decode("ascii")

    def reproduzir_audio(self, audio_wav: bytes, bloquear: bool = True) -> None:
        """Reproduz WAV pelo dispositivo de saída usando o mesmo stack local de áudio."""
        if not audio_wav:
            return
        import sounddevice as sd
        with wave.open(io.BytesIO(audio_wav), "rb") as wav:
            canais = wav.getnchannels()
            taxa = wav.getframerate()
            largura = wav.getsampwidth()
            frames = wav.readframes(wav.getnframes())
        if largura != 2:
            raise ValueError(f"Formato WAV não suportado para reprodução: {largura * 8} bits.")
        samples = np.frombuffer(frames, dtype=np.int16)
        if canais > 1:
            samples = samples.reshape(-1, canais)
        sd.play(samples, samplerate=taxa)
        if bloquear:
            sd.wait()

    @staticmethod
    def parar_reproducao() -> None:
        try:
            import sounddevice as sd
            sd.stop()
        except Exception:
            pass

    def gravar_ate_silencio(
        self,
        max_segundos: float = 15.0,
        inicio_silencio_ms: int = 700,
        sample_rate: int = 16000,
        pre_roll_ms: int = 220,
        min_fala_ms: int = 160,
    ) -> bytes:
        """Grava um turno de fala e finaliza quando detecta silêncio.
        O WebRTC VAD usa frames de 20 ms. Um pequeno pre-roll evita cortar o
        começo das palavras quando a detecção de voz dispara algumas dezenas de
        milissegundos depois do início real da fala.
        """
        import sounddevice as sd
        import webrtcvad
        vad = webrtcvad.Vad(int(os.environ.get("ALFRED_VAD_AGRESSIVIDADE", "2")))
        frame_ms = 20
        frame_samples = sample_rate * frame_ms // 1000
        pre_roll = deque(maxlen=max(1, pre_roll_ms // frame_ms))
        frames = []
        falando = False
        silencio = 0
        fala_ms = 0
        inicio = time.monotonic()
        with sd.RawInputStream(
            samplerate=sample_rate,
            blocksize=frame_samples,
            channels=1,
            dtype="int16",
        ) as stream:
            while time.monotonic() - inicio < max_segundos:
                frame, _ = stream.read(frame_samples)
                raw = bytes(frame)
                speech = vad.is_speech(raw, sample_rate)
                if speech:
                    if not falando:
                        frames.extend(pre_roll)
                    falando = True
                    fala_ms += frame_ms
                    silencio = 0
                    frames.append(raw)
                elif falando:
                    frames.append(raw)
                    silencio += frame_ms
                    if silencio >= inicio_silencio_ms and fala_ms >= min_fala_ms:
                        break
                pre_roll.append(raw)
        if fala_ms < min_fala_ms:
            return b""
        pcm = b"".join(frames)
        out = io.BytesIO()
        with wave.open(out, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(sample_rate)
            wav.writeframes(pcm)
        return out.getvalue()
