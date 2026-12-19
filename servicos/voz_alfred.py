"""Pipeline local de voz do ALFRED: VAD -> STT -> Ollama -> TTS.

Dependências opcionais: sounddevice, numpy, webrtcvad, av, faster-whisper e piper-tts.
O módulo degrada de forma limpa quando algum componente não está instalado.
"""
from __future__ import annotations

import base64
import io
import os
import re
import unicodedata
from difflib import SequenceMatcher
import tempfile
import time
import wave
from collections import deque
from pathlib import Path
from typing import Any

import numpy as np

PASTA_VOZ = Path(__file__).resolve().parent.parent / "dados" / "voz"
MODELO_STT = os.environ.get("ALFRED_STT_MODEL", "base")
IDIOMA_STT = os.environ.get("ALFRED_STT_LANGUAGE", "pt")
PIPER_MODEL = os.environ.get(
    "ALFRED_PIPER_MODEL",
    str(PASTA_VOZ / "pt_BR-faber-medium.onnx"),
)


_WAKE_VARIANTES = (
    "o lao ao frio",
    "ola ao frio",
    "o lao o frio",
    "ola o frio",
    "o lao o fich",
    "ola o fich",
    "alo ao frio",
    "ola alfredo",
    "alo alfredo",
    "ola alfre",
    "alo alfre",
)


def _texto_normalizado(texto: str) -> str:
    """Normaliza somente para comparação; preserva acentuação no texto final."""
    base = unicodedata.normalize("NFKD", texto or "")
    base = "".join(ch for ch in base if not unicodedata.combining(ch))
    base = base.lower()
    base = re.sub(r"[^a-z0-9]+", " ", base)
    return re.sub(r"\s+", " ", base).strip()


def normalizar_transcricao(texto: str) -> str:
    """Corrige repetições/hallucinações comuns do turno de voz.

    O objetivo é preservar comandos normais e corrigir apenas padrões muito claros:
    repetição integral do mesmo bloco e variantes conhecidas do nome "Alfred".
    """
    limpo = re.sub(r"\s+", " ", (texto or "").strip()).strip()
    if not limpo:
        return ""

    # Evita que uma alucinação curta repetida três ou mais vezes vire um comando longo.
    palavras = limpo.split()
    tokens_norm = [_texto_normalizado(p) for p in palavras]
    max_bloco = min(8, len(tokens_norm) // 3)
    for tamanho in range(1, max_bloco + 1):
        repeticoes = len(tokens_norm) // tamanho
        if repeticoes < 3 or len(tokens_norm) % tamanho:
            continue
        bloco = tokens_norm[:tamanho]
        if bloco and all(tokens_norm[i:i + tamanho] == bloco for i in range(0, len(tokens_norm), tamanho)):
            limpo = " ".join(palavras[:tamanho])
            break

    normalizado = _texto_normalizado(limpo)
    if not normalizado:
        return ""

    # Recupera a frase de chamada quando o Whisper devolve distorções fonéticas muito conhecidas.
    # O matching só olha para o começo do turno para não alterar o restante do comando.
    prefixo = " ".join(normalizado.split()[:4])
    melhor = (0.0, "")
    for variante in _WAKE_VARIANTES:
        score = SequenceMatcher(None, prefixo, variante).ratio()
        if score > melhor[0]:
            melhor = (score, variante)
    if melhor[0] >= 0.78:
        qtd = len(melhor[1].split())
        orig = limpo.split()
        # Para variantes longas, consumimos exatamente o mesmo número de palavras.
        restante = " ".join(orig[qtd:]).strip(" ,.;:!?\t")
        return "Olá, Alfred" + (f" {restante}" if restante else "")

    # Correções exatas de erros recorrentes observados no canal de voz.
    for variante in sorted(_WAKE_VARIANTES, key=len, reverse=True):
        if normalizado == variante or normalizado.startswith(variante + " "):
            qtd = len(variante.split())
            orig = limpo.split()
            restante = " ".join(orig[qtd:]).strip(" ,.;:!?\t")
            return "Olá, Alfred" + (f" {restante}" if restante else "")

    return limpo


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
            device = os.environ.get("ALFRED_STT_DEVICE", "cpu")
            compute = os.environ.get(
                "ALFRED_STT_COMPUTE",
                "int8" if device == "cpu" else "float16",
            )
            initial_prompt = os.environ.get(
                "ALFRED_STT_INITIAL_PROMPT",
                "Olá, Alfred.",
            )
            hotwords = os.environ.get(
                "ALFRED_STT_HOTWORDS",
                "Alfred, A.L.F.R.E.D.",
            )
            beam_size = max(1, int(os.environ.get("ALFRED_STT_BEAM_SIZE", "5")))
            vad_silence = max(80, int(os.environ.get("ALFRED_STT_VAD_SILENCE_MS", "160")))
            vad_padding = max(30, int(os.environ.get("ALFRED_STT_VAD_PADDING_MS", "300")))

            segments, info = model.transcribe(
                path,
                language=self.language,
                beam_size=beam_size,
                best_of=beam_size,
                temperature=0.0,
                compression_ratio_threshold=2.4,
                log_prob_threshold=-1.0,
                no_speech_threshold=0.55,
                vad_filter=True,
                vad_parameters={
                    "min_silence_duration_ms": vad_silence,
                    "speech_pad_ms": vad_padding,
                },
                condition_on_previous_text=False,
                initial_prompt=initial_prompt,
                hotwords=hotwords,
            )
            texto_bruto = " ".join(s.text.strip() for s in segments if s.text.strip()).strip()
            texto = normalizar_transcricao(texto_bruto)
            return {
                "ok": True,
                "texto": texto,
                "texto_bruto": texto_bruto,
                "idioma": getattr(info, "language", self.language),
                "modelo": self.model_name,
                "dispositivo": device,
                "compute": compute,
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
        # Piper 1.9.x espera um wave.Wave_write; BytesIO puro não possui
        # setframerate()/setsampwidth()/setnchannels().
        with wave.open(out, "wb") as wav:  # type: ignore[arg-type]
            tts.synthesize_wav(frase, wav)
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
