"""Monitoramento persistente de temas com notificações de novidades."""
from __future__ import annotations

import json
import os
import threading
import time
import unicodedata
import uuid
from pathlib import Path
from typing import Any, Callable

from armazenamento_alfred import trava_armazenamento

BASE = Path(__file__).resolve().parent.parent
MONITORES_ARQUIVO = Path(os.environ.get("ALFRED_MONITORES_FILE", str(BASE / "dados" / "monitores_alfred.json")))
_lock = threading.RLock()


def _norm(texto: str) -> str:
    base = unicodedata.normalize("NFKD", str(texto or ""))
    base = "".join(ch for ch in base if not unicodedata.combining(ch))
    return " ".join(base.lower().split())


def _ler() -> list[dict[str, Any]]:
    try:
        dados = json.loads(MONITORES_ARQUIVO.read_text(encoding="utf-8"))
        return dados if isinstance(dados, list) else []
    except Exception:
        return []


def _gravar(itens: list[dict[str, Any]]) -> None:
    try:
        MONITORES_ARQUIVO.parent.mkdir(parents=True, exist_ok=True)
        temporario = MONITORES_ARQUIVO.with_suffix(".tmp")
        temporario.write_text(json.dumps(itens[-40:], ensure_ascii=False, indent=2), encoding="utf-8")
        temporario.replace(MONITORES_ARQUIVO)
    except Exception:
        pass


def adicionar_monitor(topico: str, intervalo_min: int = 120, palavras_chave: list[str] | None = None) -> dict[str, Any]:
    tema = " ".join(str(topico or "").split()).strip()
    if not tema:
        raise ValueError("Tópico de monitoramento vazio.")
    agora = time.time()
    with _lock, trava_armazenamento(MONITORES_ARQUIVO):
        monitores = _ler()
        for m in monitores:
            if m.get("ativo") and _norm(m.get("topico")) == _norm(tema):
                m["intervalo_min"] = max(5, int(intervalo_min))
                if palavras_chave is not None:
                    m["palavras_chave"] = [str(p) for p in palavras_chave if str(p).strip()]
                _gravar(monitores)
                return m
        item = {
            "id": uuid.uuid4().hex[:8],
            "topico": tema,
            "intervalo_min": max(5, int(intervalo_min)),
            "palavras_chave": [str(p) for p in (palavras_chave or []) if str(p).strip()],
            "ativo": True,
            "criado_em": agora,
            "ultima_verificacao": 0.0,
            "vistos": [],
            "ultimas_novidades": [],
        }
        monitores.append(item)
        _gravar(monitores)
        return item


def listar_monitores(incluir_inativos: bool = False) -> list[dict[str, Any]]:
    with _lock, trava_armazenamento(MONITORES_ARQUIVO):
        monitores = _ler()
    return [m for m in monitores if incluir_inativos or m.get("ativo")]


def remover_monitor(identificador: str) -> bool:
    alvo = str(identificador or "").strip().lower()
    alvo_norm = _norm(alvo)
    with _lock, trava_armazenamento(MONITORES_ARQUIVO):
        monitores = _ler()
        alterado = False
        for m in monitores:
            if alvo and (m["id"].lower() == alvo or (alvo_norm and alvo_norm in _norm(m.get("topico", "")))):
                if m.get("ativo"):
                    m["ativo"] = False
                    alterado = True
        if alterado:
            _gravar(monitores)
        return alterado


def _notificar_padrao(topico: str, novidades: list[dict[str, str]]) -> None:
    try:
        from notificacao_alfred import notificar
        linhas = [f"- {n.get('titulo', 'Sem título')} ({n.get('url', '')})" for n in novidades[:4]]
        notificar("monitor", f"Novidades sobre {topico}", "\n".join(linhas), canal="pc")
    except Exception:
        pass


def verificar_monitor(monitor: dict[str, Any], buscar_fn: Callable[..., list[dict[str, Any]]] | None = None,
                      notificar_fn: Callable[[str, list[dict[str, str]]], Any] | None = None,
                      agora: float | None = None) -> dict[str, Any]:
    if buscar_fn is None:
        try:
            from internet_alfred import buscar_resultados_web as buscar_fn
        except Exception:
            def buscar_fn(*_a: Any, **_k: Any) -> list[dict[str, Any]]:
                return []
    topico = str(monitor.get("topico") or "")
    try:
        resultados = buscar_fn(topico, max_resultados=6) or []
    except Exception as exc:
        return {"ok": False, "id": monitor.get("id"), "topico": topico, "erro": str(exc), "novidades": []}
    palavras = [p.lower() for p in (monitor.get("palavras_chave") or []) if p]
    vistos = set(monitor.get("vistos") or [])
    novidades: list[dict[str, str]] = []
    for r in resultados:
        if not isinstance(r, dict):
            continue
        titulo = str(r.get("titulo") or r.get("title") or "").strip()
        url = str(r.get("url") or r.get("link") or "").strip()
        resumo = str(r.get("resumo") or r.get("body") or "").strip()
        chave = url or _norm(titulo)
        if not chave:
            continue
        if palavras and not any(p in _norm(titulo + " " + resumo) for p in palavras):
            continue
        if chave in vistos:
            continue
        novidades.append({"titulo": titulo or "Sem título", "url": url, "resumo": resumo[:300]})
        vistos.add(chave)
    ts = time.time() if agora is None else float(agora)
    if novidades:
        (notificar_fn or _notificar_padrao)(topico, novidades)
    monitor["vistos"] = sorted(vistos)[-150:]
    monitor["ultima_verificacao"] = ts
    monitor["ultimas_novidades"] = novidades[:5]
    return {"ok": True, "id": monitor.get("id"), "topico": topico, "novidades": novidades, "total_novidades": len(novidades)}


def verificar_monitores(forcar: bool = False, buscar_fn: Callable[..., list[dict[str, Any]]] | None = None,
                        notificar_fn: Callable[[str, list[dict[str, str]]], Any] | None = None,
                        agora: float | None = None) -> dict[str, Any]:
    ts = time.time() if agora is None else float(agora)
    verificados = 0
    total_novidades = 0
    resultados: list[dict[str, Any]] = []
    with _lock, trava_armazenamento(MONITORES_ARQUIVO):
        monitores = _ler()
        pendentes = []
        for m in monitores:
            if not m.get("ativo"):
                continue
            ultima = float(m.get("ultima_verificacao") or 0)
            if not forcar and (ts - ultima) < float(m.get("intervalo_min") or 120) * 60:
                continue
            pendentes.append(dict(m))
    atualizados: dict[str, dict[str, Any]] = {}
    for m in pendentes:
        res = verificar_monitor(m, buscar_fn=buscar_fn, notificar_fn=notificar_fn, agora=ts)
        verificados += 1
        total_novidades += int(res.get("total_novidades") or 0)
        resultados.append(res)
        if m.get("id"):
            atualizados[str(m["id"])] = m
    if atualizados:
        with _lock, trava_armazenamento(MONITORES_ARQUIVO):
            atuais = _ler()
            for atual in atuais:
                novo = atualizados.get(str(atual.get("id")))
                if novo is not None:
                    atual["vistos"] = novo.get("vistos", atual.get("vistos", []))
                    atual["ultima_verificacao"] = novo.get("ultima_verificacao", atual.get("ultima_verificacao", 0.0))
                    atual["ultimas_novidades"] = novo.get("ultimas_novidades", atual.get("ultimas_novidades", []))
            _gravar(atuais)
    return {"ok": True, "verificados": verificados, "novidades": total_novidades, "resultados": resultados}


class GerenciadorMonitoresBackground:
    def __init__(self, intervalo_s: float | None = None, pausado_fn: Callable[[], bool] | None = None):
        self.intervalo_s = max(10.0, float(intervalo_s if intervalo_s is not None else os.environ.get("ALFRED_MONITOR_POLL_S", "120")))
        self.pausado_fn = pausado_fn
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.ciclos = 0
        self.novidades = 0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="AlfredMonitoresBackground")
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                if not (self.pausado_fn and self.pausado_fn()):
                    res = verificar_monitores()
                    self.ciclos += 1
                    self.novidades += int(res.get("novidades") or 0)
            except Exception:
                pass
            self._stop.wait(self.intervalo_s)

    def stop(self) -> None:
        self._stop.set()

    def status(self) -> dict[str, Any]:
        return {
            "ativo": bool(self._thread and self._thread.is_alive()),
            "intervalo_s": self.intervalo_s,
            "ciclos": self.ciclos,
            "novidades": self.novidades,
            "monitores_ativos": len(listar_monitores()),
        }
