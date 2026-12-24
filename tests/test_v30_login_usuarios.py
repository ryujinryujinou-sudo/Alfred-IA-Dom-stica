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
    import server_controller as sc
    partes = maria["token"].split("-")
    assert len(partes) == 3 and len(set(partes)) == 3
    assert all(parte in sc.PALAVRAS_TOKEN for parte in partes)
    assert users.obter_token_usuario(maria["id"]) == maria["token"]

    novo = users.regenerar_token(maria["id"])
    assert novo != maria["token"]
    partes_novo = novo.split("-")
    assert len(partes_novo) == 3 and len(set(partes_novo)) == 3
    assert all(parte in sc.PALAVRAS_TOKEN for parte in partes_novo)

    banco = json.loads(pasta.joinpath("usuarios.json").read_text(encoding="utf-8"))
    for usuario in banco["usuarios"]:
        if usuario.get("id") == maria["id"]:
            usuario["token"] = "token-antigo-com-muitas-palavras-extensas"
    pasta.joinpath("usuarios.json").write_text(json.dumps(banco), encoding="utf-8")
    migrado = users.obter_token_usuario(maria["id"])
    partes_migrado = migrado.split("-")
    assert len(partes_migrado) == 3 and len(set(partes_migrado)) == 3
    assert all(parte in sc.PALAVRAS_TOKEN for parte in partes_migrado)
    assert migrado != "token-antigo-com-muitas-palavras-extensas"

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
        "function criarUsuario",
        "function trocarParaUsuario",
        "function voltarPerfilAdmin",
        "perfil-avatar-file",
        "perfil-bio",
        "novo-user-senha",
        'id="login-aceite-termos"',
        'id="cadastro-aceite-termos"',
        'id="modal-termos"',
        "function abrirTermos",
        "function fecharTermos",
        "Termos de Uso",
        "Política de Privacidade",
        "A coleta de dados é local e não fica guardada em um servidor universal.",
        "aceite_termos: true",
        "versao_termos: VERSAO_TERMOS",
        'id="tour-overlay"',
        "TOUR_PASSOS",
        "PULAR TOUR",
        "CONCLUIR TOUR >>",
        "function iniciarTour",
        "function talvezIniciarTour",
        "function proximoPassoTour",
        "function concluirTour",
        "/api/usuarios/me/tour",
    ):
        assert trecho in html, trecho
    for ausente in (
        "function regenerarTokenPerfil",
        "function copiarTokenPerfil",
        "perfil-token",
        "TOKEN INDIVIDUAL DO SERVIDOR",
        "100 palavras",
    ):
        assert ausente not in html, ausente
    assert 'id="login-usuario" value=' not in html
    assert 'id="login-senha" value=' not in html
    assert 'id="perfil-nome" value=' not in html
    assert 'id="tab-btn-usuarios" style="display:none;"' in html
    assert 'id="login-overlay"' in html and 'id="modal-config"' in html


def test_sessao_persistida_entre_reinicios_e_logout_invalida(tmp_path, monkeypatch):
    users, srv, client = _cliente_isolado(tmp_path, monkeypatch)
    users.criar_usuario("admin_persist", "senha-admin-persist", "Admin Persist", papel="admin")
    login = client.post("/api/auth/login", json={"username": "admin_persist", "password": "senha-admin-persist"})
    assert login.status_code == 200
    sessao = login.json()["session"]
    h = _cabecalho_sessao(sessao)
    arquivo = tmp_path / "usuarios" / "sessoes.json"
    assert arquivo.is_file()
    assert arquivo.stat().st_mode & 0o777 == 0o600

    # Simula reinício do servidor: memória zerada, arquivo persistente recarregado.
    srv.SESSOES.clear()
    srv._SESSOES_ARQUIVO_ATUAL = None
    assert client.get("/api/estado-vivo", headers=h).status_code == 200
    info = client.get("/api/auth/sessao", headers=h)
    assert info.status_code == 200 and info.json()["usuario"]["is_admin"] is True

    assert client.post("/api/auth/logout", headers=h).status_code == 200
    srv.SESSOES.clear()
    srv._SESSOES_ARQUIVO_ATUAL = None
    assert client.get("/api/estado-vivo", headers=h).status_code == 401


def test_alterar_usuario_senha_e_excluir_propria_conta(tmp_path, monkeypatch):
    users, srv, client = _cliente_isolado(tmp_path, monkeypatch)
    admin = users.criar_usuario("admin_cred_old", "senha-admin-cred", "Admin Cred", papel="admin")
    maria = users.criar_usuario("maria_cred", "senha-maria-cred", "Maria Cred", bio="Bio inicial")
    joao = users.criar_usuario("joao_cred", "senha-joao-cred", "João Cred")

    login = client.post("/api/auth/login", json={"username": "maria_cred", "password": "senha-maria-cred"})
    h_maria = _cabecalho_sessao(login.json()["session"])

    # Alterar usuário/senha exige a senha atual.
    assert client.post(
        "/api/usuarios/me/perfil",
        headers=h_maria,
        json={"username": "maria_nova", "senha_atual": "errada"},
    ).status_code == 400
    assert client.post(
        "/api/usuarios/me/perfil",
        headers=h_maria,
        json={"username": "joao_cred", "senha_atual": "senha-maria-cred"},
    ).status_code == 400

    mudou_usuario = client.post(
        "/api/usuarios/me/perfil",
        headers=h_maria,
        json={"username": "maria_nova", "senha_atual": "senha-maria-cred"},
    )
    assert mudou_usuario.status_code == 200
    assert mudou_usuario.json()["usuario"]["username"] == "maria_nova"
    assert client.post("/api/auth/login", json={"username": "maria_cred", "password": "senha-maria-cred"}).status_code == 401
    login_novo = client.post("/api/auth/login", json={"username": "maria_nova", "password": "senha-maria-cred"})
    assert login_novo.status_code == 200

    # Sessão atual sobrevive à troca de senha; outra sessão da mesma conta é invalidada.
    login_extra = client.post("/api/auth/login", json={"username": "maria_nova", "password": "senha-maria-cred"})
    assert login_extra.status_code == 200
    h_extra = _cabecalho_sessao(login_extra.json()["session"])
    mudou_senha = client.post(
        "/api/usuarios/me/perfil",
        headers=h_maria,
        json={"senha_atual": "senha-maria-cred", "nova_senha": "senha-maria-nova"},
    )
    assert mudou_senha.status_code == 200
    assert client.get("/api/usuarios/me", headers=h_maria).status_code == 200
    assert client.get("/api/usuarios/me", headers=h_extra).status_code == 401
    assert client.post("/api/auth/login", json={"username": "maria_nova", "password": "senha-maria-cred"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "maria_nova", "password": "senha-maria-nova"}).status_code == 200

    # Admin também troca o próprio usuário sem expor o login no payload nem no JSON local.
    login_admin = client.post("/api/auth/login", json={"username": "admin_cred_old", "password": "senha-admin-cred"})
    assert login_admin.status_code == 200
    h_admin = _cabecalho_sessao(login_admin.json()["session"])
    mudou_admin = client.post(
        "/api/usuarios/me/perfil",
        headers=h_admin,
        json={"username": "admin_cred_novo", "senha_atual": "senha-admin-cred"},
    )
    assert mudou_admin.status_code == 200
    assert "username" not in mudou_admin.json()["usuario"]
    bruto = (tmp_path / "usuarios" / "usuarios.json").read_text(encoding="utf-8")
    assert "admin_cred_old" not in bruto
    assert "admin_cred_novo" not in bruto
    assert "senha-admin-cred" not in bruto
    assert client.post("/api/auth/login", json={"username": "admin_cred_old", "password": "senha-admin-cred"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "admin_cred_novo", "password": "senha-admin-cred"}).status_code == 200

    # Exclusão da própria conta exige senha, remove dados e invalida sessões.
    login_del = client.post("/api/auth/login", json={"username": "maria_nova", "password": "senha-maria-nova"})
    h_del = _cabecalho_sessao(login_del.json()["session"])
    assert client.post("/api/usuarios/me/excluir", headers=h_del, json={"senha": "errada"}).status_code == 400
    assert client.post("/api/usuarios/me/excluir", headers=h_del, json={"senha": "senha-maria-nova"}).status_code == 200
    assert client.get("/api/usuarios/me", headers=h_del).status_code == 401
    assert client.post("/api/auth/login", json={"username": "maria_nova", "password": "senha-maria-nova"}).status_code == 401
    assert users.obter_usuario(maria["id"]) is None
    assert not users.pasta_usuario(maria["id"]).exists() or not any(users.pasta_usuario(maria["id"]).iterdir())

    # Admin não pode excluir a própria conta; usuário comum pode ser removido pelo admin.
    assert client.post("/api/usuarios/me/excluir", headers=h_admin, json={"senha": "senha-admin-cred"}).status_code == 400
    assert client.post(f"/api/usuarios/{joao['id']}/remover", headers=h_admin).status_code == 200
    assert users.obter_usuario(joao["id"]) is None


def test_site_contas_multiplas_sair_excluir_e_credenciais():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    for trecho in (
        'id="modal-contas"',
        'id="contas-lista"',
        'id="btn-sair-conta"',
        'id="perfil-username"',
        'id="perfil-senha-atual"',
        'id="perfil-senha-nova"',
        'id="perfil-senha-confirmar"',
        'id="btn-excluir-conta"',
        "alfred_contas",
        "function carregarContasSalvas",
        "function atualizarContaSalva",
        "function abrirContas",
        "function usarContaSalva",
        "function sairContaAtual",
        "function salvarCredenciais",
        "function excluirMinhaConta",
        "/api/usuarios/me/excluir",
        "ADICIONAR CONTA",
        "EXCLUIR MINHA CONTA",
        "SALVAR USUÁRIO / SENHA",
        "PEDE SENHA",
        'id="login-cadastro"',
        'id="btn-login-cadastro"',
        "function abrirCadastroConta",
        "function criarContaLogin",
        "/api/auth/registrar",
        "CRIAR NOVA CONTA",
    ):
        assert trecho in html, trecho
    assert 'id="login-contas"' in html
    assert 'id="btn-login-cancelar"' in html


def test_registrar_nova_conta_local_e_remota_com_token(tmp_path, monkeypatch):
    users, srv, client = _cliente_isolado(tmp_path, monkeypatch)
    from fastapi.testclient import TestClient

    payload = {
        "username": "nova_conta",
        "password": "senha-nova-conta",
        "display_name": "Nova Conta",
    }
    remoto = TestClient(srv.app, client=("100.64.10.7", 50000))
    assert remoto.post("/api/auth/registrar", json=payload).status_code == 401
    assert remoto.post(
        "/api/auth/registrar",
        json={**payload, "token_servidor": "token-errado"},
    ).status_code == 401
    assert users.autenticar("nova_conta", "senha-nova-conta") is None

    criada_remota = remoto.post(
        "/api/auth/registrar",
        json={**payload, "token_servidor": "TOKEN: token-global-teste-alfred"},
    )
    assert criada_remota.status_code == 200
    dados = criada_remota.json()
    assert dados["session"]
    assert dados["usuario"]["username"] == "nova_conta"
    assert not dados["usuario"]["is_admin"]
    assert "password_hash" not in dados["usuario"] and "salt" not in dados["usuario"]
    assert client.get("/api/usuarios/me", headers=_cabecalho_sessao(dados["session"])).status_code == 200
    assert [p["username"] for p in client.get("/api/auth/perfis").json()["perfis"]] == ["nova_conta"]

    # Duplicidade é rejeitada e o cadastro local não exige token.
    assert client.post("/api/auth/registrar", json=payload).status_code == 400
    local = client.post(
        "/api/auth/registrar",
        json={
            "username": "conta_local",
            "password": "senha-local",
            "display_name": "Conta Local",
        },
    )
    assert local.status_code == 200
    assert local.json()["usuario"]["username"] == "conta_local"
    assert client.post("/api/auth/login", json={"username": "conta_local", "password": "senha-local"}).status_code == 200


def test_api_aceite_termos_privacidade_e_tour(tmp_path, monkeypatch):
    users, srv, client = _cliente_isolado(tmp_path, monkeypatch)
    esposta = client.get("/api/termos")
    assert esposta.status_code == 200
    dados = esposta.json()
    assert dados["documentos"]["uso"]["titulo"] == "Termos de Uso"
    assert dados["documentos"]["privacidade"]["titulo"] == "Política de Privacidade"
    for doc in dados["documentos"].values():
        assert "não fica guardada em um servidor universal" in doc["texto"]
        assert "local" in doc["texto"].lower()

    registrada = client.post(
        "/api/auth/registrar",
        json={
            "username": "tour_novo",
            "password": "senha-tour-nova",
            "display_name": "Tour Novo",
            "aceite_termos": True,
            "versao_termos": dados["versao"],
        },
    )
    assert registrada.status_code == 200
    usuario = registrada.json()["usuario"]
    assert usuario["tour_concluido"] is False
    assert usuario["termos_versao"] == dados["versao"]
    assert usuario["termos_aceitos_em"]
    h = _cabecalho_sessao(registrada.json()["session"])
    assert client.get("/api/usuarios/me", headers=h).json()["usuario"]["tour_concluido"] is False

    concluido = client.post("/api/usuarios/me/tour", headers=h)
    assert concluido.status_code == 200
    assert concluido.json()["usuario"]["tour_concluido"] is True
    assert client.get("/api/usuarios/me", headers=h).json()["usuario"]["tour_concluido"] is True

    relogin = client.post(
        "/api/auth/login",
        json={
            "username": "tour_novo",
            "password": "senha-tour-nova",
            "aceite_termos": True,
            "versao_termos": "2099-01-01",
        },
    )
    assert relogin.status_code == 200
    assert relogin.json()["usuario"]["termos_versao"] == "2099-01-01"
    assert client.post("/api/usuarios/me/tour", headers={"x-token": "errado"}).status_code == 401


def test_documentos_legais_e_modulo_de_termos():
    import re

    import termos_alfred as termos

    assert termos.VERSAO_TERMOS == "2026-12-24"
    assert "Termos de Uso" in termos.TERMOS_TEXTO
    assert termos.PRIVACIDADE_TITULO == "Política de Privacidade"
    assert "POLÍTICA DE PRIVACIDADE" in termos.PRIVACIDADE_TEXTO
    assert termos.AVISO_LOCAL in termos.TERMOS_TEXTO
    assert termos.AVISO_LOCAL in termos.PRIVACIDADE_TEXTO
    assert termos.documento("privacidade")["titulo"] == "Política de Privacidade"
    termos_md = termos.TERMOS_TEXTO
    priv_md = termos.PRIVACIDADE_TEXTO
    assert "servidor universal" in termos_md and "local" in termos_md
    assert "servidor universal" in priv_md and "OCR" in priv_md

    for termo in ("Tailscale", "rotina", "calendário", "anexos", "vídeo", "CONFIGURAÇÕES", "Voice Link"):
        assert termo.lower() in termos_md.lower(), termo
    for termo in ("Tailscale", "rotina", "calendário", "anexos", "vídeo", "SSRF", "PBKDF2"):
        assert termo.lower() in priv_md.lower(), termo

    arquivos = {
        "TERMOS_DE_USO.md": termos_md,
        "POLITICA_DE_PRIVACIDADE.md": priv_md,
    }
    for nome, texto_modulo in arquivos.items():
        caminho = ROOT / "docs" / nome
        assert caminho.exists()
        conteudo = caminho.read_text(encoding="utf-8")
        assert termos.VERSAO_TERMOS in conteudo
        normalizado = " ".join(
            re.sub(r"^#{1,2} ", "", conteudo, flags=re.MULTILINE).replace("**", "").split()
        )
        assert normalizado == " ".join(texto_modulo.split())

    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert f'const VERSAO_TERMOS = "{termos.VERSAO_TERMOS}";' in html
    assert termos_md in html
    assert priv_md in html
