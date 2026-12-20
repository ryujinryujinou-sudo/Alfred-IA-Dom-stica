from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVICE = ROOT / "servicos" / "pesquisa_web_alfred.py"

spec = importlib.util.spec_from_file_location("pesquisa_web_alfred_v9", SERVICE)
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
assert spec.loader is not None
spec.loader.exec_module(mod)


def test_resolve_previous_numbered_topics():
    historico = [
        {
            "role": "assistant",
            "content": (
                "1. Inteligência Artificial e Machine Learning\n"
                "2. Computação Quântica\n"
                "3. Blockchain e Criptomoedas\n"
                "4. Robótica\n"
            ),
        }
    ]
    pedido = "Estude sobre esses assuntos com pesquisa na internet para aprimorar seus conhecimentos."
    topicos = mod.resolver_topicos_pesquisa(pedido, historico)
    assert topicos == [
        "Inteligência Artificial e Machine Learning",
        "Computação Quântica",
        "Blockchain e Criptomoedas",
        "Robótica",
    ]


def test_emit_status():
    eventos = []
    mod.emitir_status(eventos.append, "pesquisando", "Consultando fontes")
    assert eventos == ["__ALFRED_STATUS__::pesquisando::Consultando fontes"]


def test_limits_topics():
    texto = "\n".join(f"{i}. Tópico {i}" for i in range(1, 30))
    topicos = mod.resolver_topicos_pesquisa(texto, [])
    assert len(topicos) == mod._MAX_TOPICOS


def test_empty_query_is_safe():
    if mod._IMPORT_ERROR is None:
        assert "consulta de pesquisa vazia" in mod.pesquisar_web_inteligente("")
    else:
        assert "camada web indisponível" in mod.pesquisar_web_inteligente("")
