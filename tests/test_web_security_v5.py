import sys
import types

# O teste de política não precisa do motor de busca real.
sys.modules.setdefault("ddgs", types.SimpleNamespace(DDGS=object))

import caminhos_alfred  # noqa: F401
from internet_alfred import validar_url_web


def test_bloqueia_localhost():
    ok, _, _ = validar_url_web("http://127.0.0.1:8000/api/ping")
    assert not ok


def test_bloqueia_credenciais_na_url():
    ok, _, _ = validar_url_web("https://user:pass@example.com/")
    assert not ok
