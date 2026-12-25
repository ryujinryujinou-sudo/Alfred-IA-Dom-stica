from __future__ import annotations

import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for pasta in (ROOT, ROOT / "nucleo", ROOT / "servicos", ROOT / "interface"):
    if str(pasta) not in sys.path:
        sys.path.insert(0, str(pasta))


def test_preparar_envio_chat_usa_helper_de_modulo_e_preserva_historico(monkeypatch):
    import alfred

    registros = []
    status = []
    monkeypatch.setattr(
        alfred,
        "_registrar_interacao_no_contexto",
        lambda texto: registros.append(texto),
    )
    monkeypatch.setattr(
        alfred,
        "_montar_system_prompt_com_personalidade",
        lambda: {"role": "system", "content": "prompt"},
    )
    monkeypatch.setattr(alfred, "_sanitizar_historico", lambda historico: list(historico))

    app = object.__new__(alfred.AlfredApp)
    app._lock_chat = threading.RLock()
    app.historico = []
    app._iniciar_status_ia = lambda texto: status.append(texto)

    snapshot = app._preparar_envio_chat("Olá, Alfred")

    assert registros == ["Olá, Alfred"]
    assert status == ["Olá, Alfred"]
    assert snapshot == [{"role": "system", "content": "prompt"}]
    assert app.historico == [
        {"role": "system", "content": "prompt"},
        {"role": "user", "content": "Olá, Alfred"},
    ]


def test_enviar_mensagem_entrega_para_submissao_sem_falhar(monkeypatch):
    import alfred

    class EntryFake:
        def __init__(self, texto):
            self.texto = texto

        def get(self):
            return self.texto

        def delete(self, *_args):
            self.texto = ""

    mensagens = []
    enviadas = []

    monkeypatch.setattr(alfred, "_registrar_interacao_no_contexto", lambda _texto: None)
    monkeypatch.setattr(
        alfred,
        "_montar_system_prompt_com_personalidade",
        lambda: {"role": "system", "content": "prompt"},
    )
    monkeypatch.setattr(alfred, "_sanitizar_historico", lambda historico: list(historico))
    monkeypatch.setattr(alfred, "_nome_exibicao_chat", lambda _usuario: "Teste")

    app = object.__new__(alfred.AlfredApp)
    app.usuario_atual = {"id": "u1", "display_name": "Teste"}
    app.entry_chat = EntryFake("Qual é a minha tarefa de hoje?")
    app._anexos_pendentes = []
    app._lock_chat = threading.RLock()
    app.historico = []
    app._iniciar_status_ia = lambda _texto: None
    app._append_chat = lambda texto: mensagens.append(texto)
    app._preparar_envio_chat = alfred.AlfredApp._preparar_envio_chat.__get__(app, alfred.AlfredApp)
    app._submeter_chat_agora = lambda msg, snapshot: enviadas.append((msg, snapshot))

    app.enviar_mensagem()

    assert any("Qual é a minha tarefa de hoje?" in m for m in mensagens)
    assert enviadas
    assert enviadas[0][0] == "Qual é a minha tarefa de hoje?"
    assert enviadas[0][1] == [{"role": "system", "content": "prompt"}]
