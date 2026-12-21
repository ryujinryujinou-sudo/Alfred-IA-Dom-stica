from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "nucleo", ROOT / "servicos"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from roteador_capacidades import resolver_capacidade


def test_routes_local_time_phrasings():
    for text in (
        "Alfred, que horas são?",
        "Que horas são agora?",
        "Qual é o horário atual?",
        "Me diga a hora.",
    ):
        result = resolver_capacidade(text)
        assert result is not None
        assert result["capacidade"] == "horario_atual"


def test_does_not_confuse_deadline_with_current_time():
    assert resolver_capacidade("Quanto tempo falta em duas horas?") is None
    assert resolver_capacidade("Pesquise segurança até 18:30") is not None


def test_routes_web_research_and_preserves_subject():
    result = resolver_capacidade(
        "Olá, Alfred, pesquise na internet as principais novidades sobre inteligência artificial."
    )
    assert result is not None
    assert result["capacidade"] == "pesquisa_web"
    assert result["tipo"] == "noticias"
    assert "inteligência artificial" in result["consulta"].casefold()


def test_routes_latest_ai_without_literal_search_verb():
    result = resolver_capacidade("Quais são as principais novidades sobre IA hoje?")
    assert result is not None
    assert result["capacidade"] == "pesquisa_web"
    assert result["tipo"] == "noticias"


def test_ordinary_chat_is_not_forced_to_web():
    assert resolver_capacidade("Olá, Alfred, como você está?") is None


def test_execute_time_uses_local_clock(monkeypatch):
    import types
    import roteador_capacidades as router

    fake_time = types.ModuleType("tempo_alfred")
    fake_time.obter_data_hora_local = lambda: {
        "data": "20/12/2026",
        "hora": "15:30:00",
        "dia_semana": "domingo",
        "completo": "20/12/2026 15:30:00 (domingo)",
    }
    monkeypatch.setitem(sys.modules, "tempo_alfred", fake_time)
    result = router.executar_capacidade("Que horas são?")
    assert result["ok"] is True
    assert "15:30:00" in result["resposta"]


def test_execute_news_routes_to_news_tool(monkeypatch):
    import types
    import roteador_capacidades as router

    calls = []
    fake_tools = types.ModuleType("ferramentas_alfred")
    fake_tools.pesquisar_noticias_web = lambda tema, max_resultados=6: calls.append((tema, max_resultados)) or "noticias coletadas"
    fake_tools.pesquisar_e_aprofundar = lambda tema, max_resultados=5: (_ for _ in ()).throw(AssertionError("rota geral não deveria ser chamada"))
    monkeypatch.setitem(sys.modules, "ferramentas_alfred", fake_tools)
    monkeypatch.setattr(router, "_resumir_resultados", lambda consulta, bruto: f"Resumo de {consulta}: {bruto}")

    result = router.executar_capacidade(
        "Pesquise as novidades sobre inteligência artificial",
    )
    assert result["ok"] is True
    assert calls and "inteligência artificial" in calls[0][0].casefold()
    assert "noticias coletadas" in result["resposta"]


def test_existing_tool_registry_exposes_local_time_tool():
    import caminhos_alfred  # noqa: F401
    from ferramentas_alfred import MAPA_FERRAMENTAS
    from tool_registry import ToolRegistry

    registry = ToolRegistry(MAPA_FERRAMENTAS)
    names = {item["function"]["name"] for item in registry.ollama_tools()}
    assert "obter_horario_atual" in names


def test_does_not_answer_remote_timezone_with_local_clock():
    assert resolver_capacidade("Que horas são em Tóquio?") is None
