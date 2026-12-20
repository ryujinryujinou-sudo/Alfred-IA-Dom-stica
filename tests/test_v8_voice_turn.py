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
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self, n):
            return frames.pop(0), None

    class FakeSD:
        def RawInputStream(self, **kwargs): return FakeStream()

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
