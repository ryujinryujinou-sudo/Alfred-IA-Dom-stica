from __future__ import annotations

import importlib
import json
import os
import re
import secrets
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
for pasta in (ROOT, ROOT / "servidor"):
    if str(pasta) not in sys.path:
        sys.path.insert(0, str(pasta))


def _garantir_limpo(monkeypatch):
    for nome in ("ALFRED_HOST", "ALFRED_API_TOKEN"):
        monkeypatch.delenv(nome, raising=False)


def test_controlador_gera_token_forte_persistido_e_monta_ambiente_remoto(monkeypatch, tmp_path):
    _garantir_limpo(monkeypatch)
    import server_controller as sc

    token_file = tmp_path / ".alfred_api_token"
    monkeypatch.setattr(sc, "TOKEN_FILE", token_file)

    assert len(sc.PALAVRAS_TOKEN) == len(set(sc.PALAVRAS_TOKEN))
    assert all(re.fullmatch(r"[a-z]+", palavra) for palavra in sc.PALAVRAS_TOKEN)

    env, erro = sc.preparar_ambiente_servidor("0.0.0.0", 8000, {})
    assert erro is None
    token = env["ALFRED_API_TOKEN"]
    partes_token = token.split("-")
    assert len(partes_token) == 3
    assert re.fullmatch(r"[a-z]+(?:-[a-z]+){2}", token)
    assert len(set(partes_token)) == 3
    assert all(parte in sc.PALAVRAS_TOKEN for parte in partes_token)
    assert env["ALFRED_HOST"] == "0.0.0.0"
    assert env["ALFRED_PORT"] == "8000"
    assert token_file.read_text(encoding="utf-8").strip() == token
    assert token_file.stat().st_mode & 0o777 == 0o600
    assert sc.obter_api_token(criar=False) == token

    env_custom, erro_custom = sc.preparar_ambiente_servidor(
        "0.0.0.0", 8000, {"ALFRED_API_TOKEN": "TOKEN: Avião Baunilha Macaco"}
    )
    assert erro_custom is None
    assert env_custom["ALFRED_API_TOKEN"] == "aviao-baunilha-macaco"

    env_curto, erro_curto = sc.preparar_ambiente_servidor(
        "0.0.0.0", 8000, {"ALFRED_API_TOKEN": "curto"}
    )
    assert env_curto == {}
    assert "3 palavras" in erro_curto

    env_longo, erro_longo = sc.preparar_ambiente_servidor(
        "0.0.0.0", 8000, {"ALFRED_API_TOKEN": "aviao-baunilha-macaco-nuvem"}
    )
    assert env_longo == {}
    assert "3 palavras" in erro_longo

    assert sc._listeners_atendem_host([{"ip": "127.0.0.1"}], "0.0.0.0") is False
    assert sc._listeners_atendem_host([{"ip": "0.0.0.0"}], "0.0.0.0") is True
    assert sc._listeners_expostos([{"ip": "0.0.0.0"}]) is True
    assert sc._listeners_expostos([{"ip": "127.0.0.1"}]) is False
    assert sc._montar_urls("0.0.0.0", 8000, "192.168.1.10", "100.64.0.2") == {
        "local": "http://127.0.0.1:8000",
        "lan": "http://192.168.1.10:8000",
        "tailscale": "http://100.64.0.2:8000",
    }


def test_start_server_migra_token_antigo_quando_servidor_esta_online(monkeypatch, tmp_path):
    _garantir_limpo(monkeypatch)
    import server_controller as sc

    pasta_servidor = tmp_path / "servidor"
    pasta_servidor.mkdir()
    (pasta_servidor / "server_alfred.py").write_text("print('server')\n", encoding="utf-8")
    token_file = tmp_path / ".alfred_api_token"
    antigo = secrets.token_urlsafe(32)
    token_file.write_text(antigo, encoding="utf-8")

    monkeypatch.setattr(sc, "PASTA_BASE", tmp_path)
    monkeypatch.setattr(sc, "PASTA_SERVIDOR", pasta_servidor)
    monkeypatch.setattr(sc, "SERVER_SCRIPT", "server_alfred.py")
    monkeypatch.setattr(sc, "TOKEN_FILE", token_file)
    monkeypatch.setattr(sc, "PID_FILE", tmp_path / ".alfred_server.pid")
    monkeypatch.setattr(sc, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(sc, "LOG_FILE", tmp_path / "alfred_server.log")
    monkeypatch.setattr(sc, "DEFAULT_HOST", "0.0.0.0")
    monkeypatch.setattr(sc, "_pythonw_path", lambda: Path(sys.executable))
    monkeypatch.setattr(sc, "_port_listeners", lambda port: [])
    monkeypatch.setattr(sc, "_tcp_check", lambda *a, **k: True)
    online = {
        "status": "ONLINE",
        "running": True,
        "port_listening": True,
        "bind_ok": True,
        "host": "0.0.0.0",
        "port": 8000,
        "listeners": [{"ip": "0.0.0.0", "pid": 111}],
    }
    monkeypatch.setattr(sc, "get_status", lambda host=None, port=None: dict(online))
    monkeypatch.setattr(sc, "stop_server", lambda host=None, port=None: {"ok": True})

    capturado = {}

    class FakeProc:
        pid = os.getpid()

    def fake_popen(args, **kwargs):
        capturado["kwargs"] = kwargs
        return FakeProc()

    monkeypatch.setattr(sc.subprocess, "Popen", fake_popen)
    resultado = sc.start_server()

    assert resultado["ok"] is True
    token = capturado["kwargs"]["env"]["ALFRED_API_TOKEN"]
    assert token != antigo
    partes_token = token.split("-")
    assert len(partes_token) == 3 and len(set(partes_token)) == 3
    assert all(parte in sc.PALAVRAS_TOKEN for parte in partes_token)
    assert token_file.read_text(encoding="utf-8").strip() == token


def test_controlador_migra_token_antigo_para_palavras(monkeypatch, tmp_path):
    _garantir_limpo(monkeypatch)
    import server_controller as sc

    token_file = tmp_path / ".alfred_api_token"
    monkeypatch.setattr(sc, "TOKEN_FILE", token_file)
    antigo = secrets.token_urlsafe(32)
    token_file.write_text(antigo, encoding="utf-8")

    assert sc.obter_api_token(criar=False) == ""
    novo = sc.obter_api_token(criar=True)
    assert novo != antigo
    partes_novo = novo.split("-")
    assert len(partes_novo) == 3 and len(set(partes_novo)) == 3
    assert all(parte in sc.PALAVRAS_TOKEN for parte in partes_novo)
    assert token_file.read_text(encoding="utf-8").strip() == novo
    assert token_file.stat().st_mode & 0o777 == 0o600


def test_servidor_aceita_token_normalizado_em_variacoes(monkeypatch):
    _garantir_limpo(monkeypatch)
    import server_alfred

    importlib.reload(server_alfred)
    monkeypatch.setattr(server_alfred, "API_TOKEN", "aviao-baunilha-macaco")
    monkeypatch.setattr(server_alfred, "SERVER_HOST", "0.0.0.0")
    from fastapi.testclient import TestClient

    client = TestClient(server_alfred.app)
    assert server_alfred._normalizar_token("AVIÃO BAUNILHA MACACO") == "aviao-baunilha-macaco"
    variacoes = (
        "aviao-baunilha-macaco",
        "AVIAO BAUNILHA MACACO",
        "TOKEN: aviao_baunilha_macaco",
        "  Aviao - Baunilha - Macaco  ",
    )
    for variacao in variacoes:
        resp = client.get("/api/estado-vivo", headers={"x-token": variacao})
        assert resp.status_code == 200, variacao

    resp_alt = client.get(
        "/api/estado-vivo",
        headers={"x-alfred-token": "TOKEN: aviao baunilha macaco"},
    )
    assert resp_alt.status_code == 200
    assert client.get("/api/estado-vivo", headers={"x-token": "outra-coisa-longa-aqui"}).status_code == 401


def test_start_server_reinicia_bind_loopback_e_passa_host_token_ao_processo(monkeypatch, tmp_path):
    _garantir_limpo(monkeypatch)
    import server_controller as sc

    pasta_servidor = tmp_path / "servidor"
    pasta_servidor.mkdir()
    (pasta_servidor / "server_alfred.py").write_text("print('server')\n", encoding="utf-8")
    token_file = tmp_path / ".alfred_api_token"
    pid_file = tmp_path / ".alfred_server.pid"
    log_file = tmp_path / "alfred_server.log"

    monkeypatch.setattr(sc, "PASTA_BASE", tmp_path)
    monkeypatch.setattr(sc, "PASTA_SERVIDOR", pasta_servidor)
    monkeypatch.setattr(sc, "SERVER_SCRIPT", "server_alfred.py")
    monkeypatch.setattr(sc, "TOKEN_FILE", token_file)
    monkeypatch.setattr(sc, "PID_FILE", pid_file)
    monkeypatch.setattr(sc, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(sc, "LOG_FILE", log_file)
    monkeypatch.setattr(sc, "DEFAULT_HOST", "0.0.0.0")
    monkeypatch.setattr(sc, "_pythonw_path", lambda: Path(sys.executable))
    monkeypatch.setattr(sc, "_port_listeners", lambda port: [])
    monkeypatch.setattr(sc, "_tcp_check", lambda *a, **k: True)

    estados = [
        {
            "status": "INICIANDO / PARCIAL",
            "port_listening": True,
            "bind_ok": False,
            "host": "0.0.0.0",
            "port": 8000,
            "listeners": [{"ip": "127.0.0.1", "pid": 111}],
        },
        {"status": "OFFLINE", "port_listening": False, "pid": None, "host": "0.0.0.0", "port": 8000, "listeners": []},
        {"status": "ONLINE", "running": True, "port_listening": True, "host": "0.0.0.0", "port": 8000, "listeners": []},
    ]
    monkeypatch.setattr(sc, "get_status", lambda host=None, port=None: estados.pop(0))

    capturado = {}

    class FakeProc:
        pid = os.getpid()

    def fake_popen(args, **kwargs):
        capturado["args"] = args
        capturado["kwargs"] = kwargs
        return FakeProc()

    monkeypatch.setattr(sc.subprocess, "Popen", fake_popen)
    resultado = sc.start_server()

    assert resultado["ok"] is True
    assert not estados
    assert capturado["args"][1] == str(pasta_servidor / "server_alfred.py")
    env = capturado["kwargs"]["env"]
    assert env["ALFRED_HOST"] == "0.0.0.0"
    assert len(env["ALFRED_API_TOKEN"].split("-")) == 3
    assert env["ALFRED_API_TOKEN"] == token_file.read_text(encoding="utf-8").strip()
    assert "STOP" in log_file.read_text(encoding="utf-8")


def test_site_pwa_e_servidor_usam_avatar_como_icone(monkeypatch):
    _garantir_limpo(monkeypatch)
    import server_alfred

    mod = importlib.reload(server_alfred)
    from fastapi.testclient import TestClient

    client = TestClient(mod.app)
    resp_ico = client.get("/favicon.ico")
    assert resp_ico.status_code == 200
    assert resp_ico.content.startswith(b"\x00\x00\x01\x00")

    for rota in ("/favicon.png", "/apple-touch-icon.png", "/icons/icon-192.png", "/icons/icon-512.png"):
        resp = client.get(rota)
        assert resp.status_code == 200, rota
        assert resp.content.startswith(b"\x89PNG\r\n\x1a\n"), rota

    for identificador in ("netrunner", "pastel", "forest", "pinkpie", "obsidian", "mint", "dark_corporative", "light_corporative", "retro_internet"):
        resp_tema = client.get(f"/temas/{identificador}.jpg")
        assert resp_tema.status_code == 200, identificador
        assert resp_tema.content.startswith(b"\xff\xd8"), identificador
    assert client.get("/temas/inexistente.jpg").status_code == 404
    assert client.get("/temas/pastel.png").status_code == 404
    assert client.get("/temas/..%2Fserver_alfred.py.jpg").status_code == 404

    resp_manifest = client.get("/manifest.json")
    assert resp_manifest.status_code == 200
    manifesto = resp_manifest.json()
    assert manifesto["name"] == "ALFRED // NETRUNNER HUD"
    fontes = {item["src"] for item in manifesto["icons"]}
    assert "/icons/icon-192.png" in fontes
    assert "/icons/icon-512.png" in fontes
    assert any(item.get("purpose") == "maskable" for item in manifesto["icons"])

    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert '<link rel="manifest" href="/manifest.json"' in html
    assert '<link rel="icon" href="/favicon.ico"' in html
    assert 'rel="apple-touch-icon"' in html
    assert "TOKEN necessário" in html
    assert 'onclick="validarConfig()">VALIDAR</button>' in html
    assert 'onclick="salvarConfig()"' not in html
    assert "function normalizarToken" in html
    assert 'id="cfg-status"' in html
    assert 'autocapitalize="off"' in html

    for nome in ("icon-192.png", "icon-512.png", "apple-touch-icon.png"):
        assert (ROOT / "web" / "icons" / nome).exists()

    manager_src = (ROOT / "servidor" / "manager_desktop.py").read_text(encoding="utf-8")
    assert "from tema_netrunner import (" in manager_src
    assert "aplicar_icone_janela," in manager_src
    assert "aplicar_icone_janela(self)" in manager_src
    assert "URL CELULAR" in manager_src
    assert "COPIAR TOKEN" in manager_src


def test_manager_desktop_cores_dos_widgets_sao_validas():
    for pasta in (ROOT / "servidor", ROOT / "interface"):
        if str(pasta) not in sys.path:
            sys.path.insert(0, str(pasta))
    manager = importlib.import_module("manager_desktop")
    for nome in (
        "BG_DARK",
        "PANEL_BG",
        "CARD_BG",
        "CARD_HOVER",
        "BORDER_DIM",
        "YELLOW",
        "CYAN",
        "GREEN",
        "RED",
        "AMBER",
        "TEXT_MAIN",
        "TEXT_MUTED",
        "STATUS_BG",
        "ERROR_BG",
        "ERROR_FG",
    ):
        valor = getattr(manager, nome)
        assert isinstance(valor, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", valor), nome
