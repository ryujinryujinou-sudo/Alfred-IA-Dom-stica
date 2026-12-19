"""Event Bus local do NETRUNNER OS.

Eventos são publicados em memória para listeners e também persistidos em JSONL
para auditoria e diagnóstico sem depender de banco externo.
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Callable

PASTA_BASE = Path(__file__).resolve().parent.parent
ARQUIVO_EVENTOS = PASTA_BASE / "dados" / "eventos_alfred.jsonl"
Listener = Callable[[dict[str, Any]], None]


class EventBus:
    def __init__(self, caminho: Path | None = None, max_memoria: int = 500):
        self.caminho = Path(caminho or ARQUIVO_EVENTOS)
        self._listeners: dict[str, list[Listener]] = defaultdict(list)
        self._eventos = deque(maxlen=max_memoria)
        self._lock = threading.RLock()

    def subscribe(self, evento: str, callback: Listener) -> None:
        with self._lock:
            if callback not in self._listeners[evento]:
                self._listeners[evento].append(callback)

    def unsubscribe(self, evento: str, callback: Listener) -> None:
        with self._lock:
            if callback in self._listeners.get(evento, []):
                self._listeners[evento].remove(callback)

    def publish(self, evento: str, origem: str = "system", **payload: Any) -> dict[str, Any]:
        item = {
            "id": uuid.uuid4().hex,
            "ts": time.time(),
            "evento": str(evento),
            "origem": str(origem),
            "payload": payload,
        }
        with self._lock:
            self._eventos.append(item)
            self.caminho.parent.mkdir(parents=True, exist_ok=True)
            with self.caminho.open("a", encoding="utf-8") as f:
                f.write(json.dumps(item, ensure_ascii=False) + "\n")
            listeners = [*self._listeners.get("*", []), *self._listeners.get(str(evento), [])]
        for callback in listeners:
            try:
                callback(item)
            except Exception:
                pass
        return item

    def recent(self, limite: int = 50, evento: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            itens = list(self._eventos)
        if evento:
            itens = [x for x in itens if x.get("evento") == evento]
        return itens[-max(1, limite):]

    def snapshot(self) -> dict[str, Any]:
        recentes = self.recent(30)
        contagem: dict[str, int] = {}
        for item in recentes:
            nome = str(item.get("evento", ""))
            contagem[nome] = contagem.get(nome, 0) + 1
        return {"eventos_memoria": len(self._eventos), "ultimos": recentes, "por_tipo": contagem}


_BUS = EventBus()


def get_event_bus() -> EventBus:
    return _BUS
