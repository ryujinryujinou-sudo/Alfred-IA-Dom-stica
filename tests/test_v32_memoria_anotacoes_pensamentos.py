from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for pasta in (ROOT, ROOT / "servidor"):
    if str(pasta) not in sys.path:
        sys.path.insert(0, str(pasta))


def _isolar(tmp_path, monkeypatch):
    import personalidade
    import usuarios_alfred as users

    dados = tmp_path / "dados"
    pasta = dados / "runtime" / "usuarios"
    pasta.mkdir(parents=True)
    monkeypatch.setattr(users, "PASTA_USUARIOS", pasta)
    monkeypatch.setattr(users, "ARQUIVO_USUARIOS", pasta / "usuarios.json")
    monkeypatch.setattr(personalidade, "_USUARIO_ATIVO_PADRAO", None)
    personalidade.limpar_cache_personalidade()
    return users, dados, pasta


def _gravar_legado(dados: Path) -> None:
    (dados / "alfred_anotacoes.json").write_text(
        json.dumps(
            [
                {"id": 1, "data": "01/12/2026 10:00:00", "categoria": "Geral", "titulo": "Nota legada 1", "conteudo": "Conteúdo 1"},
                {"id": 2, "data": "02/12/2026 11:00:00", "categoria": "Estudo", "titulo": "Nota legada 2", "conteudo": "Conteúdo 2"},
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (dados / "alfred_pensamentos.json").write_text(
        json.dumps(
            [
                {"data": "01/12/2026 09:00:00", "titulo": "Pensamento legado 1", "detalhes": "Detalhe 1", "id": 1},
                {"data": "02/12/2026 09:30:00", "titulo": "Pensamento legado 2", "detalhes": "Detalhe 2", "id": 2},
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def test_migra_dados_legados_apenas_para_admin_e_uma_unica_vez(tmp_path, monkeypatch):
    users, dados, pasta = _isolar(tmp_path, monkeypatch)
    admin = users.criar_usuario("admin_legado", "senha-admin-123", "Sasha Admin", papel="admin")
    maria = users.criar_usuario("maria_legado", "senha-maria-123", "Maria")
    _gravar_legado(dados)

    assert users.carregar_anotacoes_usuario(maria["id"]) == []
    assert users.carregar_pensamentos_usuario(maria["id"]) == []

    notas = users.carregar_anotacoes_usuario(admin["id"])
    pensamentos = users.carregar_pensamentos_usuario(admin["id"])
    assert [n["titulo"] for n in notas] == ["Nota legada 1", "Nota legada 2"]
    assert [p["titulo"] for p in pensamentos] == ["Pensamento legado 1", "Pensamento legado 2"]

    pasta_admin = pasta / admin["id"]
    assert (pasta_admin / "anotacoes.json").exists()
    assert (pasta_admin / "pensamentos.json").exists()
    assert (pasta_admin / "migracao_legado_anotacoes.json").exists()
    assert (pasta_admin / "migracao_legado_pensamentos.json").exists()

    (pasta_admin / "anotacoes.json").write_text("[]", encoding="utf-8")
    assert users.carregar_anotacoes_usuario(admin["id"]) == []

    users.salvar_anotacao_usuario(admin["id"], "Nota nova", "Conteúdo novo")
    users.salvar_pensamento_usuario(admin["id"], "Pensamento novo", "Detalhe novo")
    assert [n["titulo"] for n in users.carregar_anotacoes_usuario(admin["id"])] == ["Nota nova"]
    assert [p["titulo"] for p in users.carregar_pensamentos_usuario(admin["id"])] == [
        "Pensamento legado 1",
        "Pensamento legado 2",
        "Pensamento novo",
    ]


def test_ferramentas_gravam_no_usuario_ativo_sem_poluir_arquivos_legais(tmp_path, monkeypatch):
    import ferramentas_alfred as fa
    import personalidade as pers

    users, dados, _pasta = _isolar(tmp_path, monkeypatch)
    admin = users.criar_usuario("admin_ferramentas", "senha-admin-123", "Sasha Admin", papel="admin")
    monkeypatch.setattr(fa, "ARQUIVO_ANOTACOES", str(dados / "alfred_anotacoes.json"))
    monkeypatch.setattr(fa, "ARQUIVO_PENSAMENTOS", str(dados / "alfred_pensamentos.json"))

    with pers.contexto_usuario(admin["id"]):
        fa.salvar_anotacao("Nota da ferramenta", "Conteúdo da ferramenta", "Geral")
        fa.registrar_pensamento_pesquisa("Pensamento da ferramenta", "Detalhes")
        assert [n["titulo"] for n in fa.carregar_anotacoes()] == ["Nota da ferramenta"]
        assert [p["titulo"] for p in fa.carregar_pensamentos()] == ["Pensamento da ferramenta"]

    assert not (dados / "alfred_anotacoes.json").exists()
    assert not (dados / "alfred_pensamentos.json").exists()
    assert [n["titulo"] for n in users.carregar_anotacoes_usuario(admin["id"])] == ["Nota da ferramenta"]
    assert [p["titulo"] for p in users.carregar_pensamentos_usuario(admin["id"])] == ["Pensamento da ferramenta"]

    pers.definir_usuario_ativo(None)
    with pers.contexto_usuario(None):
        fa.salvar_anotacao("Nota global", "Global")
        fa.registrar_pensamento_pesquisa("Pensamento global", "Global")
        assert [n["titulo"] for n in fa.carregar_anotacoes()] == ["Nota global"]
        assert [p["titulo"] for p in fa.carregar_pensamentos()] == ["Pensamento global"]


def test_tela_memoria_exibe_legado_migrado_e_atualiza_troca_de_usuario(tmp_path, monkeypatch):
    import alfred

    users, dados, _pasta = _isolar(tmp_path, monkeypatch)
    admin = users.criar_usuario("admin_tela", "senha-admin-123", "Sasha Admin", papel="admin")
    maria = users.criar_usuario("maria_tela", "senha-maria-123", "Maria")
    _gravar_legado(dados)
    users.salvar_anotacao_usuario(maria["id"], "Nota da Maria", "Conteúdo da Maria")

    class CaixaFake:
        def __init__(self):
            self.conteudo = ""

        def configure(self, **_kwargs):
            pass

        def delete(self, *_args):
            self.conteudo = ""

        def insert(self, _indice, texto):
            self.conteudo += texto

    app = object.__new__(alfred.AlfredApp)
    app.box_anotacoes = CaixaFake()
    app.box_pensamentos = CaixaFake()

    app.usuario_atual = {"id": admin["id"], "role": "admin", "is_admin": True}
    alfred.AlfredApp.atualizar_memoria_ui(app)
    assert "Nota legada 1" in app.box_anotacoes.conteudo
    assert "Pensamento legado 1" in app.box_pensamentos.conteudo
    assert "Nota da Maria" not in app.box_anotacoes.conteudo

    app.usuario_atual = {"id": maria["id"], "role": "user"}
    alfred.AlfredApp.atualizar_memoria_ui(app)
    assert "Nota da Maria" in app.box_anotacoes.conteudo
    assert "Nota legada 1" not in app.box_anotacoes.conteudo
    assert app.box_pensamentos.conteudo == ""


def test_api_memoria_migra_legado_do_admin_e_mantem_isolamento(tmp_path, monkeypatch):
    users, dados, _pasta = _isolar(tmp_path, monkeypatch)
    _gravar_legado(dados)
    monkeypatch.delenv("ALFRED_API_TOKEN", raising=False)
    import server_alfred as srv
    from fastapi.testclient import TestClient

    monkeypatch.setattr(srv, "API_TOKEN", "token-global-teste-alfred")
    srv.SESSOES.clear()
    admin = users.criar_usuario("admin_api_legado", "senha-admin-123", "Admin API", papel="admin")
    maria = users.criar_usuario("maria_api_legado", "senha-maria-123", "Maria API")
    client = TestClient(srv.app)

    mem_admin = client.get("/api/memoria", headers={"x-token": admin["token"]}).json()
    mem_maria = client.get("/api/memoria", headers={"x-token": maria["token"]}).json()
    assert [a["titulo"] for a in mem_admin["anotacoes"]] == ["Nota legada 2", "Nota legada 1"]
    assert [p["titulo"] for p in mem_admin["pensamentos"]] == ["Pensamento legado 2", "Pensamento legado 1"]
    assert mem_maria["anotacoes"] == []
    assert mem_maria["pensamentos"] == []

    assert client.post(
        "/api/anotacoes",
        headers={"x-token": maria["token"]},
        json={"titulo": "Nota Maria", "conteudo": "Privada", "categoria": "Pessoal"},
    ).status_code == 200
    mem_admin = client.get("/api/memoria", headers={"x-token": admin["token"]}).json()
    mem_maria = client.get("/api/memoria", headers={"x-token": maria["token"]}).json()
    assert all(a["titulo"] != "Nota Maria" for a in mem_admin["anotacoes"])
    assert [a["titulo"] for a in mem_maria["anotacoes"]] == ["Nota Maria"]
