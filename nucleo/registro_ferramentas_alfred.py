"""Registro único das ferramentas do ALFRED v13.0 (legado + módulos v6..v9)."""
from __future__ import annotations

from typing import Any

_MODULOS_FERRAMENTAS = (
    ("ferramentas_alfred", "MAPA_FERRAMENTAS", "legacy"),
    ("v6_tools", "MAPA_FERRAMENTAS_V6", "v6"),
    ("v7_tools", "MAPA_FERRAMENTAS_V7", "v7"),
    ("v8_tools", "MAPA_FERRAMENTAS_V8", "v8"),
    ("v9_tools", "MAPA_FERRAMENTAS_V9", "v9"),
)


def registrar_ferramentas_padrao(registry: Any, incluir_v9: bool = True) -> int:
    """Registra todos os mapas de ferramentas disponíveis no registry informado."""
    total = 0
    for nome_modulo, nome_mapa, source in _MODULOS_FERRAMENTAS:
        if nome_modulo == "v9_tools" and not incluir_v9:
            continue
        try:
            modulo = __import__(nome_modulo)
            mapa = getattr(modulo, nome_mapa, None)
            if isinstance(mapa, dict) and mapa:
                registry.register_map(mapa, source=source)
                total += len(mapa)
        except Exception:
            continue
    return total


def mapa_completo_ferramentas() -> dict[str, Any]:
    """Retorna a união de todos os mapas de ferramentas (nome -> handler)."""
    uniao: dict[str, Any] = {}
    for nome_modulo, nome_mapa, _source in _MODULOS_FERRAMENTAS:
        try:
            modulo = __import__(nome_modulo)
            mapa = getattr(modulo, nome_mapa, None)
            if isinstance(mapa, dict):
                uniao.update(mapa)
        except Exception:
            continue
    return uniao
