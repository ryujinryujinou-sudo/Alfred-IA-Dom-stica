"""Observabilidade leve do runtime: eventos estruturados e métricas locais."""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from collections import Counter, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import caminhos_alfred as _cam
from event_bus import AlfredEvent, EventBus

try:
    import psutil
except Exception:
    psutil = None

ARQUIVO_METRICAS = Path(
    os.environ.get("ALFRED_METRICAS_FILE", str(Path(__file__).resolve().parent.parent / "dados" / "observabilidade_alfred.jsonl"))
)
_lock = threading.RLock()
_SESSAO_CTX = threading.local()


def definir_sessao_observabilidade(sessao_id: str | None) -> None:
    _SESSAO_CTX.sessao = str(sessao_id) if sessao_id else None


def sessao_observabilidade_atual() -> str | None:
    return getattr(_SESSAO_CTX, "sessao", None)


def _redigir(dados: Any) -> Any:
    try:
        from seguranca_conteudo import redigir_estrutura, redigir_segredos
        if isinstance(dados, dict):
            return redigir_estrutura(dados)
        if isinstance(dados, str):
            return redigir_segredos(dados)
    except Exception:
        pass
    return dados


class ObservabilidadeAlfred:
    def __init__(self, event_bus: EventBus, arquivo: str | None = None) -> None:
        self.event_bus = event_bus
        self.arquivo = Path(arquivo or (_cam.PASTA_LOGS / "eventos_alfred.jsonl"))
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._recentes: deque[dict[str, Any]] = deque(maxlen=200)
        self._contadores: Counter[str] = Counter()
        self._inicio = time.time()
        self._unsubscribe = event_bus.subscribe("*", self._on_event)

    @staticmethod
    def _sanitizar_payload(payload: dict[str, Any]) -> dict[str, Any]:
        proibidos = {"token", "api_token", "password", "senha", "secret", "key", "authorization", "audio_base64"}
        out: dict[str, Any] = {}
        for k, v in payload.items():
            if k.lower() in proibidos:
                out[k] = "[REDACTED]"
            elif isinstance(v, str):
                texto = v if len(v) <= 4000 else v[:4000] + "…"
                try:
                    from seguranca_conteudo import redigir_segredos
                    texto = redigir_segredos(texto)
                except Exception:
                    pass
                out[k] = texto
            elif isinstance(v, (int, float, bool)) or v is None:
                out[k] = v
            else:
                texto = str(v)[:1000]
                try:
                    from seguranca_conteudo import redigir_segredos
                    texto = redigir_segredos(texto)
                except Exception:
                    pass
                out[k] = texto
        return out

    def _on_event(self, event: AlfredEvent) -> None:
        nome_evento = str(getattr(event, "name", None) or event.get("evento", "event"))
        registro = {
            "event_id": str(getattr(event, "event_id", None) or event.get("id", "")),
            "event": nome_evento,
            "source": str(getattr(event, "source", None) or event.get("origem", "system")),
            "created_at": getattr(event, "created_at", None) or event.get("ts"),
            "payload": self._sanitizar_payload(dict(event.payload or {})),
        }
        with self._lock:
            self._contadores[nome_evento] += 1
            self._recentes.append(registro)
            try:
                if self.arquivo.exists() and self.arquivo.stat().st_size > 5_000_000:
                    antigo = self.arquivo.with_suffix(".jsonl.1")
                    try:
                        antigo.unlink(missing_ok=True)
                    except Exception:
                        pass
                    self.arquivo.replace(antigo)
                with self.arquivo.open("a", encoding="utf-8") as fp:
                    fp.write(json.dumps(registro, ensure_ascii=False) + "\n")
            except Exception:
                pass

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "uptime_segundos": round(max(0.0, time.time() - self._inicio), 2),
                "eventos": dict(self._contadores),
                "recentes": list(self._recentes)[-40:],
                "arquivo": str(self.arquivo),
            }

    def close(self) -> None:
        try:
            if callable(self._unsubscribe):
                self._unsubscribe()
        except Exception:
            pass


def registrar_metrica(nome: str, duracao: float | None = None, sucesso: bool = True, **detalhes: Any) -> dict[str, Any]:
    sessao = sessao_observabilidade_atual()
    if sessao and "sessao" not in detalhes:
        detalhes["sessao"] = sessao
    item = {
        "ts": time.time(),
        "nome": nome,
        "duracao_s": round(float(duracao), 4) if duracao is not None else None,
        "sucesso": bool(sucesso),
        "detalhes": _redigir(detalhes),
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


def resumo_sessao(sessao_id: str, limite: int = 2000) -> dict[str, Any]:
    """Agrega métricas e eventos de uma sessão específica."""
    itens: list[dict[str, Any]] = []
    try:
        if ARQUIVO_METRICAS.exists():
            for linha in ARQUIVO_METRICAS.read_text(encoding="utf-8", errors="replace").splitlines()[-max(1, limite):]:
                try:
                    item = json.loads(linha)
                except Exception:
                    continue
                detalhes = item.get("detalhes") if isinstance(item.get("detalhes"), dict) else {}
                if str(detalhes.get("sessao") or item.get("sessao") or "") == str(sessao_id):
                    itens.append(item)
    except Exception:
        itens = []
    por_nome: dict[str, dict[str, Any]] = {}
    for item in itens:
        nome = str(item.get("nome") or "desconhecido")
        d = float(item.get("duracao_s") or 0.0)
        reg = por_nome.setdefault(nome, {"count": 0, "total_s": 0.0, "sucessos": 0})
        reg["count"] += 1
        reg["total_s"] = round(reg["total_s"] + d, 4)
        reg["sucessos"] += 1 if item.get("sucesso") else 0
    for reg in por_nome.values():
        reg["media_s"] = round(reg["total_s"] / reg["count"], 4) if reg["count"] else 0.0
    return {"sessao": sessao_id, "eventos": len(itens), "por_nome": por_nome, "ultimo_ts": itens[-1].get("ts") if itens else None}

_ALIAS_PRONTO = sys.modules.get(__name__)
if _ALIAS_PRONTO is not None:
    sys.modules.setdefault("observabilidade_alfred", _ALIAS_PRONTO)
    sys.modules.setdefault("nucleo.observabilidade_alfred", _ALIAS_PRONTO)
