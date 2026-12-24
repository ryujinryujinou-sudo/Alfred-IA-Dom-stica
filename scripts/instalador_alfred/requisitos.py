"""Verificação dos requisitos mínimos e das ferramentas externas do ALFRED."""
from __future__ import annotations

import os
import platform
import shutil
import sys
from pathlib import Path
from typing import Any

RAM_MINIMA_GB = 16.0
DISCO_MINIMO_GB = 10.0
PYTHON_MINIMO = (3, 10)


def memoria_total_gb() -> float:
    try:
        import psutil
        return round(psutil.virtual_memory().total / (1024 ** 3), 1)
    except Exception:
        pass
    try:
        if hasattr(os, "sysconf"):
            pagina = os.sysconf("SC_PAGE_SIZE")
            total = os.sysconf("SC_PHYS_PAGES")
            return round((pagina * total) / (1024 ** 3), 1)
    except Exception:
        pass
    return 0.0


def disco_livre_gb(base: Path) -> float:
    try:
        return round(shutil.disk_usage(str(base)).free / (1024 ** 3), 1)
    except Exception:
        return 0.0


def _check(nome: str, ok: bool, detalhe: str, critico: bool = False, valor: str = "") -> dict[str, Any]:
    return {"nome": nome, "ok": bool(ok), "detalhe": detalhe, "critico": critico, "valor": valor}


def verificar_requisitos(root: Path) -> dict[str, Any]:
    root = Path(root).expanduser().resolve()
    sistema = platform.system() or "Desconhecido"
    versao = platform.release()
    ram = memoria_total_gb()
    disco = disco_livre_gb(root if root.exists() else root.parent)
    py_ok = sys.version_info >= PYTHON_MINIMO
    checks = [
        _check("sistema", True, f"{sistema} {versao}", valor=sistema),
        _check("python", py_ok, f"Python {platform.python_version()} (mínimo 3.10; recomendado 3.12)", critico=True, valor=platform.python_version()),
        _check("memoria_ram", ram >= RAM_MINIMA_GB, f"{ram or '?'} GB detectados (mínimo {RAM_MINIMA_GB:.0f} GB)", critico=True, valor=f"{ram} GB"),
        _check("disco_livre", disco >= DISCO_MINIMO_GB, f"{disco or '?'} GB livres (mínimo {DISCO_MINIMO_GB:.0f} GB)", critico=True, valor=f"{disco} GB"),
        _check("ollama", shutil.which("ollama") is not None, "Ollama é necessário para as respostas locais (qwen2.5-coder:7b; moondream opcional para visão).", valor="ollama"),
        _check("ffmpeg", shutil.which("ffmpeg") is not None, "Opcional: fallback para extração de quadros de vídeo (OpenCV/PyAV também são suportados).", valor="ffmpeg"),
        _check("tesseract", shutil.which("tesseract") is not None, "Opcional: OCR local de tela e imagens.", valor="tesseract"),
    ]
    if sistema == "Linux":
        checks.append(_check("systemd", shutil.which("systemctl") is not None, "Usado para o agente residente e autostart no Linux.", valor="systemctl"))
    bloqueios = [c["detalhe"] for c in checks if c["critico"] and not c["ok"]]
    avisos = [c["detalhe"] for c in checks if not c["critico"] and not c["ok"]]
    return {"plataforma": sistema, "checks": checks, "ok": not bloqueios, "bloqueios": bloqueios, "avisos": avisos}


def formatar_requisitos(resultado: dict[str, Any]) -> str:
    linhas = ["// VERIFICAÇÃO DE REQUISITOS DO ALFRED", ""]
    for c in resultado.get("checks", []):
        marca = "OK" if c["ok"] else ("BLOQUEIO" if c["critico"] else "AVISO")
        linhas.append(f"[{marca}] {c['nome']}: {c['detalhe']}")
    if resultado.get("avisos"):
        linhas.append("")
        linhas.append("Avisos não bloqueiam a instalação. Instale as ferramentas opcionais depois se desejar.")
    return "\n".join(linhas)
