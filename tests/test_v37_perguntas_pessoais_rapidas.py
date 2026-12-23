from __future__ import annotations

import re
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
for pasta in (ROOT, ROOT / "nucleo", ROOT / "servicos", ROOT / "servidor"):
    if str(pasta) not in sys.path:
        sys.path.insert(0, str(pasta))


def _isolar_usuarios(tmp_path, monkeypatch):
    import personalidade
    import usuarios_alfred as users

    pasta = tmp_path / "usuarios"
    pasta.mkdir()
    monkeypatch.setattr(users, "PASTA_USUARIOS", pasta)
    monkeypatch.setattr(users, "ARQUIVO_USUARIOS", pasta / "usuarios.json")
    monkeypatch.setattr(personalidade, "_USUARIO_ATIVO_PADRAO", None)
    personalidade.limpar_cache_personalidade()
    return users, personalidade


def _criar_usuario(tmp_path, monkeypatch, username="perfil_teste", nome="Pessoa Teste", bio=""):
    users, pers = _isolar_usuarios(tmp_path, monkeypatch)
    usuario = users.criar_usuario(username, "senha-ficticia-123", nome, bio=bio)
    return users, pers, usuario


def test_respostas_locais_sao_imediatas_naturais_e_nao_copiam_a_bio(tmp_path, monkeypatch):
    bio_bruta = (
        "Gosta de xadrez e estuda astronomia em Recife. :) "
        "Site: https://exemplo.invalido/perfil"
    )
    _users, pers, usuario = _criar_usuario(
        tmp_path, monkeypatch, "ana_rapida", "Ana Teste", bio_bruta
    )

    t0 = time.perf_counter()
    resumo = pers.resposta_pessoal_local("Quem sou eu?", usuario["id"])
    duracao = time.perf_counter() - t0
    nome = pers.resposta_pessoal_local("Qual é o meu nome?", usuario["id"])

    assert duracao < 0.5
    assert resumo and nome == "Seu nome é Ana Teste."
    assert "Ana Teste" in resumo
    assert "xadrez" in resumo
    assert "astronomia" in resumo
    assert "http" not in resumo
    assert ":)" not in resumo
    assert resumo != bio_bruta
    assert biografia_copiada_ausente(resumo, bio_bruta)
    assert len(resumo) <= 360
    assert not re.search(r"[😀-🙏🚀-🛿]", resumo)


def biografia_copiada_ausente(resposta: str, bio: str) -> bool:
    limpa = re.sub(r"\s+", " ", bio).strip()
    return limpa not in resposta


def test_intencoes_especificas_usam_perfil_sem_copiar_a_bio(tmp_path, monkeypatch):
    bio = (
        "Nasci em 05/03/2004. Sou estudante de biologia e adoro fotografia e leitura. "
        "Uso pronomes ela/dela. Moro em São Paulo."
    )
    _users, pers, usuario = _criar_usuario(
        tmp_path, monkeypatch, "carla_rapida", "Carla Souza", bio=bio
    )

    nascimento = pers.resposta_pessoal_local("Quando eu nasci?", usuario["id"])
    idade = pers.resposta_pessoal_local("Quantos anos eu tenho?", usuario["id"])
    pronomes = pers.resposta_pessoal_local("Quais são meus pronomes?", usuario["id"])
    local = pers.resposta_pessoal_local("Onde eu moro?", usuario["id"])
    trabalho = pers.resposta_pessoal_local("Qual é a minha profissão?", usuario["id"])
    interesses = pers.resposta_pessoal_local("Do que eu gosto?", usuario["id"])

    assert nascimento == "Você nasceu em 05/03/2004."
    assert re.fullmatch(r"Você tem \d{2} anos\.", idade)
    assert "ela/dela" in pronomes
    assert "São Paulo" in local
    assert "estudante de biologia" in trabalho
    assert "fotografia" in interesses
    for resposta in (nascimento, idade, pronomes, local, trabalho, interesses):
        assert resposta != bio
        assert bio not in resposta


def test_perfil_sem_dado_nao_inventa_resposta(tmp_path, monkeypatch):
    _users, pers, usuario = _criar_usuario(
        tmp_path, monkeypatch, "sem_dados", "Sem Dados", bio="Gosta de música."
    )

    assert "não registra sua data de nascimento" in pers.resposta_pessoal_local(
        "Quando eu nasci?", usuario["id"]
    )
    assert "não registra sua idade" in pers.resposta_pessoal_local(
        "Quantos anos eu tenho?", usuario["id"]
    )
    assert "não registra seus pronomes" in pers.resposta_pessoal_local(
        "Quais são meus pronomes?", usuario["id"]
    )
    assert "não diz onde você mora" in pers.resposta_pessoal_local(
        "Onde eu moro?", usuario["id"]
    )
    assert "não registra sua profissão" in pers.resposta_pessoal_local(
        "Qual é a minha profissão?", usuario["id"]
    )

    resumo = pers.resposta_pessoal_local("Quem sou eu?", usuario["id"])
    assert "Sem Dados" in resumo
    assert "música" in resumo


def test_fast_path_local_nao_chama_ollama_e_registra_metrica(tmp_path, monkeypatch):
    _users, pers, usuario = _criar_usuario(
        tmp_path,
        monkeypatch,
        "bruno_rapido",
        "Bruno Lima",
        bio="Sou desenvolvedor de software, tenho 28 anos e gosto de música.",
    )
    import latencia_alfred as lat
    import observabilidade_alfred as obs

    metricas = []
    chamadas = []
    monkeypatch.setattr(obs, "registrar_metrica", lambda *a, **k: metricas.append((a, k)))

    def fake_chat(*args, **kwargs):
        chamadas.append((args, kwargs))
        raise AssertionError("Ollama não deveria ser chamado em pergunta pessoal")

    monkeypatch.setattr(lat, "_chat_ollama_rapido", fake_chat)

    with pers.contexto_usuario(usuario["id"]):
        resultado = lat.responder_rapido("Quem sou eu?")

    assert resultado is not None
    texto, duracao = resultado
    assert "Bruno Lima" in texto
    assert "desenvolvedor de software" in texto
    assert duracao < 0.5
    assert not chamadas
    assert any(k.get("modelo") == "perfil_local" for _, k in metricas)


def test_orquestrador_responde_pergunta_pessoal_sem_ollama(tmp_path, monkeypatch):
    _users, pers, usuario = _criar_usuario(
        tmp_path,
        monkeypatch,
        "diego_rapido",
        "Diego Alves",
        bio="Gosto de ciclismo e estudo história.",
    )
    import multitarefa_alfred_2 as mt
    import tela_alfred as ta

    class RuntimeFake:
        started = True

        def start(self):
            return None

        def publish(self, nome, **payload):
            return payload

    monkeypatch.setattr(mt, "montar_prompt_sistema", lambda modo_rapido=True: {"role": "system", "content": "BASE"})
    monkeypatch.setattr(mt, "precisa_ferramentas", lambda texto: False)
    monkeypatch.setattr(mt, "resolver_capacidade", lambda texto: None)
    monkeypatch.setattr(ta, "precisa_contexto_tela", lambda texto, origem="gui": False)

    def ollama_proibido(*args, **kwargs):
        raise AssertionError("Ollama não deveria ser chamado em pergunta pessoal")

    monkeypatch.setattr(mt.ollama, "chat", ollama_proibido)
    orq = mt.OrquestradorMultitarefaAlfred(runtime=RuntimeFake())
    done = threading.Event()
    resposta = {}
    try:
        with pers.contexto_usuario(usuario["id"]):
            orq.submeter_chat(
                "Quem sou eu?",
                [],
                on_chunk=lambda _c: None,
                on_done=lambda texto, _d, _s: (resposta.setdefault("texto", texto), done.set()),
                origem="teste",
            )
            assert done.wait(5.0)
    finally:
        for pool in (orq._pool_chat, orq._pool_code, orq._pool_pesquisa):
            pool.shutdown(wait=True, cancel_futures=True)

    assert "Diego Alves" in resposta["texto"]
    assert "ciclismo" in resposta["texto"]


def test_fallback_rapido_do_orquestrador_usa_prompt_compacto(tmp_path, monkeypatch):
    import multitarefa_alfred_2 as mt
    import latencia_alfred as lat
    import personalidade as pers
    import tela_alfred as ta

    class RuntimeFake:
        started = True

        def start(self):
            return None

        def publish(self, nome, **payload):
            return payload

    capturado = {}
    monkeypatch.setattr(mt, "montar_prompt_sistema", lambda modo_rapido=True: {"role": "system", "content": "BASE GIGANTE"})
    monkeypatch.setattr(mt, "precisa_ferramentas", lambda texto: False)
    monkeypatch.setattr(mt, "resolver_capacidade", lambda texto: None)
    monkeypatch.setattr(ta, "precisa_contexto_tela", lambda texto, origem="gui": False)
    monkeypatch.setattr(pers, "obter_prompt_personalidade", lambda uid=None: "PERSONALIDADE PESADA")
    monkeypatch.setattr(lat, "responder_rapido", lambda *a, **k: None)

    def stream_fake(**kwargs):
        capturado.update(kwargs)
        return [{"message": {"content": "ok"}}]

    monkeypatch.setattr(mt.ollama, "chat", stream_fake)
    orq = mt.OrquestradorMultitarefaAlfred(runtime=RuntimeFake())
    done = threading.Event()
    try:
        orq.submeter_chat(
            "oi",
            [],
            on_chunk=lambda _c: None,
            on_done=lambda _t, _d, _s: done.set(),
            origem="teste",
        )
        assert done.wait(5.0)
    finally:
        for pool in (orq._pool_chat, orq._pool_code, orq._pool_pesquisa):
            pool.shutdown(wait=True, cancel_futures=True)

    system = capturado["messages"][0]["content"]
    assert "BASE GIGANTE" not in system
    assert "PERSONALIDADE PESADA" not in system
    assert "ALFRED" in system
    assert len(system) < 600
    assert capturado["options"]["num_predict"] == lat.opcoes_stream_rapido()["num_predict"]


def test_daemon_usa_resposta_local_do_perfil_sem_chamar_modelo(tmp_path, monkeypatch):
    _users, _pers, usuario = _criar_usuario(
        tmp_path,
        monkeypatch,
        "elisa_rapida",
        "Elisa Ramos",
        bio="Sou estudante de arquitetura e gosto de desenho.",
    )
    import app.alfred_daemon as mod

    monkeypatch.setattr(mod, "_usuario_sessao_ativa_id", lambda: usuario["id"])
    monkeypatch.setattr(mod, "montar_prompt_sistema", lambda modo_rapido=True: (_ for _ in ()).throw(AssertionError("não deveria montar prompt")))
    monkeypatch.setattr(mod, "chat_ollama_seguro", lambda *a, **k: (_ for _ in ()).throw(AssertionError("não deveria chamar Ollama")))

    daemon = mod.AlfredDaemon.__new__(mod.AlfredDaemon)
    resposta = daemon._fast_chat("Quem sou eu?")
    assert "Elisa Ramos" in resposta
    assert "arquitetura" in resposta


def test_responder_alfred_prioriza_perfil_local_antes_dos_roteadores(tmp_path, monkeypatch):
    _users, pers, usuario = _criar_usuario(
        tmp_path,
        monkeypatch,
        "felipe_rapido",
        "Felipe Costa",
        bio="Sou músico e gosto de jazz.",
    )
    import alfred
    import roteador_desktop_alfred as rot
    import roteador_v9_alfred as v9

    monkeypatch.setattr(rot, "interpretar_comando_rapido", lambda texto: None)
    monkeypatch.setattr(v9, "processar_comando_v9", lambda texto, origem="gui": {"handled": True, "ok": True, "resposta": "ROTA_v9_NAO_DEVERIA"})
    registradas = []
    monkeypatch.setattr(alfred, "_registrar_resposta_direta", lambda texto, resposta: registradas.append((texto, resposta)))

    with pers.contexto_usuario(usuario["id"]):
        resposta = alfred.responder_alfred("Quem sou eu?", timeout_segundos=1.0)

    assert "Felipe Costa" in resposta
    assert "jazz" in resposta
    assert "ROTA_v9_NAO_DEVERIA" not in resposta
    assert registradas and registradas[0][1] == resposta
