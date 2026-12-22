from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

import caminhos_alfred  # noqa: F401
import agente_programacao_alfred as ag
import ferramentas_alfred as fa
import indice_projeto_alfred as idx


def _isolar(tmp_path, monkeypatch):
    raiz = tmp_path.resolve()
    monkeypatch.setattr(fa, "_RAIZ_USUARIO", raiz)
    monkeypatch.setattr(fa, "_raizes_escrita_permitidas", lambda: [raiz])
    monkeypatch.setattr(fa, "_patch_history_path", lambda: str(tmp_path / "patch_history.json"))
    monkeypatch.setattr(fa, "BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setattr(idx, "DB_INDICE", tmp_path / "indice.db")
    return raiz


def test_preparar_projeto_cria_pasta_permitida_e_ativa_nova_raiz(tmp_path, monkeypatch):
    raiz = _isolar(tmp_path, monkeypatch)
    documentos = raiz / "Documentos"
    documentos.mkdir()
    atual = raiz / "proj"
    atual.mkdir()
    alvo = documentos / "teste"
    prompt = (
        f"Alfred, eu gostaria que você criasse uma pasta em {documentos} chamada 'teste' "
        "e dentro desta pasta você fizesse o projeto de uma calculadora feita em python."
    )

    res = ag.preparar_projeto_para_pedido(prompt, atual)
    assert res["ok"] is True
    assert res["mudou"] is True
    assert res["criado"] is True
    assert Path(res["projeto"]) == alvo.resolve()
    assert alvo.is_dir()

    res_existente = ag.preparar_projeto_para_pedido(
        f"Crie uma pasta chamada teste em {documentos}", atual
    )
    assert res_existente["ok"] is True and res_existente["mudou"] is True
    assert res_existente["criado"] is False
    assert Path(res_existente["projeto"]) == alvo.resolve()

    res_atual = ag.preparar_projeto_para_pedido(f"Crie o projeto em {alvo}", alvo)
    assert res_atual["ok"] is True and res_atual["mudou"] is False and res_atual["atual"] is True

    monkeypatch.setenv("HOME", str(raiz))
    res_tilde = ag.preparar_projeto_para_pedido(
        "Crie uma pasta em ~/Documentos chamada 'teste_tilde' e faça um app em python", atual
    )
    assert res_tilde["ok"] is True and res_tilde["mudou"] is True
    assert Path(res_tilde["projeto"]) == (documentos / "teste_tilde").resolve()
    assert (documentos / "teste_tilde").is_dir()


def test_preparar_projeto_bloqueia_fora_das_raizes_e_nomes_sensiveis(tmp_path, monkeypatch):
    raiz = _isolar(tmp_path, monkeypatch)
    documentos = raiz / "Documentos"
    documentos.mkdir()
    atual = raiz / "proj"
    atual.mkdir()

    fora = ag.preparar_projeto_para_pedido("Crie uma pasta em /tmp/alfred_pasta_proibida_xyz", atual)
    assert fora["ok"] is False
    assert "fora" in fora["erro"].lower()
    assert not Path("/tmp/alfred_pasta_proibida_xyz").exists()

    sensivel = ag.preparar_projeto_para_pedido(
        f"Crie uma pasta em {documentos} chamada .env", atual
    )
    assert sensivel["ok"] is False
    assert "sensível" in sensivel["erro"].lower()

    oculta = ag.preparar_projeto_para_pedido(
        f"Crie um projeto em {documentos}/.config", atual
    )
    assert oculta["ok"] is False
    assert "oculta" in oculta["erro"].lower() or "sensível" in oculta["erro"].lower()
    assert not (documentos / ".config").exists()


def test_contexto_projeto_vazio_rapido_sem_indexar_nem_diagnosticar(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    vazio = tmp_path / "novo_projeto"
    vazio.mkdir()

    def _proibido(*_args, **_kwargs):
        raise AssertionError("projeto vazio não deveria indexar nem diagnosticar")

    monkeypatch.setattr(ag, "indexar_projeto", _proibido)
    monkeypatch.setattr(ag, "diagnosticar_projeto", _proibido)
    sessao = ag.SessaoProgramacao(vazio, gerar_fn=lambda mensagens, cancelar=None: "{}")
    contexto = sessao.construir_contexto("Crie uma calculadora em Python")
    assert "vazio" in contexto.lower()
    assert "caminhos relativos" in contexto.lower()
    assert str(vazio) in contexto


def test_prompt_unico_envia_regras_de_raiz_e_criacao(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "alpha.py").write_text("VALOR = 1\n", encoding="utf-8")
    capturadas = []

    def _gerar(mensagens, cancelar=None):
        capturadas.extend(mensagens)
        return json.dumps({"resposta": "ok", "plano": [], "acoes": []})

    sessao = ag.SessaoProgramacao(proj, gerar_fn=_gerar)
    resultado = sessao.processar("Explique alpha.py", modo="explicar")
    assert resultado["ok"] is True
    sistema = capturadas[0]["content"]
    usuario = capturadas[-1]["content"]
    assert sistema.count("Tipos de ação permitidos") == 1
    assert "Tipos de ação permitidos" not in usuario
    assert "raiz ativa" in sistema
    assert "caminhos relativos" in sistema
    assert "mkdir" in sistema
    assert "não crie uma subpasta com o mesmo nome da raiz" in sistema.lower()
    assert "Python" in sistema and "JavaScript" in sistema and "Rust" in sistema
    assert "CONTEXTO DO PROJETO" in usuario


def test_streaming_emite_status_digitando_codigo(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "mod.py").write_text("X = 1\n", encoding="utf-8")
    resposta_json = json.dumps({"resposta": "ok", "plano": [], "acoes": []})

    def _fake_stream(**_kwargs):
        yield {"message": {"content": resposta_json[:8]}}
        yield {"message": {"content": resposta_json[8:]}}

    monkeypatch.setattr(ag.fa, "chat_ollama_seguro", _fake_stream)
    eventos = []
    sessao = ag.SessaoProgramacao(proj)
    resultado = sessao.processar("Explique mod.py", modo="explicar", on_evento=eventos.append)
    assert resultado["ok"] is True and resultado["resposta"] == "ok"
    status = [e.get("texto") for e in eventos if e.get("tipo") == "status"]
    assert "Alfred está digitando código..." in status


def test_json_invalido_tem_segunda_chance_sem_gravar_parcial(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    proj.mkdir()
    respostas = [
        "Não consegui seguir o formato agora, mas aqui está uma ideia.",
        json.dumps({
            "resposta": "Arquivo criado.",
            "plano": ["Criar calc.py"],
            "acoes": [{"tipo": "criar", "caminho": "calc.py", "conteudo": "VALOR = 1\n"}],
        }),
    ]

    def _gerar(mensagens, cancelar=None):
        return respostas.pop(0)

    sessao = ag.SessaoProgramacao(proj, gerar_fn=_gerar, max_rodadas=2)
    resultado = sessao.processar(
        "Crie calc.py com VALOR igual a 1",
        modo="editar",
        executar_testes_agora=False,
    )
    assert resultado["ok"] is True
    assert resultado["rodadas"] == 2
    assert (proj / "calc.py").read_text(encoding="utf-8") == "VALOR = 1\n"


def test_anexos_texto_entra_no_prompt_e_midia_vira_asset(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    proj.mkdir()
    script = tmp_path / "script.py"
    script.write_text("def dobro(x):\n    return x * 2\n", encoding="utf-8")
    gif = tmp_path / "foto.gif"
    gif.write_bytes(b"GIF89a" + b"0" * 120)
    segredo = tmp_path / "privado" / ".env"
    segredo.parent.mkdir()
    segredo.write_text("TOKEN=abc\n", encoding="utf-8")
    token = tmp_path / "token.json"
    token.write_text('{"token":"x"}\n', encoding="utf-8")

    prep = ag.preparar_anexos_chat(proj, [str(script), str(gif), str(segredo), str(token)])
    assert prep["ok"] is True
    assert "ARQUIVOS ANEXADOS PELO USUÁRIO" in prep["prompt"]
    assert "def dobro(x):" in prep["prompt"]
    assert "anexos/foto.gif" in prep["prompt"]
    assert (proj / "anexos" / "foto.gif").is_file()
    assert not (proj / "script.py").exists()
    erros = " ".join(prep["erros"]).lower()
    assert "sensível" in erros
    assert any(a["nome"] == "script.py" and a["texto_incluido"] for a in prep["anexos"])
    assert any(a["nome"] == "foto.gif" and a["caminho"] == "anexos/foto.gif" for a in prep["anexos"])

    # Cópia repetida com o mesmo nome não sobrescreve o asset anterior.
    gif2 = tmp_path / "outra" / "foto.gif"
    gif2.parent.mkdir()
    gif2.write_bytes(b"GIF89a" + b"1" * 50)
    prep2 = ag.preparar_anexos_chat(proj, [str(gif2)])
    assert prep2["ok"] is True
    assert (proj / "anexos" / "foto_1.gif").is_file()
    assert (proj / "anexos" / "foto.gif").read_bytes().startswith(b"GIF89a" + b"0" * 10)


def test_ui_prepara_projeto_e_anexos_no_code_chat(tmp_path, monkeypatch):
    if not os.environ.get("DISPLAY"):
        pytest.skip("DISPLAY ausente para smoke test de UI")
    import tkinter as tk
    import customtkinter as ctk
    import programacao_alfred as prog

    raiz = _isolar(tmp_path, monkeypatch)
    documentos = raiz / "Documentos"
    documentos.mkdir()
    proj = raiz / "proj"
    proj.mkdir()
    anexo = raiz / "extra.py"
    anexo.write_text("VALOR = 7\n", encoding="utf-8")
    alvo = (documentos / "teste").resolve()
    capturado = {}

    class FakeSessao:
        def __init__(self, projeto):
            capturado["projeto"] = str(projeto)
            self.tem_checkpoint = False
            self.checkpoints = []

        def processar(self, prompt, modo="auto", cancelar=None, on_evento=None):
            capturado["prompt"] = prompt
            if on_evento:
                on_evento({"tipo": "status", "texto": "Alfred está pensando..."})
            return {
                "ok": True,
                "cancelado": False,
                "resposta": "Projeto criado.",
                "arquivos_alterados": [],
                "checkpoints": [],
                "duracao_s": 0.01,
            }

        def reverter_ate(self, ids):
            return {"ok": True, "arquivos": [], "revertidos": []}

    monkeypatch.setattr(prog, "PASTA_BASE", str(proj))
    monkeypatch.setattr(prog, "SessaoProgramacao", FakeSessao)
    ctk.set_appearance_mode("dark")
    try:
        root = ctk.CTk()
    except tk.TclError as exc:
        pytest.skip(f"Tk indisponível: {exc}")
    try:
        root.geometry("1024x720")
        ui = prog.EstudioProgramacaoUI(root)
        ui.pack(fill="both", expand=True)
        ui._anexos_chat = [str(anexo)]
        ui._atualizar_hint_anexos_chat()
        root.update()
        assert ui.btn_anexar_chat.cget("text") == "ANEXAR [1]"
        assert "ANEXOS (1)" in ui.lbl_prompt_hint.cget("text")

        prompt = (
            f"Crie uma pasta em {documentos} chamada 'teste' e dentro dela "
            "faça uma calculadora em Python."
        )
        ui.entry_prompt_code.insert("1.0", prompt)
        ui.enviar_prompt_chat("auto")
        prazo = time.time() + 6
        while (ui.gerando or not capturado) and time.time() < prazo:
            root.update()
            time.sleep(0.02)
        root.update()
        assert ui.gerando is False
        assert capturado["projeto"] == str(alvo)
        assert alvo.is_dir()
        assert "PROJETO ATIVO" in capturado["prompt"]
        assert "NÃO crie uma pasta com esse mesmo nome" in capturado["prompt"]
        assert "ARQUIVOS ANEXADOS PELO USUÁRIO" in capturado["prompt"]
        assert "VALOR = 7" in capturado["prompt"]
        conversa = ui.chat_code.get("1.0", "end-1c")
        assert "// PROJETO" in conversa
        assert "// ANEXOS" in conversa
        assert "PROJETO: teste" in ui.lbl_subtitulo_chat.cget("text")
        assert ui._anexos_chat == []
        assert ui.btn_anexar_chat.cget("state") == "normal"
    finally:
        try:
            root.destroy()
        except Exception:
            pass


def test_pedido_de_projeto_bloqueia_mkdir_redundante_e_cria_arquivos_na_raiz(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    proj = tmp_path / "Documentos" / "teste"
    proj.mkdir(parents=True)
    respostas = [
        json.dumps({
            "resposta": "Pasta 'teste' criada e calculadora em Python programada.",
            "plano": [],
            "acoes": [{"tipo": "comando", "comando": "mkdir teste"}],
        }),
        json.dumps({
            "resposta": "Calculadora criada.",
            "plano": [],
            "acoes": [{
                "tipo": "criar",
                "caminho": "teste/calculadora.py",
                "conteudo": "def somar(a, b):\n    return a + b\n",
            }],
        }),
    ]
    prompts = []

    def _gerar(mensagens, cancelar=None):
        prompts.append(mensagens[-1]["content"])
        return respostas.pop(0)

    sessao = ag.SessaoProgramacao(proj, gerar_fn=_gerar, max_rodadas=2)
    resultado = sessao.processar(
        f"Crie uma pasta em {tmp_path / 'Documentos'} chamada 'teste' e programe uma calculadora em Python.",
        modo="editar",
        executar_testes_agora=False,
    )
    assert resultado["ok"] is True
    assert (proj / "calculadora.py").is_file()
    assert not (proj / "teste").exists()
    assert resultado["arquivos_alterados"] == ["calculadora.py"]
    assert "mkdir redundante" in prompts[1].lower()


def test_pedido_de_projeto_sem_arquivos_nao_reporta_sucesso_falso(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    proj = tmp_path / "Documentos" / "teste"
    proj.mkdir(parents=True)

    def _gerar(mensagens, cancelar=None):
        return json.dumps({
            "resposta": "Pasta 'teste' criada e calculadora em Python programada.",
            "plano": [],
            "acoes": [{"tipo": "comando", "comando": "mkdir teste"}],
        })

    sessao = ag.SessaoProgramacao(proj, gerar_fn=_gerar, max_rodadas=1)
    resultado = sessao.processar(
        "Crie uma pasta chamada teste e programe uma calculadora em Python.",
        modo="editar",
        executar_testes_agora=False,
    )
    assert resultado["ok"] is False
    assert resultado["arquivos_alterados"] == []
    assert not (proj / "teste").exists()
    assert "programada" not in resultado["resposta"].lower()
    assert "mkdir redundante" in resultado["resposta"].lower()


def test_multilinguagem_prompt_contexto_e_extensoes(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    proj.mkdir()
    sessao = ag.SessaoProgramacao(proj, gerar_fn=lambda mensagens, cancelar=None: "{}")
    contexto = sessao.construir_contexto("Crie uma API em Rust com testes")
    assert "Linguagem pedida: rust" in contexto
    assert ag._detectar_linguagem_pedido("Faça um site em JavaScript") == "javascript"
    assert ag._detectar_linguagem_pedido("Programe em PHP") == "php"
    assert ".rb" in ag._EXTENSOES_CONTEXTO and ".php" in ag._EXTENSOES_CONTEXTO
    assert ".php" in idx._EXTENSOES and ".cs" in idx._EXTENSOES
    assert ag._pedido_exige_arquivos("execute echo ola-chat", "editar") is False
    assert ag._pedido_exige_arquivos("Crie uma calculadora em Python", "editar") is True
    adaptado = ag.neutralizar_pedido_pasta_ativa(
        "Alfred, eu gostaria que você criasse uma pasta em ~/Documentos chamada 'teste' "
        "e dentro desta pasta você fizesse o projeto de uma calculadora feita em python.",
        "teste",
    )
    assert "criasse uma pasta" not in adaptado.lower()
    assert "calculadora" in adaptado.lower()
    assert "na pasta ativa" in adaptado.lower()


def test_acesso_admin_libera_pastas_locais_nao_sensiveis(tmp_path, monkeypatch):
    monkeypatch.delenv("ALFRED_ACESSO_ADMIN", raising=False)
    monkeypatch.delenv("ALFRED_RAIZES_EXTRAS", raising=False)
    home = tmp_path / "home"
    home.mkdir()
    base = tmp_path / "base"
    base.mkdir()
    atual = tmp_path / "atual"
    atual.mkdir()
    monkeypatch.setattr(fa, "_RAIZ_USUARIO", home.resolve())
    monkeypatch.setattr(fa, "PASTA_BASE", str(base.resolve()))
    assert fa._acesso_admin_arquivos() is True
    assert Path("/tmp") in fa._raizes_escrita_permitidas()
    assert Path("/") in fa._raizes_escrita_permitidas()
    assert fa._parte_bloqueada(Path("/etc/projeto")) is True
    assert fa._parte_bloqueada(Path("/tmp/projeto")) is False

    res = ag.preparar_projeto_para_pedido(
        f"Crie uma pasta em {tmp_path} chamada 'meuapp_admin' e faça um app em Rust",
        atual,
    )
    assert res["ok"] is True
    alvo = tmp_path / "meuapp_admin"
    assert alvo.is_dir()
    assert Path(res["projeto"]) == alvo.resolve()

    sensivel = ag.preparar_projeto_para_pedido(
        f"Crie uma pasta em {tmp_path} chamada '.ssh' e faça um app",
        atual,
    )
    assert sensivel["ok"] is False

    monkeypatch.setenv("ALFRED_ACESSO_ADMIN", "0")
    assert fa._acesso_admin_arquivos() is False
    bloqueado = ag.preparar_projeto_para_pedido(
        f"Crie uma pasta em {tmp_path} chamada 'fora_admin' e faça um app em Python",
        atual,
    )
    assert bloqueado["ok"] is False
    assert not (tmp_path / "fora_admin").exists()
