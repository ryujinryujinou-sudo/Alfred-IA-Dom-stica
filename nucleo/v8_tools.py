"""Ferramentas de latência e operação de voz do NETRUNNER OS v13.0."""
from __future__ import annotations

from typing import Any


def diagnostico_latencia() -> dict[str, Any]:
    from latencia_alfred import diagnostico_latencia as _diag
    return _diag()


def preaquecer_modelo() -> dict[str, Any]:
    from latencia_alfred import preaquecer_modelo as _warm
    return _warm()


MAPA_FERRAMENTAS_V8 = {
    "diagnostico_latencia": diagnostico_latencia,
    "preaquecer_modelo": preaquecer_modelo,
}
