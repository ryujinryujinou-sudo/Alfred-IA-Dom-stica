"""Sinalizadores leves de estado de recursos do NETRUNNER OS."""
from __future__ import annotations

import errno
import os

import caminhos_alfred


def _flag_voz() -> str:
    return str(caminhos_alfred.PASTA_RUNTIME / "voice_active.flag")


def voice_link_ativo(caminho: str | os.PathLike[str] | None = None) -> bool:
    """True enquanto o Voice Link estiver aberto/falando neste ou em outro processo."""
    caminho = os.fspath(caminho) if caminho is not None else _flag_voz()
    if not os.path.exists(caminho):
        return False
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            conteudo = f.read().strip()
    except OSError:
        return True
    if not conteudo:
        return True
    try:
        pid = int(conteudo.split()[0])
    except ValueError:
        return True
    if pid <= 0:
        return True
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        try:
            os.remove(caminho)
        except OSError:
            pass
        return False
    except PermissionError:
        return True
    except OSError as exc:
        if exc.errno == errno.ESRCH:
            return False
        return True
