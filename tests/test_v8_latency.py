import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "nucleo"))
sys.path.insert(0, str(ROOT / "servicos"))

from latencia_alfred import diagnostico_latencia, eh_pedido_rapido


def test_short_conversation_uses_fast_path_classifier():
    assert eh_pedido_rapido("Olá, Alfred")
    assert eh_pedido_rapido("como você está?")
    assert not eh_pedido_rapido("Alfred, pesquise isso na internet")
    assert not eh_pedido_rapido("abra a pasta Downloads")


def test_latency_defaults_are_bounded():
    diag = diagnostico_latencia()
    assert 8.0 <= diag["voice_turn_max_s"] <= 15.0
    assert 300 <= diag["voice_end_silence_ms"] <= 2000
    assert diag["fast_num_predict"] <= 128
