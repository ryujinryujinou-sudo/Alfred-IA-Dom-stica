from pathlib import Path


def test_voice_status_api_usa_componentes_reais():
    origem = Path(__file__).resolve().parents[1] / "nucleo" / "ferramentas_alfred.py"
    texto = origem.read_text(encoding="utf-8")
    assert "from voz_alfred import status_voz" in texto
    assert "stt_pronto" not in texto
    assert "pyttsx3/edge-tts" not in texto


def test_desktop_voice_call_nao_usa_dependencias_legadas():
    origem = Path(__file__).resolve().parents[1] / "alfred.py"
    texto = origem.read_text(encoding="utf-8")
    assert "Voice Call" in texto or "VOICE CALL" in texto
    assert "SpeechRecognition/whisper" not in texto
    assert "pyttsx3/edge-tts" not in texto
    assert "_loop_voice_call" in texto


def test_instalador_de_voz_existe():
    script = Path(__file__).resolve().parents[1] / "scripts" / "instalar_voz.py"
    assert script.exists()
    texto = script.read_text(encoding="utf-8")
    for pacote in ("av==18.1.1", "faster-whisper==1.2.1", "piper-tts==1.9.2", "sounddevice==0.5.6"):
        assert pacote in texto


def test_voice_pina_pyav_compatibilidade():
    req = Path(__file__).resolve().parents[1] / "requirements.txt"
    texto = req.read_text(encoding="utf-8")
    assert "av==18.1.1" in texto
    assert "faster-whisper==1.2.1" in texto


def test_instalador_reinstala_pyav_compativel():
    script = Path(__file__).resolve().parents[1] / "scripts" / "instalar_voz.py"
    texto = script.read_text(encoding="utf-8")
    assert '"av==18.1.1"' in texto
