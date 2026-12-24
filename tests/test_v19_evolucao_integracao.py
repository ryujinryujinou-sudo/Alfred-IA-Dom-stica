"""Testes de integração da evolução v19: ferramentas, roteamento, daemon, CLI e voz.

Os testes usam armazenamentos temporários e módulos simulados para não tocar
nos dados reais do usuário nem na infraestrutura residente.
"""
from __future__ import annotations

import io
import json
import os
import sys
import threading
import time
import types
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "nucleo", ROOT / "servicos", ROOT / "interface"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))


@pytest.fixture(autouse=True)
def _ambiente_limpo(monkeypatch):
    snapshot = {k: v for k, v in os.environ.items() if k.startswith("ALFRED_")}
    for chave in list(os.environ):
        if chave.startswith("ALFRED_"):
            monkeypatch.delenv(chave, raising=False)
    try:
        from observabilidade_alfred import definir_sessao_observabilidade
        definir_sessao_observabilidade(None)
    except Exception:
        pass
    yield
    for chave in [k for k in os.environ if k.startswith("ALFRED_")]:
        os.environ.pop(chave, None)
    os.environ.update(snapshot)
    try:
        from observabilidade_alfred import definir_sessao_observabilidade
        definir_sessao_observabilidade(None)
    except Exception:
        pass


def _isolar_memoria(monkeypatch, tmp_path):
    import memoria_2
    monkeypatch.setenv("ALFRED_MEMORIA_DB", str(tmp_path / "memoria.db"))
    monkeypatch.setattr(memoria_2, "ARQUIVO_MEMORIA2", tmp_path / "legado_inexistente.json")
    mem = memoria_2.MemoriaContextual()
    monkeypatch.setattr(memoria_2, "_MEMORIA", mem)
    return mem


def _isolar_agenda(monkeypatch, tmp_path):
    import agenda_alfred
    monkeypatch.setattr(agenda_alfred, "AGENDA_ARQUIVO", tmp_path / "agenda.json")


def _isolar_monitores(monkeypatch, tmp_path):
    import monitoramento_alfred
    monkeypatch.setattr(monitoramento_alfred, "MONITORES_ARQUIVO", tmp_path / "monitores.json")


def _isolar_perfil(monkeypatch, tmp_path):
    import budgets_alfred
    chaves = {"ALFRED_PERFIL"}
    for valores in budgets_alfred.PERFIS.values():
        chaves |= set(valores)
    for chave in chaves:
        monkeypatch.setenv(chave, os.environ.get(chave, ""))
    monkeypatch.setattr(budgets_alfred, "ARQUIVO_PERFIL", tmp_path / "perfil.json")
    monkeypatch.setattr(budgets_alfred, "_PERFIL_CARREGADO", None)


def _isolar_stores(monkeypatch, tmp_path):
    _isolar_memoria(monkeypatch, tmp_path)
    _isolar_agenda(monkeypatch, tmp_path)
    _isolar_monitores(monkeypatch, tmp_path)
    _isolar_perfil(monkeypatch, tmp_path)


# --------------------------------------------------------------------------- #
# Fase 1: registro, contratos, runtime e orquestrador
# --------------------------------------------------------------------------- #
def test_registry_registra_mapas_governanca_e_executa_com_isolamento(monkeypatch, tmp_path):
    import registro_ferramentas_alfred as registro
    import v9_tools
    from seguranca_alfred import ToolPermissionError
    from tool_registry import RiskLevel, ToolRegistry

    reg = ToolRegistry()
    registro.registrar_ferramentas_padrao(reg)
    mapa = registro.mapa_completo_ferramentas()
    assert len(v9_tools.MAPA_FERRAMENTAS_V9) == 44
    for nome_v13 in (
        "analisar_rotina_alfred",
        "consultar_calendario_alfred",
        "adicionar_evento_calendario_alfred",
        "ler_link_alfred",
        "acessar_link_alfred",
        "analisar_anexos_alfred",
    ):
        assert nome_v13 in v9_tools.MAPA_FERRAMENTAS_V9
    assert set(v9_tools.MAPA_FERRAMENTAS_V9) <= set(reg.names())
    assert len(reg.names()) >= 100
    assert len(reg.names()) == len(mapa)
    assert reg.get("executar_comando_terminal_alfred").risk == RiskLevel.CRITICAL
    assert reg.get("criar_rascunho_email_alfred").risk == RiskLevel.CRITICAL
    assert reg.get("criar_documento_alfred").risk == RiskLevel.CAUTION
    assert reg.get("status_memoria").risk == RiskLevel.SAFE

    schemas = reg.ollama_tools(["memorizar_contexto", "executar_comando_terminal_alfred"])
    por_nome = {s["function"]["name"]: s for s in schemas}
    assert set(por_nome) == {"memorizar_contexto", "executar_comando_terminal_alfred"}
    for schema in schemas:
        assert schema["type"] == "function"
        fn = schema["function"]
        assert fn["description"]
        assert fn["parameters"]["type"] == "object"
        assert fn["parameters"]["additionalProperties"] is False
    params_mem = por_nome["memorizar_contexto"]["function"]["parameters"]
    assert "conteudo" in params_mem["properties"] and params_mem["properties"]["conteudo"]["type"] == "string"
    assert "conteudo" in params_mem["required"]
    assert "escopo" in params_mem["properties"] and "escopo" not in params_mem["required"]
    params_term = por_nome["executar_comando_terminal_alfred"]["function"]["parameters"]
    assert set(params_term["required"]) == {"caminho", "comando"}
    assert params_term["properties"]["aprovado"]["type"] == "boolean"

    with pytest.raises(ToolPermissionError):
        reg.call("executar_comando_terminal_alfred", {"caminho": str(tmp_path), "comando": "pwd"})
    with pytest.raises(ToolPermissionError):
        reg.call("criar_rascunho_email_alfred", {"para": "a@b.com", "assunto": "x", "corpo": "y"})
    with pytest.raises(ToolPermissionError):
        reg.call(
            "criar_documento_alfred",
            {"caminho": str(tmp_path / "doc.md"), "conteudo": "# Oi\nconteúdo"},
            autonomia=2,
        )
    criado = reg.call(
        "criar_documento_alfred",
        {"caminho": str(tmp_path / "doc.md"), "conteudo": "# Oi\nconteúdo"},
        aprovado=True,
    )
    assert "Documento criado com sucesso" in criado
    assert (tmp_path / "doc.md").exists()

    _isolar_memoria(monkeypatch, tmp_path)
    salvo = reg.call("memorizar_contexto", {"conteudo": "prefiro chá verde", "escopo": "long_term"})
    assert "Memória salva" in salvo
    achado = reg.call("buscar_memoria", {"consulta": "chá verde"})
    assert "chá verde" in achado

    _isolar_perfil(monkeypatch, tmp_path)
    status = json.loads(reg.call("status_perfil_desempenho"))
    assert status["perfil"]["nome"] == "padrao"
    assert set(status["orcamentos"]) >= {"chat_rapido", "pesquisa", "ferramentas", "voz"}


def test_contratos_verificacao_retry_limitado_e_auditoria(monkeypatch):
    import agente_contratos as ac
    from seguranca_alfred import ToolPermissionError

    assert ac.contrato_ferramenta("executar_comando_terminal_alfred")["aprovacao_obrigatoria"] is True
    contrato_term = ac.contrato_ferramenta("executar_comando_terminal_alfred")
    assert contrato_term["custo"] == "sistema" and contrato_term["reversivel"] is False
    contrato_doc = ac.contrato_ferramenta("criar_documento_alfred")
    assert contrato_doc["nivel_risco"] == 3 and contrato_doc["reversivel"] is True

    assert ac.verificar_resultado("x", None)[0] is False
    assert ac.verificar_resultado("x", "")[0] is False
    assert ac.verificar_resultado("x", {"ok": False})[0] is False
    assert ac.verificar_resultado("x", {"ok": True, "valor": 1})[0] is True
    assert ac.verificar_resultado("x", "ERRO: falhou")[0] is False
    assert ac.verificar_resultado("x", "Erro ao salvar")[0] is False
    assert ac.verificar_resultado("x", "FALHA na operação")[0] is False
    assert ac.verificar_resultado("x", "AÇÃO BLOQUEADA pela política")[0] is False
    assert ac.verificar_resultado("x", "texto\nTraceback (most recent call last):\n...")[0] is False
    assert ac.verificar_resultado("x", "SyntaxError: invalid syntax")[0] is False
    assert ac.verificar_resultado("x", "Relatório gerado com sucesso")[0] is True

    auditorias = []
    monkeypatch.setattr(ac, "auditar_acao", lambda origem, acao, detalhes: auditorias.append((origem, acao, detalhes)))
    eventos = []
    monkeypatch.setattr(ac, "publicar", lambda *a, **k: None, raising=False)

    def publicar(evento, dados):
        eventos.append((evento, dados))

    respostas = iter(["ERRO temporário", "Memória salva: preferência registrada"])
    chamadas = []

    def executar(nome, params):
        chamadas.append((nome, params))
        return next(respostas)

    res = ac.executar_com_verificacao("memorizar_contexto", executar, {"conteudo": "x"}, publicar=publicar)
    assert res["ok"] is True and res["verificado"] is True and res["tentativas"] == 2
    assert res["bloqueado"] is False and res["erro"] == ""
    assert len(chamadas) == 2
    nomes_eventos = [e[0] for e in eventos]
    assert nomes_eventos == ["ToolStarted", "ToolFailed", "ToolStarted", "ToolCompleted"]
    assert [a[1] for a in auditorias] == ["tool:memorizar_contexto", "tool:memorizar_contexto"]

    eventos.clear()
    auditorias.clear()
    chamadas.clear()

    def executar_critico(nome, params):
        chamadas.append((nome, params))
        return "ERRO: falha irreversível"

    res = ac.executar_com_verificacao(
        "executar_comando_terminal_alfred",
        executar_critico,
        {"caminho": ".", "comando": "pwd"},
        max_tentativas=3,
        publicar=publicar,
    )
    assert res["ok"] is False and res["tentativas"] == 1 and len(chamadas) == 1
    assert [e[0] for e in eventos] == ["ToolStarted", "ToolFailed"]

    eventos.clear()
    auditorias.clear()

    def executar_bloqueado(nome, params):
        raise ToolPermissionError("sem aprovação")

    res = ac.executar_com_verificacao("criar_rascunho_email_alfred", executar_bloqueado, {}, publicar=publicar)
    assert res["ok"] is False and res["bloqueado"] is True
    assert "política de segurança bloqueou" in res["erro"]
    assert [e[0] for e in eventos] == ["ToolStarted", "ToolBlocked"]
    assert auditorias[-1][2]["bloqueado"] is True

    eventos.clear()
    auditorias.clear()
    chamadas.clear()

    def executar_excecao(nome, params):
        chamadas.append(nome)
        raise RuntimeError("boom")

    res = ac.executar_com_verificacao("buscar_memoria", executar_excecao, {"consulta": "x"}, max_tentativas=2, publicar=publicar)
    assert res["ok"] is False and res["tentativas"] == 2 and len(chamadas) == 2
    assert res["resultado"] == "ERRO NA FERRAMENTA buscar_memoria: boom"
    assert [e[0] for e in eventos] == ["ToolStarted", "ToolFailed", "ToolStarted", "ToolFailed"]


def test_agent_runtime_planeja_executa_bloqueia_e_verifica(monkeypatch):
    import agente_contratos as ac
    from agent_runtime import AlfredAgentRuntime
    from seguranca_alfred import ToolPermissionError

    auditorias = []
    monkeypatch.setattr(ac, "auditar_acao", lambda origem, acao, detalhes: auditorias.append((origem, acao, detalhes)))

    class FakeMemory:
        def __init__(self):
            self.chamadas = []

        def contexto_inteligente(self, texto, limite=4):
            self.chamadas.append((texto, limite))
            return "contexto simulado"

    class FakeEvents:
        def __init__(self):
            self.eventos = []

        def publish(self, evento, **kwargs):
            self.eventos.append((evento, kwargs))
            return {"evento": evento, **kwargs}

    class FakeTools:
        def __init__(self):
            self.chamadas = []

        def call(self, nome, params, autonomia=None, aprovado=False):
            self.chamadas.append((nome, params, autonomia, aprovado))
            if nome == "executar_comando_terminal_alfred":
                raise ToolPermissionError("ação crítica exige aprovação")
            if nome == "git_status_alfred":
                return "ERRO: repositório inválido"
            if nome == "pesquisar_profundo":
                return "Relatório de pesquisa profunda"
            if nome == "memorizar_contexto":
                return "Memória salva"
            return "ok"

    runtime = object.__new__(AlfredAgentRuntime)
    runtime.memory_agent = FakeMemory()
    runtime.events = FakeEvents()
    runtime.tools = FakeTools()

    plano = runtime.create_plan(
        "faça uma pesquisa profunda, anote na memória, veja meus lembretes, "
        "meus monitores, resuma meus e-mails, leia um documento e mostre o diagnóstico"
    )
    ferramentas = [p["tool"] for p in plano["passos"]]
    for esperada in (
        "pesquisar_profundo", "memorizar_contexto", "listar_agenda_alfred",
        "listar_monitores_topicos", "resumir_emails_alfred", "ler_documento_alfred",
        "status_netrunner_os",
    ):
        assert esperada in ferramentas
    assert plano["objetivo"].startswith("faça uma pesquisa profunda")
    assert plano["memoria"] == "contexto simulado"
    assert "autonomia_controlada" == plano["modo"]
    assert runtime.memory_agent.chamadas

    plano_exec = {
        "objetivo": "plano misto",
        "passos": [
            {"tool": "memorizar_contexto", "params": {"conteudo": "teste"}},
            {"tool": "executar_comando_terminal_alfred", "params": {"caminho": ".", "comando": "pwd"}},
            {"tool": "git_status_alfred", "params": {"caminho": "."}},
        ],
    }
    res = runtime.executar_plano(plano_exec, origem="teste", autonomia=2)
    assert res["ok"] is False
    assert res["executadas"] == 3 and res["falhas"] == 1 and res["bloqueadas"] == 1

    por_tool = {r["tool"]: r for r in res["resultados"]}
    assert por_tool["memorizar_contexto"]["ok"] is True
    assert por_tool["memorizar_contexto"]["tentativas"] == 1
    assert por_tool["executar_comando_terminal_alfred"]["bloqueado"] is True
    assert por_tool["executar_comando_terminal_alfred"]["tentativas"] == 1
    assert por_tool["git_status_alfred"]["ok"] is False
    assert por_tool["git_status_alfred"]["tentativas"] == 2

    eventos = [e[0] for e in runtime.events.eventos]
    assert eventos.count("ToolBlocked") == 1
    assert eventos.count("ToolFailed") == 2
    assert eventos.count("ToolCompleted") == 1
    for evento, kwargs in runtime.events.eventos:
        assert kwargs.get("origem") == "agent_runtime"
    assert len(auditorias) >= 4
    assert any(a[0] == "teste" for a in auditorias)

    plano_ok = {"objetivo": "ok", "passos": [{"tool": "pesquisar_profundo", "params": {"consulta": "x"}}]}
    res_ok = runtime.executar_plano(plano_ok)
    assert res_ok["ok"] is True and res_ok["executadas"] == 1 and res_ok["falhas"] == 0
    assert res_ok["resultados"][0]["resultado"] == "Relatório de pesquisa profunda"


def test_orquestrador_seleciona_ferramentas_relevantes_para_v9():
    from multitarefa_alfred_2 import OrquestradorMultitarefaAlfred
    from registro_ferramentas_alfred import registrar_ferramentas_padrao
    from tool_registry import ToolRegistry

    orq = object.__new__(OrquestradorMultitarefaAlfred)
    orq.tool_registry = ToolRegistry()
    registrar_ferramentas_padrao(orq.tool_registry)

    assert orq._selecionar_ferramentas("oi, tudo bem por aí?") is None

    profunda = set(orq._selecionar_ferramentas("faça uma pesquisa profunda sobre qubits") or [])
    assert {"pesquisar_profundo", "continuar_pesquisa_profunda", "listar_sessoes_pesquisa"} <= profunda
    assert {"pesquisar_e_aprofundar", "obter_horario_atual"} <= profunda

    documentos = set(orq._selecionar_ferramentas("crie um documento docx com o resumo") or [])
    assert {"ler_documento_alfred", "criar_documento_alfred", "criar_planilha_alfred"} <= documentos

    emails = set(orq._selecionar_ferramentas("resuma meus e-mails de hoje") or [])
    assert {"resumir_emails_alfred", "preparar_rascunho_email_alfred", "criar_rascunho_email_alfred"} <= emails

    agenda = set(orq._selecionar_ferramentas("adicione um lembrete para amanhã") or [])
    assert {"adicionar_lembrete_agenda", "listar_agenda_alfred", "concluir_lembrete_agenda"} <= agenda

    monitores = set(orq._selecionar_ferramentas("monitore notícias de inteligência artificial") or [])
    assert {"adicionar_monitor_topico", "listar_monitores_topicos", "remover_monitor_topico"} <= monitores

    code = set(orq._selecionar_ferramentas("verifique o diff do git e rode os testes") or [])
    assert {"git_status_alfred", "git_diff_alfred", "executar_testes_projeto", "executar_comando_terminal_alfred"} <= code

    desktop = set(orq._selecionar_ferramentas("tire um print e copie para a área de transferência") or [])
    assert {"capturar_tela_anotada_alfred", "definir_area_transferencia_alfred"} <= desktop

    subset = orq.tool_registry.ollama_tools(["status_memoria", "listar_agenda_alfred"])
    assert {s["function"]["name"] for s in subset} == {"status_memoria", "listar_agenda_alfred"}
    assert all("parameters" in s["function"] for s in subset)


# --------------------------------------------------------------------------- #
# Rotas determinísticas v9
# --------------------------------------------------------------------------- #
def test_roteador_v9_memoria_agenda_monitores_perfil_diagnostico_e_erro(monkeypatch, tmp_path):
    import v9_tools
    from roteador_v9_alfred import processar_comando_v9

    _isolar_stores(monkeypatch, tmp_path)

    salvar = processar_comando_v9("lembre que eu prefiro chá verde sem açúcar")
    assert salvar["handled"] is True and salvar["ok"] is True
    assert salvar["roteamento"] == "memoria_salvar"
    buscar = processar_comando_v9("o que você lembra sobre chá verde")
    assert buscar["handled"] is True and buscar["roteamento"] == "memoria_buscar"
    assert "chá verde" in buscar["resposta"]
    status = processar_comando_v9("minha memória")
    assert status["roteamento"] == "memoria_status"
    assert "total" in status["resposta"]
    esquecer = processar_comando_v9("esqueça chá verde")
    assert esquecer["roteamento"] == "memoria_esquecer" and esquecer["ok"] is True
    assert "1 memória" in esquecer["resposta"]

    lembrete = processar_comando_v9("me lembre de estudar física amanhã às 9 horas")
    assert lembrete["handled"] is True and lembrete["ok"] is True
    assert lembrete["roteamento"] == "agenda"
    assert "estudar" in lembrete["resposta"] and "09:00" in lembrete["resposta"]
    lista_agenda = processar_comando_v9("quais são meus lembretes?")
    assert lista_agenda["roteamento"] == "agenda" and "estudar" in lista_agenda["resposta"]
    rotina = processar_comando_v9("crie rotina de leitura às 20:30")
    assert rotina["roteamento"] == "agenda_rotina" and rotina["ok"] is True
    assert "20:30" in rotina["resposta"]

    mon_add = processar_comando_v9("monitore novidades sobre inteligência artificial a cada 3 horas")
    assert mon_add["roteamento"] == "monitores_adicionar" and mon_add["ok"] is True
    assert "180" in mon_add["resposta"]
    mon_list = processar_comando_v9("listar monitores")
    assert mon_list["roteamento"] == "monitores_listar"
    assert "inteligência artificial" in mon_list["resposta"]
    mon_rm = processar_comando_v9("remover monitor inteligência artificial")
    assert mon_rm["roteamento"] == "monitores_remover" and mon_rm["ok"] is True
    assert "removido" in mon_rm["resposta"].lower()

    perfil = processar_comando_v9("ativar perfil turbo")
    assert perfil["roteamento"] == "perfil_aplicar" and perfil["ok"] is True
    assert "turbo" in perfil["resposta"]
    perfil_status = processar_comando_v9("qual o perfil de desempenho?")
    assert perfil_status["roteamento"] == "perfil_status" and perfil_status["ok"] is True
    assert "turbo" in perfil_status["resposta"]

    monkeypatch.setattr(v9_tools, "diagnosticar_alfred", lambda: '{"ok": true}')
    diag = processar_comando_v9("rode o diagnóstico do alfred")
    assert diag["roteamento"] == "diagnostico" and diag["ok"] is True

    assert processar_comando_v9("conte uma piada sobre gatos")["handled"] is False
    assert processar_comando_v9("   ")["handled"] is False

    def falhar_memoria(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(v9_tools, "memorizar_contexto", falhar_memoria)
    erro = processar_comando_v9("lembre que isso vai falhar")
    assert erro["handled"] is True and erro["ok"] is False
    assert erro["roteamento"] == "memoria"
    assert erro["resposta"].startswith("Não consegui concluir a operação: boom")


def test_roteador_v9_pesquisa_profunda_e_email(monkeypatch):
    import v9_tools
    from roteador_v9_alfred import processar_comando_v9

    chamadas = []

    def fake_pesquisar(consulta, exportar_pdf=True):
        chamadas.append(("deep", consulta, exportar_pdf))
        return "Relatório profundo pronto"

    def fake_continuar(consulta, sessao_id=""):
        chamadas.append(("continue", consulta, sessao_id))
        return "Pesquisa continuada"

    monkeypatch.setattr(v9_tools, "pesquisar_profundo", fake_pesquisar)
    monkeypatch.setattr(v9_tools, "continuar_pesquisa_profunda", fake_continuar)
    monkeypatch.setattr(v9_tools, "listar_sessoes_pesquisa", lambda: "Sessões de pesquisa:\n- [abc123] teste")

    r = processar_comando_v9("faça uma pesquisa profunda sobre computação quântica")
    assert r["handled"] is True and r["ok"] is True
    assert r["roteamento"] == "pesquisa_profunda"
    assert r["consulta"] == "computação quântica"
    assert chamadas[-1] == ("deep", "computação quântica", True)

    r = processar_comando_v9("continuar pesquisa profunda sessao abc123 regulação gênica")
    assert r["roteamento"] == "pesquisa_profunda_continuar" and r["ok"] is True
    assert chamadas[-1] == ("continue", "regulação gênica", "abc123")

    r = processar_comando_v9("listar sessões de pesquisa")
    assert r["roteamento"] == "pesquisa_profunda_listar" and "abc123" in r["resposta"]

    emails = []

    def fake_resumir(consulta="", limite=8):
        emails.append(consulta)
        return "Triagem: 1 urgente, 2 gerais"

    monkeypatch.setattr(v9_tools, "resumir_emails_alfred", fake_resumir)
    r = processar_comando_v9("resuma meus e-mails de hoje não lidos")
    assert r["roteamento"] == "email_resumir" and r["ok"] is True
    assert emails[-1] == "in:inbox newer_than:1d is:unread"

    rascunhos = []

    def fake_preparar(para, assunto, corpo, cc=""):
        rascunhos.append((para, assunto, corpo, cc))
        return '{"ok": true, "previa": true}'

    monkeypatch.setattr(v9_tools, "preparar_rascunho_email_alfred", fake_preparar)
    r = processar_comando_v9("preparar rascunho de email para aluno@example.com assunto: Revisão corpo: Segue o material")
    assert r["roteamento"] == "email_preparar_rascunho" and r["ok"] is True
    assert rascunhos[-1][0] == "aluno@example.com"
    assert "Revisão" in rascunhos[-1][1] and "Segue" in rascunhos[-1][2]


# --------------------------------------------------------------------------- #
# Daemon e CLI
# --------------------------------------------------------------------------- #
class _PerfState:
    def __init__(self):
        self.gaming = False


class _FakePerf:
    def __init__(self):
        self.state = _PerfState()
        self.stopped = False

    def snapshot(self):
        return {"cpu_percent": 1.0, "ram_percent": 2.0, "gaming": self.state.gaming}

    def stop(self):
        self.stopped = True

    def set_gaming(self, enabled, motivo=""):
        self.state.gaming = bool(enabled)


def _novo_daemon():
    import app.alfred_daemon as mod
    d = object.__new__(mod.AlfredDaemon)
    d.running = True
    d.started_at = time.time()
    d.state = "IDLE"
    d.last_error = ""
    d.last_command = ""
    d.last_response = ""
    d.performance = _FakePerf()
    d.voice = None
    d.wake_listener = None
    d.wake_state = "DISABLED"
    d._server = None
    d._voice_lock = threading.Lock()
    d._voice_ui_lock = threading.Lock()
    d._voice_ui_active = False
    d._voice_ui_pid = None
    d._terminal_ui_lock = threading.Lock()
    d._terminal_ui_pid = None
    d._lazy_voice = False
    d._agenda_bg = None
    d._monitores_bg = None
    d._bg_started = False
    return d


def test_daemon_dispatch_acoes_v9_com_stores_isolados(monkeypatch, tmp_path):
    import app.alfred_daemon as mod
    import diagnostico_alfred as diag
    import monitoramento_alfred as mon
    import v9_tools

    _isolar_stores(monkeypatch, tmp_path)
    d = _novo_daemon()

    doctor_args = {}
    monkeypatch.setattr(diag, "rotacionar_logs", lambda *a, **k: [])
    monkeypatch.setattr(
        diag, "executar_diagnostico",
        lambda incluir_voz=True, incluir_ollama=True: doctor_args.update(voz=incluir_voz, ollama=incluir_ollama) or {"ok": True},
    )
    r = d.dispatch({"action": "doctor", "incluir_voz": False, "incluir_ollama": False})
    assert r["ok"] is True and doctor_args == {"voz": False, "ollama": False}

    benchmark_args = {}
    monkeypatch.setattr(diag, "executar_benchmark", lambda rapido=True: benchmark_args.update(rapido=rapido) or {"ok": True, "rapido": rapido})
    r = d.dispatch({"action": "benchmark"})
    assert r["ok"] is True and r["rapido"] is True and benchmark_args["rapido"] is True

    r = d.dispatch({"action": "eval"})
    assert r["ok"] is True and r["total"] == 10 and r["aprovados"] == 10

    r = d.dispatch({"action": "profile"})
    assert r["ok"] is True and r["perfil"]["nome"] == "padrao"
    r = d.dispatch({"action": "profile", "nome": "turbo"})
    assert r["ok"] is True and r["perfil"] == "turbo"
    r = d.dispatch({"action": "profile", "nome": "inexistente"})
    assert r["ok"] is False

    r = d.dispatch({"action": "memory", "operacao": "lembrar", "conteudo": "gosto de chá verde", "escopo": "long_term"})
    assert r["ok"] is True and "Memória salva" in r["resultado"]
    r = d.dispatch({"action": "memory", "operacao": "buscar", "consulta": "chá verde"})
    assert r["ok"] is True and "chá verde" in r["resultado"]
    r = d.dispatch({"action": "memory", "operacao": "status"})
    assert r["ok"] is True and json.loads(r["resultado"])["total"] >= 1
    r = d.dispatch({"action": "memory", "operacao": "esquecer", "consulta": "chá verde"})
    assert r["ok"] is True and "1 memória" in r["resultado"]
    assert d.dispatch({"action": "memory", "operacao": "nada"})["ok"] is False

    research_calls = []
    monkeypatch.setattr(v9_tools, "pesquisar_profundo", lambda consulta, exportar_pdf=True: research_calls.append((consulta, exportar_pdf)) or "Relatório")
    monkeypatch.setattr(v9_tools, "listar_sessoes_pesquisa", lambda: "Sessões: []")
    monkeypatch.setattr(v9_tools, "continuar_pesquisa_profunda", lambda consulta, sessao_id="": f"Continuado {sessao_id}: {consulta}")
    r = d.dispatch({"action": "research", "operacao": "sessions"})
    assert r["ok"] is True and "Sessões" in r["resultado"]
    r = d.dispatch({"action": "research", "operacao": "deep", "consulta": "qubits", "exportar_pdf": False})
    assert r["ok"] is True and research_calls[-1] == ("qubits", False)
    r = d.dispatch({"action": "research", "operacao": "continue", "consulta": "mais", "sessao_id": "abc123"})
    assert r["ok"] is True and r["resultado"] == "Continuado abc123: mais"
    assert d.dispatch({"action": "research", "operacao": "nada"})["ok"] is False

    r = d.dispatch({"action": "monitor", "operacao": "add", "topico": "robótica", "intervalo_min": 30})
    assert r["ok"] is True and "robótica" in r["resultado"]
    r = d.dispatch({"action": "monitor", "operacao": "list"})
    assert r["ok"] is True and "robótica" in r["resultado"]
    monkeypatch.setattr(mon, "verificar_monitores", lambda **k: {"verificados": 0, "novidades": 0, "resultados": []})
    r = d.dispatch({"action": "monitor", "operacao": "check"})
    assert r["ok"] is True and "verificados: 0" in r["resultado"]
    r = d.dispatch({"action": "monitor", "operacao": "remove", "identificador": "robótica"})
    assert r["ok"] is True
    assert d.dispatch({"action": "monitor", "operacao": "remove", "identificador": "robótica"})["ok"] is False
    assert d.dispatch({"action": "monitor", "operacao": "nada"})["ok"] is False

    r = d.dispatch({"action": "agenda", "operacao": "add", "texto": "pagar aluguel", "quando": "2026-12-30T09:00:00"})
    assert r["ok"] is True and "pagar aluguel" in r["resultado"]
    r = d.dispatch({"action": "agenda", "operacao": "list"})
    assert r["ok"] is True and "pagar aluguel" in r["resultado"]
    r = d.dispatch({"action": "agenda", "operacao": "complete", "identificador": "pagar aluguel"})
    assert r["ok"] is True and "concluído" in r["resultado"].lower()
    monkeypatch.setattr("agenda_alfred.verificar_vencidos", lambda *a, **k: [])
    r = d.dispatch({"action": "agenda", "operacao": "check"})
    assert r["ok"] is True and r["disparados"] == []
    r = d.dispatch({"action": "agenda", "operacao": "remove", "identificador": "não existe xyz"})
    assert r["ok"] is False
    assert d.dispatch({"action": "agenda", "operacao": "nada"})["ok"] is False

    r = d.dispatch({"action": "acao_inexistente"})
    assert r["ok"] is False and "Ação desconhecida" in r["erro"]


def test_daemon_command_v9_e_background_managers(monkeypatch, tmp_path):
    import agenda_alfred
    import app.alfred_daemon as mod
    import diagnostico_alfred as diag
    import monitoramento_alfred as mon
    import roteador_v9_alfred as rv9_nucleo

    _isolar_agenda(monkeypatch, tmp_path)
    monkeypatch.setattr(mod, "interpretar_comando_rapido", lambda texto: None)
    monkeypatch.setitem(
        sys.modules,
        "tela_alfred",
        types.SimpleNamespace(
            precisa_contexto_tela=lambda *a, **k: False,
            responder_sobre_tela=lambda *a, **k: "",
        ),
    )
    d = _novo_daemon()
    r = d.command("me lembre de estudar matemática amanhã às 10:00", origem="voice")
    assert r["ok"] is True and r["roteamento"] == "agenda"
    assert "Lembrete #" in r["resposta"] and d.state == "IDLE"
    assert d.last_command and d.last_response == r["resposta"]

    monkeypatch.setattr(
        rv9_nucleo,
        "processar_comando_v9",
        lambda texto, origem="desktop": {"handled": True, "ok": False, "resposta": "erro v9 simulado", "roteamento": "teste"},
    )
    erro = d.command("qualquer pergunta", origem="voice")
    assert erro["ok"] is False and erro["resposta"] == "erro v9 simulado"
    assert erro["roteamento"] == "teste"
    assert d.state == "ERROR" and d.last_error == "erro v9 simulado"

    rotacoes = []
    monkeypatch.setattr(diag, "rotacionar_logs", lambda *a, **k: rotacoes.append("rot") or [])
    monkeypatch.setenv("ALFRED_DAEMON_BG_JOBS", "0")
    d_sem_bg = _novo_daemon()
    d_sem_bg._start_background_managers()
    assert rotacoes == ["rot"] and d_sem_bg._bg_started is True
    assert d_sem_bg._agenda_bg is None and d_sem_bg._monitores_bg is None
    d_sem_bg._start_background_managers()
    assert rotacoes == ["rot"]

    class FakeManager:
        instances = []

        def __init__(self, *args, **kwargs):
            self.kwargs = kwargs
            self.started = False
            self.stopped = False
            FakeManager.instances.append(self)

        def start(self):
            self.started = True

        def stop(self):
            self.stopped = True

        def status(self):
            return {"ativo": self.started and not self.stopped}

    monkeypatch.setenv("ALFRED_DAEMON_BG_JOBS", "1")
    monkeypatch.setattr(agenda_alfred, "GerenciadorAgendaBackground", FakeManager)
    monkeypatch.setattr(mon, "GerenciadorMonitoresBackground", FakeManager)
    monkeypatch.setattr(mod, "socket_path", lambda: tmp_path / "alfred.sock")
    d_bg = _novo_daemon()
    d_bg._start_background_managers()
    assert len(FakeManager.instances) == 2
    assert all(m.started for m in FakeManager.instances)
    assert d_bg._agenda_bg is not None and d_bg._monitores_bg is not None
    pausado_fn = d_bg._monitores_bg.kwargs["pausado_fn"]
    assert pausado_fn() is False
    d_bg.state = "SPEAKING"
    assert pausado_fn() is True
    d_bg.state = "IDLE"
    d_bg.performance.state.gaming = True
    assert pausado_fn() is True
    d_bg.performance.state.gaming = False
    d_bg.shutdown()
    assert all(m.stopped for m in FakeManager.instances)
    assert d_bg.performance.stopped is True and d_bg.running is False


def test_alfredctl_fallback_local_e_execucao(monkeypatch, tmp_path):
    import app.alfredctl as ctl
    import diagnostico_alfred as diag
    import monitoramento_alfred as mon
    import v9_tools

    _isolar_stores(monkeypatch, tmp_path)
    monkeypatch.setattr(ctl, "send_request", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("daemon offline")))

    r = ctl._local_v9("memory", operacao="lembrar", conteudo="gosto de chá", escopo="long_term")
    assert r["ok"] is True and "Memória salva" in r["resultado"]
    r = ctl._local_v9("memory", operacao="buscar", consulta="chá")
    assert r["ok"] is True and "chá" in r["resultado"]
    r = ctl._local_v9("memory", operacao="status")
    assert r["ok"] is True and json.loads(r["resultado"])["total"] >= 1
    r = ctl._local_v9("memory", operacao="esquecer", consulta="chá")
    assert r["ok"] is True and "1 memória" in r["resultado"]
    assert ctl._local_v9("memory", operacao="nada")["ok"] is False

    r = ctl._local_v9("agenda", operacao="add", texto="pagar aluguel", quando="2026-12-30T09:00:00")
    assert r["ok"] is True and "pagar aluguel" in r["resultado"]
    r = ctl._local_v9("agenda", operacao="list")
    assert r["ok"] is True and "pagar aluguel" in r["resultado"]
    r = ctl._local_v9("agenda", operacao="complete", identificador="pagar aluguel")
    assert r["ok"] is True
    r = ctl._local_v9("agenda", operacao="remove", identificador="não existe")
    assert r["ok"] is False

    r = ctl._local_v9("monitor", operacao="add", topico="robótica", intervalo_min=30)
    assert r["ok"] is True and "robótica" in r["resultado"]
    r = ctl._local_v9("monitor", operacao="list")
    assert r["ok"] is True and "robótica" in r["resultado"]
    monkeypatch.setattr(mon, "verificar_monitores", lambda **k: {"verificados": 0, "novidades": 0, "resultados": []})
    r = ctl._local_v9("monitor", operacao="check")
    assert r["ok"] is True and "verificados: 0" in r["resultado"]
    r = ctl._local_v9("monitor", operacao="remove", identificador="robótica")
    assert r["ok"] is True
    assert ctl._local_v9("monitor", operacao="nada")["ok"] is False

    research_calls = []
    monkeypatch.setattr(v9_tools, "pesquisar_profundo", lambda consulta, exportar_pdf=True: research_calls.append((consulta, exportar_pdf)) or "Relatório")
    monkeypatch.setattr(v9_tools, "listar_sessoes_pesquisa", lambda: "Sessões: []")
    monkeypatch.setattr(v9_tools, "continuar_pesquisa_profunda", lambda consulta, sessao_id="": f"Continuado {sessao_id}: {consulta}")
    r = ctl._local_v9("research", operacao="deep", consulta="qubits", exportar_pdf=False)
    assert r["ok"] is True and research_calls[-1] == ("qubits", False)
    r = ctl._local_v9("research", operacao="sessions")
    assert r["ok"] is True and "Sessões" in r["resultado"]
    r = ctl._local_v9("research", operacao="continue", consulta="mais", sessao_id="abc123")
    assert r["ok"] is True and r["resultado"] == "Continuado abc123: mais"
    assert ctl._local_v9("research", operacao="nada")["ok"] is False
    assert ctl._local_v9("acao_desconhecida")["ok"] is False

    r = ctl._enviar_ou_local("eval")
    assert r["ok"] is True and r["total"] == 10 and r["aprovados"] == 10
    r = ctl._enviar_ou_local("profile")
    assert r["ok"] is True and r["perfil"]["nome"] == "padrao"
    assert "orcamentos" in r and "chat_rapido" in r["orcamentos"]
    r = ctl._enviar_ou_local("profile", nome="economico")
    assert r["ok"] is True and r["perfil"] == "economico"
    with pytest.raises(RuntimeError):
        ctl._enviar_ou_local("status")

    monkeypatch.setattr(diag, "rotacionar_logs", lambda *a, **k: [])
    monkeypatch.setattr(diag, "executar_diagnostico", lambda incluir_voz=True, incluir_ollama=True: {"ok": True, "args": (incluir_voz, incluir_ollama)})
    monkeypatch.setattr(diag, "executar_benchmark", lambda rapido=True: {"rapido": rapido})
    r = ctl._enviar_ou_local("doctor", incluir_ollama=False)
    assert r["args"] == (True, False) and r["logs_rotacionados"] == []
    r = ctl._enviar_ou_local("benchmark", rapido=False)
    assert r["ok"] is True and r["rapido"] is False

    r = ctl._executar_local(SimpleNamespace(cmd="doctor", sem_ollama=True))
    assert r["ok"] is True and r["args"] == (True, False)
    r = ctl._executar_local(SimpleNamespace(cmd="benchmark", completo=True))
    assert r["ok"] is True and r["rapido"] is False
    r = ctl._executar_local(SimpleNamespace(cmd="eval", arquivo=""))
    assert r["ok"] is True and r["total"] == 10
    r = ctl._executar_local(SimpleNamespace(cmd="profile", nome="status"))
    assert r["ok"] is True and "orcamentos" in r
    r = ctl._executar_local(SimpleNamespace(cmd="agenda", ag_cmd="add", texto=["revisar", "notas"], quando="2026-12-31T10:00:00", recorrencia=""))
    assert r["ok"] is True and "revisar notas" in r["resultado"]
    r = ctl._executar_local(SimpleNamespace(cmd="agenda", ag_cmd="list"))
    assert r["ok"] is True and "revisar notas" in r["resultado"]
    r = ctl._executar_local(SimpleNamespace(cmd="research", res_cmd="deep", consulta=["qubits"], sem_pdf=True))
    assert r["ok"] is True and research_calls[-1] == ("qubits", False)
    r = ctl._executar_local(SimpleNamespace(cmd="memory", mem_cmd="status"))
    assert r["ok"] is True and "total" in r["resultado"]


# --------------------------------------------------------------------------- #
# Fase 4: voz, barge-in e responder
# --------------------------------------------------------------------------- #
def _wav_zeros(segundos: float = 0.2, rate: int = 16000) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.zeros(int(segundos * rate), dtype=np.int16).tobytes())
    return out.getvalue()


def test_config_voz_e_alfred_voice_respeitam_ambiente(monkeypatch):
    from voz_alfred import AlfredVoice, config_voz

    cfg = config_voz()
    assert cfg["barge_in"] is False and cfg["tts_prefetch"] is True and cfg["prewarm"] is True
    monkeypatch.setenv("ALFRED_BARGE_IN", "1")
    assert config_voz()["barge_in"] is True
    assert cfg["followup_window_s"] == 6.0
    assert cfg["max_turn_s"] == 12.0
    assert cfg["end_silence_ms"] == 520 and cfg["min_speech_ms"] == 160
    assert cfg["tts_max_chars"] == 180
    assert cfg["barge_in_rms"] == 900 and cfg["barge_in_min_speech_ms"] == 180
    assert cfg["beam_size"] == 1
    assert cfg["vad_silence_ms"] == 160
    assert cfg["language"] == "pt"
    assert "Alfred" in cfg["hotwords"]

    monkeypatch.setenv("ALFRED_BARGE_IN", "0")
    monkeypatch.setenv("ALFRED_TTS_PREFETCH", "0")
    monkeypatch.setenv("ALFRED_VOICE_PREWARM", "0")
    monkeypatch.setenv("ALFRED_FOLLOWUP_WINDOW_S", "2.5")
    monkeypatch.setenv("ALFRED_VOICE_MAX_TURN_S", "8")
    monkeypatch.setenv("ALFRED_VOICE_END_SILENCE_MS", "400")
    monkeypatch.setenv("ALFRED_VOICE_MIN_SPEECH_MS", "120")
    monkeypatch.setenv("ALFRED_TTS_MAX_CHARS", "240")
    monkeypatch.setenv("ALFRED_BARGEIN_RMS", "1200")
    monkeypatch.setenv("ALFRED_BARGEIN_MIN_SPEECH_MS", "250")
    monkeypatch.setenv("ALFRED_STT_BEAM_SIZE", "3")
    monkeypatch.setenv("ALFRED_STT_HOTWORDS", "Alfred,NETRUNNER")
    monkeypatch.setenv("ALFRED_STT_VAD_SILENCE_MS", "220")
    monkeypatch.setenv("ALFRED_STT_MODEL", "tiny")
    monkeypatch.setenv("ALFRED_STT_LANGUAGE", "pt-BR")

    cfg = config_voz()
    assert cfg["barge_in"] is False and cfg["tts_prefetch"] is False and cfg["prewarm"] is False
    assert cfg["followup_window_s"] == 2.5 and cfg["max_turn_s"] == 8.0
    assert cfg["end_silence_ms"] == 400 and cfg["min_speech_ms"] == 120
    assert cfg["tts_max_chars"] == 240
    assert cfg["barge_in_rms"] == 1200 and cfg["barge_in_min_speech_ms"] == 250
    assert cfg["beam_size"] == 3 and cfg["hotwords"] == "Alfred,NETRUNNER"
    assert cfg["vad_silence_ms"] == 220
    voz = AlfredVoice()
    assert voz.model_name == "tiny" and voz.language == "pt-BR"


def test_voice_session_play_interruptible_progresso_e_cancelamento(monkeypatch):
    import voice_session

    escritos = []

    class FakeOutputStream:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def write(self, bloco):
            escritos.append(np.asarray(bloco).copy())

    class FakeRawInputStream:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, frames):
            time.sleep(0.001)
            return (b"\x00\x00" * frames, None)

    fake_sd = types.SimpleNamespace(RawInputStream=FakeRawInputStream, OutputStream=FakeOutputStream)
    fake_vad = types.SimpleNamespace(Vad=lambda agressividade=2: types.SimpleNamespace(is_speech=lambda raw, sr: False))
    monkeypatch.setitem(sys.modules, "sounddevice", fake_sd)
    monkeypatch.setitem(sys.modules, "webrtcvad", fake_vad)

    engine = types.SimpleNamespace(parar_reproducao=lambda: None)
    sessao = voice_session.VoiceSession(engine, threading.Event(), sample_rate=16000)
    wav = _wav_zeros(0.2, 16000)
    progresso = []
    estado = {"n": 0}

    def cancelar():
        estado["n"] += 1
        return estado["n"] >= 2

    interrompido = sessao.play_interruptible(
        wav,
        ao_progredir=lambda e, p: progresso.append((e, p)),
        cancelar=cancelar,
    )
    assert interrompido is False
    assert len(escritos) == 1
    assert len(progresso) == 1
    assert progresso[0][0] == pytest.approx(0.0, abs=1e-4)
    assert progresso[0][1] == pytest.approx(640 / 3200, abs=1e-3)
    assert sessao.play_interruptible(b"") is False


def test_falar_resposta_voz_barge_in_e_fallback(monkeypatch):
    import alfred
    import voice_session

    class FakeOverlay:
        def __init__(self):
            self.eventos = []

        def iniciar_fala(self, total):
            self.eventos.append(("iniciar", total))

        def atualizar_fala(self, **kwargs):
            self.eventos.append(("atualizar", kwargs))

        def encerrar_fala(self):
            self.eventos.append(("encerrar",))

    class FakeApp:
        def __init__(self):
            self.metricas = []

        def _registrar_metrica_voz(self, nome, duracao, sucesso, **detalhes):
            self.metricas.append((nome, duracao, sucesso, detalhes))

    class FakeBargeEngine:
        def __init__(self):
            self.frases = []

        def dividir_texto_tts(self, texto):
            return ["Primeira frase.", "Segunda frase."]

        def sintetizar(self, frase):
            self.frases.append(frase)
            return _wav_zeros(0.2)

        def analisar_envelope_wav(self, audio):
            return 0.2, [0.5, 0.5]

        def parar_reproducao(self):
            return None

        def reproduzir_audio(self, *args, **kwargs):
            raise AssertionError("barge-in deveria usar VoiceSession.play_interruptible")

    monkeypatch.setenv("ALFRED_TTS_PREFETCH", "0")
    monkeypatch.setenv("ALFRED_BARGE_IN", "1")
    play_calls = []

    def fake_play(self, audio_wav, on_interrupt=None, min_speech_ms=180, frame_ms=20,
                  rms_threshold=None, ao_progredir=None, cancelar=None):
        play_calls.append(audio_wav)
        if ao_progredir:
            ao_progredir(0.4, 0.5)
        return True

    monkeypatch.setattr(voice_session.VoiceSession, "play_interruptible", fake_play)
    app = FakeApp()
    engine = FakeBargeEngine()
    overlay = FakeOverlay()
    alfred.AlfredApp._falar_resposta_voz(app, engine, overlay, "resposta", threading.Event())
    assert engine.frases == ["Primeira frase."]
    assert len(play_calls) == 1
    nomes = [m[0] for m in app.metricas]
    assert "voice_tts_frase" in nomes and "voice_barge_in" in nomes and "voice_fala" in nomes
    fala = next(m for m in app.metricas if m[0] == "voice_fala")
    assert fala[3]["barge_in"] is True and fala[3]["frases"] == 2
    assert overlay.eventos[0] == ("iniciar", 2)
    assert overlay.eventos[-1] == ("encerrar",)
    assert any(e[0] == "atualizar" and e[1].get("progresso") == 0.5 for e in overlay.eventos)

    # Sem barge-in: usa engine.reproduzir_audio para todas as frases.
    monkeypatch.setenv("ALFRED_BARGE_IN", "0")
    reproduzidas = []

    class FakeSimpleEngine:
        def __init__(self):
            self.frases = []

        def dividir_texto_tts(self, texto):
            return ["Frase um.", "Frase dois."]

        def sintetizar(self, frase):
            self.frases.append(frase)
            return _wav_zeros(0.1)

        def analisar_envelope_wav(self, audio):
            return 0.1, [0.3, 0.6]

        def parar_reproducao(self):
            return None

        def reproduzir_audio(self, audio, bloquear=True, ao_progredir=None, cancelar=None):
            reproduzidas.append(audio)
            if ao_progredir:
                ao_progredir(0.5, 0.5)

    monkeypatch.setattr(voice_session.VoiceSession, "play_interruptible", lambda *a, **k: (_ for _ in ()).throw(AssertionError("não deveria usar barge-in")))
    app2 = FakeApp()
    engine2 = FakeSimpleEngine()
    overlay2 = FakeOverlay()
    alfred.AlfredApp._falar_resposta_voz(app2, engine2, overlay2, "resposta", threading.Event())
    assert engine2.frases == ["Frase um.", "Frase dois."]
    assert len(reproduzidas) == 2
    assert [m[0] for m in app2.metricas].count("voice_tts_frase") == 2
    assert not any(m[0] == "voice_barge_in" for m in app2.metricas)
    fala2 = next(m for m in app2.metricas if m[0] == "voice_fala")
    assert fala2[3]["barge_in"] is False


def test_responder_alfred_usa_rota_v9_e_propaga_erro(monkeypatch):
    import alfred
    import roteador_desktop_alfred as rda
    import roteador_v9_alfred as rv9

    monkeypatch.setattr(alfred, "_INSTANCIA_APP", None)
    monkeypatch.setattr(rda, "interpretar_comando_rapido", lambda texto: None)
    monkeypatch.setitem(
        sys.modules,
        "tela_alfred",
        types.SimpleNamespace(
            precisa_contexto_tela=lambda *a, **k: False,
            responder_sobre_tela=lambda *a, **k: "",
        ),
    )

    chamadas = []

    def fake_v9(texto, origem="desktop"):
        chamadas.append((texto, origem))
        return {"handled": True, "ok": True, "resposta": "Rota v9 respondeu", "roteamento": "teste"}

    monkeypatch.setattr(rv9, "processar_comando_v9", fake_v9)
    assert alfred.responder_alfred("pergunta de teste", origem="voice") == "Rota v9 respondeu"
    assert chamadas[-1] == ("pergunta de teste", "voice")

    monkeypatch.setattr(
        rv9,
        "processar_comando_v9",
        lambda texto, origem="desktop": {"handled": True, "ok": False, "resposta": "falhou na rota", "roteamento": "teste"},
    )
    with pytest.raises(RuntimeError, match="falhou na rota"):
        alfred.responder_alfred("pergunta que falha", origem="gui")
