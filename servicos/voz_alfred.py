"""Pipeline local de voz do ALFRED: VAD -> STT -> Ollama -> TTS.

v13.0: Voice Link resiliente, diagnóstico detalhado, normalização pt-BR,
saída Piper compatível com wave.Wave_write, síntese por blocos e estado operacional.
"""
from __future__ import annotations

import base64
import importlib.util
import inspect
import io
import os
import re
import tempfile
import threading
import time
import unicodedata
import wave
from collections import deque
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Callable

import numpy as np

PASTA_VOZ = Path(__file__).resolve().parent.parent / "dados" / "voz"
MODELO_STT = os.environ.get("ALFRED_STT_MODEL", "base")
IDIOMA_STT = os.environ.get("ALFRED_STT_LANGUAGE", "pt")
MODELO_PIPER_CADU = PASTA_VOZ / "pt_BR-cadu-medium.onnx"
MODELO_PIPER_FABER = PASTA_VOZ / "pt_BR-faber-medium.onnx"


def resolver_modelo_piper(ambiente: dict[str, str] | None = None) -> str:
    """Escolhe a voz Piper: override explícito, depois cadu (grave) e faber (fallback)."""
    env = os.environ if ambiente is None else ambiente
    override = str(env.get("ALFRED_PIPER_MODEL", "") or "").strip()
    if override:
        override_path = Path(override).expanduser()
        legado_faber = override_path.name == MODELO_PIPER_FABER.name
        if not (legado_faber and MODELO_PIPER_CADU.exists()):
            return override
    if MODELO_PIPER_CADU.exists():
        return str(MODELO_PIPER_CADU)
    return str(MODELO_PIPER_FABER)


PIPER_MODEL = resolver_modelo_piper()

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
        "model": os.environ.get("ALFRED_STT_MODEL", MODELO_STT),
        "language": os.environ.get("ALFRED_STT_LANGUAGE", IDIOMA_STT),
        "beam_size": max(1, int(os.environ.get("ALFRED_STT_BEAM_SIZE", "1"))),
        "vad_silence_ms": max(80, int(os.environ.get("ALFRED_STT_VAD_SILENCE_MS", "160"))),
        "vad_padding_ms": max(30, int(os.environ.get("ALFRED_STT_VAD_PADDING_MS", "300"))),
        "initial_prompt": os.environ.get("ALFRED_STT_INITIAL_PROMPT", "Olá, Alfred."),
        "hotwords": os.environ.get("ALFRED_STT_HOTWORDS", "Alfred, A.L.F.R.E.D."),
        "vad_agressividade": max(0, min(3, int(os.environ.get("ALFRED_VAD_AGRESSIVIDADE", "2")))),
        "vad_rms_min": float(os.environ.get("ALFRED_VAD_RMS_MIN", "90")),
        "vad_ruido_fator": float(os.environ.get("ALFRED_VAD_RUIDO_FATOR", "1.8")),
    }


def _float_env(nome: str, padrao: float, minimo: float, maximo: float) -> float:
    try:
        valor = float(os.environ.get(nome, str(padrao)))
    except (TypeError, ValueError):
        valor = float(padrao)
    return round(max(minimo, min(maximo, valor)), 4)


def _tts_perfil_config() -> dict[str, Any]:
    """Perfil de timbre grave, calmo e articulado inspirado em narração cinematográfica."""
    return {
        "length_scale": _float_env("ALFRED_TTS_LENGTH_SCALE", 1.03, 0.80, 1.40),
        "noise_scale": _float_env("ALFRED_TTS_NOISE_SCALE", 0.42, 0.0, 1.5),
        "noise_w_scale": _float_env("ALFRED_TTS_NOISE_W", 0.28, 0.0, 1.5),
        "sentence_silence": _float_env("ALFRED_TTS_SENTENCE_SILENCE", 0.10, 0.0, 0.5),
        "pitch_factor": _float_env("ALFRED_TTS_PITCH_FACTOR", 0.95, 0.85, 1.10),
        "bass_db": _float_env("ALFRED_TTS_BASS_DB", 2.5, -6.0, 9.0),
        "presence_db": _float_env("ALFRED_TTS_PRESENCE_DB", 1.2, -6.0, 6.0),
        "volume": _float_env("ALFRED_TTS_VOLUME", 1.0, 0.2, 2.0),
    }


def config_voz() -> dict[str, Any]:
    """Configuração efetiva do pipeline de voz (perfil, VAD, barge-in, follow-up)."""
    cfg = _stt_config()
    cfg.update({
        "barge_in": os.environ.get("ALFRED_BARGE_IN", "0") == "1",
        "barge_in_rms": float(os.environ.get("ALFRED_BARGEIN_RMS", "900")),
        "barge_in_min_speech_ms": int(os.environ.get("ALFRED_BARGEIN_MIN_SPEECH_MS", "180")),
        "tts_prefetch": os.environ.get("ALFRED_TTS_PREFETCH", "1") != "0",
        "tts_max_chars": max(120, int(os.environ.get("ALFRED_TTS_MAX_CHARS", "180"))),
        "followup_window_s": max(0.0, float(os.environ.get("ALFRED_FOLLOWUP_WINDOW_S", "6.0"))),
        "prewarm": os.environ.get("ALFRED_VOICE_PREWARM", "1") != "0",
        "max_turn_s": float(os.environ.get("ALFRED_VOICE_MAX_TURN_S", os.environ.get("ALFRED_VOICE_MAX_TURNO", "12"))),
        "end_silence_ms": int(os.environ.get("ALFRED_VOICE_END_SILENCE_MS", os.environ.get("ALFRED_VOICE_SILENCIO_MS", "520"))),
        "min_speech_ms": int(os.environ.get("ALFRED_VOICE_MIN_SPEECH_MS", "160")),
        "tts_modelo": PIPER_MODEL,
        "tts_perfil": _tts_perfil_config(),
    })
    return cfg


class AlfredVoice:
    def __init__(self, model_name: str | None = None, language: str | None = None):
        self.model_name = model_name or os.environ.get("ALFRED_STT_MODEL", MODELO_STT)
        self.language = language or os.environ.get("ALFRED_STT_LANGUAGE", IDIOMA_STT)
        self._stt = None
        self._tts = None
        self._stt_lock = threading.RLock()
        self._tts_lock = threading.RLock()
        self._stt_error = ""
        self._tts_error = ""
        self._last_stt_info: dict[str, Any] = {}
        self._last_tts_info: dict[str, Any] = {}
        self._last_capture_info: dict[str, Any] = {}

    def _load_stt(self):
        with self._stt_lock:
            return self._load_stt_locked()

    def _load_stt_locked(self):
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
        with self._tts_lock:
            return self._load_tts_locked()

    def _load_tts_locked(self):
        if self._tts is None:
            try:
                try:
                    from piper_tts import PiperVoice
                except ImportError:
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

    def precarregar_stt(self) -> None:
        self._load_stt()

    def precarregar_tts(self) -> None:
        self._load_tts()

    def diagnosticar(self, carregar_modelos: bool = False, rapido: bool = False) -> dict[str, Any]:
        mods: dict[str, bool] = {}
        versoes: dict[str, str] = {}
        packages = {
            "sounddevice": ("sounddevice", "sounddevice"),
            "numpy": ("numpy", "numpy"),
            "webrtcvad": ("webrtcvad", "webrtcvad"),
            "av": ("av", "av"),
            "faster_whisper": ("faster_whisper", "faster-whisper"),
            "piper": ("piper", "piper-tts"),
            "openwakeword": ("openwakeword", "openwakeword"),
        }
        if rapido:
            from importlib import metadata as importlib_metadata

            for nome, (modulo, distrib) in packages.items():
                try:
                    encontrado = importlib.util.find_spec(modulo) is not None
                except Exception:
                    encontrado = False
                mods[nome] = encontrado
                if encontrado:
                    try:
                        versoes[nome] = str(importlib_metadata.version(distrib))
                    except Exception:
                        versoes[nome] = "desconhecida"
        else:
            for nome, (modulo, _distrib) in packages.items():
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
            if rapido:
                microfone = True
            else:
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
            "perfil_tts": _tts_perfil_config(),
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
                without_timestamps=os.environ.get("ALFRED_STT_TIMESTAMPS", "0") != "1",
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

    @staticmethod
    def _suporta_syn_config(tts: Any) -> bool:
        try:
            return "syn_config" in inspect.signature(tts.synthesize_wav).parameters
        except Exception:
            return False

    @staticmethod
    def _criar_syn_config(perfil: dict[str, Any]):
        try:
            from piper_tts.config import SynthesisConfig
        except Exception:
            try:
                from piper.config import SynthesisConfig
            except Exception:
                return None
        return SynthesisConfig(
            length_scale=perfil["length_scale"],
            noise_scale=perfil["noise_scale"],
            noise_w_scale=perfil["noise_w_scale"],
            normalize_audio=True,
            volume=perfil["volume"],
            sentence_silence=perfil["sentence_silence"],
        )

    @staticmethod
    def _aplicar_perfil_timbre(audio_wav: bytes, perfil: dict[str, Any] | None = None) -> bytes:
        """Abaixa levemente o tom e dá corpo ao grave, preservando clareza e inteligibilidade."""
        if not audio_wav:
            return audio_wav
        cfg = perfil or _tts_perfil_config()
        fator = float(cfg.get("pitch_factor", 1.0))
        bass_db = float(cfg.get("bass_db", 0.0))
        presence_db = float(cfg.get("presence_db", 0.0))
        volume = float(cfg.get("volume", 1.0))
        if (
            abs(fator - 1.0) < 1e-4
            and abs(bass_db) < 0.05
            and abs(presence_db) < 0.05
            and abs(volume - 1.0) < 0.01
        ):
            return audio_wav
        try:
            with wave.open(io.BytesIO(audio_wav), "rb") as wav:
                canais = wav.getnchannels()
                taxa = wav.getframerate()
                largura = wav.getsampwidth()
                frames = wav.readframes(wav.getnframes())
            if largura != 2 or not frames or taxa <= 0:
                return audio_wav
            samples = np.frombuffer(frames, dtype=np.int16).astype(np.float64) / 32768.0
            if canais > 1:
                samples = samples.reshape(-1, canais).mean(axis=1)
            if abs(fator - 1.0) >= 1e-4 and samples.size > 1:
                n_saida = max(1, int(round(samples.size / fator)))
                indices = np.arange(n_saida, dtype=np.float64) * fator
                samples = np.interp(indices, np.arange(samples.size, dtype=np.float64), samples)
            if abs(bass_db) >= 0.05 or abs(presence_db) >= 0.05:
                espectro = np.fft.rfft(samples)
                freq = np.fft.rfftfreq(samples.size, d=1.0 / taxa)
                ganho = np.ones_like(freq)
                if abs(bass_db) >= 0.05:
                    g_bass = 10.0 ** (bass_db / 20.0) - 1.0
                    shelf = 1.0 / (1.0 + (freq / 220.0) ** 2.0)
                    ganho += g_bass * shelf
                if abs(presence_db) >= 0.05:
                    g_pres = 10.0 ** (presence_db / 20.0) - 1.0
                    centro = np.log2(np.maximum(freq, 1.0) / 2800.0)
                    sino = np.exp(-0.5 * (centro / 0.75) ** 2)
                    ganho += g_pres * sino
                samples = np.fft.irfft(espectro * ganho, n=samples.size)
            samples *= volume
            pico = float(np.max(np.abs(samples))) if samples.size else 0.0
            if pico > 0.94:
                samples *= 0.94 / pico
            pcm = np.clip(np.round(samples * 32768.0), -32768, 32767).astype(np.int16)
            saida = io.BytesIO()
            with wave.open(saida, "wb") as wav_out:
                wav_out.setnchannels(1)
                wav_out.setsampwidth(2)
                wav_out.setframerate(taxa)
                wav_out.writeframes(pcm.tobytes())
            return saida.getvalue()
        except Exception:
            return audio_wav

    def sintetizar(self, texto: str) -> bytes:
        frase = (texto or "").strip()
        if not frase:
            return b""
        t0 = time.perf_counter()
        tts = self._load_tts()
        perfil = _tts_perfil_config()
        kwargs: dict[str, Any] = {}
        if self._suporta_syn_config(tts):
            syn_config = self._criar_syn_config(perfil)
            if syn_config is not None:
                kwargs["syn_config"] = syn_config
        out = io.BytesIO()
        # Piper 1.9.x espera um wave.Wave_write; BytesIO puro causa setframerate().
        with wave.open(out, "wb") as wav:
            tts.synthesize_wav(frase, wav, **kwargs)
        audio = self._aplicar_perfil_timbre(out.getvalue(), perfil)
        self._last_tts_info = {
            "duracao": round(time.perf_counter() - t0, 3),
            "caracteres": len(frase),
            "modelo": Path(PIPER_MODEL).name,
            "perfil_voz": perfil,
        }
        return audio

    def sintetizar_base64(self, texto: str) -> str:
        return base64.b64encode(self.sintetizar(texto)).decode("ascii")

    def sintetizar_em_blocos(self, texto: str) -> list[bytes]:
        return [self.sintetizar(parte) for parte in self.dividir_texto_tts(texto)]

    @staticmethod
    def _envelope_de_samples(samples: np.ndarray, taxa: int, janela_ms: int = 80) -> list[float]:
        if samples.size == 0 or taxa <= 0:
            return []
        if samples.ndim > 1:
            samples = samples.mean(axis=1)
        mono = samples.astype(np.float32)
        if np.issubdtype(samples.dtype, np.integer):
            mono = mono / 32768.0
        janela = max(1, int(taxa * janela_ms / 1000))
        rms = []
        for i in range(0, mono.size, janela):
            bloco = mono[i:i + janela]
            rms.append(float(np.sqrt(np.mean(np.square(bloco)))) if bloco.size else 0.0)
        pico = max(rms) if rms else 0.0
        if pico <= 1e-5:
            return [0.0 for _ in rms]
        # Normaliza pelo percentil 95 para não achatar a fala quando há um pico isolado.
        ordenados = sorted(rms)
        ref = float(ordenados[min(len(ordenados) - 1, int(len(ordenados) * 0.95))]) or pico
        ref = max(ref, pico * 0.65)
        return [max(0.0, min(1.0, v / ref)) for v in rms]

    @staticmethod
    def analisar_envelope_wav(audio_wav: bytes, janela_ms: int = 80) -> tuple[float, list[float]]:
        """Retorna (duração_s, envelope RMS normalizado 0..1) de um WAV PCM16."""
        if not audio_wav:
            return 0.0, []
        try:
            with wave.open(io.BytesIO(audio_wav), "rb") as wav:
                canais = wav.getnchannels()
                taxa = wav.getframerate()
                largura = wav.getsampwidth()
                nframes = wav.getnframes()
                frames = wav.readframes(nframes)
            if taxa <= 0 or not frames:
                return 0.0, []
            duracao = nframes / float(taxa)
            if largura != 2:
                return round(duracao, 3), []
            samples = np.frombuffer(frames, dtype=np.int16)
            if canais > 1:
                samples = samples.reshape(-1, canais)
            envelope = AlfredVoice._envelope_de_samples(samples, taxa, janela_ms)
            return round(duracao, 3), envelope
        except Exception:
            return 0.0, []

    def reproduzir_audio(
        self,
        audio_wav: bytes,
        bloquear: bool = True,
        ao_progredir=None,
        cancelar=None,
    ) -> None:
        if not audio_wav:
            return
        import sounddevice as sd
        with wave.open(io.BytesIO(audio_wav), "rb") as wav:
            canais = wav.getnchannels()
            taxa = wav.getframerate()
            largura = wav.getsampwidth()
            nframes = wav.getnframes()
            frames = wav.readframes(nframes)
        if largura != 2:
            raise ValueError(f"Formato WAV não suportado para reprodução: {largura * 8} bits.")
        samples = np.frombuffer(frames, dtype=np.int16)
        if canais > 1:
            samples = samples.reshape(-1, canais)
        sd.play(samples, samplerate=taxa)
        if not bloquear:
            return
        if ao_progredir is None and cancelar is None:
            sd.wait()
            return
        duracao = (nframes / float(taxa)) if taxa > 0 else 0.0
        envelope = self._envelope_de_samples(samples, taxa) if duracao > 0 else []
        inicio = time.monotonic()
        proximo_aviso = 0.0
        intervalo = 0.07
        while duracao > 0:
            if callable(cancelar) and cancelar():
                try:
                    sd.stop()
                except Exception:
                    pass
                break
            transcorrido = time.monotonic() - inicio
            progresso = max(0.0, min(1.0, transcorrido / duracao))
            if callable(ao_progredir) and transcorrido >= proximo_aviso:
                idx = min(len(envelope) - 1, int(progresso * len(envelope))) if envelope else -1
                energia = envelope[idx] if idx >= 0 else 0.5
                try:
                    ao_progredir(energia, progresso)
                except Exception:
                    pass
                proximo_aviso = transcorrido + intervalo
            if transcorrido >= duracao + 0.06:
                break
            time.sleep(0.02)
        try:
            sd.wait()
        except Exception:
            pass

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
        parar: Callable[[], bool] | None = None,
    ) -> bytes:
        """Captura um turno de fala com VAD robusto e limite absoluto de turno.

        O limiar de energia é adaptativo (percentil baixo do ruído ambiente) para
        não ficar "surdo" em microfones fracos nem travar com ruído de fundo.
        O turno termina assim que há silêncio sustentado; max_segundos é o teto.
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
        rms_minimo = float(os.environ.get("ALFRED_VAD_RMS_MIN", "90"))
        ganho_ruido = float(os.environ.get("ALFRED_VAD_RUIDO_FATOR", "1.8"))

        if callable(parar) and parar():
            return b""

        import queue

        audio_q: queue.Queue[bytes] = queue.Queue(maxsize=256)

        def _ao_chegar(indata, _frames, _time_info, _status):
            try:
                audio_q.put_nowait(bytes(indata))
            except queue.Full:
                try:
                    audio_q.get_nowait()
                except queue.Empty:
                    pass
                try:
                    audio_q.put_nowait(bytes(indata))
                except queue.Full:
                    pass

        prazo = inicio + max(1.0, float(max_segundos))
        with sd.RawInputStream(
            samplerate=sample_rate,
            blocksize=frame_samples,
            channels=1,
            dtype="int16",
            callback=_ao_chegar,
        ):
            while True:
                if callable(parar) and parar():
                    break
                restante = prazo - time.monotonic()
                if restante <= 0:
                    break
                try:
                    raw = audio_q.get(timeout=min(0.2, restante))
                except queue.Empty:
                    continue
                pre_roll.append(raw)

                samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
                rms = float(np.sqrt(np.mean(np.square(samples))) if samples.size else 0.0)
                if len(rms_samples) < calibracao_frames and not falando:
                    rms_samples.append(rms)
                    continue

                if env_rms > 0:
                    rms_threshold = env_rms
                    baseline = env_rms / max(1.0, ganho_ruido)
                else:
                    ordenados = sorted(rms_samples)
                    baseline = float(ordenados[len(ordenados) // 4]) if ordenados else 0.0
                    rms_threshold = max(rms_minimo, baseline * ganho_ruido)

                vad_speech = vad.is_speech(raw, sample_rate)
                # Fallback de energia: captura fala suave mesmo quando o VAD rejeita.
                energia_forte = rms >= max(rms_threshold * 2.0, baseline * 3.5 + 150.0)
                speech = bool((vad_speech and rms >= rms_threshold) or energia_forte)

                if speech:
                    fala_consecutiva += 1
                    silencio_ms = 0
                    if not falando and fala_consecutiva >= max(1, onset_frames):
                        falando = True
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


def status_voz(rapido: bool = False) -> dict[str, Any]:
    return AlfredVoice().diagnosticar(carregar_modelos=False, rapido=rapido)
