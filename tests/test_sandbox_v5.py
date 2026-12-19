import caminhos_alfred  # noqa: F401

from sandbox_alfred import capacidades_sandbox, executar_isolado


def test_sandbox_python_execution():
    result = executar_isolado([__import__("sys").executable, "-c", "print(123)"], timeout=5)
    assert result.returncode == 0
    assert "123" in result.stdout
    assert result.backend


def test_sandbox_capabilities_are_explicit():
    caps = capacidades_sandbox()
    assert "resource_limits" in caps
    assert "network_isolation" in caps
