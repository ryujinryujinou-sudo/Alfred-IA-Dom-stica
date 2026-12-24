import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
NUCLEO = ROOT / "nucleo"
SERVICOS = ROOT / "servicos"
for p in (ROOT, NUCLEO, SERVICOS):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))


@pytest.fixture(autouse=True)
def _isolar_memoria_unificada(tmp_path_factory, monkeypatch):
    base = tmp_path_factory.mktemp("memoria_unificada")
    caminho = base / "memoria_unificada.db"
    monkeypatch.setenv("ALFRED_MEMORIA_DB", str(caminho))
    monkeypatch.setenv("ALFRED_CONFIG_FILE", str(base / "configuracoes_alfred.json"))
    monkeypatch.setenv("ALFRED_ROTINA_FILE", str(base / "rotina_alfred.json"))
    monkeypatch.setenv("ALFRED_CALENDARIO_FILE", str(base / "calendario_alfred.json"))
    monkeypatch.setenv("ALFRED_AGENDA_FILE", str(base / "agenda_alfred.json"))
    try:
        import configuracoes_alfred
        configuracoes_alfred.limpar_cache_configuracoes()
    except Exception:
        pass
    yield caminho
    try:
        from memoria_conversa_alfred import limpar_cache_memoria_conversa
        limpar_cache_memoria_conversa()
    except Exception:
        pass
    try:
        import configuracoes_alfred
        configuracoes_alfred.limpar_cache_configuracoes()
    except Exception:
        pass
