from __future__ import annotations

from nucleo.roteador_capacidades import classificar_capacidade


def test_horario_local():
    assert classificar_capacidade("Que horas são?") == "horario"
    assert classificar_capacidade("Me diga a hora agora") == "horario"


def test_pesquisa_web():
    assert classificar_capacidade("Pesquise na internet as principais novidades sobre inteligência artificial") == "pesquisa_noticias"
    assert classificar_capacidade("Procure na web documentação sobre Python") == "pesquisa"


def test_nao_confundir_clima_ou_fuso():
    assert classificar_capacidade("Como está o clima agora?") is None
    assert classificar_capacidade("Que horas são em Tóquio?") is None


def test_comando_comum_nao_forca_capacidade():
    assert classificar_capacidade("Abra o terminal") is None
