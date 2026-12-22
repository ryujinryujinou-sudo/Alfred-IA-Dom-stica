from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "nucleo", ROOT / "servicos", ROOT / "interface"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))


def test_parece_pedido_diagnostico_pc_reconhece_recursos_e_nao_confunde_alfred():
    from diagnostico_pc_alfred import parece_pedido_diagnostico_pc

    for frase in (
        "quanto de RAM está sendo puxada?",
        "Quanto espaço livre tem no meu disco?",
        "quantos discos tem no pc?",
        "faça um diagnóstico do meu computador",
        "verifique o uso de memória e armazenamento da máquina",
    ):
        assert parece_pedido_diagnostico_pc(frase), frase
    for frase in (
        "rode o diagnóstico do alfred",
        "me explique como funciona a RAM",
        "Olá Alfred, tudo bem?",
        "",
    ):
        assert not parece_pedido_diagnostico_pc(frase), frase


def test_formatar_diagnostico_pc_mostra_ram_discos_e_espaco_livre():
    from diagnostico_pc_alfred import formatar_diagnostico_pc

    texto = formatar_diagnostico_pc({
        "ok": True,
        "ram": {
            "total_gb": 15.5, "usada_gb": 10.25, "disponivel_gb": 5.25,
            "livre_gb": 0.5, "percentual_usado": 66.1,
        },
        "swap": {"total_gb": 2.0, "usada_gb": 0.1, "percentual_usado": 5.0},
        "cpu": {"percentual": 12.0, "nucleos_logicos": 4, "carga": [0.5, 0.4, 0.3]},
        "discos": [{"nome": "sda", "tamanho_gb": 111.79, "midia": "SSD", "modelo": "Patriot"}],
        "particoes": [{
            "ponto_montagem": "/", "total_gb": 109.0, "livre_gb": 27.3,
            "percentual_usado": 69.8, "sistema_arquivos": "ext4",
        }],
        "total_discos": 1,
    })
    assert "Diagnóstico do PC" in texto
    assert "10,25 GB usados de 15,50 GB" in texto
    assert "Discos físicos: 1" in texto
    assert "sda: 111,79 GB" in texto
    assert "27,30 GB livres" in texto


def test_coletar_diagnostico_pc_retorna_estrutura_real():
    from diagnostico_pc_alfred import coletar_diagnostico_pc

    dados = coletar_diagnostico_pc()
    assert dados["ok"] is True
    assert dados["ram"]["total_gb"] > 0
    assert isinstance(dados["discos"], list)
    assert isinstance(dados["particoes"], list)
    assert dados["total_discos"] >= 1


def test_executar_comando_terminal_detalhado_registra_saida_e_bloqueia_riscos(tmp_path):
    from codigo_studio_alfred import executar_comando_terminal_detalhado

    ok = executar_comando_terminal_detalhado(tmp_path, "echo oi-terminal", aprovado=True)
    assert ok["ok"] is True and ok["returncode"] == 0
    assert "oi-terminal" in ok["saida"]

    sem_aprovacao = executar_comando_terminal_detalhado(tmp_path, "echo oi", aprovado=False)
    assert sem_aprovacao["ok"] is False and sem_aprovacao["bloqueado"] is True

    destrutivo = executar_comando_terminal_detalhado(tmp_path, "rm -rf /", aprovado=True)
    assert destrutivo["ok"] is False and destrutivo["bloqueado"] is True
    assert "POLÍTICA DE SEGURANÇA" in destrutivo["erro"]

    operador = executar_comando_terminal_detalhado(tmp_path, "echo a && echo b", aprovado=True)
    assert operador["ok"] is False and "operadores de shell" in operador["erro"]

    sensivel = executar_comando_terminal_detalhado(tmp_path, "cat .env", aprovado=True)
    assert sensivel["ok"] is False and sensivel["bloqueado"] is True


def test_agente_executa_comando_no_terminal_e_emite_eventos(tmp_path):
    from agente_programacao_alfred import SessaoProgramacao

    def _gerar(_mensagens, cancelar=None):
        return json.dumps({
            "resposta": "Comando executado.",
            "plano": ["Executar echo no terminal"],
            "acoes": [{"tipo": "comando", "comando": "echo ola-chat"}],
        })

    eventos = []
    sessao = SessaoProgramacao(tmp_path, gerar_fn=_gerar, max_rodadas=0)
    resultado = sessao.processar("execute echo ola-chat", on_evento=eventos.append)
    assert resultado["ok"] is True
    assert "ola-chat" in resultado["resposta"]
    assert "Terminal [$ echo ola-chat] OK" in resultado["resposta"]
    assert resultado["ferramentas"] and resultado["ferramentas"][0]["tipo"] == "comando"
    ferramenta_ev = [e for e in eventos if e.get("tipo") == "ferramenta"]
    assert [e.get("estado") for e in ferramenta_ev] == ["executando", "concluido"]
    assert ferramenta_ev[-1]["comando"] == "echo ola-chat"
    assert "ola-chat" in ferramenta_ev[-1]["saida"]


def test_agente_bloqueia_comando_destrutivo_e_registra_no_resultado(tmp_path):
    from agente_programacao_alfred import SessaoProgramacao

    def _gerar(_mensagens, cancelar=None):
        return json.dumps({
            "resposta": "",
            "plano": [],
            "acoes": [{"tipo": "comando", "comando": "rm -rf /"}],
        })

    eventos = []
    sessao = SessaoProgramacao(tmp_path, gerar_fn=_gerar, max_rodadas=0)
    resultado = sessao.processar("execute rm -rf /", on_evento=eventos.append)
    assert resultado["ok"] is False
    assert resultado["ferramentas"][0]["bloqueado"] is True
    assert "BLOQUEADO" in resultado["resposta"]
    assert any(e.get("tipo") == "ferramenta" and e.get("estado") == "bloqueado" for e in eventos)


def test_agente_responde_diagnostico_do_pc_sem_chamar_modelo(tmp_path):
    from agente_programacao_alfred import SessaoProgramacao

    def _gerar(_mensagens, cancelar=None):
        raise AssertionError("diagnóstico de PC não deveria chamar o modelo")

    eventos = []
    sessao = SessaoProgramacao(tmp_path, gerar_fn=_gerar, max_rodadas=0)
    resultado = sessao.processar("quanto de RAM está sendo puxada e quanto espaço livre tem no disco?", on_evento=eventos.append)
    assert resultado["ok"] is True
    assert "Diagnóstico do PC" in resultado["resposta"]
    assert "RAM:" in resultado["resposta"]
    assert "Discos físicos:" in resultado["resposta"]
    assert resultado["ferramentas"][0]["nome"] == "diagnostico_pc"
    ferramenta_ev = [e for e in eventos if e.get("tipo") == "ferramenta"]
    assert ferramenta_ev and ferramenta_ev[-1]["nome"] == "diagnostico_pc"
    assert "Diagnóstico do PC" in ferramenta_ev[-1]["saida"]


def test_roteadores_direcionam_diagnostico_pc_e_preservam_diagnostico_alfred(monkeypatch):
    import roteador_v9_alfred as v9
    import roteador_capacidades as cap
    import v9_tools

    pc = v9.processar_comando_v9("quantos discos tem no pc?")
    assert pc["handled"] is True and pc["roteamento"] == "diagnostico_pc"
    assert "Discos físicos" in pc["resposta"]

    monkeypatch.setattr(v9_tools, "diagnosticar_alfred", lambda: '{"ok": true}')
    alfred = v9.processar_comando_v9("rode o diagnóstico do alfred")
    assert alfred["roteamento"] == "diagnostico"

    assert cap.classificar_capacidade("quanto espaço livre tem no meu disco?") == "diagnostico_pc"
    resolvido = cap.resolver_capacidade("quanto de RAM está sendo usada?")
    assert resolvido["capacidade"] == "diagnostico_pc" and resolvido["tipo"] == "local"
    executado = cap.executar_capacidade("quanto de RAM está sendo usada?")
    assert executado["handled"] is True and executado["ok"] is True
    assert executado["capacidade"] == "diagnostico_pc"
    assert "RAM:" in executado["resposta"]


def test_status_classifica_diagnostico_e_terminal():
    from status_alfred import classificar_solicitacao, sequencia_atividade

    diag = "quanto espaço livre tem no meu disco?"
    assert classificar_solicitacao(diag) == "diagnostico_pc"
    seq_diag = sequencia_atividade(diag)
    assert "Alfred está pensando" in seq_diag
    assert "Alfred está diagnosticando o PC" in seq_diag

    terminal = "execute o comando ls no terminal"
    assert classificar_solicitacao(terminal) == "terminal"
    seq_term = sequencia_atividade(terminal)
    assert "Alfred está executando comando no terminal" in seq_term


class _FakeLabel:
    def __init__(self):
        self.opts = {}

    def configure(self, **kwargs):
        self.opts.update(kwargs)


def test_ui_chat_anima_status_e_registra_timeline_de_ferramentas(monkeypatch):
    import programacao_alfred as prog

    class FakeUI:
        def __init__(self):
            self.lbl_chat_status = _FakeLabel()
            self._chat_status_token = 0
            self._chat_status_after = None
            self._chat_status_frases = []
            self._chat_status_inicio = 0.0
            self.blocos = []
            self.frases_status = []
            self.after_calls = []
            self.after_cancelled = []

        def after(self, ms, fn):
            self.after_calls.append((ms, fn))
            return len(self.after_calls)

        def after_cancel(self, ident):
            self.after_cancelled.append(ident)

        def _log_chat_bloco(self, titulo, texto, tag="status"):
            self.blocos.append((titulo, texto, tag))

        def _ativar_status_chat_frase(self, texto):
            self.frases_status.append(texto)

    ui = FakeUI()
    for nome in ("_definir_status_chat", "_parar_animacao_status_chat", "_iniciar_status_chat", "_passo_status_chat"):
        setattr(ui, nome, getattr(prog.EstudioProgramacaoUI, nome).__get__(ui, type(ui)))
    ui._ao_evento_ferramenta_chat = prog.EstudioProgramacaoUI._ao_evento_ferramenta_chat.__get__(ui, type(ui))

    ui._iniciar_status_chat("Crie um script em python para ordenar dados")
    assert ui.lbl_chat_status.opts["text"].startswith("STATUS // Alfred está pensando")
    assert ui.lbl_chat_status.opts["text_color"] == prog.CP_AQUA
    token = ui._chat_status_token
    ui._chat_status_inicio = time.monotonic() - 2.4
    ui._passo_status_chat(token)
    assert ui.lbl_chat_status.opts["text"].startswith("STATUS // Alfred está digitando código")

    ui._ao_evento_ferramenta_chat({
        "tipo": "ferramenta", "nome": "terminal", "estado": "executando",
        "comando": "echo ola-chat",
    })
    assert "Alfred está executando comando no terminal" in ui.frases_status[-1]
    ui._ao_evento_ferramenta_chat({
        "tipo": "ferramenta", "nome": "terminal", "estado": "concluido",
        "comando": "echo ola-chat", "saida": "ola-chat", "returncode": 0,
        "ok": True, "duracao_s": 0.01,
    })
    titulo, texto, tag = ui.blocos[-1]
    assert "TERMINAL :: CONCLUÍDO" in titulo and "$ echo ola-chat" in texto
    assert "ola-chat" in texto and tag == "terminal_saida"

    ui._ao_evento_ferramenta_chat({
        "tipo": "ferramenta", "nome": "diagnostico_pc", "estado": "concluido",
        "saida": "Diagnóstico do PC:\nRAM: 8 GB", "ok": True, "duracao_s": 0.02,
    })
    titulo_diag, texto_diag, tag_diag = ui.blocos[-1]
    assert "DIAGNÓSTICO DO PC :: CONCLUÍDO" in titulo_diag
    assert "RAM: 8 GB" in texto_diag and tag_diag == "diagnostico"

    ui._ao_evento_ferramenta_chat({
        "tipo": "ferramenta", "nome": "terminal", "estado": "bloqueado",
        "comando": "rm -rf /", "ok": False, "bloqueado": True,
        "saida": "AÇÃO BLOQUEADA", "erro": "comando destrutivo",
    })
    titulo_bloq, texto_bloq, tag_bloq = ui.blocos[-1]
    assert "TERMINAL :: BLOQUEADO" in titulo_bloq and "AÇÃO BLOQUEADA" in texto_bloq
    assert tag_bloq == "erro"
