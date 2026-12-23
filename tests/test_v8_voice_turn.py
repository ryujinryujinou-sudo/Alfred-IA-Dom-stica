import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'servicos'))


def test_turn_detector_closes_on_sustained_silence(monkeypatch):
    import numpy as np
    import voz_alfred

    speech_frames = 16
    silence_frames = 40
    total = 12 + speech_frames + silence_frames
    loud = (np.ones(320, dtype=np.int16) * 3500).tobytes()
    quiet = (np.zeros(320, dtype=np.int16)).tobytes()
    frames = [quiet] * 12 + [loud] * speech_frames + [quiet] * silence_frames

    class FakeStream:
        def __init__(self, callback):
            self.callback = callback

        def __enter__(self):
            for frame in frames:
                self.callback(np.frombuffer(frame, dtype=np.int16), 320, None, None)
            return self

        def __exit__(self, *args): return False

    class FakeSD:
        def RawInputStream(self, callback=None, **kwargs): return FakeStream(callback)

    class FakeVad:
        def __init__(self, level): pass
        def is_speech(self, raw, rate): return raw == loud

    monkeypatch.setitem(sys.modules, 'sounddevice', FakeSD())
    monkeypatch.setitem(sys.modules, 'webrtcvad', types.SimpleNamespace(Vad=FakeVad))

    engine = voz_alfred.AlfredVoice.__new__(voz_alfred.AlfredVoice)
    engine._last_capture_info = {}
    audio = engine.gravar_ate_silencio(max_segundos=15.0, inicio_silencio_ms=700, sample_rate=16000)

    assert audio.startswith(b'RIFF')
    assert engine._last_capture_info['duracao_s'] < 5.0
    assert engine._last_capture_info['fala_ms'] >= 180


def test_captura_cooperativa_nao_abre_microfone_quando_ja_parada(monkeypatch):
    import voz_alfred

    class FakeSD:
        def RawInputStream(self, **kwargs):
            raise AssertionError("não deveria abrir microfone com captura parada")

    monkeypatch.setitem(sys.modules, "sounddevice", FakeSD())
    monkeypatch.setitem(sys.modules, "webrtcvad", types.SimpleNamespace(Vad=lambda level: object()))
    engine = voz_alfred.AlfredVoice.__new__(voz_alfred.AlfredVoice)
    engine._last_capture_info = {}
    assert engine.gravar_ate_silencio(parar=lambda: True) == b""


def test_captura_nao_trava_quando_stream_nao_entrega_frames(monkeypatch):
    import time
    import voz_alfred

    class FakeStream:
        def __init__(self, callback):
            self.callback = callback

        def __enter__(self): return self
        def __exit__(self, *args): return False

    class FakeSD:
        def RawInputStream(self, **kwargs): return FakeStream(kwargs.get("callback"))

    fake_vad = types.SimpleNamespace(
        Vad=lambda level: types.SimpleNamespace(is_speech=lambda raw, rate: False)
    )
    monkeypatch.setitem(sys.modules, 'sounddevice', FakeSD())
    monkeypatch.setitem(sys.modules, 'webrtcvad', fake_vad)

    engine = voz_alfred.AlfredVoice.__new__(voz_alfred.AlfredVoice)
    engine._last_capture_info = {}
    inicio = time.monotonic()
    audio = engine.gravar_ate_silencio(max_segundos=1.0, sample_rate=16000)
    duracao = time.monotonic() - inicio
    assert audio == b""
    assert duracao < 2.5
