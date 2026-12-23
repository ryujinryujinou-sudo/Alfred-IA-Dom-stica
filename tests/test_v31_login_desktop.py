from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for pasta in (ROOT, ROOT / "servidor"):
    if str(pasta) not in sys.path:
        sys.path.insert(0, str(pasta))


def _isolar(tmp_path, monkeypatch):
    import usuarios_alfred as users
    import personalidade
    import sessao_desktop_alfred as sdesk

    pasta = tmp_path / "usuarios"
    pasta.mkdir()
    monkeypatch.setattr(users, "PASTA_USUARIOS", pasta)
    monkeypatch.setattr(users, "ARQUIVO_USUARIOS", pasta / "usuarios.json")
    personalidade.limpar_cache_personalidade()
    return users, sdesk, pasta


def test_sessao_desktop_persiste_login_seguro_e_oculta_admin(tmp_path, monkeypatch):
    users, sdesk, pasta = _isolar(tmp_path, monkeypatch)
    admin = users.criar_usuario("admin_oculto_teste", "SenhaAdmin123", "Sasha Admin", papel="admin")

    resultado = sdesk.autenticar_e_entrar("admin_oculto_teste", "SenhaAdmin123")
    assert resultado["session"]
    assert resultado["usuario"]["is_admin"] is True
    assert "username" not in resultado["usuario"]
    assert "password_hash" not in resultado["usuario"]
    assert len(resultado["usuario"]["token_servidor"].split("-")) == 3

    arquivo_sessoes = pasta / "sessoes_desktop.json"
    assert arquivo_sessoes.exists()
    assert stat.S_IMODE(arquivo_sessoes.stat().st_mode) == 0o600
    conteudo = arquivo_sessoes.read_text(encoding="utf-8")
    assert "admin_oculto_teste" not in conteudo

    contas = sdesk.listar_contas_salvas()
    assert len(contas) == 1
    assert contas[0]["is_admin"] is True
    assert contas[0]["username"] == ""
    assert contas[0]["tem_sessao"] is True and contas[0]["ativa"] is True
    assert sdesk.sessao_ativa()["usuario"]["id"] == admin["id"]
    assert all(p["id"] != admin["id"] for p in sdesk.listar_perfis_publicos())

    try:
        sdesk.excluir_conta_atual("SenhaAdmin123")
        raise AssertionError("admin não deveria ser excluído")
    except ValueError as exc:
        assert "administrativa" in str(exc).lower()

    sdesk.sair_conta_atual()
    assert sdesk.sessao_ativa() is None
    contas = sdesk.listar_contas_salvas()
    assert len(contas) == 1 and contas[0]["tem_sessao"] is False
    assert "admin_oculto_teste" not in arquivo_sessoes.read_text(encoding="utf-8")


def test_multicontas_troca_sair_senha_nome_exclusao_e_config(tmp_path, monkeypatch):
    users, sdesk, pasta = _isolar(tmp_path, monkeypatch)
    a = sdesk.criar_conta_e_entrar("operador_a", "senha123", "Operador A")
    uid_a = a["usuario"]["id"]
    b = sdesk.criar_conta_e_entrar("operador_b", "senha456", "Operador B")
    uid_b = b["usuario"]["id"]
    assert len(sdesk.listar_contas_salvas()) == 2
    assert sdesk.sessao_ativa()["usuario"]["id"] == uid_b

    trocado = sdesk.trocar_conta(uid_a)
    assert trocado["usuario"]["username"] == "operador_a"
    assert sdesk.sessao_ativa()["usuario"]["id"] == uid_a

    assert sdesk.sair_conta_atual() is True
    assert sdesk.sessao_ativa() is None
    contas = {c["user_id"]: c for c in sdesk.listar_contas_salvas()}
    assert contas[uid_a]["tem_sessao"] is False
    assert contas[uid_b]["tem_sessao"] is True
    with pytest.raises(ValueError):
        sdesk.trocar_conta(uid_a)

    relogin = sdesk.autenticar_e_entrar("operador_a", "senha123")
    assert relogin["usuario"]["id"] == uid_a
    with pytest.raises(ValueError):
        sdesk.autenticar_e_entrar("operador_a", "senha-errada")

    with pytest.raises(ValueError):
        sdesk.atualizar_perfil_conta(uid_a, username="operador_novo", senha_atual="errada")
    atualizado = sdesk.atualizar_perfil_conta(
        uid_a,
        username="operador_novo",
        display_name="Operador Editado",
        bio="Chame-me de Operador.",
        senha_atual="senha123",
        nova_senha="novaSenha99",
    )
    assert atualizado["usuario"]["username"] == "operador_novo"
    assert atualizado["usuario"]["display_name"] == "Operador Editado"
    assert atualizado["usuario"]["bio"] == "Chame-me de Operador."
    with pytest.raises(ValueError):
        sdesk.autenticar_e_entrar("operador_a", "senha123")
    assert sdesk.autenticar_e_entrar("operador_novo", "novaSenha99")["usuario"]["id"] == uid_a

    config = sdesk.salvar_config({"notificar_pc_ao_terminar": False})
    assert config["notificar_pc_ao_terminar"] is False
    assert sdesk.obter_config()["notificar_pc_ao_terminar"] is False

    sdesk.trocar_conta(uid_b)
    with pytest.raises(ValueError):
        sdesk.excluir_conta_atual("senha-errada")
    assert sdesk.excluir_conta_atual("senha456") is True
    assert sdesk.sessao_ativa() is None
    assert all(c["user_id"] != uid_b for c in sdesk.listar_contas_salvas())
    assert users.obter_usuario(uid_b) is None
    assert not (pasta / uid_b).exists()


def test_desktop_smoke_login_por_primeiro_acesso_perfil_contas_e_exclusao(tmp_path, monkeypatch):
    if not os.environ.get("DISPLAY"):
        pytest.skip("DISPLAY ausente para smoke test da GUI desktop")
    users, sdesk, pasta = _isolar(tmp_path, monkeypatch)
    import alfred

    monkeypatch.setattr(alfred.AlfredApp, "_boot_servicos_background", lambda self: None)
    import tkinter.messagebox as mb
    monkeypatch.setattr(mb, "askyesno", lambda *a, **k: True)

    try:
        app = alfred.AlfredApp()
    except Exception as exc:
        pytest.skip(f"Tk/CustomTkinter indisponível: {exc}")
    try:
        app.update()
        assert app._login_overlay is not None
        assert app.usuario_atual is None

        ov = app._login_overlay
        assert hasattr(ov, "var_termos") and hasattr(ov, "chk_termos")
        assert ov._termos_aceitos() is False
        ov._toggle_cadastro(True)
        app.update()
        ov.entry_cad_usuario.insert(0, "operador_ui")
        ov.entry_cad_nome.insert(0, "Operador UI")
        ov.entry_cad_senha.insert(0, "senha123")
        ov.entry_cad_confirmar.insert(0, "senha123")
        ov._criar_conta()
        app.update()
        assert app.usuario_atual is None
        assert "Termos de Uso" in ov.lbl_cadastro_status.cget("text")
        ov.var_termos.set(True)
        ov._criar_conta()
        app.update()
        assert app.usuario_atual["username"] == "operador_ui"
        assert app._login_overlay is None
        assert app.usuario_atual["tour_concluido"] is False
        assert app._tour_overlay is not None
        tour = app._tour_overlay
        assert len(tour.lbl_titulo.cget("text")) > 0
        tour.proximo()
        tour.pular()
        app.update()
        assert app._tour_overlay is None
        assert users.obter_usuario(app.usuario_atual["id"])["tour_concluido"] is True
        assert app.usuario_atual["tour_concluido"] is True
        assert "Operador UI" in app.lbl_sidebar_nome.cget("text")
        assert "operador_ui" in app.lbl_sidebar_login.cget("text")
        assert "Operador UI" in app.chat_box.get("1.0", "end")

        app.trocar_aba("perfil")
        app.update()
        tela = app.telas["perfil"]
        assert tela.entry_nome.get() == "Operador UI"
        assert tela.entry_username.get() == "operador_ui"
        assert not hasattr(tela, "entry_token")
        assert not hasattr(tela, "_copiar_token")
        assert not hasattr(tela, "_regenerar_token")

        tela.entry_nome.delete(0, "end")
        tela.entry_nome.insert(0, "Operador Editado")
        tela.txt_bio.insert("1.0", "Chame-me de Operador.")
        tela.salvar_perfil()
        app.update()
        assert app.usuario_atual["display_name"] == "Operador Editado"
        assert "Operador Editado" in app.lbl_sidebar_nome.cget("text")

        tela.var_notificar_pc.set(False)
        tela._alternar_notificacao_pc()
        assert sdesk.obter_config()["notificar_pc_ao_terminar"] is False
        assert app.notificar_pc_ao_terminar is False

        uid1 = app.usuario_atual["id"]
        app._abrir_login_adicionar()
        app.update()
        ov = app._login_overlay
        assert ov is not None
        ov._toggle_cadastro(True)
        ov.entry_cad_usuario.insert(0, "segunda_conta")
        ov.entry_cad_nome.insert(0, "Segunda Conta")
        ov.entry_cad_senha.insert(0, "abc12345")
        ov.entry_cad_confirmar.insert(0, "abc12345")
        ov.var_termos.set(True)
        ov._criar_conta()
        app.update()
        assert app.usuario_atual["username"] == "segunda_conta"
        assert app._tour_overlay is not None
        app._tour_overlay.pular()
        app.update()
        assert len(sdesk.listar_contas_salvas()) == 2
        assert app._trocar_conta_rapida(uid1) is True
        app.update()
        assert app.usuario_atual["username"] == "operador_ui"

        app._sair_conta_atual()
        app.update()
        assert app.usuario_atual is None
        assert app._login_overlay is not None
        contas = sdesk.listar_contas_salvas()
        assert any(c["username"] == "operador_ui" and not c["tem_sessao"] for c in contas)
        ov = app._login_overlay
        assert ov.entry_usuario.get() == "operador_ui"
        ov.entry_senha.insert(0, "senha123")
        ov._entrar()
        app.update()
        assert app.usuario_atual is None
        assert "Termos de Uso" in ov.lbl_login_status.cget("text")
        ov.var_termos.set(True)
        ov._entrar()
        app.update()
        assert app.usuario_atual["username"] == "operador_ui"
        assert app._tour_overlay is None

        app.trocar_aba("perfil")
        app.update()
        tela = app.telas["perfil"]
        tela.entry_senha_atual.insert(0, "senha123")
        tela.excluir_conta()
        app.update()
        assert app.usuario_atual is None
        assert app._login_overlay is not None
        assert all(c["username"] != "operador_ui" for c in sdesk.listar_contas_salvas())
        assert app._login_overlay.frame_cadastro.winfo_manager() != ""
    finally:
        try:
            app._encerrar_aplicacao()
        except Exception:
            try:
                app.destroy()
            except Exception:
                pass


def test_desktop_admin_nao_expõe_login_na_ui(tmp_path, monkeypatch):
    if not os.environ.get("DISPLAY"):
        pytest.skip("DISPLAY ausente para smoke test da GUI desktop")
    users, sdesk, pasta = _isolar(tmp_path, monkeypatch)
    users.criar_usuario("admin_ui_secreto", "SenhaAdminUi9", "Sasha Admin", papel="admin")
    import alfred

    monkeypatch.setattr(alfred.AlfredApp, "_boot_servicos_background", lambda self: None)
    try:
        app = alfred.AlfredApp()
    except Exception as exc:
        pytest.skip(f"Tk/CustomTkinter indisponível: {exc}")
    try:
        app.update()
        ov = app._login_overlay
        assert ov is not None
        ov.entry_usuario.insert(0, "admin_ui_secreto")
        ov.entry_senha.insert(0, "SenhaAdminUi9")
        ov.var_termos.set(True)
        ov._entrar()
        app.update()
        assert app.usuario_atual["is_admin"] is True
        assert "username" not in app.usuario_atual
        assert "ADMIN" in app.lbl_sidebar_login.cget("text")
        assert "admin_ui_secreto" not in app.lbl_sidebar_login.cget("text")
        assert "admin_ui_secreto" not in app.lbl_sidebar_nome.cget("text")
        assert "admin_ui_secreto" not in app.lbl_usuario_topo.cget("text")
        assert "admin_ui_secreto" not in (pasta / "sessoes_desktop.json").read_text(encoding="utf-8")

        app.trocar_aba("perfil")
        app.update()
        tela = app.telas["perfil"]
        assert tela.entry_username.get() == ""
        assert "admin_ui_secreto" not in tela.lbl_login_atual.cget("text")
        assert tela.btn_excluir_conta.cget("state") == "disabled"
        assert sdesk.listar_contas_salvas()[0]["username"] == ""
    finally:
        try:
            app._encerrar_aplicacao()
        except Exception:
            try:
                app.destroy()
            except Exception:
                pass
