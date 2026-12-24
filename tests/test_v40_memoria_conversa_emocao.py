from __future__ import annotations

import os
import sqlite3
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for pasta in (ROOT, ROOT / "nucleo", ROOT / "servicos", ROOT / "interface"):
    if str(pasta) not in sys.path:
        sys.path.insert(0, str(pasta))


def test_diretrizes_emocionais_orientam_resposta_em_primeira_pessoa():
    from emocional_alfred import descrever_estado_emocional, resumo_emocional_curto
    from ferramentas_alfred import montar_prompt_sistema

    estado = {"emocao_dominante": "calma", "intensidade": 0.5}
    completa = descrever_estado_emocional(estado)
    assert "Nunca responda que não tem sentimentos" in completa
    assert "primeira pessoa" in completa
    assert "descrição de sentimento" not in completa

    curta = resumo_emocional_curto(estado)
    assert "Tom emocional interno" in curta
    assert "sem negar sentimentos" in curta

    prompt = montar_prompt_sistema(modo_rapido=True)
    texto = prompt.get("content", "") if isinstance(prompt, dict) else str(prompt)
    assert "Nunca responda que não tem sentimentos" in texto
    assert "responda em primeira pessoa" in texto


def test_memoria_conversa_persiste_por_usuario_e_ordena_turnos(tmp_path):
    from memoria_conversa_alfred import MemoriaConversa

    mem = MemoriaConversa(tmp_path / "memoria.db")
    mem.registrar_mensagem("ana", "user", "Meu projeto favorito é o Orion.")
    mem.registrar_mensagem("ana", "assistant", "Entendi, o Orion é seu projeto favorito.")
    mem.registrar_mensagem("bruno", "user", "Gosto de astronomia.")

    recentes_ana = mem.listar_recentes("ana", limite=8)
    assert [m["role"] for m in recentes_ana] == ["user", "assistant"]
    assert "Orion" in recentes_ana[0]["content"]
    assert all("astronomia" not in m["content"] for m in recentes_ana)
    assert mem.listar_recentes("bruno", limite=8)[0]["content"] == "Gosto de astronomia."

    relevantes = mem.buscar_relevantes("ana", "fale sobre o projeto Orion", limite=3)
    assert relevantes
    assert any("Orion" in item["content"] for item in relevantes)
    assert all("astronomia" not in item["content"] for item in relevantes)


def test_memoria_conversa_mascara_segredos_e_limita_tamanho(tmp_path):
    from memoria_conversa_alfred import MemoriaConversa

    caminho = tmp_path / "memoria.db"
    mem = MemoriaConversa(caminho)
    texto = (
        "minha senha é SuperSecreta123 e uso https://usuario:senha@exemplo.com "
        "com token abcdefghijklmnopqrstuvwxyz1234567890 " + "x" * 4000
    )
    mem.registrar_mensagem("ana", "user", texto)
    salvo = mem.listar_recentes("ana", limite=1)[0]["content"]
    assert "SuperSecreta123" not in salvo
    assert "usuario:senha" not in salvo
    assert "abcdefghijklmnopqrstuvwxyz1234567890" not in salvo
    assert len(salvo) <= 1801
    bruto = caminho.read_bytes()
    assert b"SuperSecreta123" not in bruto
    assert b"abcdefghijklmnopqrstuvwxyz1234567890" not in bruto


def test_registrar_turno_extrai_aprendizado_e_contexto_por_usuario(tmp_path, monkeypatch):
    monkeypatch.setenv("ALFRED_MEMORIA_DB", str(tmp_path / "memoria_unificada.db"))
    from memoria_conversa_alfred import (
        contexto_para_prompt,
        limpar_cache_memoria_conversa,
        registrar_turno,
    )

    limpar_cache_memoria_conversa()
    aprendizados = registrar_turno(
        "uid-maria",
        "Lembre que eu prefiro respostas curtas e diretas.",
        "Certo, vou manter as respostas curtas.",
        origem="teste",
    )
    assert any("respostas curtas" in a for a in aprendizados)

    registrar_turno(
        "uid-joao",
        "Estou estudando violino.",
        "Boa sorte com o violino.",
        origem="teste",
    )

    contexto_maria = contexto_para_prompt("respostas curtas", "uid-maria")
    assert "Memórias relevantes deste usuário" in contexto_maria
    assert "respostas curtas" in contexto_maria
    assert "violino" not in contexto_maria

    contexto_joao = contexto_para_prompt("violino", "uid-joao")
    assert "violino" in contexto_joao
    assert "respostas curtas" not in contexto_joao

    contexto_vazio = contexto_para_prompt("violino", None)
    assert contexto_vazio == ""


def test_contexto_para_prompt_respeita_limites_e_aprendizados_vazios(tmp_path, monkeypatch):
    monkeypatch.setenv("ALFRED_MEMORIA_DB", str(tmp_path / "memoria_unificada.db"))
    from memoria_conversa_alfred import (
        contexto_para_prompt,
        limpar_cache_memoria_conversa,
        registrar_turno,
    )

    limpar_cache_memoria_conversa()
    for i in range(5):
        registrar_turno(
            "uid-limite",
            f"Gosto de xadrez e estratégia número {i}.",
            f"Anotado sobre xadrez {i}.",
            origem="teste",
        )
    contexto = contexto_para_prompt("xadrez estratégia", "uid-limite", limite_conversas=2, limite_aprendizados=1)
    linhas = [linha for linha in contexto.splitlines() if linha.startswith("- ")]
    assert len(linhas) <= 3
    assert "Memórias relevantes deste usuário" in contexto


def test_orquestrador_persiste_turno_e_injeta_contexto_para_mesmo_usuario(tmp_path, monkeypatch):
    import latencia_alfred as lat
    import multitarefa_alfred_2 as mt
    import personalidade as pers
    import tela_alfred as ta

    monkeypatch.setenv("ALFRED_MEMORIA_DB", str(tmp_path / "memoria_unificada.db"))
    from memoria_conversa_alfred import historico_recente, limpar_cache_memoria_conversa

    limpar_cache_memoria_conversa()

    class RuntimeFake:
        started = True

        def start(self):
            return None

        def publish(self, nome, **payload):
            return payload

    capturado = []
    monkeypatch.setattr(mt, "montar_prompt_sistema", lambda modo_rapido=True: {"role": "system", "content": "BASE"})
    monkeypatch.setattr(mt, "precisa_ferramentas", lambda texto: False)
    monkeypatch.setattr(mt, "resolver_capacidade", lambda texto: None)
    monkeypatch.setattr(ta, "precisa_contexto_tela", lambda texto, origem="gui": False)
    monkeypatch.setattr(
        pers,
        "obter_prompt_personalidade",
        lambda uid=None: "PERSONALIDADE",
    )

    def responder_rapido_fake(texto, historico, **kwargs):
        capturado.append({"texto": texto, "contexto": kwargs.get("contexto_memoria", "")})
        return ("Anotado com atenção.", 0.1)

    monkeypatch.setattr(lat, "responder_rapido", responder_rapido_fake)

    orq = mt.OrquestradorMultitarefaAlfred(runtime=RuntimeFake())
    try:
        with pers.contexto_usuario("uid-orq"):
            done = threading.Event()
            orq.submeter_chat(
                "Meu projeto favorito se chama Orion.",
                [],
                on_chunk=lambda _c: None,
                on_done=lambda _t, _d, _s: done.set(),
                origem="teste",
            )
            assert done.wait(5.0)

            hist = historico_recente("uid-orq", limite=8)
            assert [m["role"] for m in hist] == ["user", "assistant"]
            assert "Orion" in hist[0]["content"]
            assert hist[1]["content"] == "Anotado com atenção."

            done2 = threading.Event()
            orq.submeter_chat(
                "O que você lembra sobre o projeto Orion?",
                [],
                on_chunk=lambda _c: None,
                on_done=lambda _t, _d, _s: done2.set(),
                origem="teste",
            )
            assert done2.wait(5.0)
    finally:
        for pool in (orq._pool_chat, orq._pool_code, orq._pool_pesquisa):
            pool.shutdown(wait=True, cancel_futures=True)
        limpar_cache_memoria_conversa()

    assert len(capturado) == 2
    assert capturado[0]["contexto"] == ""
    assert "Orion" in capturado[1]["contexto"]
    assert historico_recente("outro-usuario", limite=8) == []


def test_banco_de_teste_isolado_nao_usa_caminho_real():
    caminho = Path(os.environ["ALFRED_MEMORIA_DB"])
    assert "memoria_unificada" in caminho.name
    assert str(ROOT / "dados" / "memoria_unificada.db") != str(caminho)
