from __future__ import annotations

import importlib.util
import os
import threading
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_trigger_servidor_reconhece_variacoes_e_rejeita_frases_ambiguas():
    from trigger_terminal_alfred import (
        eh_trigger_servidor,
        eh_trigger_terminal,
        score_trigger_servidor,
    )

    for frase in (
        "Abrir servidor",
        "Abre o servidor",
        "Alfred, abrir servidor",
        "Abrir o servidor do Alfred",
        "Abrir servidor agora",
        "Servidor do Alfred",
        "Abrir gerenciador do servidor",
        "Abrir o manager do servidor",
    ):
        assert eh_trigger_servidor(frase), f"deveria reconhecer: {frase!r}"
    assert score_trigger_servidor("Abrir servidor") == 1.0

    for frase in (
        "Abrir terminal",
        "Abrir o terminal do Alfred",
        "servidor",
        "O servidor",
        "Abrir servidor no vscode",
        "Abrir o navegador",
        "Olá Alfred, que horas são?",
        "",
    ):
        assert not eh_trigger_servidor(frase), f"não deveria reconhecer: {frase!r}"
    assert not eh_trigger_terminal("Abrir servidor")


def test_avaliar_trigger_comando_escolhe_terminal_ou_servidor_com_uma_transcricao(monkeypatch):
    import trigger_terminal_alfred as trigger

    for nome in (
        "ALFRED_TERMINAL_TRIGGER_MIN_DURATION_S",
        "ALFRED_TERMINAL_TRIGGER_MAX_NO_SPEECH",
        "ALFRED_TERMINAL_TRIGGER_MIN_LOGPROB",
        "ALFRED_TERMINAL_TRIGGER_THRESHOLD",
        "ALFRED_SERVER_TRIGGER_THRESHOLD",
        "ALFRED_TERMINAL_TRIGGER_VERIFY",
        "ALFRED_TERMINAL_TRIGGER_VERIFY_PROMPT",
        "ALFRED_TERMINAL_TRIGGER_VERIFY_HOTWORDS",
        "ALFRED_TERMINAL_TRIGGER_VERIFY_MIN_SCORE",
    ):
        monkeypatch.delenv(nome, raising=False)

    base = {
        "texto": "Abrir servidor",
        "duracao_s": 1.2,
        "no_speech_prob": 0.1,
        "avg_logprob": -0.2,
        "temperature": 0.0,
    }
    chamadas = []

    def fake_transcrever(*args, **kwargs):
        chamadas.append(kwargs)
        return dict(base)

    monkeypatch.setattr(trigger, "_transcrever_detalhes", fake_transcrever)

    res_servidor = trigger.avaliar_trigger_comando(b"\x00\x00")
    assert res_servidor["aceito"] is True and res_servidor["motivo"] == "ok"
    assert res_servidor["comando"] == "servidor"
    assert res_servidor["score_servidor"] == 1.0
    assert len(chamadas) == 2
    assert chamadas[0].get("prompt") is None
    assert chamadas[1]["prompt"] == trigger.PROMPT_VERIFICACAO
    assert "Abrir terminal" not in chamadas[1]["prompt"]

    base["texto"] = "Abrir terminal"
    chamadas.clear()
    res_terminal = trigger.avaliar_trigger_comando(b"\x00\x00")
    assert res_terminal["aceito"] is True and res_terminal["comando"] == "terminal"
    assert res_terminal["score_terminal"] == 1.0
    assert len(chamadas) == 2

    base["texto"] = "O servidor"
    res_ambiguo = trigger.avaliar_trigger_comando(b"\x00\x00")
    assert res_ambiguo["aceito"] is False and res_ambiguo["motivo"] == "score_baixo"

    base["texto"] = "Abrir servidor"
    base["temperature"] = 0.4
    res_fallback = trigger.avaliar_trigger_comando(b"\x00\x00")
    assert res_fallback["aceito"] is False and res_fallback["motivo"] == "fallback_decodificacao"

    base["temperature"] = 0.0
    res_direto = trigger.avaliar_trigger_servidor(b"\x00\x00")
    assert res_direto["aceito"] is True and res_direto["score"] == 1.0


def test_segunda_passada_rejeita_alucinacao_de_fala_comum(monkeypatch):
    import trigger_terminal_alfred as trigger

    for nome in (
        "ALFRED_TERMINAL_TRIGGER_VERIFY",
        "ALFRED_TERMINAL_TRIGGER_VERIFY_PROMPT",
        "ALFRED_TERMINAL_TRIGGER_VERIFY_HOTWORDS",
        "ALFRED_TERMINAL_TRIGGER_VERIFY_MIN_SCORE",
        "ALFRED_TERMINAL_TRIGGER_MIN_LOGPROB",
    ):
        monkeypatch.delenv(nome, raising=False)

    base = {
        "duracao_s": 1.28,
        "no_speech_prob": 0.05,
        "avg_logprob": -0.60,
        "temperature": 0.0,
    }

    def fake_transcrever(*args, **kwargs):
        if kwargs.get("prompt"):
            return {**base, "texto": "Abrir. Abrir."}
        return {**base, "texto": "Abrir o terminal do Alfred."}

    monkeypatch.setattr(trigger, "_transcrever_detalhes", fake_transcrever)

    res = trigger.avaliar_trigger_comando(b"\x00\x00")
    assert res["aceito"] is False
    assert res["motivo"] == "verificacao_falhou"
    assert res["comando"] == ""
    assert res["verificacao_texto"] == "Abrir. Abrir."

    res_terminal = trigger.avaliar_trigger_terminal(b"\x00\x00")
    assert res_terminal["aceito"] is False and res_terminal["motivo"] == "verificacao_falhou"


def test_segunda_passada_reclassifica_comando_de_servidor(monkeypatch):
    import trigger_terminal_alfred as trigger

    monkeypatch.delenv("ALFRED_TERMINAL_TRIGGER_VERIFY", raising=False)
    base = {
        "duracao_s": 1.4,
        "no_speech_prob": 0.05,
        "avg_logprob": -0.30,
        "temperature": 0.0,
    }

    def fake_transcrever(*args, **kwargs):
        if kwargs.get("prompt"):
            return {**base, "texto": "Abrir o gerenciador do servidor."}
        return {**base, "texto": "Abrir o terminal do Alfred."}

    monkeypatch.setattr(trigger, "_transcrever_detalhes", fake_transcrever)
    res = trigger.avaliar_trigger_comando(b"\x00\x00")
    assert res["aceito"] is True
    assert res["comando"] == "servidor"
    assert res["comando_candidato_inicial"] == "terminal"
    assert res["verificacao_texto"] == "Abrir o gerenciador do servidor."


def test_wake_listener_processa_utterance_servidor_e_publica_status(monkeypatch):
    spec = importlib.util.spec_from_file_location("wake_server_test", ROOT / "app" / "alfred_wake_listener.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    listener = mod.WakeWordListener()

    class FakeTrigger:
        @staticmethod
        def transcrever_trigger_terminal(audio_pcm, sample_rate=16000, model_name=None):
            return "Abrir servidor"

        @staticmethod
        def eh_trigger_servidor(texto):
            return True

        @staticmethod
        def score_trigger_servidor(texto):
            return 1.0

    monkeypatch.setattr(mod, "_modulo_trigger_terminal", lambda: FakeTrigger)
    ciclo = object()
    assert listener._processar_utterance_servidor(ciclo, b"\x00\x00") is True
    with listener._server_hit_lock:
        assert listener._server_hit_cycle is ciclo
    assert listener.server_trigger_hits == 1
    assert listener.last_server_transcript == "Abrir servidor"
    assert listener.last_server_reason == "ok"

    status = listener.status()
    assert status["server_trigger"]["enabled"] is True
    assert status["server_trigger"]["hits"] == 1
    assert status["server_trigger"]["last_transcript"] == "Abrir servidor"
    assert status["server_trigger"]["model"] == listener.terminal_trigger_model

    assert listener._processar_utterance_servidor(ciclo, b"\x00\x00") is False
    assert listener.last_server_reason == "cooldown"
    assert listener.server_trigger_hits == 1


def test_wake_listener_comando_generico_roteia_servidor(monkeypatch):
    spec = importlib.util.spec_from_file_location("wake_comando_test", ROOT / "app" / "alfred_wake_listener.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    listener = mod.WakeWordListener()

    class FakeTrigger:
        @staticmethod
        def avaliar_trigger_comando(audio_pcm, sample_rate=16000, model_name=None):
            return {
                "aceito": True,
                "motivo": "ok",
                "texto": "Abrir servidor",
                "score": 1.0,
                "comando": "servidor",
                "comando_candidato": "servidor",
                "score_terminal": 0.0,
                "score_servidor": 1.0,
            }

    monkeypatch.setattr(mod, "_modulo_trigger_terminal", lambda: FakeTrigger)
    ciclo = object()
    assert listener._processar_utterance_comando(ciclo, b"\x00\x00") == "servidor"
    with listener._server_hit_lock:
        assert listener._server_hit_cycle is ciclo
    assert listener.server_trigger_hits == 1
    assert listener.terminal_trigger_hits == 0


def test_listener_mantem_handoff_do_servidor_apos_fechar_stream():
    text = (ROOT / "app" / "alfred_wake_listener.py").read_text(encoding="utf-8")
    stream_pos = text.index("with sd.RawInputStream")
    handoff_pos = text.index("if triggered and not self.stop_event.is_set()", stream_pos)
    server_pos = text.index("on_server_trigger()", handoff_pos)
    assert stream_pos < handoff_pos < server_pos


def test_launcher_open_server_manager_abre_janela_e_liga_servidor(monkeypatch, tmp_path):
    import app.alfred_launcher as launcher

    launcher._SERVER_LAUNCH_GUARD.clear()
    (tmp_path / "servidor").mkdir()
    (tmp_path / "servidor" / "manager_desktop.py").write_text("print('manager')\n", encoding="utf-8")
    python_fake = tmp_path / "python"
    python_fake.write_text("", encoding="utf-8")
    monkeypatch.setattr(launcher, "ROOT", tmp_path)
    monkeypatch.setattr(launcher, "VENV", python_fake)
    monkeypatch.setattr(launcher, "start_service", lambda: None)
    monkeypatch.setattr(launcher, "_ativar_janela_server_existente", lambda: False)
    iniciou = []

    def fake_iniciar():
        iniciou.append(True)
        return {"ok": True, "message": "Servidor iniciado com sucesso."}

    monkeypatch.setattr(launcher, "_iniciar_servidor_local", fake_iniciar)
    chamadas = []

    class FakeProc:
        pid = os.getpid()

    def fake_popen(args, **kwargs):
        chamadas.append((args, kwargs))
        return FakeProc()

    monkeypatch.setattr(launcher.subprocess, "Popen", fake_popen)
    monkeypatch.setenv("ALFRED_AUTO_VOICE_CALL", "1")
    monkeypatch.setenv("ALFRED_VOICE_ONLY", "1")
    try:
        res = launcher.open_server_manager()
        assert res["ok"] is True and res["already_open"] is False
        assert res["pid"] == os.getpid()
        assert res["server_started"] is True and res["servidor"]["ok"] is True
        assert iniciou
        args, kwargs = chamadas[0]
        assert args[0] == str(python_fake)
        assert args[1] == str(tmp_path / "servidor" / "manager_desktop.py")
        assert kwargs["start_new_session"] is True
        assert "ALFRED_AUTO_VOICE_CALL" not in kwargs["env"]
        assert "ALFRED_VOICE_ONLY" not in kwargs["env"]
        assert (tmp_path / "dados" / "runtime" / "logs" / "alfred_server_manager.log").exists()

        segundo = launcher.open_server_manager()
        assert segundo["ok"] is True and segundo["already_open"] is True
        assert len(chamadas) == 1
    finally:
        launcher._SERVER_LAUNCH_GUARD.clear()


def test_launcher_server_manager_reativa_janela_existente(monkeypatch):
    import app.alfred_launcher as launcher

    monkeypatch.setattr(launcher, "start_service", lambda: None)
    monkeypatch.setattr(launcher, "_iniciar_servidor_local", lambda: {"ok": True, "message": "ok"})
    monkeypatch.setattr(launcher, "_ativar_janela_server_existente", lambda: True)
    monkeypatch.setattr(
        launcher.subprocess,
        "Popen",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("não deveria abrir outra janela")),
    )
    res = launcher.open_server_manager()
    assert res["ok"] is True and res["already_open"] is True
    assert res["server_started"] is True
    assert "já está aberto" in res["mensagem"]


def test_daemon_callback_servidor_abre_manager_e_registra_estado(monkeypatch):
    import app.alfred_daemon as daemon_mod
    import app.alfred_launcher as launcher

    daemon = object.__new__(daemon_mod.AlfredDaemon)
    daemon.performance = types.SimpleNamespace(state=types.SimpleNamespace(gaming=False))
    daemon._server_ui_lock = threading.Lock()
    daemon._server_ui_pid = None
    daemon._server_last_trigger_mono = 0.0
    daemon.last_command = ""
    daemon.last_response = ""
    daemon.last_error = ""
    notificacoes = []
    monkeypatch.setattr(daemon_mod, "_notify", lambda titulo, corpo: notificacoes.append((titulo, corpo)))
    monkeypatch.setattr(
        launcher,
        "open_server_manager",
        lambda: {
            "ok": True,
            "pid": 777,
            "already_open": False,
            "server_started": True,
            "mensagem": "Manager do Servidor aberto. Servidor ligado.",
        },
    )

    daemon._on_server_trigger()
    assert daemon._server_ui_pid == 777
    assert daemon.last_command == "Abrir Servidor"
    assert "Servidor ligado" in daemon.last_response
    assert daemon.last_error == ""
    assert notificacoes == [("ALFRED", "Manager do Servidor aberto. Servidor ligado.")]

    daemon._on_server_trigger()
    assert len(notificacoes) == 1


def test_alfred_nao_inicia_servidor_automaticamente_e_wiring_do_servidor_existe():
    alfred_src = (ROOT / "alfred.py").read_text(encoding="utf-8")
    assert "iniciar_servidor_remoto" not in alfred_src
    assert "server_alfred" not in alfred_src
    inicio = alfred_src.index("def _boot_servicos_background")
    fim = alfred_src.index("def _ao_atualizar_estudo_autonomo", inicio)
    assert "servidor" not in alfred_src[inicio:fim].lower()

    daemon_src = (ROOT / "app" / "alfred_daemon.py").read_text(encoding="utf-8")
    assert "def _on_server_trigger" in daemon_src
    assert "self.wake_listener.on_server_trigger = self._on_server_trigger" in daemon_src
    assert 'action == "server_ui"' in daemon_src
    assert "start_server(" not in daemon_src
    assert "server_alfred" not in daemon_src

    ctl = (ROOT / "app" / "alfredctl.py").read_text(encoding="utf-8")
    assert '"server"' in ctl and '"server_ui"' in ctl
