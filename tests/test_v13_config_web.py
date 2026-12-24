from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for pasta in (ROOT, ROOT / "servidor"):
    if str(pasta) not in sys.path:
        sys.path.insert(0, str(pasta))


def test_configuracoes_persistencia_normalizacao_e_cache():
    import configuracoes_alfred as cfg

    cfg.limpar_cache_configuracoes()
    padrao = cfg.obter_configuracoes()
    assert padrao["tema"] == "netrunner"
    assert padrao["notificar_pc_ao_terminar"] is True
    assert padrao["rotina_monitoramento"] is True
    assert padrao["video_quadros"] == 4
    assert padrao["calendario_fontes_ics"] == []

    salvo = cfg.salvar_configuracoes(
        tema="Matrix",
        notificar_pc_ao_terminar="nao",
        rotina_monitoramento="sim",
        usar_rotina_no_prompt=False,
        video_quadros=99,
        rotina_reter_dias=0,
        calendario_fontes_ics="https://exemplo.com/agenda.ics",
        chave_desconhecida="ignorar",
    )
    assert salvo["tema"] == "matrix"
    assert salvo["notificar_pc_ao_terminar"] is False
    assert salvo["rotina_monitoramento"] is True
    assert salvo["usar_rotina_no_prompt"] is False
    assert salvo["video_quadros"] == 6
    assert salvo["rotina_reter_dias"] == 1
    assert salvo["calendario_fontes_ics"] == ["https://exemplo.com/agenda.ics"]
    assert "chave_desconhecida" not in salvo
    caminho = cfg.caminho_configuracao()
    assert caminho.exists()
    assert "matrix" in caminho.read_text(encoding="utf-8")
    assert cfg.tema_ativo() == "matrix"
    assert cfg.definir_tema("abissal") == "abissal"
    assert cfg.obter_valor("tema") == "abissal"
    assert cfg.rotina_monitoramento_ativo() is True
    assert cfg.notificar_pc_ativo() is False


def test_registro_de_temas_preserva_netrunner_como_padrao():
    tema = importlib.import_module("interface.tema_netrunner")
    ids = [t["id"] for t in tema.listar_temas()]
    assert "netrunner" in ids
    for esperado in ("abissal", "matrix", "ambar", "violeta"):
        assert esperado in ids
    padrao = tema.obter_tema("netrunner")
    assert padrao["id"] == "netrunner"
    assert next(t for t in tema.listar_temas() if t["id"] == "netrunner")["padrao"] is True

    criado = tema.registrar_tema("teste_v13", "Teste V13", "Tema temporario", {"crimson": "#123456"})
    try:
        assert criado["id"] == "teste_v13"
        assert criado["paleta"]["crimson"] == "#123456"
        assert criado["paleta"]["yellow"] == tema.obter_tema("netrunner")["paleta"]["yellow"]
        assert tema.definir_tema("teste_v13")["id"] == "teste_v13"
        assert tema.tema_ativo_id() == "teste_v13"
        assert tema.recarregar_tema() == "teste_v13"
        with pytest.raises(ValueError):
            tema.definir_tema("tema_inexistente")
    finally:
        tema._PALETAS.pop("teste_v13", None)
        tema.definir_tema("netrunner")


def test_tour_desktop_e_web_tem_10_passos_e_conteudo_v13():
    tour_src = (ROOT / "interface" / "tour_alfred.py").read_text(encoding="utf-8")
    assert tour_src.count('"icone":') == 10
    assert "class TourAlfredUI" in tour_src
    for termo in (
        "Terminal Neural", "ANEXAR", "Voice Link", "wakeword", "CONFIGURAÇÕES",
        "TEMAS", "NETRUNNER", "vídeo", "links", "rotina", "calendário",
        "Tailscale", "Manager", "não iniciam o servidor",
    ):
        assert termo in tour_src, termo

    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    for termo in (
        "LIVE SYNC v13.0", "TOUR_PASSOS", "1 / 10", "CONFIGURAÇÕES",
        "PULAR TOUR", "CONCLUIR TOUR >>", "id=\"tab-perfil\"", "id=\"tab-usuarios\"",
        "cfg-tema", "cfg-fontes-ics", "cfg-video-quadros", "/api/configuracoes",
        "Tailscale", "Voice Link", "ANEXAR",
    ):
        assert termo in html, termo
    assert "v12.8" not in html


def test_terminal_neural_usa_anexos_e_configuracoes_desacopladas():
    app_src = (ROOT / "alfred.py").read_text(encoding="utf-8")
    assert "btn_anexar_chat" in app_src
    assert "DialogoAnexos" in app_src
    assert "processar_anexos" in app_src
    assert "ANEXAR" in app_src
    assert "TelaConfiguracoesUI" in app_src
    assert "CONFIGURAÇÕES" in app_src

    anexo = (ROOT / "interface" / "anexo_dialogo_alfred.py").read_text(encoding="utf-8")
    assert "class DialogoAnexos" in anexo
    assert "pastas" in anexo.lower()

    config_ui = (ROOT / "interface" / "tela_configuracoes_alfred.py").read_text(encoding="utf-8")
    assert "class TelaConfiguracoesUI" in config_ui
    for aba in ("PERFIL", "CONTAS", "TEMAS", "SISTEMA"):
        assert aba in config_ui
    shim = (ROOT / "interface" / "configuracoes_alfred.py").read_text(encoding="utf-8")
    assert "tela_configuracoes_alfred" in shim and "TelaConfiguracoesUI" in shim
    assert "from tela_configuracoes_alfred import TelaConfiguracoesUI" in app_src
    for modulo in (
        "config_perfil_alfred.py", "config_contas_alfred.py",
        "config_temas_alfred.py", "config_sistema_alfred.py",
        "config_seguranca_alfred.py", "config_comum_alfred.py",
    ):
        arquivo = ROOT / "interface" / modulo
        assert arquivo.exists() and arquivo.stat().st_size > 100
        assert arquivo.stat().st_size < 40_000

    reexport = (ROOT / "interface" / "perfil_contas_alfred.py").read_text(encoding="utf-8")
    assert "TelaConfiguracoesUI" in reexport


def test_api_configuracoes_autentica_valida_tema_e_persiste():
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient
    from servidor.configuracoes_api_alfred import criar_router_alfred

    app = FastAPI()

    def validar_token(x_token=None, x_alfred_token=None, x_alfred_session=None):
        if x_token != "token-ok":
            raise HTTPException(status_code=401, detail="nao autorizado")
        return {"id": "u1"}

    app.include_router(criar_router_alfred(validar_token))
    client = TestClient(app)

    assert client.get("/api/configuracoes").status_code == 401
    assert client.get("/api/configuracoes", headers={"x-token": "errado"}).status_code == 401

    resposta = client.get("/api/configuracoes", headers={"x-token": "token-ok"})
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["ok"] is True
    assert corpo["tema_ativo"] == "netrunner"
    assert any(t["id"] == "netrunner" for t in corpo["temas"])

    invalido = client.post("/api/configuracoes", headers={"x-token": "token-ok"}, json={"tema": "nao_existe"})
    assert invalido.status_code == 400

    salvo = client.post(
        "/api/configuracoes",
        headers={"x-token": "token-ok"},
        json={
            "tema": "matrix",
            "video_quadros": 5,
            "rotina_monitoramento": False,
            "calendario_fontes_ics": ["https://exemplo.com/cal.ics"],
        },
    )
    assert salvo.status_code == 200
    dados = salvo.json()
    assert dados["ok"] is True
    assert dados["config"]["tema"] == "matrix"
    assert dados["config"]["video_quadros"] == 5
    assert dados["config"]["rotina_monitoramento"] is False
    assert dados["config"]["calendario_fontes_ics"] == ["https://exemplo.com/cal.ics"]
    assert dados["tema_ativo"] == "matrix"
    assert "próximo início" in dados["aviso"]

    import configuracoes_alfred as cfg
    cfg.limpar_cache_configuracoes()
    assert cfg.obter_valor("tema") == "matrix"
    assert cfg.obter_valor("video_quadros") == 5
