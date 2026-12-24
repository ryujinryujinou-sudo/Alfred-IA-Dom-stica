"""Compatibilidade: reexporta a tela de Configurações desacoplada.

A implementação vive em ``interface/tela_configuracoes_alfred.py`` para não
colidir com ``nucleo/configuracoes_alfred.py`` (persistência de configurações).
"""
from __future__ import annotations

try:
    from tela_configuracoes_alfred import TelaConfiguracoesUI
except Exception:
    from interface.tela_configuracoes_alfred import TelaConfiguracoesUI

__all__ = ["TelaConfiguracoesUI"]
