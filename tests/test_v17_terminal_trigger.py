from __future__ import annotations

import importlib.util
import sys
import threading
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "nucleo", ROOT / "servicos"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))


def test_trigger_terminal_reconhece_variacoes_e_rejeita_frases_ambiguas():
    from trigger_terminal_alfred import eh_trigger_terminal, score_trigger_terminal

    for frase in (
        "Abrir terminal",
        "Abra o terminal do Alfred",
        "Alfred, abrir terminal",
        "Abrir o terminal neural",
        "Abrir, terminal.",
        "Abrir o terminal agora",
        "Abrir o terminau",
        "Brir o terminal do Alfredio.",
    ):
        assert eh_trigger_terminal(frase), f"deveria reconhecer: {frase!r}"

    for frase in (
        "Abrir terminal no vscode",
        "terminal do linux",
        "O terminal",
        "Abrir o navegador",
        "Olá Alfred, que horas são?",
        "vamos estudar biologia",
        "",
    ):
        assert not eh_trigger_terminal(frase), f"não deveria reconhecer: {frase!r}"
    assert score_trigger_terminal("Abrir terminal") == 1.0


def test_avaliar_trigger_terminal_exige_confianca_acustica(monkeypatch):
    import numpy as np
    import trigger_terminal_alfred as trigger

    for nome in (
        "ALFRED_TERMINAL_TRIGGER_MIN_DURATION_S",
        "ALFRED_TERMINAL_TRIGGER_MAX_NO_SPEECH",
        "ALFRED_TERMINAL_TRIGGER_MIN_LOGPROB",
        "ALFRED_TERMINAL_TRIGGER_THRESHOLD",
    ):
        monkeypatch.delenv(nome, raising=False)

    class Segmento:
        def __init__(self, text="Abrir terminal", no_speech=0.15, logprob=-0.30, temp=0.0):
            self.text = text
            self.no_speech_prob = no_speech
            self.avg_logprob = logprob
            self.temperature = temp

    class Modelo:
        def __init__(self, segmento):
            self.segmento = segmento

        def transcribe(self, audio, **kwargs):
            return iter([self.segmento]), None

    def avaliar(segmento, duracao_s=1.1, monkeypatch=monkeypatch):
        monkeypatch.setattr(trigger, "_obter_modelo", lambda nome, compute: Modelo(segmento))
        pcm = np.zeros(int(16000 * duracao_s), dtype=np.int16).tobytes()
        return trigger.avaliar_trigger_terminal(pcm, sample_rate=16000, model_name="tiny")

    ok = avaliar(Segmento())
    assert ok["aceito"] is True and ok["motivo"] == "ok"
    assert ok["score"] == 1.0

    sem_fala = avaliar(Segmento(no_speech=0.92))
    assert sem_fala["aceito"] is False and sem_fala["motivo"] == "sem_fala_confiavel"

    baixa = avaliar(Segmento(logprob=-1.6))
    assert baixa["aceito"] is False and baixa["motivo"] == "baixa_confianca"

    fallback = avaliar(Segmento(temp=0.4))
    assert fallback["aceito"] is False and fallback["motivo"] == "fallback_decodificacao"

    curta = avaliar(Segmento(), duracao_s=0.25)
    assert curta["aceito"] is False and curta["motivo"] == "fala_curta"

    ruido = avaliar(Segmento(text="O terminal", no_speech=0.10, logprob=-0.10))
    assert ruido["aceito"] is False and ruido["motivo"] == "score_baixo"


def test_transcrever_trigger_usa_modelo_offline_com_prompt(monkeypatch):
    import numpy as np
    import trigger_terminal_alfred as trigger

    capturado = {}

    class FakeSegmento:
        def __init__(self, text):
            self.text = text

    class FakeModel:
        def transcribe(self, audio, **kwargs):
            capturado["audio"] = audio
            capturado["kwargs"] = kwargs
            return [FakeSegmento("Abrir terminal")], None

    monkeypatch.setattr(trigger, "_obter_modelo", lambda nome, compute: capturado.update(model=nome, compute=compute) or FakeModel())
    pcm = (np.zeros(16000 // 2, dtype=np.int16)).tobytes()
    texto = trigger.transcrever_trigger_terminal(pcm, sample_rate=16000, model_name="tiny")
    assert texto == "Abrir terminal"
    assert capturado["model"] == "tiny"
    assert "Abrir terminal" in capturado["kwargs"]["initial_prompt"]
    assert capturado["kwargs"]["language"] == "pt"
    assert capturado["audio"].dtype == np.float32


def test_segmentador_fala_emite_enunciado_curto_e_descarta_longo():
    from trigger_terminal_alfred import SegmentadorFalaTrigger

    seg = SegmentadorFalaTrigger(sample_rate=16000, frame_ms=20, pre_roll_ms=100, end_silence_ms=120, min_speech_ms=100, max_utterance_ms=1000)
    ativo = (b"\x01\x00" + b"\x00" * 638)
    silencio = b"\x00" * 640
    seg._quadro_ativo = lambda frame: frame[:2] == b"\x01\x00"

    blocos = silencio * 3 + ativo * 12 + silencio * 10
    saida = []
    # Alimenta em pedaços desalinhados para exercitar o buffer interno.
    for i in range(0, len(blocos), 1000):
        saida.extend(seg.alimentar(blocos[i:i + 1000]))
    assert len(saida) == 1
    assert len(saida[0]) >= len(ativo) * 12

    # Fala longa demais é descartada para não transcrever conversas inteiras.
    seg._quadro_ativo = lambda frame: True
    assert seg.alimentar(ativo * 100) == []


def test_wake_listener_processa_utterance_terminal_e_publica_status(monkeypatch):
    spec = importlib.util.spec_from_file_location("wake_trigger_test", ROOT / "app" / "alfred_wake_listener.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    listener = mod.WakeWordListener(command_trigger=False) if False else mod.WakeWordListener()
    listener.command_trigger_enabled = True

    class FakeTrigger:
        @staticmethod
        def transcrever_trigger_terminal(audio_pcm, sample_rate=16000, model_name=None):
            return "Abrir terminal"

        @staticmethod
        def eh_trigger_terminal(texto):
            return True

    monkeypatch.setattr(mod, "_modulo_trigger_terminal", lambda: FakeTrigger)
    ciclo = object()
    assert listener._processar_utterance_terminal(ciclo, b"\x00\x00") is True
    with listener._terminal_hit_lock:
        assert listener._terminal_hit_cycle is ciclo
    assert listener.terminal_trigger_hits == 1
    assert listener.last_terminal_transcript == "Abrir terminal"
    status = listener.status()
    assert status["terminal_trigger"]["enabled"] is True
    assert status["terminal_trigger"]["hits"] == 1
    assert status["terminal_trigger"]["model"] == listener.terminal_trigger_model


def test_listener_mantem_handoff_apos_fechar_stream_e_suporta_terminal():
    text = (ROOT / "app" / "alfred_wake_listener.py").read_text(encoding="utf-8")
    stream_pos = text.index("with sd.RawInputStream")
    handoff_pos = text.index("if triggered and not self.stop_event.is_set()", stream_pos)
    wake_pos = text.index("on_wake()", handoff_pos)
    terminal_pos = text.index("on_terminal_trigger()", handoff_pos)
    assert stream_pos < handoff_pos < wake_pos
    assert stream_pos < handoff_pos < terminal_pos


def test_launcher_terminal_abre_gui_sem_flags_de_voz(monkeypatch, tmp_path):
    import app.alfred_launcher as launcher

    (tmp_path / "alfred.py").write_text("print('gui')\n", encoding="utf-8")
    python_fake = tmp_path / "python"
    python_fake.write_text("", encoding="utf-8")
    monkeypatch.setattr(launcher, "ROOT", tmp_path)
    monkeypatch.setattr(launcher, "VENV", python_fake)
    monkeypatch.setattr(launcher, "start_service", lambda: None)
    monkeypatch.setattr(launcher, "_ativar_janela_existente", lambda: False)
    chamado = {}

    class FakeProc:
        pid = 4321

    def fake_popen(args, **kwargs):
        chamado["args"] = args
        chamado["kwargs"] = kwargs
        return FakeProc()

    monkeypatch.setattr(launcher.subprocess, "Popen", fake_popen)
    monkeypatch.setenv("ALFRED_AUTO_VOICE_CALL", "1")
    monkeypatch.setenv("ALFRED_VOICE_ONLY", "1")
    res = launcher.open_terminal()
    assert res["ok"] and res["pid"] == 4321
    assert chamado["args"][0] == str(python_fake)
    assert chamado["args"][1] == str(tmp_path / "alfred.py")
    env = chamado["kwargs"]["env"]
    assert "ALFRED_AUTO_VOICE_CALL" not in env
    assert "ALFRED_VOICE_ONLY" not in env
    assert env["ALFRED_TERMINAL_LAUNCH"] == "1"
    assert chamado["kwargs"]["start_new_session"] is True
    assert (tmp_path / "dados" / "runtime" / "logs" / "alfred_terminal.log").exists()


def test_listener_confirmacao_wake_exige_multiplos_frames(monkeypatch):
    from collections import deque
    spec = importlib.util.spec_from_file_location("wake_confirm_test", ROOT / "app" / "alfred_wake_listener.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    monkeypatch.setenv("ALFRED_WAKEWORD_MIN_HITS", "2")
    monkeypatch.setenv("ALFRED_WAKEWORD_CONFIRM_WINDOW_S", "0.9")
    listener = mod.WakeWordListener()
    historico = deque()
    assert listener._confirmar_wake(historico, 0.55, 100.0) is False
    assert listener._confirmar_wake(historico, 0.10, 100.1) is False
    assert listener._confirmar_wake(historico, 0.60, 100.3) is True
    historico2 = deque()
    assert listener._confirmar_wake(historico2, 0.55, 200.0) is False
    assert listener._confirmar_wake(historico2, 0.55, 201.2) is False
    assert listener._confirmar_wake(historico2, 0.60, 201.3) is True
    historico3 = deque()
    assert listener._confirmar_wake(historico3, 0.90, 300.0) is True
    historico4 = deque()
    assert listener._confirmar_wake(historico4, 0.60, 400.0) is False
    assert listener._confirmar_wake(historico4, 0.38, 400.1) is True
    historico5 = deque()
    assert listener._confirmar_wake(historico5, 0.38, 500.0) is False
    assert listener._confirmar_wake(historico5, 0.60, 500.1) is True
    historico6 = deque()
    assert listener._confirmar_wake(historico6, 0.60, 600.0) is False
    assert listener._confirmar_wake(historico6, 0.20, 600.1) is False
    assert listener._confirmar_wake(historico6, 0.10, 600.5) is False
    historico7 = deque()
    assert listener._confirmar_wake(historico7, 0.55, 700.0) is False
    assert listener._confirmar_wake(historico7, 0.38, 700.8) is False


def test_listener_rejeita_trigger_terminal_sem_confianca_e_aplica_cooldown(monkeypatch):
    spec = importlib.util.spec_from_file_location("wake_reject_test", ROOT / "app" / "alfred_wake_listener.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)

    estado = {"aceito": False}

    class FakeTrigger:
        @staticmethod
        def avaliar_trigger_terminal(audio_pcm, sample_rate=16000, model_name=None):
            aceito = estado["aceito"]
            return {
                "aceito": aceito,
                "motivo": "ok" if aceito else "baixa_confianca",
                "texto": "Abrir terminal",
                "score": 0.95,
            }

    monkeypatch.setattr(mod, "_modulo_trigger_terminal", lambda: FakeTrigger)
    listener = mod.WakeWordListener()
    ciclo = object()
    assert listener._processar_utterance_terminal(ciclo, b"\x00\x00") is False
    assert listener.terminal_trigger_rejected == 1
    assert listener.last_terminal_reason == "baixa_confianca"
    with listener._terminal_hit_lock:
        assert listener._terminal_hit_cycle is None

    estado["aceito"] = True
    assert listener._processar_utterance_terminal(ciclo, b"\x00\x00") is True
    assert listener.terminal_trigger_hits == 1
    assert listener.last_terminal_reason == "ok"
    assert listener._processar_utterance_terminal(ciclo, b"\x00\x00") is False
    assert listener.last_terminal_reason == "cooldown"
    assert listener.terminal_trigger_hits == 1


def test_launcher_evita_spawn_duplicado_antes_da_janela_mapear(monkeypatch, tmp_path):
    import os
    import app.alfred_launcher as launcher

    launcher._TERMINAL_LAUNCH_GUARD.clear()
    (tmp_path / "alfred.py").write_text("print('gui')\n", encoding="utf-8")
    python_fake = tmp_path / "python"
    python_fake.write_text("", encoding="utf-8")
    monkeypatch.setattr(launcher, "ROOT", tmp_path)
    monkeypatch.setattr(launcher, "VENV", python_fake)
    monkeypatch.setattr(launcher, "start_service", lambda: None)
    monkeypatch.setattr(launcher, "_ativar_janela_existente", lambda: False)
    chamadas = []

    class FakeProc:
        pid = os.getpid()

    def fake_popen(args, **kwargs):
        chamadas.append(args)
        return FakeProc()

    monkeypatch.setattr(launcher.subprocess, "Popen", fake_popen)
    try:
        primeiro = launcher.open_terminal()
        segundo = launcher.open_terminal()
        assert primeiro["ok"] and not primeiro["already_open"]
        assert segundo["ok"] and segundo["already_open"]
        assert segundo["pid"] == os.getpid()
        assert len(chamadas) == 1
    finally:
        launcher._TERMINAL_LAUNCH_GUARD.clear()


def test_launcher_terminal_reativa_janela_existente(monkeypatch):
    import app.alfred_launcher as launcher

    monkeypatch.setattr(launcher, "start_service", lambda: None)
    monkeypatch.setattr(launcher, "_ativar_janela_existente", lambda: True)
    monkeypatch.setattr(launcher.subprocess, "Popen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("não deveria abrir outra GUI")))
    res = launcher.open_terminal()
    assert res["ok"] and res["already_open"] is True
    assert "já está aberto" in res["mensagem"]


def test_daemon_callback_terminal_abre_gui_e_registra_estado(monkeypatch):
    import app.alfred_daemon as daemon_mod
    import app.alfred_launcher as launcher

    daemon = object.__new__(daemon_mod.AlfredDaemon)
    daemon.performance = types.SimpleNamespace(state=types.SimpleNamespace(gaming=False))
    daemon._terminal_ui_lock = threading.Lock()
    daemon._terminal_ui_pid = None
    daemon.last_command = ""
    daemon.last_response = ""
    daemon.last_error = ""
    notificacoes = []
    monkeypatch.setattr(daemon_mod, "_notify", lambda titulo, corpo: notificacoes.append((titulo, corpo)))
    monkeypatch.setattr(launcher, "open_terminal", lambda: {"ok": True, "pid": 999, "mensagem": "Terminal do ALFRED aberto."})

    daemon._on_terminal_trigger()
    assert daemon._terminal_ui_pid == 999
    assert daemon.last_command == "Abrir Terminal"
    assert "Terminal do ALFRED aberto" in daemon.last_response
    assert daemon.last_error == ""
    assert notificacoes == [("ALFRED", "Terminal do ALFRED aberto.")]

    # Segunda chamada dentro do cooldown não abre nem notifica novamente.
    daemon._on_terminal_trigger()
    assert len(notificacoes) == 1


def test_roteador_abre_terminal_do_alfred_mas_preserva_terminal_do_sistema(monkeypatch):
    import roteador_desktop_alfred as router
    import app.alfred_launcher as launcher

    acao = router.interpretar_comando_rapido("Alfred, abrir o terminal do Alfred")
    assert acao and acao["acao"] == "abrir_terminal_alfred"
    acao_neural = router.interpretar_comando_rapido("abrir terminal neural")
    assert acao_neural and acao_neural["acao"] == "abrir_terminal_alfred"

    sistema = router.interpretar_comando_rapido("Alfred, abra o terminal")
    assert sistema and sistema["acao"] == "abrir_aplicativo" and sistema["nome"] == "terminal"

    monkeypatch.setattr(launcher, "open_terminal", lambda: {"ok": True, "mensagem": "Terminal do ALFRED aberto."})
    assert "Terminal do ALFRED aberto" in router.executar_acao_rapida(acao)


def test_servico_residente_wiring_e_comando_alfredctl():
    daemon = (ROOT / "app" / "alfred_daemon.py").read_text(encoding="utf-8")
    assert "self.wake_listener.start(self._on_wake_word, self._on_terminal_trigger)" in daemon
    assert 'action == "terminal_ui"' in daemon
    ctl = (ROOT / "app" / "alfredctl.py").read_text(encoding="utf-8")
    assert '"terminal"' in ctl and '"terminal_ui"' in ctl
