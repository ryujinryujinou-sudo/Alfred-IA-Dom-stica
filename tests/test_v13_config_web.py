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
    assert salvo["tema"] == "netrunner"
    assert salvo["tema_cor"] == "matrix"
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
    assert cfg.tema_ativo() == "netrunner"
    assert cfg.tema_cor_ativa() == "matrix"
    assert cfg.definir_tema("abissal") == "netrunner"
    assert cfg.tema_cor_ativa() == "abissal"
    assert cfg.obter_valor("tema") == "netrunner"
    assert cfg.obter_valor("tema_cor") == "abissal"
    assert cfg.rotina_monitoramento_ativo() is True
    assert cfg.notificar_pc_ativo() is False
    cfg.definir_tema("netrunner", tema_cor="netrunner")


def test_registro_de_temas_preserva_netrunner_como_padrao():
    tema = importlib.import_module("interface.tema_netrunner")
    ids = [t["id"] for t in tema.listar_temas()]
    assert ids[0] == "netrunner"
    for esperado in (
        "netrunner", "pastel", "forest", "pinkpie", "obsidian",
        "mint", "dark_corporative", "light_corporative", "retro_internet",
    ):
        assert esperado in ids
    for esperado in ("abissal", "matrix", "ambar", "violeta"):
        assert any(c["id"] == esperado for c in tema.listar_cores_netrunner())
    padrao = tema.obter_tema("netrunner")
    assert padrao["id"] == "netrunner"
    assert next(t for t in tema.listar_temas() if t["id"] == "netrunner")["padrao"] is True
    previews = ROOT / "recursos" / "temas"
    for identificador in ids:
        assert (previews / f"{identificador}.jpg").exists(), identificador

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
        tema._TEMAS.pop("teste_v13", None)
        tema.definir_tema("netrunner", cor_netrunner="netrunner")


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
        "LIVE SYNC v13.1", "TOUR_PASSOS", "1 / 10", "CONFIGURAÇÕES",
        "PULAR TOUR", "CONCLUIR TOUR >>", "id=\"tab-perfil\"", "id=\"tab-usuarios\"",
        "cfg-tema", "cfg-fontes-ics", "cfg-video-quadros", "/api/configuracoes",
        "temas-preview-grid", "cores-netrunner-grid", "/temas/", "_aplicarTemaWeb",
        "tema_visual", "tema_cor_ativo", "cores_netrunner", "aplicarTemaWeb",
        "aplicarCorNetrunner", "carregarConfiguracoesWeb", "visibilitychange",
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
    assert dados["config"]["tema"] == "netrunner"
    assert dados["config"]["tema_cor"] == "matrix"
    assert dados["config"]["video_quadros"] == 5
    assert dados["config"]["rotina_monitoramento"] is False
    assert dados["config"]["calendario_fontes_ics"] == ["https://exemplo.com/cal.ics"]
    assert dados["tema_ativo"] == "netrunner"
    assert dados["tema_cor_ativo"] == "matrix"
    assert dados["tema_visual"]["paleta"]["crimson"] == "#00B85C"
    assert "reiniciado automaticamente" in dados["aviso"]

    import configuracoes_alfred as cfg
    cfg.limpar_cache_configuracoes()
    assert cfg.tema_ativo("u1") == "netrunner"
    assert cfg.tema_cor_ativa("u1") == "matrix"
    assert cfg.obter_valor("video_quadros") == 5

    cor_invalida = client.post(
        "/api/configuracoes", headers={"x-token": "token-ok"}, json={"tema_cor": "nao_existe"}
    )
    assert cor_invalida.status_code == 400
    cor_com_tema = client.post(
        "/api/configuracoes", headers={"x-token": "token-ok"}, json={"tema": "pastel", "tema_cor": "matrix"}
    )
    assert cor_com_tema.status_code == 400
    pastel = client.post("/api/configuracoes", headers={"x-token": "token-ok"}, json={"tema": "pastel"})
    assert pastel.status_code == 200
    assert pastel.json()["tema_ativo"] == "pastel"
    assert pastel.json()["tema_visual"]["estilo"]["radius_card"] > 0
    cfg.definir_tema("netrunner", usuario_id="u1", tema_cor="netrunner")


def test_temas_sao_distintos_com_preview_cores_e_estilo_proprio():
    tema = importlib.import_module("interface.tema_netrunner")
    temas = {t["id"]: t for t in tema.listar_temas()}
    esperados = (
        "pastel", "forest", "pinkpie", "obsidian",
        "mint", "dark_corporative", "light_corporative", "retro_internet",
    )
    impressoes = set()
    for identificador in esperados:
        item = temas[identificador]
        assert item["preview"] == f"{identificador}.jpg"
        assert item["preview_url"] == f"/temas/{identificador}.jpg"
        assert (ROOT / "web" / "temas" / item["preview"]).exists()
        assert item["paleta"]["black"] and item["paleta"]["surface_alt"]
        assert item["fontes"]["titulo"] and item["fontes"]["corpo"]
        impressoes.add((
            item["paleta"]["black"], item["paleta"]["yellow"],
            item["paleta"]["aqua"], item["estilo"]["radius_card"],
            item["fontes"]["titulo"],
        ))
    assert len(impressoes) == len(esperados)
    assert temas["pastel"]["estilo"]["claro"] is True
    assert temas["obsidian"]["estilo"]["claro"] is False
    assert temas["retro_internet"]["estilo"]["bevel"] is True
    assert temas["pastel"]["estilo"]["radius_card"] > temas["netrunner"]["estilo"]["radius_card"]


def test_tema_netrunner_tem_cores_separadas_e_tema_verdadeiro_nao_usa_cor(monkeypatch, tmp_path):
    import configuracoes_alfred as cfg
    tema = importlib.import_module("interface.tema_netrunner")
    monkeypatch.setenv("ALFRED_CONFIG_FILE", str(tmp_path / "config.json"))
    cfg.limpar_cache_configuracoes()
    try:
        cores = [c["id"] for c in tema.listar_cores_netrunner()]
        assert cores == ["netrunner", "abissal", "matrix", "ambar", "violeta"]
        tema.definir_cor_netrunner("ambar", usuario_id="u_cor")
        assert cfg.tema_ativo("u_cor") == "netrunner"
        assert cfg.tema_cor_ativa("u_cor") == "ambar"
        visual = tema.obter_tema_visual("netrunner", "ambar")
        assert visual["tema_base"] == "netrunner"
        assert visual["cor_netrunner"] == "ambar"
        assert visual["paleta"]["yellow"] == tema.listar_cores_netrunner()[3]["paleta"]["yellow"]
        tema.definir_tema("forest", usuario_id="u_cor")
        assert cfg.tema_ativo("u_cor") == "forest"
        assert cfg.tema_cor_ativa("u_cor") == "netrunner"
        visual_forest = tema.obter_tema_visual("forest")
        assert visual_forest["tema_base"] == "forest"
        assert visual_forest["cor_netrunner"] == ""
        with pytest.raises(ValueError):
            tema.definir_cor_netrunner("inexistente")
    finally:
        tema.definir_tema("netrunner", usuario_id="u_cor", cor_netrunner="netrunner")
        cfg.limpar_cache_configuracoes()


def test_tema_salvo_por_usuario_ativo_troca_ao_mudar_de_conta(monkeypatch, tmp_path):
    import configuracoes_alfred as cfg
    sessao = importlib.import_module("sessao_desktop_alfred")
    monkeypatch.setenv("ALFRED_CONFIG_FILE", str(tmp_path / "config.json"))
    cfg.limpar_cache_configuracoes()
    uids = {"ativo": "u_pastel"}
    monkeypatch.setattr(sessao, "usuario_ativo_id", lambda: uids["ativo"])
    try:
        cfg.definir_tema("pastel", usuario_id="u_pastel")
        cfg.definir_tema("obsidian", usuario_id="u_obsidian")
        cfg.definir_tema("netrunner", usuario_id="u_matrix", tema_cor="matrix")

        assert cfg.obter_configuracoes()["tema"] == "pastel"
        assert cfg.tema_ativo() == "pastel"
        assert cfg.tema_cor_ativa() == "netrunner"

        uids["ativo"] = "u_obsidian"
        cfg.limpar_cache_configuracoes()
        assert cfg.obter_configuracoes()["tema"] == "obsidian"
        assert cfg.tema_ativo() == "obsidian"

        uids["ativo"] = "u_matrix"
        cfg.limpar_cache_configuracoes()
        assert cfg.tema_ativo() == "netrunner"
        assert cfg.tema_cor_ativa() == "matrix"
        assert cfg.obter_configuracoes()["tema_cor"] == "matrix"

        dados = cfg.obter_configuracoes()
        assert dados["temas_usuarios"]["u_pastel"] == {"tema": "pastel", "cor": "netrunner"}
        assert dados["temas_usuarios"]["u_obsidian"] == {"tema": "obsidian", "cor": "netrunner"}
    finally:
        cfg.limpar_cache_configuracoes()


def test_modulos_ui_de_temas_e_perfil_carregam_sem_import_quebrado():
    tema = importlib.import_module("interface.tema_netrunner")
    assert callable(tema.cor_netrunner_ativa)
    assert tema.cor_netrunner_ativa() in {c["id"] for c in tema.listar_cores_netrunner()}
    for nome in ("interface.config_temas_alfred", "interface.config_perfil_alfred"):
        assert importlib.import_module(nome) is not None
