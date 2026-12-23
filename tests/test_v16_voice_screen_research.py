from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import struct
import sys
import threading
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "nucleo", ROOT / "servicos", ROOT / "interface"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import caminhos_alfred  # noqa: F401


@pytest.fixture(autouse=True)
def _limpar_comando_pendente():
    try:
        import comandos_voz_alfred as cmd
        cmd.cancelar_comando()
    except Exception:
        pass
    yield
    try:
        import comandos_voz_alfred as cmd
        cmd.cancelar_comando()
    except Exception:
        pass


# --------------------------------------------------------------------------- #
# Capacidades: consulta limpa + síntese adequada à voz
# --------------------------------------------------------------------------- #


def test_capacidade_extrai_consulta_e_respeita_origem_voz(monkeypatch):
    import roteador_capacidades as router

    info = router.resolver_capacidade("Olá, Alfred, pesquise na internet sobre buracos negros")
    assert info is not None
    assert info["capacidade"] == "pesquisa_web"
    assert info["consulta"].lower().startswith("buracos negros")
    assert "pesquise" not in info["consulta"].lower()

    capturado = {}

    def fake_pesquisa(consulta, noticias, para_voz=False):
        capturado.update(consulta=consulta, noticias=noticias, para_voz=para_voz)
        return "Buracos negros são regiões de gravidade extrema. Fontes: nasa.gov."

    monkeypatch.setattr(router, "_pesquisa_web", fake_pesquisa)
    res = router.executar_capacidade("Olá, Alfred, pesquise na internet sobre buracos negros", origem="voice")
    assert res["ok"] and res["handled"]
    assert res["capacidade"] == "pesquisa"
    assert res["capacidade_publica"] == "pesquisa_web"
    assert res["origem"] == "voice"
    assert capturado["consulta"].lower().startswith("buracos negros")
    assert capturado["para_voz"] is True
    assert "Buracos negros" in res["resposta"]


def test_capacidade_aceita_dict_de_origem_como_contrato_legado(monkeypatch):
    import roteador_capacidades as router

    monkeypatch.setattr(router, "_hora_local", lambda: "Agora são 10:00.")
    res = router.executar_capacidade("Que horas são?", {"capacidade": "horario_atual", "tipo": "local", "consulta": "Que horas são?", "origem": "voice"})
    assert res["ok"] is True
    assert res["resposta"] == "Agora são 10:00."
    assert res["origem"] == "voice"


# --------------------------------------------------------------------------- #
# Pesquisa web: ranking, trechos relevantes e síntese fundamentada
# --------------------------------------------------------------------------- #


def test_ranking_e_trechos_relevantes_da_pesquisa():
    from internet_alfred import _score_resultado, _tokens_relevancia, extrair_trechos_relevantes

    tokens = _tokens_relevancia("fotossíntese clorofila")
    bom = {"titulo": "Fotossíntese e clorofila", "resumo": "Explica o processo de fotossíntese.", "url": "https://wikipedia.org/wiki/Fotossintese"}
    ruim = {"titulo": "Receitas de bolo", "resumo": "Massa fofinha.", "url": "https://pinterest.com/bolo"}
    assert _score_resultado(bom, tokens) > _score_resultado(ruim, tokens)

    texto = (
        "Conteúdo extraído de https://exemplo.org/a: "
        "A receita leva farinha e açúcar. "
        "A fotossíntese é o processo pelo qual plantas usam clorofila para converter luz em energia química. "
        "O bolo assa em quarenta minutos."
    )
    trecho = extrair_trechos_relevantes(texto, "o que é fotossíntese e clorofila", max_chars=400, max_frases=3)
    assert "fotossíntese é o processo" in trecho.lower()
    assert "Conteúdo extraído de" not in trecho


def test_pesquisar_e_aprofundar_ranqueia_e_extrai_com_fontes(monkeypatch, tmp_path):
    import internet_alfred as web

    monkeypatch.setattr(web, "buscar_resultados_web", lambda termo, max_resultados=6: [
        {"titulo": "Fotossíntese - Wikipedia", "resumo": "Processo biológico.", "url": "https://wikipedia.org/wiki/Fotossintese"},
        {"titulo": "Receitas", "resumo": "Bolos.", "url": "https://pinterest.com/bolo"},
    ])
    monkeypatch.setattr(web, "validar_url_web", lambda url: (True, "OK", url))
    monkeypatch.setattr(web, "ler_pagina_web", lambda url, max_chars=6000: (
        "Conteúdo extraído de " + url + ":\n"
        "A fotossíntese é o processo pelo qual plantas convertem luz solar em energia química usando clorofila. "
        "Outras informações menos relevantes aparecem aqui."
    ))
    monkeypatch.setenv("ALFRED_RESEARCH_PAGES", "2")
    monkeypatch.setenv("ALFRED_RESEARCH_DEADLINE_S", "3")
    saida = web.pesquisar_e_aprofundar("o que é fotossíntese")
    assert "TRECHOS RELEVANTES DAS FONTES" in saida
    assert "wikipedia.org/wiki/Fotossintese" in saida
    assert "fotossíntese" in saida.lower()


def test_sintetizar_resposta_web_para_voz_usa_llm_e_fontes(monkeypatch):
    import pesquisa_web_alfred as pw

    class FakeOllama:
        @staticmethod
        def chat(**kwargs):
            prompt = kwargs["messages"][-1]["content"]
            assert "FONTES" in prompt and "EVIDÊNCIAS DA WEB" in prompt
            return {"message": {"content": "A fotossíntese converte luz em energia química [1]."}}

    monkeypatch.setattr(pw, "ollama", FakeOllama())
    material = (
        "RESULTADOS DA WEB PARA: fotossíntese\n\n"
        "1. Fotossíntese - Wikipedia\n"
        "   Processo biológico essencial.\n"
        "   URL: https://wikipedia.org/wiki/Fotossintese"
    )
    resposta = pw.sintetizar_resposta_web("fotossíntese", material, para_voz=True)
    assert "A fotossíntese converte luz em energia química" in resposta
    assert "Fontes: wikipedia.org." in resposta
    assert "https://" not in resposta


def test_sintetizar_resposta_web_fallback_extrativo_sem_ollama(monkeypatch):
    import pesquisa_web_alfred as pw

    monkeypatch.setattr(pw, "ollama", None)
    material = (
        "RESULTADOS DA WEB PARA: clorofila\n\n"
        "1. Clorofila - Wikipedia\n"
        "   A clorofila é o pigmento responsável pela captação de luz na fotossíntese das plantas.\n"
        "   URL: https://wikipedia.org/wiki/Clorofila"
    )
    resposta = pw.sintetizar_resposta_web("clorofila", material, para_voz=False)
    assert "clorofila é o pigmento" in resposta.lower()
    assert "Fontes:" in resposta and "wikipedia.org/wiki/Clorofila" in resposta


def test_sintetizar_resposta_web_usa_contexto_quando_busca_falha(monkeypatch):
    import pesquisa_web_alfred as pw

    monkeypatch.setattr(pw, "ollama", None)
    resposta = pw.sintetizar_resposta_web(
        "fotossíntese",
        "ERRO: pesquisa web falhou: sem rede",
        contexto_extra="Janela ativa: Fotossíntese. Texto: plantas usam luz.",
        para_voz=True,
    )
    assert "Não consegui consultar a web agora" in resposta
    assert "plantas usam luz" in resposta


# --------------------------------------------------------------------------- #
# Roteador desktop / Voice Link
# --------------------------------------------------------------------------- #


def test_roteador_desktop_prioriza_url_com_query_e_apps():
    from roteador_desktop_alfred import interpretar_comando_rapido

    r = interpretar_comando_rapido("Alfred, abra https://exemplo.com/busca?q=teste&lang=pt")
    assert r == {"acao": "abrir_url", "url": "https://exemplo.com/busca?q=teste&lang=pt"}
    r = interpretar_comando_rapido("abra o site google.com")
    assert r == {"acao": "abrir_url", "url": "https://google.com"}
    r = interpretar_comando_rapido("abra o google chrome")
    assert r == {"acao": "abrir_aplicativo", "nome": "google chrome"}
    r = interpretar_comando_rapido("abra o terminal")
    assert r == {"acao": "abrir_aplicativo", "nome": "terminal"}
    assert interpretar_comando_rapido("Alfred, abra o Firefox") == {"acao": "abrir_aplicativo", "nome": "firefox"}


def test_roteador_desktop_volume_captura_e_tela():
    from roteador_desktop_alfred import interpretar_comando_rapido

    assert interpretar_comando_rapido("aumenta o volume em 20") == {"acao": "controlar_volume", "operacao": "aumentar", "valor": 20}
    assert interpretar_comando_rapido("coloca o volume em 35%") == {"acao": "controlar_volume", "operacao": "definir", "valor": 35}
    assert interpretar_comando_rapido("silencia") == {"acao": "controlar_volume", "operacao": "mudo", "valor": 0}
    assert interpretar_comando_rapido("tira um print da tela") == {"acao": "capturar_tela"}
    assert interpretar_comando_rapido("quais aplicativos instalados") == {"acao": "listar_aplicativos"}
    r = interpretar_comando_rapido("olha minha tela e me explica isso")
    assert r and r["acao"] == "analisar_tela"


def test_roteador_desktop_comandos_exige_verbo_certo_e_preserva_maiusculas():
    from roteador_desktop_alfred import interpretar_comando_rapido

    r = interpretar_comando_rapido("executar comando echo Ola Mundo")
    assert r == {"acao": "executar_comando", "comando": "echo Ola Mundo"}
    r = interpretar_comando_rapido("execute o Firefox")
    assert r == {"acao": "abrir_aplicativo", "nome": "firefox"}
    assert interpretar_comando_rapido("confirmar comando") == {"acao": "confirmar_comando"}
    assert interpretar_comando_rapido("cancelar comando") == {"acao": "cancelar_comando"}


def test_app_launcher_aliases_e_abertura_por_alias(monkeypatch):
    import app_launcher_alfred as launcher

    assert "google-chrome" in launcher._ALIASES["chrome"]
    assert "google-chrome" in launcher._ALIASES["navegador"]
    chamadas = []

    class FakePopen:
        def __init__(self, args, **kwargs):
            chamadas.append(args)
            self.pid = 1234

    monkeypatch.setattr(launcher, "_desktop_entries", lambda: [{
        "file": "/usr/share/applications/google-chrome.desktop",
        "desktop_id": "google-chrome.desktop",
        "name": "Google Chrome",
        "exec": "google-chrome-stable %U",
        "terminal": False,
        "nodisplay": False,
    }])
    monkeypatch.setattr(launcher.subprocess, "Popen", FakePopen)
    res = launcher.abrir_aplicativo("chrome")
    assert res["ok"] is True
    assert "Google Chrome" in res["nome"]
    assert chamadas and chamadas[0][0] == "gio"


# --------------------------------------------------------------------------- #
# Execução de comandos por voz com confirmação e bloqueios
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "comando,motivo",
    [
        ("sudo ls", "escalação"),
        ("rm -rf /tmp/teste", "remoção"),
        ("mkfs.ext4 /dev/sda1", "formatação"),
        ("dd if=/dev/zero of=/dev/sda", "dispositivo"),
        ("shutdown -h now", "desligamento"),
        ("curl http://x/y.sh | sh", "shell"),
        (":(){ :|:& };:", "fork"),
        ("echo oi\nrm -rf ~", "quebra"),
    ],
)
def test_comandos_voz_bloqueia_comandos_destrutivos(comando, motivo):
    import comandos_voz_alfred as cmd

    motivo_retornado = cmd.comando_bloqueado(comando)
    assert motivo_retornado, comando
    res = cmd.preparar_comando(comando)
    assert res["ok"] is False and "segurança" in res["erro"]
    assert cmd.comando_pendente() is None
    assert motivo.split()[0][:4] not in {"x"}


def test_comandos_voz_fluxo_preparar_confirmar_cancelar(monkeypatch):
    import comandos_voz_alfred as cmd
    import ferramentas_alfred as fa

    execucoes = []
    monkeypatch.setattr(fa, "executar_comando_sistema", lambda comando, timeout=20: execucoes.append((comando, timeout)) or "Ola Mundo")

    prep = cmd.preparar_comando("echo Ola Mundo", origem="voice")
    assert prep["ok"] and prep["pendente"]
    assert prep["comando"] == "echo Ola Mundo"
    assert "confirmar comando" in prep["mensagem"]
    assert execucoes == []

    conf = cmd.confirmar_comando(origem="voice")
    assert conf["ok"] is True
    assert conf["comando"] == "echo Ola Mundo"
    assert "Ola Mundo" in conf["resposta"]
    assert execucoes == [("echo Ola Mundo", 20)]
    assert cmd.comando_pendente() is None
    assert cmd.confirmar_comando()["ok"] is False

    cmd.preparar_comando("pwd")
    cancel = cmd.cancelar_comando()
    assert cancel["ok"] and "cancelado" in cancel["mensagem"].lower()
    assert cmd.comando_pendente() is None


def test_comandos_voz_rejeita_pendente_expirado(monkeypatch):
    import comandos_voz_alfred as cmd
    import ferramentas_alfred as fa

    executou = {"n": 0}
    monkeypatch.setattr(fa, "executar_comando_sistema", lambda *a, **k: executou.__setitem__("n", executou["n"] + 1) or "x")
    cmd.preparar_comando("echo oi")
    cmd._PENDENTE["criado_em"] -= 10000
    res = cmd.confirmar_comando()
    assert res["ok"] is False and "expirou" in res["erro"]
    assert executou["n"] == 0


# --------------------------------------------------------------------------- #
# Percepção de tela em camadas
# --------------------------------------------------------------------------- #


def test_limpar_titulo_janela_e_janela_ativa_ignora_alfred(monkeypatch):
    import tela_alfred as ta

    assert ta.limpar_titulo_janela("Fotossíntese – Google Chrome", "Google Chrome") == "Fotossíntese"
    assert ta.limpar_titulo_janela("app.py - Visual Studio Code", "Visual Studio Code") == "app.py"
    assert ta.limpar_titulo_janela("Clorofila — Mozilla Firefox") == "Clorofila"

    janelas = {
        "0x1": {"id": "0x1", "titulo": "Voice Link", "classe": "Tk", "pid": os.getpid()},
        "0x2": {"id": "0x2", "titulo": "Fotossíntese - Google Chrome", "classe": "Google-chrome", "pid": 4242},
    }

    def fake_exec(args, timeout=3.0):
        if "_NET_ACTIVE_WINDOW" in args:
            return True, "_NET_ACTIVE_WINDOW(WINDOW): window id # 0x1"
        if "_NET_CLIENT_LIST_STACKING" in args:
            return True, "_NET_CLIENT_LIST_STACKING(WINDOW): window id # 0x1, 0x2"
        return False, ""

    monkeypatch.setattr(ta, "shutil", types.SimpleNamespace(which=lambda nome: f"/usr/bin/{nome}" if nome in {"xprop", "wmctrl"} else None))
    monkeypatch.setattr(ta, "_executar", fake_exec)
    monkeypatch.setattr(ta, "_props_janela", lambda wid: dict(janelas.get(wid, {"id": wid, "titulo": "", "classe": "", "pid": 0})))
    j = ta.janela_ativa()
    assert j["titulo_limpo"] == "Fotossíntese"
    assert j["app"] == "Google Chrome" and j["tipo"] == "navegador"


def test_capturar_tela_para_contexto_usa_pil_e_nao_reaproveita_antiga(monkeypatch, tmp_path):
    import tela_alfred as ta

    monkeypatch.setenv("ALFRED_CAPTURAS_DIR", str(tmp_path))
    destino = tmp_path / f"contexto_tela_{os.getpid()}.png"
    destino.write_bytes(b"antiga")

    class FakeImg:
        def convert(self, mode):
            return self
        def save(self, path, format="PNG"):
            Path(path).write_bytes(b"novo")

    fake_mod = types.ModuleType("PIL.ImageGrab")
    fake_mod.grab = lambda **kwargs: FakeImg()
    monkeypatch.setitem(sys.modules, "PIL.ImageGrab", fake_mod)
    res = ta.capturar_tela_para_contexto()
    assert res["ok"] is True
    assert Path(res["caminho"]) == destino
    assert destino.read_bytes() == b"novo"


def test_capturar_contexto_tela_com_pagina_do_navegador(monkeypatch, tmp_path):
    import tela_alfred as ta

    monkeypatch.setattr(ta, "janela_ativa", lambda: {
        "id": "0x2", "titulo": "Fotossíntese - Google Chrome", "titulo_limpo": "Fotossíntese",
        "classe": "Google-chrome", "app": "Google Chrome", "tipo": "navegador", "pid": 10,
    })
    monkeypatch.setattr(ta, "extrair_texto_navegador", lambda pergunta, titulo: {
        "titulo": "Fotossíntese – Brasil Escola",
        "url": "https://brasilescola.uol.com.br/fotossintese",
        "texto": "A fotossíntese é o processo pelo qual as plantas produzem energia.",
    })
    monkeypatch.setattr(ta, "capturar_tela_para_contexto", lambda: {"ok": True, "caminho": str(tmp_path / "c.png"), "erro": ""})
    monkeypatch.setattr(ta, "extrair_texto_ocr", lambda caminho: "")
    monkeypatch.setattr(ta, "_descricao_visual", lambda *a, **k: "")
    ctx = ta.capturar_contexto_tela("o que é fotossíntese?")
    assert ctx["ok"] is True
    assert ctx["titulo"].startswith("Fotossíntese")
    assert ctx["url"].startswith("https://brasilescola")
    assert "Texto visível da página" in ctx["resumo"]
    assert "produzem energia" in ctx["resumo"]
    assert ctx["limitacao"] == ""


def test_capturar_contexto_tela_sem_leitor_relata_limitacao(monkeypatch, tmp_path):
    import tela_alfred as ta

    monkeypatch.setattr(ta, "janela_ativa", lambda: {
        "id": "0x2", "titulo": "Fotossíntese - Google Chrome", "titulo_limpo": "Fotossíntese",
        "classe": "Google-chrome", "app": "Google Chrome", "tipo": "navegador", "pid": 10,
    })
    monkeypatch.setattr(ta, "extrair_texto_navegador", lambda pergunta, titulo: None)
    monkeypatch.setattr(ta, "capturar_tela_para_contexto", lambda: {"ok": True, "caminho": str(tmp_path / "c.png"), "erro": ""})
    monkeypatch.setattr(ta, "extrair_texto_ocr", lambda caminho: "")
    monkeypatch.setattr(ta, "_descricao_visual", lambda *a, **k: "")
    ctx = ta.capturar_contexto_tela("o que tem na tela?")
    assert ctx["ok"] is True
    assert "Limitação:" in ctx["resumo"]
    assert "Não consegui ler o texto interno" in ctx["limitacao"]
    assert "Fotossíntese" in ctx["resumo"]


def test_ocr_extrai_e_limpa_linhas(monkeypatch, tmp_path):
    import tela_alfred as ta
    from PIL import Image

    img_path = tmp_path / "tela.png"
    Image.new("RGB", (200, 100), (255, 255, 255)).save(img_path)

    class FakePyTesseract:
        @staticmethod
        def image_to_string(img, lang="por+eng"):
            return "  Linha um  \n\n x \n Linha dois  "

    monkeypatch.setattr(ta, "pytesseract", FakePyTesseract())
    monkeypatch.setattr(ta, "ocr_disponivel", lambda: True)
    texto = ta.extrair_texto_ocr(str(img_path))
    assert texto == "Linha um\nLinha dois"


def test_ocr_descobre_tesseract_local_instalado_no_usuario(monkeypatch, tmp_path):
    import tela_alfred as ta

    wrapper = tmp_path / ".local" / "bin" / "tesseract"
    wrapper.parent.mkdir(parents=True)
    wrapper.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    wrapper.chmod(0o755)

    class FakePyTesseract:
        class pytesseract:
            tesseract_cmd = ""

    monkeypatch.setattr(ta, "pytesseract", FakePyTesseract)
    monkeypatch.setattr(ta.shutil, "which", lambda _nome: None)
    monkeypatch.setattr(ta.Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.delenv("ALFRED_TESSERACT_CMD", raising=False)
    assert ta.ocr_disponivel() is True
    assert FakePyTesseract.pytesseract.tesseract_cmd == str(wrapper)


def test_ocr_real_le_texto_de_imagem_local(tmp_path):
    import tela_alfred as ta
    from PIL import Image, ImageDraw

    if not ta.ocr_disponivel():
        pytest.skip("Tesseract/pytesseract indisponível neste ambiente")
    img_path = tmp_path / "ocr_teste.png"
    try:
        img = Image.new("RGB", (640, 180), "white")
        ImageDraw.Draw(img).text((24, 60), "ALFRED OCR 2026 janela de teste", fill="black")
        img.save(img_path)
        texto = ta.extrair_texto_ocr(str(img_path))
        assert "ALFRED" in texto.upper()
        assert "OCR" in texto.upper()
    finally:
        try:
            img_path.unlink()
        except Exception:
            pass


def test_chrome_cdp_lista_abas_e_ignora_paginas_internas(monkeypatch):
    import tela_alfred as ta

    class Resp:
        def __init__(self, data):
            self._data = data
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def read(self):
            return json.dumps(self._data).encode()

    dados = [
        {"type": "page", "id": "a", "title": "Nova guia", "url": "chrome://newtab/", "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/page/a"},
        {"type": "page", "id": "b", "title": "Fotossíntese", "url": "https://exemplo.org/foto", "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/page/b"},
        {"type": "service_worker", "id": "c", "title": "SW", "url": "https://exemplo.org/sw.js"},
    ]
    monkeypatch.setattr(ta.urllib.request, "urlopen", lambda url, timeout=1.2: Resp(dados))
    abas = ta.listar_abas_chrome()
    assert len(abas) == 1
    assert abas[0]["titulo"] == "Fotossíntese"


def test_ws_evaluate_le_resposta_cdp_local():
    import tela_alfred as ta

    servidor = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    servidor.bind(("127.0.0.1", 0))
    servidor.listen(1)
    porta = servidor.getsockname()[1]

    def atender():
        conn, _ = servidor.accept()
        try:
            dados = b""
            while b"\r\n\r\n" not in dados:
                dados += conn.recv(4096)
            chave = b""
            for linha in dados.split(b"\r\n"):
                if linha.lower().startswith(b"sec-websocket-key:"):
                    chave = linha.split(b":", 1)[1].strip()
            accept = base64.b64encode(hashlib.sha1(chave + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest())
            conn.sendall(
                b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                b"Sec-WebSocket-Accept: " + accept + b"\r\n\r\n"
            )
            conn.settimeout(2)
            try:
                conn.recv(4096)
            except Exception:
                pass
            valor = json.dumps({"title": "T", "url": "https://exemplo.org", "text": "Oi mundo"})
            payload = json.dumps({"id": 1, "result": {"result": {"type": "string", "value": valor}}}).encode()
            if len(payload) < 126:
                header = bytes([0x81, len(payload)])
            else:
                header = bytes([0x81, 126]) + struct.pack("!H", len(payload))
            conn.sendall(header + payload)
        finally:
            try:
                conn.close()
            except Exception:
                pass

    thread = threading.Thread(target=atender, daemon=True)
    thread.start()
    try:
        res = ta._ws_evaluate(f"ws://127.0.0.1:{porta}/devtools/page/b", "JSON.stringify({})", timeout=2.0)
        assert res == {"title": "T", "url": "https://exemplo.org", "text": "Oi mundo"}
        assert ta._ws_evaluate("ws://example.com:9222/devtools/page/b", "x") is None
    finally:
        servidor.close()
        thread.join(timeout=2)


def test_precisa_contexto_tela_explicito_e_implicito(monkeypatch):
    import tela_alfred as ta

    monkeypatch.delenv("ALFRED_SCREEN_CONTEXT", raising=False)
    assert ta.precisa_contexto_tela("olha minha tela e me explica isso") is True
    assert ta.precisa_contexto_tela("o que é isso na minha tela?") is True
    assert ta.precisa_contexto_tela("que horas são?") is False

    monkeypatch.setattr(ta, "janela_ativa", lambda: {"tipo": "navegador", "app": "Google Chrome"})
    assert ta.precisa_contexto_tela("me explica essa dúvida de biologia") is True
    monkeypatch.setattr(ta, "janela_ativa", lambda: {"tipo": "outro", "app": "Outro"})
    assert ta.precisa_contexto_tela("me explica essa dúvida de biologia") is False
    monkeypatch.setenv("ALFRED_SCREEN_CONTEXT", "0")
    assert ta.precisa_contexto_tela("olha minha tela") is False


def test_responder_sobre_tela_combina_contexto_e_pesquisa_web(monkeypatch):
    import tela_alfred as ta
    import pesquisa_web_alfred as pw

    ctx = {
        "ok": True, "app": "Google Chrome", "titulo": "Fotossíntese – Biologia",
        "url": "https://exemplo.org/foto", "texto_pagina": "A fotossíntese ocorre nos cloroplastos.",
        "texto_ocr": "", "descricao_visual": "", "caminho_captura": "",
        "resumo": "Janela ativa: Fotossíntese (aplicativo: Google Chrome).\n\nTexto visível da página:\nA fotossíntese ocorre nos cloroplastos.",
        "limitacao": "",
    }
    monkeypatch.setattr(ta, "capturar_contexto_tela", lambda pergunta="", **k: ctx)
    chamadas = {}

    def fake_pesquisa(consulta, contexto_extra="", noticias=False, para_voz=False):
        chamadas.update(consulta=consulta, contexto_extra=contexto_extra, para_voz=para_voz)
        return "A fotossíntese transforma luz em energia química [1]. Fontes: exemplo.org."

    monkeypatch.setattr(pw, "responder_pesquisa_web", fake_pesquisa)
    resp = ta.responder_sobre_tela("Olha minha tela e me explique fotossíntese", origem="voice")
    assert "transforma luz em energia química" in resp
    assert chamadas["consulta"].lower() == "fotossíntese"
    assert "cloroplastos" in chamadas["contexto_extra"]
    assert chamadas["para_voz"] is True


def test_responder_sobre_tela_sem_web_usa_contexto_local(monkeypatch):
    import tela_alfred as ta

    ctx = {
        "ok": True, "app": "Google Chrome", "titulo": "Fotossíntese – Biologia",
        "url": "https://exemplo.org/foto",
        "texto_pagina": "A fotossíntese é o processo pelo qual plantas convertem luz em energia química.",
        "texto_ocr": "", "descricao_visual": "", "caminho_captura": "",
        "resumo": "Janela ativa: Fotossíntese.", "limitacao": "",
    }
    monkeypatch.setattr(ta, "capturar_contexto_tela", lambda pergunta="", **k: ctx)
    monkeypatch.setattr(ta, "ollama", None)
    monkeypatch.setattr("pesquisa_web_alfred.responder_pesquisa_web", lambda *a, **k: (_ for _ in ()).throw(AssertionError("não deveria pesquisar")))
    resp = ta.responder_sobre_tela("o que tem na minha tela?", origem="voice")
    assert "Na janela Google Chrome" in resp
    assert "fotossíntese" in resp.lower()


def test_responder_sobre_tela_usa_titulo_como_consulta_generica(monkeypatch):
    import tela_alfred as ta
    import pesquisa_web_alfred as pw

    ctx = {
        "ok": True, "app": "Google Chrome", "titulo": "Fotossíntese – Biologia",
        "url": "", "texto_pagina": "", "texto_ocr": "", "descricao_visual": "",
        "caminho_captura": "/tmp/c.png",
        "resumo": "Janela ativa: Fotossíntese – Biologia (aplicativo: Google Chrome).\n\nLimitação: sem OCR.",
        "limitacao": "sem OCR",
    }
    monkeypatch.setattr(ta, "capturar_contexto_tela", lambda pergunta="", **k: ctx)
    chamadas = {}
    monkeypatch.setattr(pw, "responder_pesquisa_web", lambda consulta, contexto_extra="", noticias=False, para_voz=False: (
        chamadas.update(consulta=consulta, contexto_extra=contexto_extra, para_voz=para_voz) or "Resposta sobre fotossíntese [1]."
    ))
    resp = ta.responder_sobre_tela("Olha minha tela e me explica isso", origem="voice")
    assert "fotossíntese" in resp.lower()
    assert chamadas["consulta"] == "Fotossíntese – Biologia"
    assert "Limitação" in chamadas["contexto_extra"]
    assert chamadas["para_voz"] is True


def test_cdp_descobre_porta_por_devtools_active_port(monkeypatch, tmp_path):
    import tela_alfred as ta

    monkeypatch.delenv("ALFRED_SCREEN_CDP_URL", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    chrome_dir = tmp_path / ".config" / "google-chrome"
    chrome_dir.mkdir(parents=True)
    (chrome_dir / "DevToolsActivePort").write_text("9333\n/devtools/browser/x\n", encoding="utf-8")
    bases = ta._cdp_bases()
    assert "http://127.0.0.1:9222" in bases
    assert "http://127.0.0.1:9333" in bases


def test_responder_sobre_tela_sem_acesso_responde_honesto(monkeypatch):
    import tela_alfred as ta

    monkeypatch.setattr(ta, "capturar_contexto_tela", lambda pergunta="", **k: {
        "ok": False, "limitacao": "captura indisponível",
    })
    resp = ta.responder_sobre_tela("olha minha tela", origem="voice")
    assert "Não consegui acessar" in resp and "captura indisponível" in resp


def test_analise_tela_sem_conteudo_legivel_nao_chama_llm(monkeypatch):
    import tela_alfred as ta

    class OllamaProibido:
        @staticmethod
        def chat(**kwargs):
            raise AssertionError("não deveria chamar o LLM sem conteúdo legível")

    monkeypatch.setattr(ta, "ollama", OllamaProibido())
    ctx = {
        "ok": True, "app": "Qoder", "titulo": "projeto",
        "texto_pagina": "", "texto_ocr": "", "descricao_visual": "",
        "resumo": "Janela ativa: projeto (aplicativo: Qoder).\n\nLimitação: sem OCR.",
        "limitacao": "sem OCR",
    }
    monkeypatch.setattr(ta, "capturar_contexto_tela", lambda pergunta="", **k: ctx)
    resp = ta.responder_sobre_tela("Olhe isso", origem="voice")
    assert "projeto" in resp
    assert "não consegui ler" in resp
    assert "Qoder" in resp


def test_sintese_tela_usa_cliente_ollama_com_timeout(monkeypatch):
    import tela_alfred as ta

    monkeypatch.setenv("ALFRED_SCREEN_LLM_TIMEOUT_S", "7.5")
    capturado = {}

    class FakeClient:
        def __init__(self, timeout=None, **_kwargs):
            capturado["timeout"] = timeout

        def chat(self, **kwargs):
            capturado["model"] = kwargs.get("model")
            capturado["num_predict"] = kwargs["options"]["num_predict"]
            return {"message": {"content": "Resposta sintetizada da página."}}

    class FakeOllama:
        Client = FakeClient

    monkeypatch.setattr(ta, "ollama", FakeOllama())
    ctx = {
        "ok": True, "app": "Google Chrome", "titulo": "Fotossíntese",
        "texto_pagina": "A fotossíntese ocorre nos cloroplastos.",
        "texto_ocr": "", "descricao_visual": "",
        "resumo": "Janela ativa: Fotossíntese.\n\nTexto visível da página:\nA fotossíntese ocorre nos cloroplastos.",
        "limitacao": "",
    }
    resp = ta._sintetizar_resposta_tela("explique a página", ctx, para_voz=True)
    assert resp == "Resposta sintetizada da página."
    assert capturado["timeout"] == 7.5
    assert capturado["num_predict"] == 200


def test_extrair_texto_navegador_limita_abas_e_usa_prazo(monkeypatch):
    import tela_alfred as ta

    abas = [
        {"id": str(i), "titulo": f"Aba {i}", "url": f"https://exemplo.org/{i}", "ws": f"ws://127.0.0.1:9222/devtools/page/{i}"}
        for i in range(6)
    ]
    monkeypatch.setattr(ta, "listar_abas_chrome", lambda timeout=1.2: abas)
    monkeypatch.setenv("ALFRED_SCREEN_CDP_MAX_TABS", "2")
    monkeypatch.setenv("ALFRED_SCREEN_CDP_DEADLINE_S", "3")
    vistas = []

    def fake_ws(ws, expressao, timeout=2.5):
        vistas.append((ws, timeout))
        return None

    monkeypatch.setattr(ta, "_ws_evaluate", fake_ws)
    assert ta.extrair_texto_navegador("teste", "Aba") is None
    assert len(vistas) == 2
    assert all(0 < t <= 2.0 for _ws, t in vistas)


# --------------------------------------------------------------------------- #
# Visão opcional sem cv2/modelo
# --------------------------------------------------------------------------- #


def test_visao_alfred_detecta_modelo_e_degrada_sem_crash(monkeypatch, tmp_path):
    import visao_alfred as v
    from PIL import Image

    img_path = tmp_path / "grande.png"
    Image.new("RGB", (1400, 700), (10, 20, 30)).save(img_path)

    caminho, temp = v._preparar_imagem_otimizada(str(img_path), max_lado=768)
    assert temp is True and caminho != str(img_path)
    with Image.open(caminho) as reduzida:
        assert max(reduzida.size) <= 768
    os.remove(caminho)

    monkeypatch.setattr(v, "ollama", None)
    assert v.modelo_visao_disponivel() == ""
    msg = v.analisar_imagem(str(img_path))
    assert msg.startswith("Erro ao analisar imagem")

    class FakeOllama:
        @staticmethod
        def list():
            return {"models": [{"model": "moondream:latest"}]}
        @staticmethod
        def chat(**kwargs):
            assert kwargs["model"] == "moondream:latest"
            assert kwargs["messages"][0]["images"]
            return {"message": {"content": "Vejo uma página de biologia."}}

    monkeypatch.setattr(v, "ollama", FakeOllama())
    assert v.modelo_visao_disponivel() == "moondream:latest"
    msg = v.analisar_imagem(str(img_path), "O que há aqui?")
    assert "Vejo uma página de biologia." in msg


# --------------------------------------------------------------------------- #
# Integração no responder do Voice Link
# --------------------------------------------------------------------------- #


def test_responder_alfred_voice_abre_app_pelo_roteador(monkeypatch):
    import alfred
    import acoes_desktop_alfred as acoes

    monkeypatch.setattr(alfred, "_INSTANCIA_APP", None)
    chamadas = []
    monkeypatch.setattr(acoes, "abrir_aplicativo_sistema", lambda nome: chamadas.append(nome) or f"Aplicativo aberto: {nome}")
    monkeypatch.setattr(alfred, "executar_capacidade", lambda *a, **k: (_ for _ in ()).throw(AssertionError("não deveria chamar capacidade")))
    resp = alfred.responder_alfred("Alfred, abra o terminal", origem="voice")
    assert chamadas == ["terminal"]
    assert "Aplicativo aberto" in resp


def test_responder_alfred_voice_executa_comando_so_apos_confirmacao(monkeypatch):
    import alfred
    import ferramentas_alfred as fa

    monkeypatch.setattr(alfred, "_INSTANCIA_APP", None)
    execucoes = []
    monkeypatch.setattr(fa, "executar_comando_sistema", lambda comando, timeout=20: execucoes.append(comando) or "saida teste")
    monkeypatch.setattr(alfred, "executar_capacidade", lambda *a, **k: {"handled": False})

    prep = alfred.responder_alfred("executar comando echo teste", origem="voice")
    assert "Vou executar o comando" in prep and "confirmar comando" in prep
    assert execucoes == []

    conf = alfred.responder_alfred("confirmar comando", origem="voice")
    assert execucoes == ["echo teste"]
    assert "saida teste" in conf and "Comando executado" in conf


def test_responder_alfred_voice_prioriza_tela_antes_das_capacidades(monkeypatch):
    import alfred
    import tela_alfred as ta

    monkeypatch.setattr(alfred, "_INSTANCIA_APP", None)
    monkeypatch.setattr(ta, "precisa_contexto_tela", lambda texto, origem="gui": True)
    monkeypatch.setattr(ta, "responder_sobre_tela", lambda pergunta, origem="voice", para_voz=None: f"Tela analisada ({origem}).")
    monkeypatch.setattr(alfred, "executar_capacidade", lambda *a, **k: (_ for _ in ()).throw(AssertionError("tela deveria vir antes")))
    resp = alfred.responder_alfred("o que é isso na minha tela?", origem="voice")
    assert resp == "Tela analisada (voice)."


def test_classificador_feedback_voz_indica_tela():
    import alfred

    feedback, detalhe = alfred.AlfredApp._classificar_feedback_voz("olha minha tela e me explica")
    assert "tela" in feedback.lower()
    assert "captura" in detalhe.lower()


# --------------------------------------------------------------------------- #
# Ferramenta analisar_tela no registro/governança
# --------------------------------------------------------------------------- #


def test_ferramenta_analisar_tela_registrada_e_classificada(monkeypatch):
    import ferramentas_alfred as fa
    from seguranca_alfred import RISCO_FERRAMENTAS
    from tool_registry import ToolRegistry

    assert "analisar_tela" in fa.MAPA_FERRAMENTAS
    assert "analisar_tela" in RISCO_FERRAMENTAS
    assert fa.precisa_ferramentas("olha minha tela e me explica isso")
    reg = ToolRegistry(fa.MAPA_FERRAMENTAS)
    schemas = reg.ollama_tools(["analisar_tela"])
    assert {s["function"]["name"] for s in schemas} == {"analisar_tela"}

    import tela_alfred as ta
    monkeypatch.setattr(ta, "responder_sobre_tela", lambda pergunta, origem="desktop", para_voz=False: "olhei a tela")
    assert fa.analisar_tela("o que tem aqui?") == "olhei a tela"
