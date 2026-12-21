"""Pipeline local de voz do ALFRED: VAD -> STT -> Ollama -> TTS.

v6: Voice Link resiliente, diagnóstico detalhado, normalização pt-BR,
saída Piper compatível com wave.Wave_write, síntese por blocos e estado operacional.
"""
from __future__ import annotations

import base64
import io
import os
import re
import tempfile
import time
import unicodedata
import wave
from collections import deque
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import numpy as np

PASTA_VOZ = Path(__file__).resolve().parent.parent / "dados" / "voz"
MODELO_STT = os.environ.get("ALFRED_STT_MODEL", "base")
IDIOMA_STT = os.environ.get("ALFRED_STT_LANGUAGE", "pt")
PIPER_MODEL = os.environ.get("ALFRED_PIPER_MODEL", str(PASTA_VOZ / "pt_BR-faber-medium.onnx"))

_WAKE_VARIANTES = (
    "o lao ao frio", "ola ao frio", "o lao o frio", "ola o frio",
    "o lao o fich", "ola o fich", "alo ao frio", "ola alfredo",
    "alo alfredo", "ola alfre", "alo alfre", "ola alfred",
    "alo alfred", "a l f r e d", "a l f r e d o",
)


def _texto_normalizado(texto: str) -> str:
    base = unicodedata.normalize("NFKD", texto or "")
    base = "".join(ch for ch in base if not unicodedata.combining(ch))
    base = base.lower()
    base = re.sub(r"[^a-z0-9]+", " ", base)
    return re.sub(r"\s+", " ", base).strip()


def _comprimento_sem_pontuacao(texto: str) -> int:
    return len(_texto_normalizado(texto).split())


def normalizar_transcricao(texto: str) -> str:
    """Normaliza somente padrões inequívocos do canal de voz.

    Não tenta corrigir arbitrariamente comandos desconhecidos. As correções são
    limitadas a repetições integrais e às variantes observadas do wake phrase.
    """
    limpo = re.sub(r"\s+", " ", (texto or "").strip()).strip()
    if not limpo:
        return ""

    palavras = limpo.split()
    tokens_norm = [_texto_normalizado(p) for p in palavras]
    max_bloco = min(8, len(tokens_norm) // 3)
    for tamanho in range(1, max_bloco + 1):
        repeticoes = len(tokens_norm) // tamanho
        if repeticoes < 3 or len(tokens_norm) % tamanho:
            continue
        bloco = tokens_norm[:tamanho]
        bloco_texto = " ".join(bloco).strip()
        parece_wake = any(
            SequenceMatcher(None, bloco_texto, variante).ratio() >= 0.78
            for variante in _WAKE_VARIANTES
        )
        if parece_wake and bloco and all(
            tokens_norm[i:i + tamanho] == bloco
            for i in range(0, len(tokens_norm), tamanho)
        ):
            limpo = " ".join(palavras[:tamanho])
            break

    normalizado = _texto_normalizado(limpo)
    if not normalizado:
        return ""

    prefixo = " ".join(normalizado.split()[:4])
    melhor = (0.0, "")
    for variante in _WAKE_VARIANTES:
        score = SequenceMatcher(None, prefixo, variante).ratio()
        if score > melhor[0]:
            melhor = (score, variante)
    if melhor[0] >= 0.78:
        qtd = len(melhor[1].split())
        orig = limpo.split()
        restante = " ".join(orig[qtd:]).strip(" ,.;:!?\t")
        return "Olá, Alfred" + (f" {restante}" if restante else "")

    for variante in sorted(_WAKE_VARIANTES, key=len, reverse=True):
        if normalizado == variante or normalizado.startswith(variante + " "):
            qtd = len(variante.split())
            orig = limpo.split()
            restante = " ".join(orig[qtd:]).strip(" ,.;:!?\t")
            return "Olá, Alfred" + (f" {restante}" if restante else "")
    return limpo


def _parse_major(version: str) -> int:
    return int(str(version).split(".", 1)[0])


def _stt_config() -> dict[str, Any]:
    device = os.environ.get("ALFRED_STT_DEVICE", "cpu")
    compute = os.environ.get("ALFRED_STT_COMPUTE", "int8" if device == "cpu" else "float16")
    return {
        "device": device,
        "compute": compute,
        "model": MODELO_STT,
        "language": IDIOMA_STT,
        "beam_size": max(1, int(os.environ.get("ALFRED_STT_BEAM_SIZE", "3"))),
        "vad_silence_ms": max(80, int(os.environ.get("ALFRED_STT_VAD_SILENCE_MS", "160"))),
        "vad_padding_ms": max(30, int(os.environ.get("ALFRED_STT_VAD_PADDING_MS", "300"))),
        "initial_prompt": os.environ.get("ALFRED_STT_INITIAL_PROMPT", "Olá, Alfred."),
        "hotwords": os.environ.get("ALFRED_STT_HOTWORDS", "Alfred, A.L.F.R.E.D."),
    }


class AlfredVoice:
    def __init__(self, model_name: str = MODELO_STT, language: str = IDIOMA_STT):
        self.model_name = model_name
        self.language = language
        self._stt = None
        self._tts = None
        self._stt_error = ""
        self._tts_error = ""
        self._last_stt_info: dict[str, Any] = {}
        self._last_tts_info: dict[str, Any] = {}
        self._last_capture_info: dict[str, Any] = {}

    def _load_stt(self):
        if self._stt is None:
            try:
                import av
                major_av = _parse_major(getattr(av, "__version__", "0"))
            except Exception as exc:
                self._stt_error = "PyAV não está instalado ou não pôde ser carregado. Instale av==18.1.1."
                raise RuntimeError(self._stt_error) from exc
            if major_av >= 19:
                av_versao = str(getattr(av, "__version__", "desconhecida"))
                self._stt_error = (
                    f"PyAV {av_versao} é incompatível com faster-whisper 1.2.1; "
                    "instale av==18.1.1."
                )
                raise RuntimeError(self._stt_error)
            try:
                from faster_whisper import WhisperModel
                cfg = _stt_config()
                self._stt = WhisperModel(self.model_name, device=cfg["device"], compute_type=cfg["compute"])
                self._stt_error = ""
            except Exception as exc:
                self._stt_error = f"Falha ao carregar faster-whisper ({self.model_name}): {exc}"
                raise RuntimeError(self._stt_error) from exc
        return self._stt

    def _load_tts(self):
        if self._tts is None:
            try:
                from piper import PiperVoice
                model_path = Path(PIPER_MODEL)
                if not model_path.exists():
                    raise FileNotFoundError(
                        f"Modelo Piper não encontrado: {model_path}. Execute scripts/instalar_voz.py."
                    )
                self._tts = PiperVoice.load(str(model_path))
                self._tts_error = ""
            except Exception as exc:
                self._tts_error = str(exc)
                raise
        return self._tts

    def precarregar(self) -> None:
        self._load_stt()
        self._load_tts()

    def diagnosticar(self, carregar_modelos: bool = False) -> dict[str, Any]:
        mods: dict[str, bool] = {}
        versoes: dict[str, str] = {}
        for nome, modulo in {
            "sounddevice": "sounddevice",
            "numpy": "numpy",
            "webrtcvad": "webrtcvad",
            "av": "av",
            "faster_whisper": "faster_whisper",
            "piper": "piper",
            "openwakeword": "openwakeword",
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
                av_compativel = _parse_major(av_versao) < 19
                if not av_compativel:
                    av_erro = f"PyAV {av_versao} incompatível; use av==18.1.1."
            except Exception:
                av_erro = f"Versão PyAV inválida: {av_versao!r}."
        else:
            av_erro = "PyAV (módulo 'av') não está instalado."

        stt_pronto = bool(mods.get("faster_whisper") and av_compativel)
        stt_erro = av_erro
        if not mods.get("faster_whisper"):
            stt_erro = "faster-whisper não está instalado."
        elif carregar_modelos and stt_pronto:
            try:
                self._load_stt()
                stt_pronto = True
            except Exception as exc:
                stt_pronto = False
                stt_erro = str(exc)

        tts_pronto = bool(mods.get("piper") and Path(PIPER_MODEL).exists())
        tts_erro = ""
        if carregar_modelos and tts_pronto:
            try:
                self._load_tts()
            except Exception as exc:
                tts_pronto = False
                tts_erro = str(exc)
        elif not Path(PIPER_MODEL).exists():
            tts_erro = f"Modelo Piper não encontrado: {PIPER_MODEL}"

        microfone = False
        microfone_erro = ""
        if mods.get("sounddevice"):
            try:
                import sounddevice as sd
                devices = sd.query_devices()
                microfone = any(float(d.get("max_input_channels", 0)) > 0 for d in devices)
                if not microfone:
                    microfone_erro = "Nenhum dispositivo de entrada disponível."
            except Exception as exc:
                microfone_erro = str(exc)
                microfone = False
        else:
            microfone_erro = "sounddevice não está instalado."

        return {
            "ok": True,
            "stt": stt_pronto,
            "stt_pronto": stt_pronto,
            "stt_erro": stt_erro,
            "tts": tts_pronto,
            "tts_erro": tts_erro,
            "vad": mods.get("webrtcvad", False),
            "microfone": microfone,
            "microfone_erro": microfone_erro,
            "modelo_stt": self.model_name,
            "modelo_tts": PIPER_MODEL,
            "config_stt": _stt_config(),
            "captura": self._last_capture_info,
            "dependencias": mods,
            "versoes": versoes,
            "av_compativel": av_compativel,
            "av_versao": av_versao,
            "wake_required": os.environ.get("ALFRED_VOICE_WAKE_REQUIRED", "0") == "1",
        }

    def transcrever_audio(self, audio_bytes: bytes, suffix: str = ".wav") -> dict[str, Any]:
        if not audio_bytes:
            raise ValueError("Áudio vazio.")
        with tempfile.NamedTemporaryFile(
            suffix=suffix if suffix.startswith(".") else ".wav", delete=False
        ) as tmp:
            tmp.write(audio_bytes)
            path = tmp.name
        t0 = time.perf_counter()
        try:
            try:
                import av
                major_av = _parse_major(getattr(av, "__version__", "0"))
            except Exception as exc:
                raise RuntimeError("PyAV não está instalado ou não pôde ser carregado. Instale av==18.1.1.") from exc
            if major_av >= 19:
                av_versao = str(getattr(av, "__version__", "desconhecida"))
                raise RuntimeError(f"PyAV {av_versao} incompatível com faster-whisper 1.2.1; use av==18.1.1.")

            model = self._load_stt()
            cfg = _stt_config()
            segments, info = model.transcribe(
                path,
                language=self.language,
                beam_size=cfg["beam_size"],
                best_of=cfg["beam_size"],
                temperature=0.0,
                compression_ratio_threshold=2.4,
                log_prob_threshold=-1.0,
                no_speech_threshold=0.55,
                vad_filter=True,
                vad_parameters={
                    "min_silence_duration_ms": cfg["vad_silence_ms"],
                    "speech_pad_ms": cfg["vad_padding_ms"],
                },
                condition_on_previous_text=False,
                initial_prompt=cfg["initial_prompt"],
                hotwords=cfg["hotwords"],
            )
            texto_bruto = " ".join(s.text.strip() for s in segments if s.text.strip()).strip()
            texto = normalizar_transcricao(texto_bruto)
            self._last_stt_info = {
                "duracao": round(time.perf_counter() - t0, 3),
                "idioma": getattr(info, "language", self.language),
                "texto_bruto": texto_bruto,
                "texto": texto,
                "modelo": self.model_name,
            }
            return {
                "ok": True,
                **self._last_stt_info,
                "dispositivo": cfg["device"],
                "compute": cfg["compute"],
            }
        finally:
            try:
                os.remove(path)
            except OSError:
                pass

    @staticmethod
    def dividir_texto_tts(texto: str, max_chars: int = 260) -> list[str]:
        partes = [p.strip() for p in re.split(r"(?<=[.!?;:])\s+", (texto or "").strip()) if p.strip()]
        saida: list[str] = []
        for parte in partes:
            if len(parte) <= max_chars:
                saida.append(parte)
                continue
            palavras = parte.split()
            atual = ""
            for palavra in palavras:
                candidato = f"{atual} {palavra}".strip()
                if atual and len(candidato) > max_chars:
                    saida.append(atual)
                    atual = palavra
                else:
                    atual = candidato
            if atual:
                saida.append(atual)
        return saida or ([texto.strip()] if texto.strip() else [])

    def sintetizar(self, texto: str) -> bytes:
        frase = (texto or "").strip()
        if not frase:
            return b""
        t0 = time.perf_counter()
        tts = self._load_tts()
        out = io.BytesIO()
        # Piper 1.9.x espera um wave.Wave_write; BytesIO puro causa setframerate().
        with wave.open(out, "wb") as wav:
            tts.synthesize_wav(frase, wav)
        self._last_tts_info = {"duracao": round(time.perf_counter() - t0, 3), "caracteres": len(frase)}
        return out.getvalue()

    def sintetizar_base64(self, texto: str) -> str:
        return base64.b64encode(self.sintetizar(texto)).decode("ascii")

    def sintetizar_em_blocos(self, texto: str) -> list[bytes]:
        return [self.sintetizar(parte) for parte in self.dividir_texto_tts(texto)]

    def reproduzir_audio(self, audio_wav: bytes, bloquear: bool = True) -> None:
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
        inicio_silencio_ms: int = 650,
        sample_rate: int = 16000,
        pre_roll_ms: int = 240,
        min_fala_ms: int = 180,
        calibracao_ms: int = 240,
        onset_frames: int = 2,
    ) -> bytes:
        """Detecta começo/fim da fala com janela curta e limite absoluto de turno.

        O padrão não fica 15 s aguardando depois do usuário terminar. O turno
        termina assim que há silêncio sustentado; 15 s é apenas o teto de segurança.
        """
        import sounddevice as sd
        import webrtcvad

        agressividade = int(os.environ.get("ALFRED_VAD_AGRESSIVIDADE", "2"))
        vad = webrtcvad.Vad(max(0, min(3, agressividade)))
        frame_ms = 20
        frame_samples = sample_rate * frame_ms // 1000
        pre_roll = deque(maxlen=max(1, pre_roll_ms // frame_ms))
        frames: list[bytes] = []
        falando = False
        silencio_ms = 0
        fala_ms = 0
        fala_consecutiva = 0
        inicio = time.monotonic()
        calibracao_frames = max(1, calibracao_ms // frame_ms)
        rms_samples: list[float] = []

        env_rms = float(os.environ.get("ALFRED_VAD_RMS_THRESHOLD", "0"))
        ganho_ruido = float(os.environ.get("ALFRED_VAD_RUIDO_FATOR", "2.2"))

        with sd.RawInputStream(
            samplerate=sample_rate,
            blocksize=frame_samples,
            channels=1,
            dtype="int16",
        ) as stream:
            while time.monotonic() - inicio < max(1.0, float(max_segundos)):
                frame, _ = stream.read(frame_samples)
                raw = bytes(frame)
                pre_roll.append(raw)

                samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
                rms = float(np.sqrt(np.mean(np.square(samples))) if samples.size else 0.0)
                if len(rms_samples) < calibracao_frames and not falando:
                    rms_samples.append(rms)
                    continue

                if env_rms > 0:
                    rms_threshold = env_rms
                else:
                    baseline = float(np.median(rms_samples)) if rms_samples else 0.0
                    rms_threshold = max(250.0, baseline * ganho_ruido)

                vad_speech = vad.is_speech(raw, sample_rate)
                speech = bool(vad_speech and rms >= rms_threshold)

                if speech:
                    fala_consecutiva += 1
                    silencio_ms = 0
                    if not falando and fala_consecutiva >= max(1, onset_frames):
                        falando = True
                        # O pre-roll já contém o frame que confirmou o início da fala.
                        # Não o adicionamos novamente para evitar duplicação do começo.
                        frames.extend(pre_roll)
                        fala_ms += frame_ms * fala_consecutiva
                    elif falando:
                        fala_ms += frame_ms
                        frames.append(raw)
                elif falando:
                    fala_consecutiva = 0
                    frames.append(raw)
                    silencio_ms += frame_ms
                    if silencio_ms >= max(320, int(inicio_silencio_ms)) and fala_ms >= min_fala_ms:
                        break
                else:
                    fala_consecutiva = 0

        duracao_captura = time.monotonic() - inicio
        self._last_capture_info = {
            "duracao_s": round(duracao_captura, 3),
            "fala_ms": fala_ms,
            "silencio_fim_ms": int(inicio_silencio_ms),
            "max_turn_s": float(max_segundos),
            "amostras_ruido": len(rms_samples),
        }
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


def status_voz() -> dict[str, Any]:
    return AlfredVoice().diagnosticar(carregar_modelos=False)
