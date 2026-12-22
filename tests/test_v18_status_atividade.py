from __future__ import annotations

import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_frases_de_atividade_por_tipo_de_solicitacao():
    from status_alfred import classificar_solicitacao, detalhe_atividade, sequencia_atividade

    pesquisa = sequencia_atividade("Alfred, pesquise sobre computação quântica")
    assert classificar_solicitacao("Alfred, pesquise sobre computação quântica") == "pesquisa"
    assert "Alfred está buscando fontes" in pesquisa
    assert "Alfred está pesquisando" in pesquisa
    assert "Alfred está lendo as fontes" in pesquisa
    assert any("Alfred está dissertando sobre computação quântica" in f for f in pesquisa)

    codigo = sequencia_atividade("Crie um script em python para ordenar dados")
    assert classificar_solicitacao("Crie um script em python para ordenar dados") == "codigo"
    assert "Alfred está digitando código" in codigo
    assert "Alfred está revisando o código" in codigo

    dissertando = sequencia_atividade("Alfred, me explique a fotossíntese")
    assert classificar_solicitacao("Alfred, me explique a fotossíntese") == "dissertando"
    assert any("Alfred está dissertando sobre a fotossíntese" in f for f in dissertando)

    tela = sequencia_atividade("olha minha tela e me explica")
    assert classificar_solicitacao("olha minha tela e me explica") == "tela"
    assert tela[0] == "Alfred está olhando a tela"
    assert "captura" in detalhe_atividade("olha minha tela e me explica").lower()

    conversa = sequencia_atividade("Olá, tudo bem?")
    assert conversa[0] == "Alfred está pensando"
    assert "Alfred está preparando a resposta" in conversa


def test_extrair_tema_remove_comandos_e_wake_word():
    from status_alfred import extrair_tema, sequencia_atividade

    assert extrair_tema("Alfred, me explique a fotossíntese") == "a fotossíntese"
    assert extrair_tema("O que é computação quântica?") == "computação quântica"
    assert extrair_tema("Qual a diferença entre mitose e meiose?") == "mitose e meiose"
    assert "Alfred está dissertando sobre mitose e meiose" in sequencia_atividade(
        "Qual a diferença entre mitose e meiose?"
    )


def test_animacao_dos_pontinhos_estavel():
    from status_alfred import frase_com_animacao

    assert frase_com_animacao("Alfred está pensando", 0) == "Alfred está pensando."
    assert frase_com_animacao("Alfred está pensando...", 1) == "Alfred está pensando.."
    assert frase_com_animacao("Alfred está pensando…", 2) == "Alfred está pensando..."
    assert frase_com_animacao("Alfred está pensando", 3) == "Alfred está pensando."
    assert frase_com_animacao("", 0) == ""


def test_classificador_feedback_voz_usa_frases_dinamicas():
    import alfred

    feedback, detalhe = alfred.AlfredApp._classificar_feedback_voz("olha minha tela e me explica")
    assert "tela" in feedback.lower() and "Alfred está" in feedback
    assert "captura" in detalhe.lower()

    feedback, detalhe = alfred.AlfredApp._classificar_feedback_voz("crie um script em python")
    assert feedback.startswith("Alfred está")
    assert "programação" in detalhe.lower()


def test_overlay_ajusta_texto_longo_sem_transbordar():
    from PIL import Image, ImageDraw
    from interface.voice_overlay_alfred import _ajustar_texto_pil, _fonte_pil

    img = Image.new("RGB", (200, 40), "#070104")
    draw = ImageDraw.Draw(img)
    fonte = _fonte_pil("FasterOne-Regular.ttf", 28)
    texto, ajustada = _ajustar_texto_pil(
        draw,
        "Alfred está dissertando sobre computação quântica e inteligência artificial...",
        140,
        [fonte],
    )
    assert texto.endswith("…")
    assert draw.textlength(texto, font=ajustada) <= 140


class _FakeLabel:
    def __init__(self):
        self.text = ""
        self.cor = None
        self.visible = False

    def configure(self, **kwargs):
        if "text" in kwargs:
            self.text = kwargs["text"]
        if "text_color" in kwargs:
            self.cor = kwargs["text_color"]

    def grid(self):
        self.visible = True

    def grid_remove(self):
        self.visible = False


class _FakeApp:
    def __init__(self):
        self.lbl_status_ia = _FakeLabel()
        self._status_ia_token = 0
        self._status_ia_after = None
        self._status_ia_frases = []
        self._status_ia_inicio = 0.0
        self.after_calls = []

    def after(self, ms, callback):
        self.after_calls.append((ms, callback))
        return len(self.after_calls)

    def after_cancel(self, _ident):
        pass


def _instalar_metodos_status(app):
    import alfred

    for nome in ("_mostrar_status_ia", "_iniciar_status_ia", "_passo_status_ia", "_finalizar_status_ia"):
        setattr(app, nome, getattr(alfred.AlfredApp, nome).__get__(app, type(app)))


def test_ui_do_terminal_neural_anima_frases_e_limpa_ao_terminar():
    import alfred

    app = _FakeApp()
    _instalar_metodos_status(app)
    alfred.AlfredApp._iniciar_status_ia(app, "Crie um script em python para ordenar dados")
    assert app.lbl_status_ia.visible
    assert app.lbl_status_ia.text.startswith("Alfred está pensando")
    assert app.lbl_status_ia.cor == alfred.CP_AQUA

    app._status_ia_inicio = time.monotonic() - 2.4
    app._passo_status_ia(app._status_ia_token)
    assert app.lbl_status_ia.text.startswith("Alfred está digitando código")

    app._finalizar_status_ia(True)
    assert app.lbl_status_ia.visible
    assert app.lbl_status_ia.text == "Alfred está pronto"
    callback_ocultar = app.after_calls[-1][1]
    callback_ocultar()
    assert not app.lbl_status_ia.visible


def test_ui_do_terminal_neural_mostra_erro():
    app = _FakeApp()
    _instalar_metodos_status(app)
    app._finalizar_status_ia(False)
    assert app.lbl_status_ia.text == "Alfred encontrou um problema"
    assert app.lbl_status_ia.cor == "#C5003C"


def test_alfred_ui_e_voz_integrados_as_frases():
    codigo = (ROOT / "alfred.py").read_text(encoding="utf-8")
    assert "lbl_status_ia" in codigo
    assert "self._iniciar_status_ia(msg)" in codigo
    assert "self._finalizar_status_ia(sucesso)" in codigo
    assert "frases_status = sequencia_atividade(texto)" in codigo
    assert "frase_com_animacao(frases_status[indice], passo)" in codigo
