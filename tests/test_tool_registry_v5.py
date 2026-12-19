import caminhos_alfred  # noqa: F401

from ferramentas_alfred import MAPA_FERRAMENTAS
from seguranca_alfred import ToolPermissionError
from tool_registry import ToolRegistry


def test_registry_produces_ollama_function_schemas():
    registry = ToolRegistry(MAPA_FERRAMENTAS)
    tools = registry.ollama_tools()
    assert tools
    assert all(item["type"] == "function" for item in tools)
    names = {item["function"]["name"] for item in tools}
    assert "pesquisar_e_aprofundar" in names
    assert "executar_codigo_universal" in names
    schema = next(item for item in tools if item["function"]["name"] == "pesquisar_e_aprofundar")
    assert schema["function"]["parameters"]["type"] == "object"


def test_registry_still_applies_governance():
    registry = ToolRegistry(MAPA_FERRAMENTAS)
    try:
        registry.call("executar_codigo_universal", {"codigo": "print(1)"}, autonomia=3)
    except ToolPermissionError:
        pass
    else:
        raise AssertionError("ferramenta crítica deveria continuar bloqueada")
