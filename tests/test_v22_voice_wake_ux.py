from __future__ import annotations

import os
import threading
import time
import tkinter as tk
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]


def _novo_daemon():
    import app.alfred_daemon as mod

    d = object.__new__(mod.AlfredDaemon)
    d.running = True
    d.started_at = time.time()
    d.state = "IDLE"
    d.last_error = ""
    d.last_command = ""
    d.last_response = ""
    d.performance = SimpleNamespace(state=SimpleNamespace(gaming=False))
    d.voice = None
    d.wake_listener = None
    d.wake_state = "DISABLED"
    d._voice_lock = threading.Lock()
    d._voice_ui_lock = threading.Lock()
    d._voice_ui_active = False
    d._voice_ui_pid = None
    d._terminal_ui_lock = threading.Lock()
    d._terminal_ui_pid = None
    d._lazy_voice = False
    d._agenda_bg = None
    d._monitores_bg = None
    d._bg_started = False
    return d


def test_icone_do_app_usa_novo_icone_sem_avatar_antigo():
    from PIL import Image

    ico = Image.open(ROOT / "recursos" / "alfred.ico")
    tamanhos = set(ico.info.get("sizes", set()))
    assert (256, 256) in tamanhos and len(tamanhos) >= 4
    png = Image.open(ROOT / "recursos" / "alfred_icone.png")
    assert png.size == (512, 512)
    assert not (ROOT / "recursos" / "avatar_alfred.png").exists()
    assert (ROOT / "alfred.ico").exists()
    for relativo in (
        "web/favicon.ico", "web/icons/icon-192.png", "web/icons/icon-512.png",
        "web/icons/apple-touch-icon.png",
    ):
        assert (ROOT / relativo).exists(), relativo

    desktop = (ROOT / "desktop" / "alfred.desktop.in").read_text(encoding="utf-8")
    assert "Icon=@ROOT@/recursos/alfred_icone.png" in desktop
    assert "avatar_alfred" not in desktop
    assert "StartupWMClass=AlfredApp" in desktop
    setup = (ROOT / "desktop" / "alfred-setup.desktop.in").read_text(encoding="utf-8")
    assert "Icon=@ROOT@/recursos/alfred_icone.png" in setup
    assert "avatar_alfred" not in setup

    codigo = (ROOT / "alfred.py").read_text(encoding="utf-8")
    assert 'className="AlfredApp"' in codigo
    assert "aplicar_icone_janela(self)" in codigo
    assert "iconbitmap" not in codigo


def test_wake_abre_somente_voice_link_sem_notificacao(monkeypatch, tmp_path):
    import app.alfred_daemon as mod

    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "alfred_voice_ui.py").write_text("print('voice')\n", encoding="utf-8")
    monkeypatch.setattr(mod, "ROOT", tmp_path)
    notificacoes = []
    monkeypatch.setattr(mod, "_notify", lambda titulo, corpo: notificacoes.append((titulo, corpo)))
    capturado = {}
    liberar = threading.Event()

    class ProcFake:
        pid = 4242

        def wait(self):
            liberar.wait(2.0)
            return 0

    def popen_fake(args, **kwargs):
        capturado["args"] = args
        capturado["kwargs"] = kwargs
        return ProcFake()

    monkeypatch.setattr(mod.subprocess, "Popen", popen_fake)
    monkeypatch.setattr(mod, "saudacao_usuario", lambda **_kwargs: "Olá, Perfil Teste")
    daemon = _novo_daemon()
    daemon._on_wake_word()

    assert not notificacoes
    assert daemon._voice_ui_pid == 4242
    assert Path(capturado["args"][1]) == tmp_path / "app" / "alfred_voice_ui.py"
    assert Path(capturado["args"][1]).name != "alfred.py"
    env = capturado["kwargs"]["env"]
    assert env["ALFRED_VOICE_ONLY"] == "1"
    assert env["ALFRED_VOICE_GREETING"] == "Olá, Perfil Teste"
    assert "criador" not in env["ALFRED_VOICE_GREETING"].lower()
    assert "ALFRED_AUTO_VOICE_CALL" not in env
    assert "ALFRED_TERMINAL_LAUNCH" not in env
    assert capturado["kwargs"]["start_new_session"] is True
    assert (tmp_path / "dados" / "runtime" / "logs" / "voice_link_ui.log").exists()

    liberar.set()
    limite = time.monotonic() + 2.0
    while daemon._voice_ui_active and time.monotonic() < limite:
        time.sleep(0.01)
    assert daemon._voice_ui_pid is None

    fonte = (ROOT / "app" / "alfred_daemon.py").read_text(encoding="utf-8")
    inicio = fonte.index("def _on_wake_word")
    fim = fonte.index("def _on_terminal_trigger", inicio)
    assert '_notify("ALFRED", "Estou ouvindo…")' not in fonte[inicio:fim]


def test_loop_de_voz_fala_saudacao_ao_abrir_canal(monkeypatch):
    import alfred
    import voz_alfred

    monkeypatch.setenv("ALFRED_VOICE_GREETING", "Olá, Perfil Teste")
    falas = []
    transcricoes = []
    estados = []
    stop = threading.Event()

    class EngineFake:
        def precarregar(self):
            pass

        def gravar_ate_silencio(self, **_kwargs):
            stop.set()
            return b""

        def parar_reproducao(self):
            pass

    engine = EngineFake()

    class AppFake:
        _FEEDBACK_VOZ = alfred.AlfredApp._FEEDBACK_VOZ
        _classificar_feedback_voz = classmethod(alfred.AlfredApp._classificar_feedback_voz.__func__)
        _voice_call_stop = stop
        _voice_overlay = object()
        _voice_engine = None
        _voice_engine_prewarm = None

        def _set_voice_status(self, texto, cor):
            estados.append(texto)

        def _append_voice_transcript(self, origem, texto):
            transcricoes.append((origem, texto))

        def _registrar_metrica_voz(self, *_args, **_kwargs):
            pass

        def _falar_resposta_voz(self, _engine, _overlay, texto, _stop):
            falas.append(texto)

    monkeypatch.setattr(voz_alfred, "AlfredVoice", lambda: engine)
    alfred.AlfredApp._loop_voice_call(AppFake())

    assert falas == ["Olá, Perfil Teste"]
    assert ("ALFRED", "Olá, Perfil Teste") in transcricoes
    assert "ALFRED FALANDO..." in estados


def test_gatilhos_olhe_isso_e_verifique_texto_ativam_tela(monkeypatch):
    import tela_alfred as ta
    from roteador_desktop_alfred import interpretar_comando_rapido

    monkeypatch.delenv("ALFRED_SCREEN_CONTEXT", raising=False)
    assert ta.precisa_contexto_tela("Olhe isso", origem="voice") is True
    assert ta.precisa_contexto_tela("verifique esse texto na minha tela", origem="voice") is True
    assert ta.precisa_contexto_tela("olha pra isso agora", origem="voice") is True

    assert interpretar_comando_rapido("Olhe isso") == {"acao": "analisar_tela", "pergunta": "Olhe isso"}
    r = interpretar_comando_rapido("verifique esse texto na minha tela")
    assert r and r["acao"] == "analisar_tela"
    assert ta._consulta_para_pesquisa("Olhe isso", {}) == ""
    assert ta._consulta_para_pesquisa("verifique esse texto na minha tela", {}) == ""


def test_responder_voz_rota_olhe_isso_e_texto_para_tela(monkeypatch):
    import alfred
    import tela_alfred as ta

    monkeypatch.setattr(alfred, "_INSTANCIA_APP", None)
    chamadas = []
    monkeypatch.setattr(ta, "responder_sobre_tela", lambda pergunta, origem="voice", para_voz=None: (
        chamadas.append((pergunta, origem)) or "Tela analisada."
    ))
    assert alfred.responder_alfred("Olhe isso", origem="voice") == "Tela analisada."
    assert alfred.responder_alfred("verifique esse texto na minha tela", origem="voice") == "Tela analisada."
    assert chamadas == [
        ("Olhe isso", "voice"),
        ("verifique esse texto na minha tela", "voice"),
    ]


def test_voice_link_tem_dimensoes_reduzidas_e_layout_dentro_da_janela():
    import voice_overlay_alfred as vo

    assert vo.LARGURA == 360
    assert vo.ALTURA == 248
    assert vo._posicao_inicial(1024, 768) == (642, 20)
    for reg in (vo.REG_ESTADO, vo.REG_INFO, vo.REG_BOTAO):
        x, y, w, h = reg
        assert x >= 0 and y >= 0 and w > 0 and h > 0
        assert x + w <= vo.LARGURA and y + h <= vo.ALTURA
    assert vo.REG_ESTADO[0] > 138
    assert vo.REG_ESTADO[0] + vo.REG_ESTADO[2] <= 354
    assert vo.REG_INFO[1] >= vo.REG_ESTADO[1] + vo.REG_ESTADO[3]
    bx, by, bw, bh = vo.REG_BOTAO
    assert bx >= vo._PAINEL[0] and bx + bw <= vo._PAINEL[2]
    assert by >= vo.REG_ESTADO[1] + vo.REG_ESTADO[3] and by + bh <= vo._PAINEL[3]
    assert not hasattr(vo, "REG_TRANSCRICAO")
    overlay_fake = object.__new__(vo.VoiceOverlay)
    assert overlay_fake._no_botao(bx + 1, by + 1) is True
    assert overlay_fake._no_botao(bx - 1, by) is False

    fonte = (ROOT / "interface" / "voice_overlay_alfred.py").read_text(encoding="utf-8")
    for removido in (
        "VOICE LINK :: CANAL NEURAL DIRETO",
        "TRANSCRICAO DO CANAL",
        "REG_TRANSCRICAO",
    ):
        assert removido not in fonte
    for presente in ("REG_BOTAO", "X  ENCERRAR", "btn_close", "def _redesenhar_botao"):
        assert presente in fonte

    fake = object.__new__(vo.VoiceOverlay)
    fake._largura, fake._altura = vo.LARGURA, vo.ALTURA
    fake._pil = {
        "cod": vo._fonte_pil("DepartureMono-Regular.otf", 6),
        "cod_p": vo._fonte_pil("DepartureMono-Regular.otf", 5),
        "top": vo._fonte_pil("FasterOne-Regular.ttf", 7),
        "nome": vo._fonte_pil("FasterOne-Regular.ttf", 22),
        "badge": vo._fonte_pil("FasterOne-Regular.ttf", 9),
        "strip": vo._fonte_pil("FasterOne-Regular.ttf", 6),
        "mini": vo._fonte_pil("DepartureMono-Regular.otf", 6),
    }
    assert "avatar_pil" not in fonte
    assert "avatar_alfred" not in fonte
    img = vo.VoiceOverlay._renderizar_estatico(fake)
    assert img.size == (vo.LARGURA, vo.ALTURA)
    ax, ay, aw, ah = fake._reg_avatar
    assert ax >= 0 and ay >= 0 and ax + aw <= vo.LARGURA and ay + ah <= vo.ALTURA
    assert 40 <= aw <= 90 and 40 <= ah <= 90
    assert "ALFRED" in fonte and "VOICE LINK" in fonte


def test_wake_ignora_flag_voice_link_stale(monkeypatch, tmp_path):
    import app.alfred_daemon as mod

    flag = tmp_path / "dados" / "runtime" / "voice_active.flag"
    flag.parent.mkdir(parents=True)
    monkeypatch.setattr(mod, "ROOT", tmp_path)
    flag.write_text("99999999", encoding="utf-8")
    assert mod.AlfredDaemon._voice_link_externo_ativo() is False
    assert not flag.exists()
    flag.write_text(str(os.getpid()), encoding="utf-8")
    assert mod.AlfredDaemon._voice_link_externo_ativo() is True
    assert flag.exists()


def test_app_voz_dedicado_nao_instancia_terminal_neural():
    import app.alfred_voice_ui as vu

    assert issubclass(vu.VoiceOnlyApp, tk.Tk)
    for nome in ("_loop_voice_call", "_abrir_voice_call", "_encerrar_voice_call", "_falar_resposta_voz"):
        assert hasattr(vu.VoiceOnlyApp, nome)
    fonte = (ROOT / "app" / "alfred_voice_ui.py").read_text(encoding="utf-8")
    assert "self.withdraw()" in fonte
    assert "AlfredApp()" not in fonte
    assert "alfred_voice_ui.py" not in fonte.split("if __name__", 1)[0]
    assert "signal.SIGTERM" in fonte
    assert "_instalar_encerramento_limpo" in fonte
    inicio = fonte.index("def destroy(self)")
    fim = fonte.index("def _preparar_voice_call", inicio)
    assert "_marcar_voice_flag(False)" in fonte[inicio:fim]
