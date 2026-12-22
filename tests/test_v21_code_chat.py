import json
import os
import time
from pathlib import Path

import pytest

import caminhos_alfred  # noqa: F401
import agente_programacao_alfred as ag
import codigo_studio_alfred as cs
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


def _respostas(*itens):
    fila = list(itens)

    def _gerar(mensagens, cancelar=None):
        if fila:
            return fila.pop(0)
        return json.dumps({"resposta": "sem mais respostas", "plano": [], "acoes": []})

    return _gerar, fila


def test_buscar_hits_no_indice_escopado_por_raiz(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    a = tmp_path / "projeto_a"
    b = tmp_path / "projeto_b"
    a.mkdir()
    b.mkdir()
    (a / "alpha.py").write_text(
        'def calcular_rota_otima(pontos):\n    """Calcula rota ótima."""\n    return pontos\n',
        encoding="utf-8",
    )
    (b / "beta.py").write_text(
        'def calcular_rota_otima(pontos):\n    """Outra rota ótima."""\n    return pontos\n',
        encoding="utf-8",
    )
    res = idx.indexar_projeto(str(tmp_path), forcar=True)
    assert isinstance(res, str) and "index" in res.lower()
    hits_a = idx.buscar_hits_no_indice("calcular_rota_otima", raiz=str(a))
    assert hits_a
    assert {h["caminho"] for h in hits_a} == {"alpha.py"}
    assert all(str(a) in h["caminho_absoluto"] for h in hits_a)
    hits_b = idx.buscar_hits_no_indice("calcular_rota_otima", raiz=str(b))
    assert {h["caminho"] for h in hits_b} == {"beta.py"}
    assert idx.buscar_hits_no_indice("", raiz=str(a)) == []
    assert idx.buscar_hits_no_indice("calcular_rota_otima", raiz=str(tmp_path / "inexistente")) == []


def test_detectar_comando_testes_python_e_npm(tmp_path):
    vazio = tmp_path / "vazio"
    vazio.mkdir()
    assert cs.detectar_comando_testes(vazio)["tem_testes"] is False

    unico = tmp_path / "unico"
    unico.mkdir()
    (unico / "test_um.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    det = cs.detectar_comando_testes(unico)
    assert det["tem_testes"] is True and det["runner"] == "unittest"

    pasta_tests = unico / "tests"
    pasta_tests.mkdir()
    (pasta_tests / "test_dois.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    det = cs.detectar_comando_testes(unico)
    assert det["tem_testes"] is True and det["runner"] == "pytest"

    npm = tmp_path / "npm"
    npm.mkdir()
    (npm / "package.json").write_text(json.dumps({"scripts": {"test": "jest --runInBand"}}), encoding="utf-8")
    det = cs.detectar_comando_testes(npm)
    assert det["tem_testes"] is True and det["comando"] == "npm test" and det["runner"] == "npm"

    sem_script = tmp_path / "npm_vazio"
    sem_script.mkdir()
    (sem_script / "package.json").write_text(
        json.dumps({"scripts": {"test": "echo \"Error: no test specified\" && exit 1"}}),
        encoding="utf-8",
    )
    assert cs.detectar_comando_testes(sem_script)["tem_testes"] is False


def test_explicar_usa_contexto_e_buffer_sem_alterar(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "alpha.py").write_text(
        'def calcular_rota_otima(pontos):\n    """Calcula rota ótima."""\n    return pontos\n',
        encoding="utf-8",
    )
    (proj / "outro.py").write_text("def auxiliar():\n    return 1\n", encoding="utf-8")
    gerar, fila = _respostas(
        json.dumps({
            "resposta": "A função calcular_rota_otima recebe pontos e os devolve.",
            "plano": ["Ler o arquivo"],
            "acoes": [{"tipo": "criar", "caminho": "nao_deve_existir.py", "conteudo": "x = 1\n"}],
        })
    )
    sessao = ag.SessaoProgramacao(proj, gerar_fn=gerar)
    resultado = sessao.processar(
        "Explique como funciona calcular_rota_otima em alpha.py?",
        modo="explicar",
        arquivo_atual="alpha.py",
        conteudo_arquivo_atual="def calcular_rota_otima(pontos):\n    return 'buffer_atual'\n",
    )
    assert resultado["ok"] is True
    assert resultado["modo"] == "explicar"
    assert resultado["arquivos_alterados"] == []
    assert "calcular_rota_otima" in resultado["resposta"]
    assert not (proj / "nao_deve_existir.py").exists()
    assert len(sessao.historico) == 2
    mensagens = fila if fila else None
    assert mensagens is None
    # Captura a mensagem efetivamente enviada ao modelo numa segunda sessão.
    capturadas = []

    def _gerar_cap(mensagens, cancelar=None):
        capturadas.extend(mensagens)
        return json.dumps({"resposta": "ok", "plano": [], "acoes": []})

    sessao2 = ag.SessaoProgramacao(proj, gerar_fn=_gerar_cap)
    sessao2.processar(
        "Explique como funciona calcular_rota_otima em alpha.py?",
        modo="explicar",
        arquivo_atual="alpha.py",
        conteudo_arquivo_atual="def calcular_rota_otima(pontos):\n    return 'buffer_atual'\n",
    )
    assert capturadas[0]["role"] == "system"
    prompt_user = capturadas[-1]["content"]
    assert "alpha.py" in prompt_user
    assert "calcular_rota_otima" in prompt_user
    assert "buffer_atual" in prompt_user
    assert "CONTEXTO DO PROJETO" in prompt_user


def test_editar_aplica_patch_diff_checkpoint_e_reverte(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    proj.mkdir()
    arquivo = proj / "mod.py"
    arquivo.write_text('def hello():\n    return "oi"\n', encoding="utf-8")
    gerar, _ = _respostas(
        json.dumps({
            "resposta": "Alterei o retorno de hello para ola.",
            "plano": ["Localizar hello", "Trocar o retorno"],
            "acoes": [{
                "tipo": "editar",
                "caminho": "mod.py",
                "trecho_antigo": '    return "oi"',
                "trecho_novo": '    return "ola"',
            }],
        })
    )
    eventos = []
    sessao = ag.SessaoProgramacao(proj, gerar_fn=gerar)
    resultado = sessao.processar(
        "Troque o retorno de hello para ola",
        modo="editar",
        on_evento=eventos.append,
        executar_testes_agora=False,
    )
    assert resultado["ok"] is True
    assert resultado["arquivos_alterados"] == ["mod.py"]
    assert arquivo.read_text(encoding="utf-8") == 'def hello():\n    return "ola"\n'
    assert sessao.tem_checkpoint is True
    tipos = [e["tipo"] for e in eventos]
    assert "plano" in tipos and "patch" in tipos and "checkpoint" in tipos and "fim" in tipos
    patch_ev = next(e for e in eventos if e["tipo"] == "patch")
    assert patch_ev["caminho"] == "mod.py"
    assert patch_ev["tipo_alteracao"] == "alterado"
    assert '+    return "ola"' in patch_ev["diff"]
    assert '-    return "oi"' in patch_ev["diff"]
    assert resultado["diffs"][0]["linhas_adicionadas"] == 1
    assert resultado["diffs"][0]["linhas_removidas"] == 1
    assert resultado["checkpoint"]["id"] in resultado["checkpoints"]
    assert "mod.py" in resultado["resposta"] and "checkpoint" in resultado["resposta"].lower()

    revertido = sessao.reverter_ate(resultado["checkpoints"])
    assert revertido["ok"] is True
    assert "mod.py" in revertido["arquivos"]
    assert arquivo.read_text(encoding="utf-8") == 'def hello():\n    return "oi"\n'
    assert sessao.tem_checkpoint is False


def test_criar_arquivo_e_reverter_remove(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    proj.mkdir()
    gerar, _ = _respostas(
        json.dumps({
            "resposta": "Criei o módulo novo.",
            "plano": ["Criar pkg/novo.py"],
            "acoes": [{
                "tipo": "criar",
                "caminho": "pkg/novo.py",
                "conteudo": "VALOR = 42\n",
            }],
        })
    )
    eventos = []
    sessao = ag.SessaoProgramacao(proj, gerar_fn=gerar, max_rodadas=0)
    resultado = sessao.processar(
        "Crie pkg/novo.py com VALOR igual a 42",
        modo="editar",
        on_evento=eventos.append,
        executar_testes_agora=False,
    )
    assert resultado["ok"] is True
    novo = proj / "pkg" / "novo.py"
    assert novo.read_text(encoding="utf-8") == "VALOR = 42\n"
    patch_ev = next(e for e in eventos if e["tipo"] == "patch")
    assert patch_ev["tipo_alteracao"] == "criado"
    assert "+VALOR = 42" in patch_ev["diff"]
    rev = sessao.reverter_ate(resultado["checkpoints"])
    assert rev["ok"] is True
    assert not novo.exists()
    assert sessao.tem_checkpoint is False


@pytest.mark.parametrize(
    "acao,esperado",
    [
        ({"tipo": "criar", "caminho": ".env", "conteudo": "A=1\n"}, "sensível"),
        ({"tipo": "editar", "caminho": ".env", "trecho_antigo": "a", "trecho_novo": "b"}, "sensível"),
        ({"tipo": "criar", "caminho": "../fora.py", "conteudo": "x = 1\n"}, "inseguro"),
        ({"tipo": "criar", "caminho": "sub/segredo.py", "conteudo": 'TOKEN = "sk-proj-abcdefghijklmnopqrstuvwxyz123456"\n'}, "segredo"),
        ({"tipo": "editar", "caminho": "mod.py", "trecho_antigo": '    return "oi"', "trecho_novo": '    return ('}, "sintaxe"),
        ({"tipo": "editar", "caminho": "mod.py", "trecho_antigo": "inexistente", "trecho_novo": "x"}, "não encontrado"),
    ],
)
def test_acoes_inseguras_ou_invalidas_sao_bloqueadas(tmp_path, monkeypatch, acao, esperado):
    _isolar(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    proj.mkdir()
    mod = proj / "mod.py"
    mod.write_text('def hello():\n    return "oi"\n', encoding="utf-8")
    gerar, _ = _respostas(json.dumps({"resposta": "tentativa", "plano": [], "acoes": [acao]}))
    sessao = ag.SessaoProgramacao(proj, gerar_fn=gerar, max_rodadas=0)
    resultado = sessao.processar("Faça a alteração", modo="editar", executar_testes_agora=False)
    assert resultado["ok"] is False
    assert esperado.lower() in resultado["erro"].lower()
    assert not (proj / ".env").exists()
    assert not (tmp_path / "fora.py").exists()
    assert not (proj / "sub" / "segredo.py").exists()
    assert mod.read_text(encoding="utf-8") == 'def hello():\n    return "oi"\n'
    assert resultado["arquivos_alterados"] == []


def test_lote_com_acao_invalida_nao_grava_parcial(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    proj.mkdir()
    mod = proj / "mod.py"
    mod.write_text('def hello():\n    return "oi"\n', encoding="utf-8")
    gerar, _ = _respostas(
        json.dumps({
            "resposta": "duas ações",
            "plano": [],
            "acoes": [
                {
                    "tipo": "editar",
                    "caminho": "mod.py",
                    "trecho_antigo": '    return "oi"',
                    "trecho_novo": '    return "ola"',
                },
                {"tipo": "criar", "caminho": ".env", "conteudo": "SEGREDO=1\n"},
            ],
        })
    )
    sessao = ag.SessaoProgramacao(proj, gerar_fn=gerar, max_rodadas=0)
    resultado = sessao.processar("Aplique as duas mudanças", modo="editar", executar_testes_agora=False)
    assert resultado["ok"] is False
    assert mod.read_text(encoding="utf-8") == 'def hello():\n    return "oi"\n'
    assert not (proj / ".env").exists()
    assert sessao.tem_checkpoint is False


def test_validacao_de_caminho_preserva_nomes_com_ponto(tmp_path):
    raiz = tmp_path.resolve()
    assert ag._validar_caminho_acao(raiz, ".env")[0] is None
    assert ag._validar_caminho_acao(raiz, ".gitignore")[0] == ".gitignore"
    assert ag._validar_caminho_acao(raiz, "./sub/arquivo.py")[0] == "sub/arquivo.py"
    assert ag._validar_caminho_acao(raiz, "sub/../ok.py")[0] is None
    assert ag._validar_caminho_acao(raiz, str(raiz / ".git" / "config"))[0] is None


def test_loop_editar_testar_corrigir_e_reverter_checkpoints(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    proj.mkdir()
    calc = proj / "calc.py"
    calc.write_text("def soma(a, b):\n    return a * b\n", encoding="utf-8")
    (proj / "tests").mkdir()
    (proj / "tests" / "test_calc.py").write_text(
        "from calc import soma\n\ndef test_soma():\n    assert soma(2, 3) == 5\n",
        encoding="utf-8",
    )
    gerar, _ = _respostas(
        json.dumps({
            "resposta": "Tentativa inicial.",
            "plano": ["Alterar soma"],
            "acoes": [{
                "tipo": "editar",
                "caminho": "calc.py",
                "trecho_antigo": "    return a * b",
                "trecho_novo": "    return a - b",
            }],
        }),
        json.dumps({
            "resposta": "Corrigi a soma para adição.",
            "plano": ["Trocar subtração por soma"],
            "acoes": [{
                "tipo": "editar",
                "caminho": "calc.py",
                "trecho_antigo": "    return a - b",
                "trecho_novo": "    return a + b",
            }],
        }),
    )
    chamadas_testes = []

    def _testes(raiz, comando=None):
        chamadas_testes.append((str(raiz), comando))
        if len(chamadas_testes) == 1:
            return {"ok": False, "resumo": "1 teste falhou", "saida": "AssertionError: esperado 5, obtido -1", "comando": "pytest"}
        return {"ok": True, "resumo": "1 teste passou", "saida": "1 passed", "comando": "pytest"}

    eventos = []
    sessao = ag.SessaoProgramacao(proj, gerar_fn=gerar, executar_testes_fn=_testes, max_rodadas=2)
    resultado = sessao.processar(
        "Corrija a função soma para passar nos testes",
        modo="editar",
        on_evento=eventos.append,
    )
    assert resultado["ok"] is True
    assert resultado["rodadas"] == 2
    assert len(resultado["checkpoints"]) == 2
    assert len(chamadas_testes) == 2
    assert calc.read_text(encoding="utf-8") == "def soma(a, b):\n    return a + b\n"
    testes_ev = [e for e in eventos if e["tipo"] == "testes"]
    assert [e["executado"] for e in testes_ev] == [True, True]
    assert [e["ok"] for e in testes_ev] == [False, True]
    assert "Corrigi a soma" in resultado["resposta"]
    assert "Testes [OK]" in resultado["resposta"]
    assert len([e for e in eventos if e["tipo"] == "patch"]) == 2
    assert len([e for e in eventos if e["tipo"] == "checkpoint"]) == 2

    rev = sessao.reverter_ate(resultado["checkpoints"])
    assert rev["ok"] is True
    assert calc.read_text(encoding="utf-8") == "def soma(a, b):\n    return a * b\n"
    assert sessao.tem_checkpoint is False


def test_modo_testar_roda_suite_sem_chamar_modelo(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "tests").mkdir()
    (proj / "tests" / "test_ok.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")

    def _gerar_proibido(*_a, **_k):
        raise AssertionError("o modelo não deveria ser chamado no modo testar")

    def _testes(raiz, comando=None):
        return {"ok": True, "resumo": "3 testes passaram", "saida": "3 passed", "comando": "pytest"}

    sessao = ag.SessaoProgramacao(proj, gerar_fn=_gerar_proibido, executar_testes_fn=_testes)
    resultado = sessao.processar("Rode os testes do projeto", modo="auto")
    assert resultado["ok"] is True
    assert resultado["modo"] == "testar"
    assert resultado["testes"]["executado"] is True and resultado["testes"]["ok"] is True
    assert "Testes [OK]" in resultado["resposta"]


def test_cancelamento_antes_e_durante_stream(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "mod.py").write_text('def hello():\n    return "oi"\n', encoding="utf-8")
    chamado = []

    def _gerar(*_a, **_k):
        chamado.append(True)
        return json.dumps({"resposta": "não deveria", "plano": [], "acoes": []})

    sessao = ag.SessaoProgramacao(proj, gerar_fn=_gerar)
    res = sessao.processar("Explique mod.py", modo="explicar", cancelar=lambda: True)
    assert res["cancelado"] is True and res["ok"] is False
    assert chamado == []
    assert sessao.historico == []

    fechado = []
    chamadas_kwargs = {}

    def _fake_stream(**kwargs):
        chamadas_kwargs.update(kwargs)
        def _gen():
            try:
                yield {"message": {"content": "parte1 "}}
                yield {"message": {"content": "parte2"}}
                yield "parte3"
            finally:
                fechado.append(True)
        return _gen()

    monkeypatch.setattr(ag.fa, "chat_ollama_seguro", _fake_stream)
    sessao_stream = ag.SessaoProgramacao(proj)
    contador = {"n": 0}

    def _cancelar_na_quinta():
        contador["n"] += 1
        return contador["n"] >= 5

    res_stream = sessao_stream.processar("Explique mod.py", modo="explicar", cancelar=_cancelar_na_quinta)
    assert "messages" in chamadas_kwargs and "mensagens" not in chamadas_kwargs
    assert chamadas_kwargs["stream"] is True
    assert res_stream["cancelado"] is True and res_stream["ok"] is False
    assert fechado == [True]
    assert sessao_stream.historico == []

    monkeypatch.setattr(
        ag.fa,
        "chat_ollama_seguro",
        lambda **kwargs: iter([{"message": {"content": "a"}}, {"content": "b"}, "c"]),
    )
    sessao_ok = ag.SessaoProgramacao(proj)
    resposta = sessao_ok._gerar_padrao([{"role": "user", "content": "oi"}])
    assert resposta == "abc"


def test_codigo_studio_chat_ui_envia_reverte_e_recarrega(tmp_path, monkeypatch):
    if not os.environ.get("DISPLAY"):
        pytest.skip("DISPLAY ausente para smoke test de UI")
    import tkinter as tk
    import customtkinter as ctk
    import programacao_alfred as prog

    _isolar(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    proj.mkdir()
    app = proj / "app.py"
    app.write_text('def hello():\n    return "oi"\n', encoding="utf-8")

    def _gerar(mensagens, cancelar=None):
        return json.dumps({
            "resposta": "Alterei o retorno de hello para ola.",
            "plano": ["Editar app.py"],
            "acoes": [{
                "tipo": "editar",
                "caminho": "app.py",
                "trecho_antigo": '    return "oi"',
                "trecho_novo": '    return "ola"',
            }],
        })

    monkeypatch.setattr(prog, "PASTA_BASE", str(proj))
    monkeypatch.setattr(
        prog,
        "SessaoProgramacao",
        lambda projeto: ag.SessaoProgramacao(projeto, gerar_fn=_gerar, max_rodadas=0),
    )
    ctk.set_appearance_mode("dark")
    try:
        root = ctk.CTk()
    except tk.TclError as exc:
        pytest.skip(f"Tk indisponível: {exc}")
    try:
        root.geometry("1024x720")
        ui = prog.EstudioProgramacaoUI(root)
        ui.pack(fill="both", expand=True)
        ui.projeto_atual = str(proj)
        ui._sessao_projeto = None
        ui.sessao_programacao = None
        root.update()
        # O Code Studio agora exibe somente o Alfred Chat ocupando toda a área.
        assert hasattr(ui, "agente")
        assert not hasattr(ui, "sidebar")
        assert not hasattr(ui, "editor")
        assert not hasattr(ui, "console")
        assert set(str(ui.agente.grid_info().get("sticky"))) == {"n", "s", "e", "w"}
        assert len(ui._chips_chat) == 6
        assert ui.btn_parar_chat.cget("state") == "disabled"
        assert ui.btn_reverter_chat.cget("state") == "disabled"
        # O chat usa tk.Text com tags NETRUNNER.
        assert "user" in ui.chat_code.tag_names()
        assert "diff_add" in ui.chat_code.tag_names()

        ui.entry_prompt_code.insert("1.0", "Troque o retorno de hello para ola")
        ui.enviar_prompt_chat("auto")
        prazo = time.time() + 6
        while (ui.gerando or ui.sessao_programacao is None) and time.time() < prazo:
            root.update()
            time.sleep(0.02)
        root.update()
        assert ui.gerando is False
        assert app.read_text(encoding="utf-8") == 'def hello():\n    return "ola"\n'
        conversa = ui.chat_code.get("1.0", "end-1c")
        assert "VOCÊ [AUTO] >" in conversa
        assert "ALFRED >" in conversa
        assert "PATCH ALTERADO :: app.py" in conversa
        assert '+    return "ola"' in conversa
        assert ui.btn_reverter_chat.cget("state") == "normal"
        assert ui.btn_gerar_code.cget("text") == "ENVIAR >>"

        ui.reverter_ultima_alteracao_chat()
        prazo = time.time() + 6
        while ui.gerando and time.time() < prazo:
            root.update()
            time.sleep(0.02)
        root.update()
        assert app.read_text(encoding="utf-8") == 'def hello():\n    return "oi"\n'
        conversa = ui.chat_code.get("1.0", "end-1c")
        assert "Alterações revertidas" in conversa
        assert ui.btn_reverter_chat.cget("state") == "disabled"
        assert "REVERTIDO" in ui.lbl_chat_status.cget("text")
    finally:
        try:
            root.destroy()
        except Exception:
            pass
