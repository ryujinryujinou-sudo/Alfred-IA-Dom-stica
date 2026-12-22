"""Alias de compatibilidade para a implementação canônica em nucleo/.

A implementação única fica em ``nucleo/observabilidade_alfred.py``. Este arquivo
existe apenas para que imports planos históricos continuem funcionando quando
``servicos`` aparece antes de ``nucleo`` no sys.path, sem duplicar código nem
criar dois objetos de módulo distintos.
"""
from __future__ import annotations

import sys

from nucleo import observabilidade_alfred as _canonico

sys.modules[__name__] = _canonico
