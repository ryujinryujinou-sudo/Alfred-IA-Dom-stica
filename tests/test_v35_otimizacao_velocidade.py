from __future__ import annotations

import io
import sys
import threading
import time
import types
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for pasta in (ROOT, ROOT / "nucleo", ROOT / "servicos"):
    if str(pasta) not in sys.path:
        sys.path.insert(0, str(pasta))


def _wav_zeros(segundos: float = 0.2, rate: int = 16000) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.zeros(int(segundos * rate), dtype=np.int16).tobytes())
    return out.getvalue()


def test_ocr_usa_grayscale_por_padrao_e_timeout_configuravel(monkeypatch, tmp_path):
    import tela_alfred as ta
    from PIL import Image

    img_path = tmp_path / "tela.png"
    Image.new("RGB", (1024, 768), (255, 255, 255)).save(img_path)
    visto = {}

    class FakePyTesseract:
        @staticmethod
        def image_to_string(img, lang="por+eng", timeout=None):
            visto["modo"] = img.mode
            visto["tamanho"] = img.size
            visto["lang"] = lang
            visto["timeout"] = timeout
            return "Texto capturado"

    monkeypatch.setattr(ta, "pytesseract", FakePyTesseract())
    monkeypatch.setattr(ta, "ocr_disponivel", lambda: True)
    monkeypatch.setenv("ALFRED_SCREEN_OCR_TIMEOUT_S", "1.25")
    monkeypatch.delenv("ALFRED_OCR_LANG", raising=False)

    assert ta.extrair_texto_ocr(str(img_path)) == "Texto capturado"
    assert visto == {"modo": "L", "tamanho": (1024, 768), "lang": "por", "timeout": 1.25}


def test_ocr_em_timeout_retorna_vazio(monkeypatch, tmp_path):
    import tela_alfred as ta
    from PIL import Image

    img_path = tmp_path / "tela.png"
    Image.new("RGB", (800, 600), (255, 255, 255)).save(img_path)

    class FakePyTesseract:
        @staticmethod
        def image_to_string(img, lang="por", timeout=None):
            raise RuntimeError("Tesseract timeout")

    monkeypatch.setattr(ta, "pytesseract", FakePyTesseract())
    monkeypatch.setattr(ta, "ocr_disponivel", lambda: True)
    assert ta.extrair_texto_ocr(str(img_path)) == ""


def test_captura_e_navegador_rodam_em_paralelo(monkeypatch, tmp_path):
    import tela_alfred as ta

    monkeypatch.setattr(ta, "janela_ativa", lambda: {
        "id": "0x1", "titulo": "Doc - Chrome", "titulo_limpo": "Doc",
        "classe": "Google-chrome", "app": "Chrome", "tipo": "navegador",
    })

    def nav_lenta(pergunta, titulo):
        time.sleep(0.30)
        return {"titulo": "Doc", "url": "https://exemplo.org", "texto": "texto da pagina"}

    def captura_lenta():
        time.sleep(0.30)
        return {"ok": True, "caminho": str(tmp_path / "c.png"), "erro": ""}

    monkeypatch.setattr(ta, "extrair_texto_navegador", nav_lenta)
    monkeypatch.setattr(ta, "capturar_tela_para_contexto", captura_lenta)
    monkeypatch.setattr(ta, "extrair_texto_ocr", lambda caminho: "texto ocr")
    monkeypatch.setattr(ta, "_descricao_visual", lambda *a, **k: "")
    monkeypatch.setenv("ALFRED_SCREEN_CONTEXT_TIMEOUT_S", "2")

    inicio = time.monotonic()
    ctx = ta.capturar_contexto_tela("o que tem na tela?")
    duracao = time.monotonic() - inicio

    assert duracao < 0.55
    assert ctx["texto_pagina"] == "texto da pagina"
    assert ctx["texto_ocr"] == "texto ocr"


def test_captura_respeita_deadline_com_navegador_travado(monkeypatch, tmp_path):
    import tela_alfred as ta

    monkeypatch.setattr(ta, "janela_ativa", lambda: {
        "id": "0x1", "titulo": "Doc - Chrome", "titulo_limpo": "Doc",
        "classe": "Google-chrome", "app": "Chrome", "tipo": "navegador",
    })
    liberar = threading.Event()
    monkeypatch.setattr(ta, "extrair_texto_navegador", lambda pergunta, titulo: liberar.wait(3) and None)
    monkeypatch.setattr(ta, "capturar_tela_para_contexto", lambda: {"ok": True, "caminho": str(tmp_path / "c.png"), "erro": ""})
    monkeypatch.setattr(ta, "extrair_texto_ocr", lambda caminho: "conteudo local")
    monkeypatch.setattr(ta, "_descricao_visual", lambda *a, **k: "")
    monkeypatch.setenv("ALFRED_SCREEN_CONTEXT_TIMEOUT_S", "0.8")

    inicio = time.monotonic()
    try:
        ctx = ta.capturar_contexto_tela("o que tem na tela?")
        duracao = time.monotonic() - inicio
    finally:
        liberar.set()

    assert duracao < 1.2
    assert ctx["texto_ocr"] == "conteudo local"


def test_descricao_visual_recebe_timeout(monkeypatch, tmp_path):
    import tela_alfred as ta

    arquivo = tmp_path / "c.png"
    arquivo.write_bytes(b"x")
    visto = {}

    def analisar(caminho, prompt, timeout=None):
        visto["timeout"] = timeout
        return "Análise visual de c.png:\nDescrição objetiva da tela."

    fake_visao = types.SimpleNamespace(
        modelo_visao_disponivel=lambda: "moondream",
        analisar_imagem=analisar,
    )
    monkeypatch.setitem(sys.modules, "visao_alfred", fake_visao)
    monkeypatch.setenv("ALFRED_SCREEN_VISION_TIMEOUT_S", "0.75")

    resultado = ta._descricao_visual(str(arquivo), "O que aparece na imagem?")
    assert resultado == "Descrição objetiva da tela."
    assert visto["timeout"] == 0.75


def test_pesquisa_web_da_tela_respeita_timeout_e_usa_sintese_local(monkeypatch):
    import tela_alfred as ta

    ctx = {
        "ok": True, "app": "Google Chrome", "titulo": "Fotossíntese – Biologia",
        "url": "https://exemplo.org/foto", "texto_pagina": "A fotossíntese ocorre nos cloroplastos.",
        "texto_ocr": "", "descricao_visual": "", "caminho_captura": "",
        "resumo": "Janela ativa: Fotossíntese (aplicativo: Google Chrome).",
        "limitacao": "",
    }
    monkeypatch.setattr(ta, "capturar_contexto_tela", lambda pergunta="", **k: ctx)
    liberar = threading.Event()

    def pesquisa_travada(*args, **kwargs):
        liberar.wait(3)
        return "resposta tardia"

    monkeypatch.setattr("pesquisa_web_alfred.responder_pesquisa_web", pesquisa_travada)
    monkeypatch.setattr(ta, "_sintetizar_resposta_tela", lambda pergunta, ctx, para_voz=False: "Síntese local rápida")
    monkeypatch.setenv("ALFRED_SCREEN_WEB_TIMEOUT_S", "0.3")

    inicio = time.monotonic()
    try:
        resp = ta.responder_sobre_tela("Olha minha tela e me explique fotossíntese", origem="voice")
        duracao = time.monotonic() - inicio
    finally:
        liberar.set()

    assert duracao < 0.9
    assert resp == "Síntese local rápida"


def test_sintese_da_tela_respeita_prazo_total_e_cai_no_extrativo(monkeypatch):
    import tela_alfred as ta

    ctx = {
        "ok": True, "app": "Bloco de Notas", "titulo": "Notas",
        "url": "", "texto_pagina": "", "texto_ocr": "Conteúdo legível da nota",
        "descricao_visual": "", "caminho_captura": "",
        "resumo": "Janela ativa: Notas (aplicativo: Bloco de Notas).",
        "limitacao": "",
    }
    monkeypatch.setattr(ta, "capturar_contexto_tela", lambda pergunta="", **k: ctx)
    liberar = threading.Event()

    def sintese_travada(*args, **kwargs):
        liberar.wait(3)
        return "tarde demais"

    monkeypatch.setattr(ta, "_sintetizar_resposta_tela", sintese_travada)
    monkeypatch.setenv("ALFRED_SCREEN_RESPONSE_TIMEOUT_S", "0.5")

    inicio = time.monotonic()
    try:
        resp = ta.responder_sobre_tela("Olhe isso", origem="voice")
        duracao = time.monotonic() - inicio
    finally:
        liberar.set()

    assert duracao < 1.0
    assert "Notas" in resp


def test_status_voz_rapido_e_leve(monkeypatch):
    import voz_alfred as vz

    monkeypatch.delenv("ALFRED_STT_MODEL", raising=False)
    inicio = time.monotonic()
    status = vz.status_voz(rapido=True)
    duracao = time.monotonic() - inicio

    assert duracao < 0.75
    assert set(status["dependencias"]) >= {"sounddevice", "av", "faster_whisper", "piper"}
    assert "stt_pronto" in status and "av_compativel" in status


def test_preparar_voice_call_sessao_encaminha_rapido(monkeypatch):
    import ferramentas_alfred as fa
    import voz_alfred as vz

    visto = {}

    def status_fake(rapido=False):
        visto["rapido"] = rapido
        return {"ok": True, "microfone": True, "vad": True, "stt": True, "tts": True}

    monkeypatch.setattr(vz, "status_voz", status_fake)
    status = fa.preparar_voice_call_sessao(canal="desktop_voice_call", idioma="pt-BR", rapido=True)
    assert visto["rapido"] is True
    assert status["canal"] == "desktop_voice_call"


def test_voice_ui_usa_preflight_rapido():
    codigo = (ROOT / "app" / "alfred_voice_ui.py").read_text(encoding="utf-8")
    assert "preparar_voice_call_sessao(canal=\"desktop_voice_call\", idioma=\"pt-BR\", rapido=True)" in codigo
    assert "AlfredApp()" not in codigo


def test_loop_voz_carrega_tts_antes_e_stt_em_segundo_plano(monkeypatch):
    import alfred
    import voz_alfred

    monkeypatch.setenv("ALFRED_VOICE_GREETING", "Olá, Perfil Teste")
    stop = threading.Event()
    liberar_stt = threading.Event()
    stt_pronto = threading.Event()
    eventos = []
    estado_saudacao = {}

    class EngineFake:
        def precarregar_tts(self):
            self.tts = True
            eventos.append("tts")

        def precarregar_stt(self):
            liberar_stt.wait(2)
            self.stt = True
            eventos.append("stt")
            stt_pronto.set()

        def gravar_ate_silencio(self, **_kwargs):
            app.stop.set()
            return b""

        def parar_reproducao(self):
            pass

    engine = EngineFake()

    class AppFake:
        _voice_call_stop = stop
        _voice_overlay = None
        _voice_engine = None
        _voice_engine_prewarm = None

        def __init__(self):
            self.stop = stop
            self.engine = engine

        def _set_voice_status(self, texto, cor):
            pass

        def _append_voice_transcript(self, origem, texto):
            pass

        def _registrar_metrica_voz(self, nome, duracao=None, sucesso=True, **detalhes):
            pass

        def _falar_resposta_voz(self, _engine, _overlay, texto, _stop):
            estado_saudacao["texto"] = texto
            estado_saudacao["tts"] = getattr(engine, "tts", False)
            estado_saudacao["stt"] = getattr(engine, "stt", False)

    monkeypatch.setattr(voz_alfred, "AlfredVoice", lambda: engine)

    try:
        alfred.AlfredApp._loop_voice_call(AppFake())
    finally:
        liberar_stt.set()

    assert stt_pronto.wait(2.0)
    assert estado_saudacao == {"texto": "Olá, Perfil Teste", "tts": True, "stt": False}
    assert eventos[:2] == ["tts", "stt"]


def test_latencia_rapida_usa_cliente_com_timeout_e_contexto_menor(monkeypatch):
    import latencia_alfred as lat

    visto = {}

    class FakeClient:
        def __init__(self, timeout=None, **_kwargs):
            visto["timeout"] = timeout

        def chat(self, **kwargs):
            visto["options"] = kwargs["options"]
            return {"message": {"content": "Oi!"}}

    class FakeOllama:
        Client = FakeClient

        @staticmethod
        def list():
            return {"models": [{"model": "qwen2.5-coder:7b"}]}

    monkeypatch.setattr(lat, "ollama", FakeOllama())
    monkeypatch.delenv("ALFRED_FAST_NUM_CTX", raising=False)
    monkeypatch.delenv("ALFRED_FAST_NUM_PREDICT", raising=False)
    monkeypatch.setenv("ALFRED_FAST_TIMEOUT_S", "12.5")

    resultado = lat.responder_rapido("oi")
    assert resultado is not None and resultado[0] == "Oi!"
    assert visto["timeout"] == 12.5
    assert visto["options"]["num_ctx"] == 2048
    assert visto["options"]["num_predict"] == 96


def test_orquestrador_roteia_analise_de_tela_no_chat_gui(monkeypatch):
    import multitarefa_alfred_2 as mt
    import tela_alfred as ta

    class RuntimeFake:
        started = True

        def __init__(self):
            self.eventos = []

        def start(self):
            return None

        def publish(self, nome, **payload):
            self.eventos.append((nome, payload))
            return payload

    visto = {}

    def responder_tela(pergunta, origem="voice", para_voz=None):
        visto["pergunta"] = pergunta
        visto["origem"] = origem
        return "Resposta direta da tela."

    monkeypatch.setattr(ta, "precisa_contexto_tela", lambda texto, origem="gui": True)
    monkeypatch.setattr(ta, "responder_sobre_tela", responder_tela)
    monkeypatch.setattr(mt.ollama, "chat", lambda **kwargs: (_ for _ in ()).throw(AssertionError("não deveria chamar LLM")))

    orq = mt.OrquestradorMultitarefaAlfred(runtime=RuntimeFake())
    done = threading.Event()
    chunks = []
    resultados = []

    def on_done(texto, duracao, sucesso):
        resultados.append((texto, sucesso))
        done.set()

    try:
        orq.submeter_chat("Olhe isso", [], on_chunk=chunks.append, on_done=on_done, origem="gui")
        assert done.wait(5.0)
    finally:
        for pool in (orq._pool_chat, orq._pool_code, orq._pool_pesquisa):
            pool.shutdown(wait=True, cancel_futures=True)

    assert visto == {"pergunta": "Olhe isso", "origem": "gui"}
    assert chunks == ["Resposta direta da tela."]
    assert resultados == [("Resposta direta da tela.", True)]
