from __future__ import annotations

import io
import sys
import threading
import time
import types
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for pasta in (ROOT, ROOT / "nucleo", ROOT / "servicos"):
    if str(pasta) not in sys.path:
        sys.path.insert(0, str(pasta))


def _wav_zeros(segundos: float = 0.2, rate: int = 16000) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.zeros(int(segundos * rate), dtype=np.int16).tobytes())
    return out.getvalue()


class _OverlayFake:
    def __init__(self):
        self.eventos = []

    def iniciar_fala(self, total):
        self.eventos.append(("iniciar", total))

    def atualizar_fala(self, **kwargs):
        self.eventos.append(("atualizar", kwargs))

    def encerrar_fala(self):
        self.eventos.append(("encerrar",))


class _AppMetricas:
    def __init__(self):
        self.metricas = []

    def _registrar_metrica_voz(self, nome, duracao=None, sucesso=True, **detalhes):
        self.metricas.append((nome, duracao, sucesso, detalhes))


def test_barge_in_desligado_por_padrao_nao_interrompe_fala(monkeypatch):
    import alfred
    import voice_session

    monkeypatch.delenv("ALFRED_BARGE_IN", raising=False)
    monkeypatch.setenv("ALFRED_TTS_PREFETCH", "0")

    class EngineFake:
        def __init__(self):
            self.tocadas = 0
            self.parou = False

        def dividir_texto_tts(self, texto):
            return ["Frase um.", "Frase dois.", "Frase três."]

        def sintetizar(self, frase):
            return _wav_zeros(0.1)

        def analisar_envelope_wav(self, audio):
            return 0.1, [0.4, 0.6]

        def parar_reproducao(self):
            self.parou = True

        def reproduzir_audio(self, audio, bloquear=True, ao_progredir=None, cancelar=None):
            self.tocadas += 1
            if ao_progredir:
                ao_progredir(0.5, 0.5)

    monkeypatch.setattr(
        voice_session.VoiceSession,
        "play_interruptible",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("barge-in deveria estar desligado por padrão")),
    )

    engine = EngineFake()
    app = _AppMetricas()
    overlay = _OverlayFake()
    alfred.AlfredApp._falar_resposta_voz(app, engine, overlay, "resposta", threading.Event())

    assert engine.tocadas == 3
    assert engine.parou is False
    assert not any(m[0] == "voice_barge_in" for m in app.metricas)
    fala = next(m for m in app.metricas if m[0] == "voice_fala")
    assert fala[3]["barge_in"] is False
    assert overlay.eventos[0] == ("iniciar", 3)
    assert overlay.eventos[-1] == ("encerrar",)


def test_loop_de_voz_timeout_de_resposta_nao_trava(monkeypatch):
    import alfred
    import voz_alfred

    monkeypatch.setenv("ALFRED_VOICE_GREETING", "")
    monkeypatch.setenv("ALFRED_VOICE_CHAT_TIMEOUT_S", "0.25")
    monkeypatch.setenv("ALFRED_VOICE_STT_TIMEOUT_S", "2")
    monkeypatch.setenv("ALFRED_BARGE_IN", "0")
    monkeypatch.setenv("ALFRED_TTS_PREFETCH", "0")

    stop = threading.Event()
    liberar = threading.Event()
    transcricoes = []
    metricas = []
    falas = []
    chamadas = {"gravar": 0, "responder": 0}

    class EngineFake:
        def precarregar(self):
            pass

        def gravar_ate_silencio(self, **_kwargs):
            chamadas["gravar"] += 1
            if chamadas["gravar"] == 1:
                return b"RIFF" + b"\x00" * 100
            stop.set()
            return b""

        def transcrever_audio(self, audio, suffix=".wav"):
            return {"texto": "teste de voz", "modelo": "fake"}

        def parar_reproducao(self):
            pass

    def responder_lento(mensagem, timeout_segundos=90.0, origem="gui", on_chunk=None, cancelar=None):
        chamadas["responder"] += 1
        liberar.wait(5.0)
        return "resposta tardia"

    class AppFake:
        _FEEDBACK_VOZ = alfred.AlfredApp._FEEDBACK_VOZ
        _classificar_feedback_voz = classmethod(alfred.AlfredApp._classificar_feedback_voz.__func__)
        _voice_call_stop = stop
        _voice_overlay = None
        _voice_engine = None
        _voice_engine_prewarm = None

        def _set_voice_status(self, texto, cor):
            pass

        def _append_voice_transcript(self, origem, texto):
            transcricoes.append((origem, texto))

        def _registrar_metrica_voz(self, nome, duracao=None, sucesso=True, **detalhes):
            metricas.append((nome, duracao, sucesso, detalhes))

        def _falar_resposta_voz(self, _engine, _overlay, texto, _stop):
            falas.append(texto)

    engine = EngineFake()
    monkeypatch.setattr(voz_alfred, "AlfredVoice", lambda: engine)
    monkeypatch.setattr(alfred, "responder_alfred", responder_lento)

    inicio = time.monotonic()
    alfred.AlfredApp._loop_voice_call(AppFake())
    duracao = time.monotonic() - inicio
    liberar.set()

    assert chamadas["responder"] == 1
    assert duracao < 2.5
    assert len(falas) == 1
    assert "demorou mais do que o esperado" in falas[0]
    assert ("ALFRED", falas[0]) in transcricoes
    llm = next(m for m in metricas if m[0] == "voice_llm")
    assert llm[2] is False and llm[3].get("erro") == "timeout"


def test_loop_de_voz_timeout_de_transcricao_nao_trava(monkeypatch):
    import alfred
    import voz_alfred

    monkeypatch.setenv("ALFRED_VOICE_GREETING", "")
    monkeypatch.setenv("ALFRED_VOICE_CHAT_TIMEOUT_S", "5")
    monkeypatch.setenv("ALFRED_VOICE_STT_TIMEOUT_S", "0.2")
    monkeypatch.setenv("ALFRED_BARGE_IN", "0")
    monkeypatch.setenv("ALFRED_TTS_PREFETCH", "0")

    stop = threading.Event()
    liberar = threading.Event()
    estados = []
    metricas = []
    chamadas = {"gravar": 0, "responder": 0}

    class EngineFake:
        def __init__(self):
            self._stt = object()
            self._ultima = {}

        def precarregar(self):
            pass

        def gravar_ate_silencio(self, **_kwargs):
            chamadas["gravar"] += 1
            if chamadas["gravar"] == 1:
                return b"RIFF" + b"\x00" * 100
            stop.set()
            return b""

        def transcrever_audio(self, audio, suffix=".wav"):
            liberar.wait(5.0)
            return {"texto": "tarde demais", "modelo": "fake"}

        def parar_reproducao(self):
            pass

    def responder_nao_deveria(*_args, **_kwargs):
        chamadas["responder"] += 1
        return "não deveria responder"

    class AppFake:
        _FEEDBACK_VOZ = alfred.AlfredApp._FEEDBACK_VOZ
        _classificar_feedback_voz = classmethod(alfred.AlfredApp._classificar_feedback_voz.__func__)
        _voice_call_stop = stop
        _voice_overlay = None
        _voice_engine = None
        _voice_engine_prewarm = None

        def _set_voice_status(self, texto, cor):
            estados.append(texto)

        def _append_voice_transcript(self, origem, texto):
            pass

        def _registrar_metrica_voz(self, nome, duracao=None, sucesso=True, **detalhes):
            metricas.append((nome, duracao, sucesso, detalhes))

        def _falar_resposta_voz(self, _engine, _overlay, texto, _stop):
            raise AssertionError("não deveria falar após timeout de STT")

    engine = EngineFake()
    monkeypatch.setattr(voz_alfred, "AlfredVoice", lambda: engine)
    monkeypatch.setattr(alfred, "responder_alfred", responder_nao_deveria)

    inicio = time.monotonic()
    alfred.AlfredApp._loop_voice_call(AppFake())
    duracao = time.monotonic() - inicio
    liberar.set()

    assert duracao < 2.0
    assert chamadas["responder"] == 0
    assert "TRANSCRIBINDO..." in estados
    assert "NÃO ENTENDI // TENTE NOVAMENTE" in estados
    assert engine._stt is None
    stt = next(m for m in metricas if m[0] == "voice_stt")
    assert stt[2] is False and stt[3].get("erro") == "timeout"


def test_monitor_barge_in_nao_chama_stop_global(monkeypatch):
    import voice_session

    class FakeRawInputStream:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, frames):
            time.sleep(0.002)
            return ((np.ones(frames, dtype=np.int16) * 3000).tobytes(), None)

    class FakeOutputStream:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def write(self, bloco):
            time.sleep(0.02)

    fake_sd = types.SimpleNamespace(
        RawInputStream=FakeRawInputStream,
        OutputStream=FakeOutputStream,
    )
    fake_vad = types.SimpleNamespace(
        Vad=lambda agressividade=2: types.SimpleNamespace(is_speech=lambda raw, sr: True)
    )
    monkeypatch.setitem(sys.modules, "sounddevice", fake_sd)
    monkeypatch.setitem(sys.modules, "webrtcvad", fake_vad)

    class EngineFake:
        def __init__(self):
            self.parou = False

        def parar_reproducao(self):
            self.parou = True

    engine = EngineFake()
    sessao = voice_session.VoiceSession(engine, threading.Event(), sample_rate=16000)
    wav = _wav_zeros(1.0, 16000)
    interrompido = sessao.play_interruptible(wav, min_speech_ms=40, frame_ms=20)

    assert interrompido is True
    assert engine.parou is False
    assert sessao._monitor_thread is None
