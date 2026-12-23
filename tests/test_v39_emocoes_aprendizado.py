from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for pasta in (ROOT, ROOT / "nucleo", ROOT / "servicos", ROOT / "interface"):
    if str(pasta) not in sys.path:
        sys.path.insert(0, str(pasta))


def test_detectar_emocao_usuario_por_sinais_e_feedback():
    from emocional_alfred import detectar_emocao_usuario

    triste = detectar_emocao_usuario("Estou muito triste hoje.")
    assert triste["emocao"] == "tristeza"
    assert triste["intensidade"] > 0.5

    raiva = detectar_emocao_usuario("Que raiva! Você não presta, isso é inaceitável!")
    assert raiva["emocao"] == "raiva"
    assert raiva["feedback"] == "negativo"
    assert raiva["dirigido_alfred"] is True

    curiosa = detectar_emocao_usuario("Como funciona a fusão nuclear?")
    assert curiosa["emocao"] == "curiosidade"
    assert curiosa["pergunta"] is True

    medo = detectar_emocao_usuario("Estou com medo de errar esse projeto.")
    assert medo["emocao"] == "medo"

    afeto = detectar_emocao_usuario("Obrigado, você é demais!")
    assert afeto["emocao"] in {"afeto", "alegria", "entusiasmo"}
    assert afeto["feedback"] == "positivo"
    assert afeto["dirigido_alfred"] is True

    neutro = detectar_emocao_usuario("A reunião começa às quinze horas.")
    assert neutro["emocao"] == ""
    assert neutro["feedback"] == ""


def test_estado_emocional_persiste_reage_decai_e_nao_guarda_texto_bruto(tmp_path):
    from personalidade import GerenciadorPersonalidade

    caminho = tmp_path / "personalidade.json"
    gerenciador = GerenciadorPersonalidade(str(caminho), identidade={"display_name": "Pessoa Teste"})
    assert gerenciador.obter_estado_emocional()["emocao_dominante"] == "calma"

    mensagem = "Estou muito triste por causa de xyzsegredo_privado."
    estado = gerenciador.processar_mensagem_usuario(mensagem)
    assert estado["emocao_dominante"] == "tristeza"
    assert estado["postura"] == "acolhedor"
    assert estado["intensidades"]["tristeza"] > estado["intensidades"]["calma"]
    assert estado["intensidades"]["cuidado"] > 0.2
    assert estado["ultima_emocao_usuario"] == "tristeza"
    assert len(estado["historico"]) == 1

    salvo = caminho.read_text(encoding="utf-8")
    assert "xyzsegredo_privado" not in salvo
    assert "estado_emocional" in salvo

    recarregado = GerenciadorPersonalidade(str(caminho), identidade={"display_name": "Pessoa Teste"})
    estado_recarregado = recarregado.obter_estado_emocional()
    assert estado_recarregado["emocao_dominante"] == "tristeza"
    assert estado_recarregado["intensidades"]["tristeza"] == estado["intensidades"]["tristeza"]

    intensidade_antes = estado_recarregado["intensidades"]["tristeza"]
    for mensagem_neutra in ("Tudo certo.", "ok", "beleza", "pode seguir"):
        estado_recarregado = recarregado.processar_mensagem_usuario(mensagem_neutra)
    assert estado_recarregado["intensidades"]["tristeza"] < intensidade_antes
    assert estado_recarregado["emocao_dominante"] == "calma"


def test_estado_e_aprendizado_emocional_sao_isolados_por_usuario(tmp_path, monkeypatch):
    import personalidade as pers

    gerenciador_a = pers.GerenciadorPersonalidade(str(tmp_path / "a.json"), identidade={"display_name": "Pessoa A"})
    gerenciador_b = pers.GerenciadorPersonalidade(str(tmp_path / "b.json"), identidade={"display_name": "Pessoa B"})
    mapa = {"uid-a": gerenciador_a, "uid-b": gerenciador_b}
    monkeypatch.setattr(pers, "_gerenciador", lambda uid=None: mapa[str(uid)])

    estado_a = pers.processar_mensagem_personalidade("Estou muito triste hoje.", "uid-a")
    estado_b = pers.processar_mensagem_personalidade("Como funciona a fusão nuclear?", "uid-b")
    assert estado_a["emocao_dominante"] == "tristeza"
    assert estado_b["emocao_dominante"] == "curiosidade"
    assert gerenciador_a.obter_estado_emocional()["emocao_dominante"] == "tristeza"
    assert gerenciador_b.obter_estado_emocional()["emocao_dominante"] == "curiosidade"
    assert gerenciador_a.estado["estado_emocional"]["aprendizado"]["interacoes"] == 1
    assert gerenciador_b.estado["estado_emocional"]["aprendizado"]["interacoes"] == 1


def test_aprendizado_reforca_posturas_e_aparece_na_diretriz(tmp_path):
    from emocional_alfred import descrever_estado_emocional, resumo_emocional_curto
    from personalidade import GerenciadorPersonalidade

    gerenciador = GerenciadorPersonalidade(str(tmp_path / "personalidade.json"), identidade={"display_name": "Pessoa Teste"})
    inicial = gerenciador.obter_estado_emocional()
    assert "Aprendizado emocional" not in descrever_estado_emocional(inicial)

    gerenciador.processar_mensagem_usuario("Estou muito triste hoje.")
    assert gerenciador.estado["estado_emocional"]["aprendizado"]["postura_anterior"] == "acolhedor"

    positivo = gerenciador.processar_mensagem_usuario("Obrigado, gostei muito, ajudou muito!")
    assert positivo["ultimo_feedback"] == "positivo"
    assert positivo["aprendizado"]["reforcos"]["acolhedor"]["positivos"] == 1
    assert positivo["aprendizado"]["reforcos"]["acolhedor"]["saldo"] > 0.2
    assert positivo["aprendizado"]["postura_recomendada"] == "acolhedor"
    assert positivo["confianca"] > inicial["confianca"]

    diretriz = gerenciador.gerar_diretriz_prompt()
    assert "ESTADO EMOCIONAL EMULADO" in diretriz
    assert "Limites" in diretriz
    assert "Aprendizado emocional" in diretriz
    assert "acolhedor" in diretriz
    assert "Curva de aprendizado emocional" in diretriz
    assert "Tom emocional interno" in resumo_emocional_curto(positivo)

    confianca_antes = positivo["confianca"]
    negativo = gerenciador.processar_mensagem_usuario("Não gostei, isso ficou ruim e não ajudou nada.")
    assert negativo["ultimo_feedback"] == "negativo"
    assert negativo["emocao_dominante"] in {"raiva", "tristeza"}
    assert negativo["confianca"] < confianca_antes
    reforcos = negativo["aprendizado"]["reforcos"]
    assert any(item["negativos"] >= 1 for item in reforcos.values())
    assert any(item["saldo"] < 0 for item in reforcos.values())
    assert "Evite repetir posturas" in gerenciador.gerar_diretriz_prompt()


def test_prompt_rapido_inclui_resumo_emocional_sem_estourar_limite(monkeypatch):
    import latencia_alfred as lat
    import personalidade as pers

    monkeypatch.setattr(
        pers,
        "obter_resumo_emocional_curto",
        lambda uid=None: "Tom emocional interno: tristeza (sóbrio, empático e acolhedor); expressão sutil.",
    )
    mensagens = lat.montar_mensagens_fast("Como você está?", [], incluir_historico=False)
    system = mensagens[0]["content"]
    assert "Tom emocional interno: tristeza" in system
    assert "naturalidade humana" in system.lower()
    assert len(system) < 600


def test_contexto_entrada_externa_evita_dupla_atualizacao(tmp_path, monkeypatch):
    import personalidade as pers

    gerenciador = pers.GerenciadorPersonalidade(str(tmp_path / "p.json"), identidade={"display_name": "Pessoa Teste"})
    monkeypatch.setattr(pers, "_gerenciador", lambda uid=None: gerenciador)

    pers.processar_mensagem_personalidade("Estou muito triste hoje.", "uid-teste")
    assert gerenciador.estado["estado_emocional"]["aprendizado"]["interacoes"] == 1
    with pers.contexto_entrada_externa("uid-teste", "Estou muito triste hoje."):
        pers.processar_mensagem_personalidade("Estou muito triste hoje.", "uid-teste")
    assert gerenciador.estado["estado_emocional"]["aprendizado"]["interacoes"] == 1
    pers.processar_mensagem_personalidade("Estou muito triste hoje.", "uid-teste")
    assert gerenciador.estado["estado_emocional"]["aprendizado"]["interacoes"] == 2


def test_voz_sprites_usam_emocao_interna_sem_quebrar_classificacao():
    from voz_sprites_alfred import classificar_emocao, sprite_para_emocao_interna

    assert sprite_para_emocao_interna("raiva") == "furious"
    assert sprite_para_emocao_interna("tristeza") == "neutral"
    assert sprite_para_emocao_interna("curiosidade") == "pondering"
    assert sprite_para_emocao_interna("afeto") == "welcome"
    assert sprite_para_emocao_interna("desconhecida") == "neutral"

    assert classificar_emocao("Ok.", energia=0.5, taxa=2.5) == "neutral"
    assert classificar_emocao(
        "Ok.",
        energia=0.5,
        taxa=2.5,
        emocao_interna="raiva",
        intensidade_interna=0.9,
    ) == "furious"
    assert classificar_emocao(
        "Qual é a capital do Brasil?",
        energia=0.6,
        taxa=2.6,
        emocao_interna="curiosidade",
        intensidade_interna=0.8,
    ) == "pondering"
    assert classificar_emocao(
        "Bem-vindo ao NETRUNNER OS, fique à vontade.",
        energia=0.6,
        taxa=2.6,
        emocao_interna="raiva",
        intensidade_interna=0.9,
    ) == "welcome"


def test_falar_resposta_voz_aplica_emocao_interna(monkeypatch):
    import alfred
    import personalidade as pers

    monkeypatch.setattr(
        pers,
        "obter_estado_emocional_personalidade",
        lambda uid=None: {"emocao_dominante": "raiva", "intensidade": 0.9},
    )

    class FakeEngine:
        def dividir_texto_tts(self, texto):
            return ["Ok."]

        def sintetizar(self, frase):
            return b"audio-fake"

        def analisar_envelope_wav(self, audio):
            return 1.5, [0.6]

        def reproduzir_audio(self, audio, bloquear=True, ao_progredir=None, cancelar=None):
            if ao_progredir:
                ao_progredir(0.6, 1.0)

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
        def _registrar_metrica_voz(self, *args, **kwargs):
            pass

    overlay = FakeOverlay()
    alfred.AlfredApp._falar_resposta_voz(FakeApp(), FakeEngine(), overlay, "Ok.", threading.Event())
    emocoes = [
        item[1].get("emocao")
        for item in overlay.eventos
        if item[0] == "atualizar" and item[1].get("emocao")
    ]
    assert emocoes == ["furious"]
