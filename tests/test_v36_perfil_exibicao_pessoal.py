from __future__ import annotations

import sys
import threading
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


def _criar_usuario_com_sessao(tmp_path, monkeypatch, *, nome="Ana Teste", bio="Gosta de xadrez e estuda astronomia em Recife."):
    users, pers = _isolar_usuarios(tmp_path, monkeypatch)
    usuario = users.criar_usuario("ana_perfil", "senha-ficticia-123", nome, bio=bio)
    import sessao_desktop_alfred as sessao

    sessao.autenticar_e_entrar("ana_perfil", "senha-ficticia-123")
    return users, pers, usuario, bio


def test_nome_exibicao_saudacao_e_diretriz_usam_perfil_ativo(tmp_path, monkeypatch):
    users, pers, usuario, bio = _criar_usuario_com_sessao(tmp_path, monkeypatch)

    assert users.nome_exibicao_usuario(usuario["id"]) == "Ana Teste"
    assert pers.nome_exibicao_ativo(usar_sessao_desktop=True) == "Ana Teste"
    assert pers.saudacao_usuario(usar_sessao_desktop=True) == "Olá, Ana Teste"
    with pers.contexto_usuario(usuario["id"]):
        assert pers.nome_exibicao_ativo() == "Ana Teste"
        assert pers.saudacao_usuario() == "Olá, Ana Teste"

    diretriz = users.diretriz_perfil_usuario(usuario["id"])
    assert "Ana Teste" in diretriz
    assert bio in diretriz
    assert "pergunta pessoal" in diretriz.lower()
    assert "não invente" in diretriz.lower()

    import sessao_desktop_alfred as sessao
    sessao.sair_conta_atual()
    assert pers.saudacao_usuario(usar_sessao_desktop=True) == "Olá"


def test_detecta_pergunta_pessoal_sem_confundir_com_pergunta_ao_alfred(tmp_path, monkeypatch):
    _users, pers = _isolar_usuarios(tmp_path, monkeypatch)

    for pergunta in (
        "Quem sou eu?",
        "O que você sabe sobre mim?",
        "Qual é o meu nome?",
        "Me fale sobre mim",
        "Quantos anos eu tenho?",
        "O que tem no meu perfil?",
    ):
        assert pers.eh_pergunta_pessoal(pergunta) is True, pergunta

    assert pers.eh_pergunta_pessoal("Quem é você?") is False
    assert pers.eh_pergunta_pessoal("Qual a capital da França?") is False


def test_fast_path_responde_pergunta_pessoal_local_sem_ollama(tmp_path, monkeypatch):
    _users, pers, usuario, bio = _criar_usuario_com_sessao(tmp_path, monkeypatch)
    import latencia_alfred as lat
    import observabilidade_alfred as obs

    metricas = []
    monkeypatch.setattr(obs, "registrar_metrica", lambda *a, **k: metricas.append((a, k)))
    monkeypatch.setattr(lat, "ollama", SimpleNamespace())
    monkeypatch.setattr(lat, "_resolver_modelo_rapido", lambda: "modelo-teste")
    chamadas = []

    def fake_chat(_timeout, **kwargs):
        chamadas.append(kwargs)
        return SimpleNamespace(message=SimpleNamespace(content="Resposta teste"))

    monkeypatch.setattr(lat, "_chat_ollama_rapido", fake_chat)

    with pers.contexto_usuario(usuario["id"]):
        resultado = lat.responder_rapido("Quem sou eu?")
        resultado_nome = lat.responder_rapido("Qual é o meu nome?")
        resultado_comum = lat.responder_rapido("Qual a capital da França?")

    assert resultado and "Ana Teste" in resultado[0]
    assert "xadrez" in resultado[0]
    assert bio not in resultado[0]
    assert resultado[1] < 0.5
    assert resultado_nome and resultado_nome[0] == "Seu nome é Ana Teste."
    assert len(chamadas) == 1
    assert resultado_comum and resultado_comum[0] == "Resposta teste"

    system_comum = chamadas[0]["messages"][0]["content"]
    assert "Ana Teste" in system_comum
    assert bio not in system_comum
    assert "PERGUNTA PESSOAL DETECTADA" not in system_comum
    assert any(k.get("modelo") == "perfil_local" for _, k in metricas)


def test_orquestrador_injeta_personalidade_e_propaga_contexto_para_thread(tmp_path, monkeypatch):
    _users, pers, usuario, bio = _criar_usuario_com_sessao(tmp_path, monkeypatch)
    import latencia_alfred as lat
    import multitarefa_alfred_2 as mt
    import tela_alfred as ta

    class RuntimeFake:
        started = True

        def start(self):
            return None

        def publish(self, nome, **payload):
            return payload

    capturado = {}

    def stream_fake(**kwargs):
        capturado.update(kwargs)
        return [{"message": {"content": "ok"}}]

    monkeypatch.setattr(mt, "montar_prompt_sistema", lambda modo_rapido=True: {"role": "system", "content": "BASE"})
    monkeypatch.setattr(mt, "precisa_ferramentas", lambda texto: False)
    monkeypatch.setattr(mt, "resolver_capacidade", lambda texto: None)
    monkeypatch.setattr(ta, "precisa_contexto_tela", lambda texto, origem="gui": False)
    monkeypatch.setattr(lat, "responder_rapido", lambda *a, **k: None)
    monkeypatch.setattr(mt.ollama, "chat", stream_fake)

    texto_longo = (
        "Explique com calma como funciona o ciclo da água na natureza e por que ele é "
        "importante para o planeta e para a vida das pessoas."
    )
    orq = mt.OrquestradorMultitarefaAlfred(runtime=RuntimeFake())
    done = threading.Event()
    try:
        with pers.contexto_usuario(usuario["id"]):
            orq.submeter_chat(
                texto_longo,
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
    assert "BASE" in system
    assert "Ana Teste" in system
    assert bio in system
    assert "pergunta pessoal" in system.lower()


def test_rotulo_do_chat_usa_nome_de_exibicao_sem_criador(monkeypatch):
    import alfred
    import personalidade

    monkeypatch.setattr(alfred, "_INSTANCIA_APP", None)
    monkeypatch.setattr(personalidade, "_USUARIO_ATIVO_PADRAO", None)
    assert alfred._nome_exibicao_chat({"display_name": "Ana Teste"}) == "Ana Teste"
    assert alfred._nome_exibicao_chat({"display_name": "  Ana   Teste  "}) == "Ana Teste"
    assert alfred._nome_exibicao_chat({"id": ""}) == "Usuário"

    fonte = (ROOT / "alfred.py").read_text(encoding="utf-8")
    assert "CRIADOR >" not in fonte
    assert "_nome_exibicao_chat(self.usuario_atual)" in fonte


def test_daemon_usa_perfil_da_sessao_no_chat_e_sem_saudacao_fixa(monkeypatch):
    import alfred
    import app.alfred_daemon as mod
    import personalidade
    import latencia_alfred as lat

    monkeypatch.setattr(personalidade, "_USUARIO_ATIVO_PADRAO", None)
    monkeypatch.setattr(mod, "_usuario_sessao_ativa_id", lambda: "uid-teste")
    monkeypatch.setattr(mod, "montar_prompt_sistema", lambda modo_rapido=True: {"role": "system", "content": "BASE"})
    monkeypatch.setattr(mod, "obter_prompt_personalidade", lambda uid=None: f"PERSONALIDADE {uid}")
    capturado = {}

    def fake_chat(**kwargs):
        capturado.update(kwargs)
        return SimpleNamespace(message=SimpleNamespace(content="ok"))

    monkeypatch.setattr(lat, "_resolver_modelo_rapido", lambda: "modelo-teste")
    monkeypatch.setattr(mod, "chat_ollama_seguro", fake_chat)

    daemon = mod.AlfredDaemon.__new__(mod.AlfredDaemon)
    assert daemon._fast_chat("Quem sou eu?") == "ok"
    system = capturado["messages"][0]["content"]
    assert "BASE" in system and "PERSONALIDADE uid-teste" in system

    visto = {}

    def responder_fake(texto, timeout_segundos=45.0):
        visto["uid"] = personalidade.usuario_ativo()
        return "ok"

    monkeypatch.setattr(alfred, "responder_alfred", responder_fake)
    assert daemon._complex_chat("faça algo") == "ok"
    assert visto["uid"] == "uid-teste"

    fonte_daemon = (ROOT / "app" / "alfred_daemon.py").read_text(encoding="utf-8")
    fonte_voice = (ROOT / "app" / "alfred_voice_ui.py").read_text(encoding="utf-8")
    assert "Olá, criador" not in fonte_daemon
    assert "Olá, criador" not in fonte_voice
    assert "saudacao_usuario(usar_sessao_desktop=True)" in fonte_daemon
    assert "usuario_da_sessao_atual" in fonte_voice
    assert "definir_usuario_ativo(uid_ativo)" in fonte_voice
