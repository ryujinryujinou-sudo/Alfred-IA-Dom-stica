from __future__ import annotations

import io
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
for pasta in (ROOT, ROOT / "nucleo", ROOT / "servicos"):
    if str(pasta) not in sys.path:
        sys.path.insert(0, str(pasta))


def _wav_tom(freq: float = 220.0, sr: int = 22050, duracao: float = 0.5) -> bytes:
    n = int(sr * duracao)
    t = np.arange(n, dtype=np.float64) / sr
    samples = (0.45 * np.sin(2.0 * np.pi * freq * t) * 32767.0).astype(np.int16)
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sr)
        wav.writeframes(samples.tobytes())
    return out.getvalue()


def _ler_wav(audio: bytes) -> tuple[int, np.ndarray]:
    with wave.open(io.BytesIO(audio), "rb") as wav:
        sr = wav.getframerate()
        frames = wav.readframes(wav.getnframes())
    return sr, np.frombuffer(frames, dtype=np.int16).astype(np.float64) / 32768.0


def test_prompt_base_humanizado_carismatico_sem_perder_precisao():
    import ferramentas_alfred as fa

    rapido = fa.montar_prompt_sistema(modo_rapido=True)
    completo = fa.montar_prompt_sistema(modo_rapido=False)

    for texto in (rapido, completo):
        minusculo = texto.lower()
        assert "português do Brasil" in texto
        assert "carism" in minusculo
        assert "clichês de assistente" in minusculo
        assert "precisão técnica" in minusculo
        assert "nunca use emojis" in minusculo
        assert "canal de voz" in minusculo
    assert "presença humana" in completo.lower()
    assert "conversa natural" in rapido.lower()


def test_diretriz_adaptativa_inclui_eloquencia_e_presenca(tmp_path):
    import personalidade as pers

    gerenciador = pers.GerenciadorPersonalidade(str(tmp_path / "personalidade.json"))
    diretriz = gerenciador.gerar_diretriz_prompt()

    assert "Eloquência e carisma" in diretriz
    assert "clichês de assistente" in diretriz
    assert "chame de" in diretriz
    assert "Tom atual calibrado" in diretriz


def test_resolver_modelo_piper_prefere_cadu_e_respeita_override(tmp_path, monkeypatch):
    import voz_alfred as vz

    cadu = tmp_path / "pt_BR-cadu-medium.onnx"
    faber = tmp_path / "pt_BR-faber-medium.onnx"
    monkeypatch.setattr(vz, "MODELO_PIPER_CADU", cadu)
    monkeypatch.setattr(vz, "MODELO_PIPER_FABER", faber)

    assert vz.resolver_modelo_piper({}) == str(faber)
    cadu.write_bytes(b"modelo")
    assert vz.resolver_modelo_piper({}) == str(cadu)
    assert vz.resolver_modelo_piper({"ALFRED_PIPER_MODEL": str(faber)}) == str(cadu)
    assert vz.resolver_modelo_piper({"ALFRED_PIPER_MODEL": "/voz/custom.onnx"}) == "/voz/custom.onnx"


def test_perfil_timbre_aproxima_voz_grave_e_desacelera_sutilmente():
    import voz_alfred as vz

    original = _wav_tom(220.0, 22050, 0.5)
    perfil = {
        "pitch_factor": 0.95,
        "bass_db": 2.5,
        "presence_db": 1.2,
        "volume": 1.0,
    }
    processado = vz.AlfredVoice._aplicar_perfil_timbre(original, perfil)

    sr_orig, samples_orig = _ler_wav(original)
    sr_novo, samples_novo = _ler_wav(processado)
    assert sr_novo == sr_orig
    assert samples_novo.size / sr_novo == pytest.approx(samples_orig.size / sr_orig / 0.95, rel=0.02)

    janela = samples_novo[int(0.05 * sr_novo):int(0.35 * sr_novo)]
    espectro = np.abs(np.fft.rfft(janela * np.hanning(janela.size)))
    freq_dominante = np.fft.rfftfreq(janela.size, d=1.0 / sr_novo)[int(np.argmax(espectro))]
    assert 205.0 <= freq_dominante <= 214.0
    assert np.max(np.abs(samples_novo)) <= 0.95


def test_sintetizar_aplica_syn_config_quando_piper_suporta(monkeypatch):
    import voz_alfred as vz

    visto = {}

    class FakePiper:
        def synthesize_wav(self, text, wav, syn_config=None):
            visto["texto"] = text
            visto["config"] = syn_config
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(22050)
            wav.writeframes(b"\x00\x00" * 200)

    engine = vz.AlfredVoice()
    engine._tts = FakePiper()
    monkeypatch.setenv("ALFRED_TTS_LENGTH_SCALE", "1.07")
    monkeypatch.setenv("ALFRED_TTS_NOISE_SCALE", "0.4")
    audio = engine.sintetizar("Boa noite.")

    assert audio.startswith(b"RIFF")
    assert visto["texto"] == "Boa noite."
    assert visto["config"] is not None
    assert visto["config"].length_scale == pytest.approx(1.07)
    assert visto["config"].noise_scale == pytest.approx(0.4)
    assert engine._last_tts_info["perfil_voz"]["length_scale"] == pytest.approx(1.07)


def test_config_voz_expoe_perfil_tts_e_limita_valores_extremos(monkeypatch):
    import voz_alfred as vz

    monkeypatch.setenv("ALFRED_TTS_LENGTH_SCALE", "9")
    monkeypatch.setenv("ALFRED_TTS_PITCH_FACTOR", "0.1")
    cfg = vz.config_voz()
    perfil = cfg["tts_perfil"]
    assert perfil["length_scale"] == pytest.approx(1.40)
    assert perfil["pitch_factor"] == pytest.approx(0.85)
    assert perfil["noise_scale"] == pytest.approx(0.42)
    assert perfil["bass_db"] == pytest.approx(2.5)
    assert cfg["tts_modelo"] == vz.PIPER_MODEL
