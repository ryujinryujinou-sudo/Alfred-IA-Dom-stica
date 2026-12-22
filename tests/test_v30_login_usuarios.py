from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for pasta in (ROOT, ROOT / "servidor"):
    if str(pasta) not in sys.path:
        sys.path.insert(0, str(pasta))


def _isolar_usuarios(tmp_path, monkeypatch):
    import usuarios_alfred as users
    import personalidade

    pasta = tmp_path / "usuarios"
    pasta.mkdir()
    monkeypatch.setattr(users, "PASTA_USUARIOS", pasta)
    monkeypatch.setattr(users, "ARQUIVO_USUARIOS", pasta / "usuarios.json")
    personalidade.limpar_cache_personalidade()
    return users, pasta


def _cliente_isolado(tmp_path, monkeypatch):
    users, pasta = _isolar_usuarios(tmp_path, monkeypatch)
    monkeypatch.delenv("ALFRED_API_TOKEN", raising=False)
    import server_alfred as srv

    monkeypatch.setattr(srv, "API_TOKEN", "token-global-teste-alfred")
    monkeypatch.setattr(srv, "SERVER_HOST", "0.0.0.0")
    srv.SESSOES.clear()
    from fastapi.testclient import TestClient

    return users, srv, TestClient(srv.app)


def _cabecalho_sessao(sessao: str) -> dict[str, str]:
    return {"x-alfred-session": sessao}


def test_admin_oculto_senha_com_hash_e_token_individual(tmp_path, monkeypatch):
    users, pasta = _isolar_usuarios(tmp_path, monkeypatch)
    admin = users.criar_usuario("admin_teste", "senha-admin-ficticia", "Chefe Teste", papel="admin", bio="Bio do chefe")
    assert admin["role"] == "admin"
    assert "username" not in admin

    bruto = pasta.joinpath("usuarios.json").read_text(encoding="utf-8")
    assert "senha-admin-ficticia" not in bruto
    assert "admin_teste" not in bruto
    assert admin["password_hash"] and admin["salt"]
    assert len(admin["password_hash"]) == 64

    assert users.autenticar("ADMIN_TESTE", "senha-admin-ficticia")["id"] == admin["id"]
    assert not users.autenticar("admin_teste", "errada")
    assert not users.autenticar("inexistente", "qualquer")

    assert users.listar_publicos() == []
    publico_admin = users.dados_publicos(admin, proprio=True)
    assert publico_admin["is_admin"] is True
    assert "username" not in publico_admin
    assert "password_hash" not in publico_admin and "salt" not in publico_admin
    assert publico_admin["token_servidor"] == admin["token"]

    maria = users.criar_usuario("maria", "senha-maria-ficticia", "Maria", bio="Prefere respostas curtas")
    assert maria["username"] == "maria"
    assert len(users.listar_publicos()) == 1
    assert users.listar_publicos()[0]["username"] == "maria"
    assert maria["token"] != admin["token"]
    partes = maria["token"].split("-")
    assert len(partes) >= 100
    assert all(partes)
    assert users.obter_token_usuario(maria["id"]) == maria["token"]

    novo = users.regenerar_token(maria["id"])
    assert novo != maria["token"]
    assert len(novo.split("-")) >= 100

    with pytest.raises(ValueError):
        users.criar_usuario("outro_admin", "senha-ficticia", "Outro", papel="admin")
    with pytest.raises(ValueError):
        users.criar_usuario("maria", "senha-ficticia", "Duplicada")
    assert not users.remover_usuario(admin["id"])


def test_api_login_sessao_admin_perfil_troca_e_tokens(tmp_path, monkeypatch):
    users, srv, client = _cliente_isolado(tmp_path, monkeypatch)
    admin = users.criar_usuario("admin_api", "senha-admin-api", "Admin API", papel="admin", bio="Admin local")
    maria = users.criar_usuario("maria_api", "senha-maria-api", "Maria API", bio="Gosta de resumos")
    global_h = {"x-token": "token-global-teste-alfred"}

    assert client.get("/api/auth/perfis").json()["perfis"][0]["username"] == "maria_api"
    assert all(p.get("is_admin") is not True for p in client.get("/api/auth/perfis").json()["perfis"])

    assert client.post("/api/auth/login", json={"username": "maria_api", "password": "errada"}).status_code == 401
    login = client.post("/api/auth/login", json={"username": "ADMIN_API", "password": "senha-admin-api"})
    assert login.status_code == 200
    dados_login = login.json()
    assert dados_login["session"]
    assert dados_login["usuario"]["is_admin"] is True
    assert "username" not in dados_login["usuario"]
    assert dados_login["usuario"]["token_servidor"] == admin["token"]
    sessao_admin = dados_login["session"]
    h_admin = _cabecalho_sessao(sessao_admin)

    sessao_info = client.get("/api/auth/sessao", headers=h_admin)
    assert sessao_info.status_code == 200
    assert sessao_info.json()["usuario"]["display_name"] == "Admin API"
    assert "username" not in sessao_info.json()["usuario"]

    vivo = client.get("/api/estado-vivo", headers=h_admin)
    assert vivo.status_code == 200
    assert vivo.json()["usuario"]["is_admin"] is True

    lista = client.get("/api/usuarios", headers=h_admin)
    assert lista.status_code == 200
    ids = [u["id"] for u in lista.json()["usuarios"]]
    assert ids == [maria["id"]]

    criada = client.post(
        "/api/usuarios",
        headers=h_admin,
        json={
            "username": "joao_api",
            "password": "senha-joao-api",
            "display_name": "João API",
            "bio": "Prefere explicações passo a passo",
        },
    )
    assert criada.status_code == 200
    assert criada.json()["usuario"]["username"] == "joao_api"
    assert "password_hash" not in criada.json()["usuario"]
    assert client.post(
        "/api/usuarios",
        headers=h_admin,
        json={"username": "joao_api", "password": "outra-senha", "display_name": "Duplicado"},
    ).status_code == 400
    assert client.post(
        "/api/usuarios",
        headers=global_h,
        json={"username": "global_api", "password": "senha-global", "display_name": "Global"},
    ).status_code == 200

    # Usuário comum entra, mas não gerencia contas.
    login_maria = client.post("/api/auth/login", json={"username": "maria_api", "password": "senha-maria-api"})
    assert login_maria.status_code == 200
    h_maria = _cabecalho_sessao(login_maria.json()["session"])
    assert client.get("/api/usuarios", headers=h_maria).status_code == 403
    assert client.post("/api/usuarios", headers=h_maria, json={"username": "x_user", "password": "senha-x", "display_name": "X"}).status_code == 403

    # Perfil e token pessoal.
    perfil = client.post(
        "/api/usuarios/me/perfil",
        headers=h_maria,
        json={"display_name": "Maria Atualizada", "bio": "Prefiro respostas diretas e objetivas"},
    )
    assert perfil.status_code == 200
    assert perfil.json()["usuario"]["display_name"] == "Maria Atualizada"
    assert perfil.json()["usuario"]["bio"] == "Prefiro respostas diretas e objetivas"
    assert "username" in perfil.json()["usuario"]
    assert perfil.json()["usuario"]["username"] == "maria_api"

    # Avatar inválido é rejeitado.
    assert client.post("/api/usuarios/me/perfil", headers=h_maria, json={"avatar": "data:text/html;base64,abc"}).status_code == 400
    avatar_ok = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    perfil_avatar = client.post("/api/usuarios/me/perfil", headers=h_maria, json={"avatar": avatar_ok})
    assert perfil_avatar.status_code == 200
    assert perfil_avatar.json()["usuario"]["avatar"] == avatar_ok

    token_antigo = users.obter_token_usuario(maria["id"])
    assert client.get("/api/usuarios/me", headers={"x-token": token_antigo}).status_code == 200
    assert client.get("/api/usuarios/me", headers={"x-alfred-token": token_antigo.upper()}).status_code == 200
    assert client.get("/api/usuarios/me", headers={"x-token": "token-errado"}).status_code == 401
    regen = client.post("/api/usuarios/me/token", headers=h_maria)
    assert regen.status_code == 200
    token_novo = regen.json()["token"]
    assert token_novo != token_antigo
    assert client.get("/api/usuarios/me", headers={"x-token": token_antigo}).status_code == 401
    assert client.get("/api/usuarios/me", headers={"x-token": token_novo}).status_code == 200
    assert client.get("/api/estado-vivo", headers={"x-alfred-token": token_novo}).status_code == 200

    # Anotações ficam isoladas por usuário.
    assert client.post("/api/anotacoes", headers=h_maria, json={"titulo": "Nota Maria", "conteudo": "segredo da maria", "categoria": "Pessoal"}).status_code == 200
    assert client.post("/api/anotacoes", headers=h_admin, json={"titulo": "Nota Admin", "conteudo": "segredo do admin", "categoria": "Pessoal"}).status_code == 200
    mem_maria = client.get("/api/memoria", headers=h_maria).json()
    mem_admin = client.get("/api/memoria", headers=h_admin).json()
    assert [a["titulo"] for a in mem_maria["anotacoes"]] == ["Nota Maria"]
    assert [a["titulo"] for a in mem_admin["anotacoes"]] == ["Nota Admin"]
    assert mem_maria["usuario_id"] == maria["id"]

    # Admin troca para o perfil comum, recebe marca de retorno e volta.
    troca = client.post(f"/api/usuarios/{maria['id']}/entrar", headers=h_admin)
    assert troca.status_code == 200
    sessao_troca = troca.json()["session"]
    assert troca.json()["usuario"]["id"] == maria["id"]
    assert troca.json()["usuario"]["pode_retornar"] is True
    h_troca = _cabecalho_sessao(sessao_troca)
    assert client.get("/api/usuarios", headers=h_troca).status_code == 403
    volta = client.post("/api/auth/retornar", headers=h_troca)
    assert volta.status_code == 200
    assert volta.json()["usuario"]["is_admin"] is True
    assert "username" not in volta.json()["usuario"]
    assert client.post(f"/api/usuarios/{admin['id']}/remover", headers=h_admin).status_code == 400

    # Remoção invalida a sessão do usuário removido; a sessão que voltou a ser admin segue válida.
    removido = client.post(f"/api/usuarios/{maria['id']}/remover", headers=h_admin)
    assert removido.status_code == 200
    assert client.get("/api/usuarios/me", headers=h_troca).status_code == 200
    assert client.get("/api/usuarios/me", headers=h_maria).status_code == 401
    assert client.get("/api/usuarios/me", headers={"x-token": token_novo}).status_code == 401

    # Logout encerra a sessão administrativa.
    assert client.post("/api/auth/logout", headers=h_admin).status_code == 200
    assert client.get("/api/estado-vivo", headers=h_admin).status_code == 401


def test_personalidade_e_registros_isolados_por_usuario(tmp_path, monkeypatch):
    users, _pasta = _isolar_usuarios(tmp_path, monkeypatch)
    import personalidade as pers

    a = users.criar_usuario("alice_teste", "senha-alice", "Alice", bio="Alice prefere tom formal e direto")
    b = users.criar_usuario("bruno_teste", "senha-bruno", "Bruno", bio="Bruno prefere brincadeiras e exemplos")

    users.registrar_interacao_usuario(a["id"], "alice pergunta sobre python")
    users.salvar_preferencia_usuario(a["id"], "respostas curtas")
    users.salvar_anotacao_usuario(a["id"], "Nota A", "conteudo A")
    users.registrar_interacao_usuario(b["id"], "bruno pergunta sobre xadrez")

    reg_a = users.carregar_registros(a["id"])
    reg_b = users.carregar_registros(b["id"])
    assert reg_a["interacoes"] == 1 and reg_a["preferencias"] == ["respostas curtas"]
    assert reg_b["interacoes"] == 1 and reg_b["preferencias"] == []
    assert [n["titulo"] for n in users.carregar_anotacoes_usuario(a["id"])] == ["Nota A"]
    assert users.carregar_anotacoes_usuario(b["id"]) == []

    with pers.contexto_usuario(a["id"]):
        pers.registrar_interacao_personalidade("excelente, perfeito, obrigado")
        prompt_a = pers.obter_prompt_personalidade()
    with pers.contexto_usuario(b["id"]):
        pers.registrar_interacao_personalidade("lento, demorou, resuma")
        prompt_b = pers.obter_prompt_personalidade()

    assert "Alice" in prompt_a and "tom formal e direto" in prompt_a
    assert "Bruno" not in prompt_a and "brincadeiras" not in prompt_a
    assert "Bruno" in prompt_b and "brincadeiras" in prompt_b
    assert "Alice" not in prompt_b
    assert "respostas curtas" in prompt_a
    assert "respostas curtas" not in prompt_b

    estado_a = json.loads((users.pasta_usuario(a["id"]) / "personalidade.json").read_text(encoding="utf-8"))
    estado_b = json.loads((users.pasta_usuario(b["id"]) / "personalidade.json").read_text(encoding="utf-8"))
    assert estado_a["criador"]["nome"] == "Alice"
    assert estado_b["criador"]["nome"] == "Bruno"
    assert estado_a["estatisticas_interacao"]["total_mensagens"] == 1
    assert estado_b["estatisticas_interacao"]["total_mensagens"] == 1
    assert estado_a["tracos"] != estado_b["tracos"]

    pers.sincronizar_perfil_usuario(a["id"], "Alice Nova")
    assert "Alice Nova" in pers.obter_prompt_personalidade(a["id"])


def test_site_tem_login_perfil_usuarios_e_sem_prefill():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    for trecho in (
        'id="login-overlay"',
        'id="login-usuario"',
        'id="login-senha"',
        'id="login-perfis"',
        "function fazerLogin",
        "function inicializarSessao",
        "function carregarPerfisLogin",
        "x-alfred-session",
        "/api/auth/login",
        "/api/auth/sessao",
        "/api/auth/perfis",
        'id="tab-perfil"',
        'id="tab-usuarios"',
        "function salvarPerfil",
        "function regenerarTokenPerfil",
        "function criarUsuario",
        "function trocarParaUsuario",
        "function voltarPerfilAdmin",
        "perfil-avatar-file",
        "perfil-bio",
        "perfil-token",
        "novo-user-senha",
    ):
        assert trecho in html, trecho
    assert 'id="login-usuario" value=' not in html
    assert 'id="login-senha" value=' not in html
    assert 'id="perfil-nome" value=' not in html
    assert 'id="tab-btn-usuarios" style="display:none;"' in html
    assert 'id="login-overlay"' in html and 'id="modal-config"' in html
