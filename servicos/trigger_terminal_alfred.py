"""Trigger residente de voz para abrir o Terminal Neural do ALFRED.

Afrase e reconhecida localmente sobre o audio capturado pelo listener residente,
sem abrir o Voice Link. O segmentador usa WebRTC VAD (ou energia como fallback)
e o reconhecimento usa faster-whisper em modo offline.
"""
from __future__ import annotations

import os
import re
import threading
import unicodedata
from collections import deque
from difflib import SequenceMatcher
from typing import Any

MODELO_PADRAO = "tiny"
PROMPT_PADRAO = "Abrir terminal. Abrir o terminal do Alfred. Abrir servidor. Abrir o servidor do Alfred."
HOTWORDS_PADRAO = "abrir terminal, terminal do Alfred, abrir servidor, servidor do Alfred"
# Segunda passada sem as frases completas do trigger para evitar que o prompt
# "ensine" o modelo a ouvir um comando de abertura em fala comum.
PROMPT_VERIFICACAO = "Abrir. Abrir. Terminal. Servidor."
HOTWORDS_VERIFICACAO = "terminal, servidor"

_FRASES_TRIGGER = (
    "abrir terminal",
    "abre terminal",
    "abre o terminal",
    "abrir o terminal",
    "abrir terminal do alfred",
    "abrir o terminal do alfred",
    "abre o terminal do alfred",
    "abrir terminal neural",
    "abrir o terminal neural",
    "abre o terminal neural",
    "abrir terminal do alfred neural",
    "terminal do alfred",
    "terminal neural",
    "abrir terminal alfred",
)

_FRASES_TRIGGER_SERVIDOR = (
    "abrir servidor",
    "abre servidor",
    "abre o servidor",
    "abrir o servidor",
    "abrir servidor do alfred",
    "abrir o servidor do alfred",
    "abre o servidor do alfred",
    "abrir servidor alfred",
    "abrir o servidor alfred",
    "abrir manager do servidor",
    "abrir o manager do servidor",
    "abrir gerenciador do servidor",
    "abrir o gerenciador do servidor",
    "servidor do alfred",
    "servidor alfred",
    "manager do servidor",
)

_PREFIXOS_IGNORADOS = (
    "ola ", "oi ", "ei ", "alo ", "alfred ", "por favor ", "pode ", "poderia ",
)
_SUFIXOS_IGNORADOS = (" por favor", " agora", " pra mim", " para mim")

_MODEL_LOCK = threading.Lock()
_MODEL_CACHE: dict[str, Any] = {}


def normalizar_frase(texto: str) -> str:
    base = unicodedata.normalize("NFKD", texto or "")
    base = "".join(ch for ch in base if not unicodedata.combining(ch)).lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", base)).strip()


def _limpar_trigger(norm: str) -> str:
    alvo = norm
    mudou = True
    while mudou and alvo:
        mudou = False
        for prefixo in _PREFIXOS_IGNORADOS:
            if alvo.startswith(prefixo):
                alvo = alvo[len(prefixo):].strip()
                mudou = True
    for sufixo in _SUFIXOS_IGNORADOS:
        if alvo.endswith(sufixo):
            alvo = alvo[: -len(sufixo)].strip()
    return alvo


def _tem_alvo(alvo: str, nome: str) -> bool:
    for token in alvo.split():
        if SequenceMatcher(None, token, nome).ratio() >= 0.82:
            return True
    return False


def _tem_alvo_terminal(alvo: str) -> bool:
    return _tem_alvo(alvo, "terminal")


def _tem_alvo_servidor(alvo: str) -> bool:
    return _tem_alvo(alvo, "servidor")


def _score_trigger(texto: str, frases: tuple[str, ...], alvo_nome: str) -> float:
    norm = normalizar_frase(texto)
    if not norm:
        return 0.0
    alvo = _limpar_trigger(norm)
    if not alvo:
        return 0.0
    if len(alvo.split()) > 7:
        return 0.0
    if not _tem_alvo(alvo, alvo_nome):
        return 0.0
    melhor = 0.0
    for frase in frases:
        canon = normalizar_frase(frase)
        if alvo == canon:
            return 1.0
        melhor = max(melhor, SequenceMatcher(None, alvo, canon).ratio())
    return round(melhor, 4)


def score_trigger_terminal(texto: str) -> float:
    """Retorna a semelhanca (0..1) entre o texto e as frases de trigger."""
    return _score_trigger(texto, _FRASES_TRIGGER, "terminal")


def score_trigger_servidor(texto: str) -> float:
    """Retorna a semelhanca (0..1) entre o texto e as frases de abertura do servidor."""
    return _score_trigger(texto, _FRASES_TRIGGER_SERVIDOR, "servidor")


def _limite_score_trigger() -> float:
    try:
        return float(os.environ.get("ALFRED_TERMINAL_TRIGGER_THRESHOLD", "0.88"))
    except (TypeError, ValueError):
        return 0.88


def _limite_score_servidor() -> float:
    try:
        return float(os.environ.get("ALFRED_SERVER_TRIGGER_THRESHOLD", "0.88"))
    except (TypeError, ValueError):
        return 0.88


def eh_trigger_terminal(texto: str) -> bool:
    return score_trigger_terminal(texto) >= _limite_score_trigger()


def eh_trigger_servidor(texto: str) -> bool:
    return score_trigger_servidor(texto) >= _limite_score_servidor()


def _obter_modelo(model_name: str, compute_type: str = "int8"):
    chave = f"{model_name}:{compute_type}"
    with _MODEL_LOCK:
        modelo = _MODEL_CACHE.get(chave)
        if modelo is not None:
            return modelo
        from faster_whisper import WhisperModel

        local_only = os.environ.get("ALFRED_TERMINAL_TRIGGER_LOCAL_ONLY", "1") != "0"
        try:
            modelo = WhisperModel(
                model_name,
                device="cpu",
                compute_type=compute_type,
                local_files_only=local_only,
            )
        except TypeError:
            modelo = WhisperModel(model_name, device="cpu", compute_type=compute_type)
        _MODEL_CACHE[chave] = modelo
        return modelo


def _transcrever_detalhes(
    pcm16: bytes,
    sample_rate: int = 16000,
    model_name: str | None = None,
    prompt: str | None = None,
    hotwords: str | None = None,
) -> dict[str, Any]:
    if not pcm16:
        return {"texto": "", "duracao_s": 0.0, "no_speech_prob": 1.0, "avg_logprob": -10.0, "temperature": 0.0}
    import numpy as np

    taxa = int(sample_rate or 16000)
    audio = np.frombuffer(pcm16, dtype=np.int16).astype(np.float32) / 32768.0
    if audio.size < max(1, int(taxa * 0.18)):
        return {"texto": "", "duracao_s": audio.size / float(taxa), "no_speech_prob": 1.0, "avg_logprob": -10.0, "temperature": 0.0}
    if taxa != 16000:
        destino = max(1, int(round(audio.size * 16000 / taxa)))
        audio = np.interp(
            np.linspace(0, audio.size - 1, destino, dtype=np.float32),
            np.arange(audio.size, dtype=np.float32),
            audio,
        ).astype(np.float32)
    duracao_s = audio.size / 16000.0
    modelo_nome = (model_name or os.environ.get("ALFRED_TERMINAL_TRIGGER_MODEL", MODELO_PADRAO)).strip() or MODELO_PADRAO
    compute = os.environ.get("ALFRED_TERMINAL_TRIGGER_COMPUTE", "int8").strip() or "int8"
    idioma = os.environ.get("ALFRED_STT_LANGUAGE", "pt")
    if prompt is None:
        prompt = os.environ.get("ALFRED_TERMINAL_TRIGGER_PROMPT", PROMPT_PADRAO)
    if hotwords is None:
        hotwords = os.environ.get("ALFRED_TERMINAL_TRIGGER_HOTWORDS", HOTWORDS_PADRAO) or None
    try:
        beam = max(1, min(5, int(os.environ.get("ALFRED_TERMINAL_TRIGGER_BEAM", "3"))))
    except (TypeError, ValueError):
        beam = 3
    modelo = _obter_modelo(modelo_nome, compute)
    segmentos_brutos, _info = modelo.transcribe(
        audio,
        language=idioma,
        beam_size=beam,
        best_of=beam,
        temperature=0.0,
        compression_ratio_threshold=2.4,
        log_prob_threshold=-1.0,
        no_speech_threshold=0.65,
        vad_filter=False,
        condition_on_previous_text=False,
        initial_prompt=prompt or None,
        hotwords=hotwords,
        without_timestamps=True,
    )
    segmentos = list(segmentos_brutos)
    texto = " ".join(str(getattr(s, "text", "") or "").strip() for s in segmentos).strip()

    def _num(seg, nome: str, padrao: float) -> float:
        try:
            valor = getattr(seg, nome)
            return float(valor)
        except (AttributeError, TypeError, ValueError):
            return padrao

    no_speech = max((_num(s, "no_speech_prob", 0.0) for s in segmentos), default=0.0)
    avg_logprob = min((_num(s, "avg_logprob", 0.0) for s in segmentos), default=0.0)
    temperatura = max((_num(s, "temperature", 0.0) for s in segmentos), default=0.0)
    return {
        "texto": texto,
        "duracao_s": round(duracao_s, 3),
        "no_speech_prob": round(no_speech, 4),
        "avg_logprob": round(avg_logprob, 4),
        "temperature": round(temperatura, 4),
    }


def transcrever_trigger_terminal(
    pcm16: bytes,
    sample_rate: int = 16000,
    model_name: str | None = None,
) -> str:
    """Transcreve um trecho curto de fala (PCM16 mono) em modo offline."""
    return str(_transcrever_detalhes(pcm16, sample_rate=sample_rate, model_name=model_name)["texto"])


def _avaliar_detalhes(detalhes: dict[str, Any], score: float, limiar: float) -> dict[str, Any]:
    texto = str(detalhes["texto"])
    try:
        min_duracao = float(os.environ.get("ALFRED_TERMINAL_TRIGGER_MIN_DURATION_S", "0.45"))
    except (TypeError, ValueError):
        min_duracao = 0.45
    try:
        max_no_speech = float(os.environ.get("ALFRED_TERMINAL_TRIGGER_MAX_NO_SPEECH", "0.60"))
    except (TypeError, ValueError):
        max_no_speech = 0.60
    try:
        min_logprob = float(os.environ.get("ALFRED_TERMINAL_TRIGGER_MIN_LOGPROB", "-0.75"))
    except (TypeError, ValueError):
        min_logprob = -0.75
    motivo = "ok"
    if not texto:
        motivo = "sem_texto"
    elif float(detalhes["duracao_s"]) < min_duracao:
        motivo = "fala_curta"
    elif float(detalhes["no_speech_prob"]) > max_no_speech:
        motivo = "sem_fala_confiavel"
    elif float(detalhes["avg_logprob"]) < min_logprob:
        motivo = "baixa_confianca"
    elif float(detalhes["temperature"]) > 0.01:
        motivo = "fallback_decodificacao"
    elif score < limiar:
        motivo = "score_baixo"
    return {
        "aceito": motivo == "ok",
        "motivo": motivo,
        "texto": texto,
        "score": score,
        **{k: v for k, v in detalhes.items() if k != "texto"},
    }


def _limite_score_verificacao() -> float:
    try:
        return float(os.environ.get("ALFRED_TERMINAL_TRIGGER_VERIFY_MIN_SCORE", "0.70"))
    except (TypeError, ValueError):
        return 0.70


def _confirmar_com_segunda_passada(
    pcm16: bytes,
    sample_rate: int,
    model_name: str | None,
    candidato: str,
    permitir_reclassificacao: bool = False,
) -> tuple[bool, str, dict[str, Any]]:
    """Confere o candidato com um prompt neutro, sem as frases completas do trigger."""
    if os.environ.get("ALFRED_TERMINAL_TRIGGER_VERIFY", "1") == "0":
        return True, candidato, {}
    prompt = os.environ.get("ALFRED_TERMINAL_TRIGGER_VERIFY_PROMPT", PROMPT_VERIFICACAO)
    hotwords = os.environ.get("ALFRED_TERMINAL_TRIGGER_VERIFY_HOTWORDS", HOTWORDS_VERIFICACAO) or None
    try:
        detalhes = _transcrever_detalhes(
            pcm16,
            sample_rate=sample_rate,
            model_name=model_name,
            prompt=prompt,
            hotwords=hotwords,
        )
    except Exception as exc:
        return False, candidato, {
            "verificacao_texto": "",
            "verificacao_score": 0.0,
            "verificacao_erro": str(exc),
        }
    texto = str(detalhes.get("texto") or "")
    score_t = score_trigger_terminal(texto)
    score_s = score_trigger_servidor(texto)
    alvo = "terminal" if candidato == "terminal" else "servidor"
    score = score_t if alvo == "terminal" else score_s
    info: dict[str, Any] = {"verificacao_texto": texto, "verificacao_score": round(score, 4)}
    limite = _limite_score_verificacao()
    if score >= limite:
        return True, alvo, info
    if permitir_reclassificacao:
        alternativo = "servidor" if alvo == "terminal" else "terminal"
        score_alt = score_s if alvo == "terminal" else score_t
        if score_alt >= limite:
            info["verificacao_score"] = round(score_alt, 4)
            return True, alternativo, info
    return False, alvo, info


def avaliar_trigger_terminal(
    pcm16: bytes,
    sample_rate: int = 16000,
    model_name: str | None = None,
) -> dict[str, Any]:
    """Valida transcrição + confiança acústica antes de abrir o Terminal."""
    detalhes = _transcrever_detalhes(pcm16, sample_rate=sample_rate, model_name=model_name)
    avaliacao = _avaliar_detalhes(detalhes, score_trigger_terminal(str(detalhes["texto"])), _limite_score_trigger())
    if avaliacao["aceito"]:
        confirmado, _alvo, info = _confirmar_com_segunda_passada(pcm16, sample_rate, model_name, "terminal")
        avaliacao.update(info)
        if not confirmado:
            avaliacao["aceito"] = False
            avaliacao["motivo"] = "verificacao_falhou"
    return avaliacao


def avaliar_trigger_servidor(
    pcm16: bytes,
    sample_rate: int = 16000,
    model_name: str | None = None,
) -> dict[str, Any]:
    """Valida transcrição + confiança acústica antes de abrir o Manager do Servidor."""
    detalhes = _transcrever_detalhes(pcm16, sample_rate=sample_rate, model_name=model_name)
    avaliacao = _avaliar_detalhes(detalhes, score_trigger_servidor(str(detalhes["texto"])), _limite_score_servidor())
    if avaliacao["aceito"]:
        confirmado, _alvo, info = _confirmar_com_segunda_passada(pcm16, sample_rate, model_name, "servidor")
        avaliacao.update(info)
        if not confirmado:
            avaliacao["aceito"] = False
            avaliacao["motivo"] = "verificacao_falhou"
    return avaliacao


def avaliar_trigger_comando(
    pcm16: bytes,
    sample_rate: int = 16000,
    model_name: str | None = None,
) -> dict[str, Any]:
    """Transcreve uma vez e decide entre os triggers 'Abrir Terminal' e 'Abrir Servidor'."""
    detalhes = _transcrever_detalhes(pcm16, sample_rate=sample_rate, model_name=model_name)
    texto = str(detalhes["texto"])
    score_t = score_trigger_terminal(texto)
    score_s = score_trigger_servidor(texto)
    limiar_t = _limite_score_trigger()
    limiar_s = _limite_score_servidor()
    if score_t >= limiar_t and score_t >= score_s:
        candidato, score, limiar = "terminal", score_t, limiar_t
    elif score_s >= limiar_s:
        candidato, score, limiar = "servidor", score_s, limiar_s
    elif score_s > score_t:
        candidato, score, limiar = "servidor", score_s, limiar_s
    else:
        candidato, score, limiar = "terminal", score_t, limiar_t
    avaliacao = _avaliar_detalhes(detalhes, score, limiar)
    comando_candidato = candidato
    if avaliacao["aceito"]:
        confirmado, candidato_final, info = _confirmar_com_segunda_passada(
            pcm16, sample_rate, model_name, candidato, permitir_reclassificacao=True
        )
        avaliacao.update(info)
        if confirmado:
            candidato = candidato_final
        else:
            avaliacao["aceito"] = False
            avaliacao["motivo"] = "verificacao_falhou"
    avaliacao["comando"] = candidato if avaliacao["aceito"] else ""
    avaliacao["comando_candidato"] = candidato
    avaliacao["comando_candidato_inicial"] = comando_candidato
    avaliacao["score_terminal"] = score_t
    avaliacao["score_servidor"] = score_s
    return avaliacao


class SegmentadorFalaTrigger:
    """Segmenta fala curta a partir do stream PCM16 do listener residente."""

    def __init__(
        self,
        sample_rate: int = 16000,
        frame_ms: int = 20,
        aggressiveness: int = 2,
        rms_min: float | None = None,
        end_silence_ms: int | None = None,
        min_speech_ms: int | None = None,
        max_utterance_ms: int | None = None,
        pre_roll_ms: int = 160,
        onset_frames: int = 2,
    ) -> None:
        self.sample_rate = int(sample_rate or 16000)
        self.frame_ms = int(frame_ms)
        self.frame_bytes = self.sample_rate * 2 * self.frame_ms // 1000
        try:
            self.rms_min = float(rms_min if rms_min is not None else os.environ.get("ALFRED_TERMINAL_TRIGGER_RMS_MIN", "80"))
        except (TypeError, ValueError):
            self.rms_min = 80.0
        try:
            self.end_silence_ms = int(end_silence_ms if end_silence_ms is not None else os.environ.get("ALFRED_TERMINAL_TRIGGER_END_SILENCE_MS", "360"))
        except (TypeError, ValueError):
            self.end_silence_ms = 360
        try:
            self.min_speech_ms = int(min_speech_ms if min_speech_ms is not None else os.environ.get("ALFRED_TERMINAL_TRIGGER_MIN_SPEECH_MS", "220"))
        except (TypeError, ValueError):
            self.min_speech_ms = 220
        try:
            self.max_utterance_ms = int(max_utterance_ms if max_utterance_ms is not None else os.environ.get("ALFRED_TERMINAL_TRIGGER_MAX_UTTERANCE_MS", "3200"))
        except (TypeError, ValueError):
            self.max_utterance_ms = 3200
        self.onset_frames = max(1, int(onset_frames))
        self._pre_roll: deque[bytes] = deque(maxlen=max(1, int(pre_roll_ms) // self.frame_ms))
        self._resto = b""
        self._vad = None
        try:
            import webrtcvad
            self._vad = webrtcvad.Vad(max(0, min(3, int(aggressiveness))))
        except Exception:
            self._vad = None
        self._reset()

    def _reset(self) -> None:
        self._falando = False
        self._frames: list[bytes] = []
        self._consecutivos = 0
        self._silencio_ms = 0
        self._fala_ms = 0

    def _quadro_ativo(self, frame: bytes) -> bool:
        import numpy as np

        amostras = np.frombuffer(frame, dtype=np.int16).astype(np.float32)
        if amostras.size == 0:
            return False
        rms = float(np.sqrt(np.mean(np.square(amostras))))
        if rms < self.rms_min:
            return False
        if self._vad is not None:
            try:
                return bool(self._vad.is_speech(frame, self.sample_rate))
            except Exception:
                return True
        return True

    def alimentar(self, pcm16: bytes) -> list[bytes]:
        """Consome PCM16 e devolve zero ou mais enunciados completos (bytes)."""
        if not pcm16:
            return []
        saida: list[bytes] = []
        dados = self._resto + bytes(pcm16)
        tamanho = self.frame_bytes
        pos = 0
        while pos + tamanho <= len(dados):
            frame = dados[pos:pos + tamanho]
            pos += tamanho
            ativo = self._quadro_ativo(frame)
            if not self._falando:
                if ativo:
                    self._consecutivos += 1
                    self._pre_roll.append(frame)
                    if self._consecutivos >= self.onset_frames:
                        self._falando = True
                        self._frames = list(self._pre_roll)
                        self._fala_ms = self._consecutivos * self.frame_ms
                        self._silencio_ms = 0
                else:
                    self._consecutivos = 0
                    self._pre_roll.append(frame)
                continue

            self._frames.append(frame)
            if ativo:
                self._fala_ms += self.frame_ms
                self._silencio_ms = 0
            else:
                self._silencio_ms += self.frame_ms
            duracao_total = len(self._frames) * self.frame_ms
            if duracao_total >= self.max_utterance_ms:
                self._pre_roll.clear()
                self._reset()
                continue
            if self._silencio_ms >= self.end_silence_ms:
                if self.min_speech_ms <= self._fala_ms <= self.max_utterance_ms:
                    saida.append(b"".join(self._frames))
                self._pre_roll.clear()
                self._reset()
        self._resto = dados[pos:]
        if len(self._resto) > self.frame_bytes * 4:
            self._resto = self._resto[-self.frame_bytes:]
        return saida


__all__ = [
    "MODELO_PADRAO",
    "PROMPT_PADRAO",
    "HOTWORDS_PADRAO",
    "PROMPT_VERIFICACAO",
    "HOTWORDS_VERIFICACAO",
    "SegmentadorFalaTrigger",
    "avaliar_trigger_comando",
    "avaliar_trigger_servidor",
    "avaliar_trigger_terminal",
    "eh_trigger_servidor",
    "eh_trigger_terminal",
    "normalizar_frase",
    "score_trigger_servidor",
    "score_trigger_terminal",
    "transcrever_trigger_terminal",
]
