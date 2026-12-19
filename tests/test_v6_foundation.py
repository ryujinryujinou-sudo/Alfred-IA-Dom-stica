from __future__ import annotations

import tempfile
from pathlib import Path

import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "nucleo"))
sys.path.insert(0, str(ROOT / "servicos"))

from event_bus import EventBus
from memoria_2 import MemoriaContextual
from tool_registry import RiskLevel, ToolRegistry
from wakeword_alfred import WakeWordController


def test_event_bus_roundtrip(tmp_path: Path):
    bus = EventBus(tmp_path / "events.jsonl")
    got = []
    bus.subscribe("X", got.append)
    event = bus.publish("X", origem="test", hello="world")
    assert event["evento"] == "X"
    assert got and got[0]["payload"]["hello"] == "world"
    assert (tmp_path / "events.jsonl").exists()


def test_memory_ranking(tmp_path: Path):
    memory = MemoriaContextual(tmp_path / "memory.json")
    memory.lembrar("O projeto ALFRED usa voz local", tags=["voz"], importance=0.9)
    memory.lembrar("Comprar lâmpada", tags=["casa"], importance=0.3)
    result = memory.buscar("ALFRED voz")
    assert result and "voz local" in result[0]["content"]


def test_registry_blocks_critical():
    registry = ToolRegistry()
    registry.register("danger", lambda: "ok", risk=RiskLevel.CRITICAL)
    try:
        registry.call("danger")
    except PermissionError:
        pass
    else:
        raise AssertionError("Ação crítica deveria ser bloqueada")
    assert registry.call("danger", approved=True) == "ok"


def test_wake_word_ptbr():
    wake = WakeWordController()
    m = wake.detect("Olá, Alfred, abra o terminal")
    assert m.detected
    assert "abra o terminal" in m.command



def test_registry_legacy_api_contract():
    registry = ToolRegistry({"ping": lambda: "pong"})
    assert registry.names() == ["ping"]
    descr = registry.all_descriptions()
    assert descr and descr[0]["name"] == "ping"
    assert descr[0]["risk"] == "safe"


def test_voice_normalization_deduplicates_wake_phrase():
    from voz_alfred import normalizar_transcricao
    assert normalizar_transcricao("O lao, ao frio. O lao, ao frio. O lao, ao frio.") == "Olá, Alfred"


def test_piper_receives_wave_writer():
    from voz_alfred import AlfredVoice
    import wave

    class FakePiper:
        def synthesize_wav(self, text, wav):
            assert isinstance(wav, wave.Wave_write)
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16000)
            wav.writeframes(b"\x00\x00" * 160)

    engine = AlfredVoice()
    engine._tts = FakePiper()
    audio = engine.sintetizar("teste")
    assert audio.startswith(b"RIFF")
    with wave.open(__import__("io").BytesIO(audio), "rb") as wav:
        assert wav.getframerate() == 16000


def test_domotica_action_is_critical_and_disabled_by_default():
    registry = ToolRegistry()
    from v6_tools import executar_servico_domotica
    registry.register("executar_servico_domotica", executar_servico_domotica, risk=RiskLevel.CRITICAL)
    try:
        registry.call("executar_servico_domotica", {"dominio": "light", "servico": "turn_on"})
    except PermissionError:
        pass
    else:
        raise AssertionError("Domótica mutável deveria exigir aprovação explícita")


def test_voice_normalization_preserves_legitimate_repetition():
    from voz_alfred import normalizar_transcricao
    phrase = "não, não, não"
    assert normalizar_transcricao(phrase) == phrase
