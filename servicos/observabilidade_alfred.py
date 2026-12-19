"""Observabilidade local do NETRUNNER OS."""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

try:
    import psutil
except Exception:
    psutil = None

ARQUIVO_METRICAS = Path(__file__).resolve().parent.parent / "dados" / "observabilidade_alfred.jsonl"
_lock = threading.RLock()


def registrar_metrica(nome: str, duracao: float | None = None, sucesso: bool = True, **detalhes: Any) -> dict[str, Any]:
    item = {
        "ts": time.time(),
        "nome": nome,
        "duracao_s": round(float(duracao), 4) if duracao is not None else None,
        "sucesso": bool(sucesso),
        "detalhes": detalhes,
    }
    with _lock:
        ARQUIVO_METRICAS.parent.mkdir(parents=True, exist_ok=True)
        with ARQUIVO_METRICAS.open("a", encoding="utf-8") as f:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    return item


def medir(nome: str):
    def deco(fn):
        def wrapper(*args, **kwargs):
            t0 = time.perf_counter()
            try:
                resultado = fn(*args, **kwargs)
                registrar_metrica(nome, time.perf_counter() - t0, True)
                return resultado
            except Exception as exc:
                registrar_metrica(nome, time.perf_counter() - t0, False, erro=str(exc)[:500])
                raise
        wrapper.__name__ = getattr(fn, "__name__", "wrapper")
        wrapper.__doc__ = fn.__doc__
        return wrapper
    return deco


def snapshot_sistema() -> dict[str, Any]:
    base: dict[str, Any] = {"ts": time.time(), "pid": os.getpid()}
    if psutil is None:
        base["psutil"] = False
        return base
    try:
        base.update({
            "psutil": True,
            "cpu_percent": psutil.cpu_percent(interval=None),
            "memoria_percent": psutil.virtual_memory().percent,
            "process_rss_mb": round(psutil.Process().memory_info().rss / (1024 * 1024), 2),
        })
    except Exception as exc:
        base["erro"] = str(exc)
    return base


def status_observabilidade() -> dict[str, Any]:
    linhas = 0
    ultimo = None
    try:
        if ARQUIVO_METRICAS.exists():
            with ARQUIVO_METRICAS.open("r", encoding="utf-8", errors="replace") as f:
                for linha in f:
                    linhas += 1
                    if linha.strip():
                        ultimo = json.loads(linha)
    except Exception:
        pass
    return {"arquivo": str(ARQUIVO_METRICAS), "metricas": linhas, "ultima": ultimo, "sistema": snapshot_sistema()}


def resumo_metricas(limite: int = 500) -> dict[str, Any]:
    itens: list[dict[str, Any]] = []
    try:
        if ARQUIVO_METRICAS.exists():
            linhas = ARQUIVO_METRICAS.read_text(encoding="utf-8", errors="replace").splitlines()
            for linha in linhas[-max(1, limite):]:
                try:
                    itens.append(json.loads(linha))
                except Exception:
                    continue
    except Exception:
        itens = []
    agrupado: dict[str, list[float]] = {}
    for item in itens:
        duracao = item.get("duracao_s")
        nome = str(item.get("nome", ""))
        if isinstance(duracao, (int, float)) and nome:
            agrupado.setdefault(nome, []).append(float(duracao))
    resumo = {}
    for nome, valores in agrupado.items():
        valores.sort()
        mediana = valores[len(valores) // 2]
        resumo[nome] = {
            "count": len(valores),
            "media_s": round(sum(valores) / len(valores), 4),
            "mediana_s": round(mediana, 4),
            "max_s": round(max(valores), 4),
        }
    return {"amostras": len(itens), "por_nome": resumo}
