import caminhos_alfred  # noqa: F401
from tempo_alfred import interpretar_prazo_prompt


def test_interpreta_deadline_relativo():
    dados = interpretar_prazo_prompt("Estude arquitetura de agentes em 2 horas")
    assert dados is not None
    assert 115 <= dados["minutos"] <= 125


def test_interpreta_deadline_horario():
    dados = interpretar_prazo_prompt("Pesquise segurança até 18:30")
    assert dados is not None
    assert dados["prazo_alvo"].hour == 18
    assert dados["prazo_alvo"].minute == 30


def test_ignora_chat_sem_intencao_de_missao():
    assert interpretar_prazo_prompt("Que horas são em duas horas?") is None
