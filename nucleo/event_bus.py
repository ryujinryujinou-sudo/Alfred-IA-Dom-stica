"""Event Bus compatível entre o runtime legado e o NETRUNNER OS v13.0.

Mantém a API atual do EventBus e adiciona AlfredEvent como objeto dict-like,
para que runtime_alfred.py possa importar/usar a classe sem quebrar módulos
mais novos que esperam eventos como dicionários.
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


class AlfredEvent(dict):
    """Evento estruturado e compatível com acesso por atributos e por dict.

    Aceita as variantes mais comuns usadas pelos runtimes anteriores:
    evento/name/tipo e payload/dados, além de campos extras.
    """

    def __init__(
        self,
        evento: str | None = None,
        origem: str = "system",
        payload: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        evento = evento or kwargs.pop("tipo", None) or kwargs.pop("name", None) or "event"
        origem = origem or kwargs.pop("source", "system")

        dados = kwargs.pop("dados", None)
        if payload is None and isinstance(dados, dict):
            payload = dados

        ts = kwargs.pop("ts", kwargs.pop("timestamp", time.time()))
        event_id = kwargs.pop("id", uuid.uuid4().hex)
        metadata = kwargs.pop("metadata", {})

        body = dict(payload or {})
        if isinstance(metadata, dict) and metadata:
            body.setdefault("_metadata", metadata)
        if kwargs:
            body.update(kwargs)

        super().__init__(
            id=str(event_id),
            ts=float(ts),
            evento=str(evento),
            origem=str(origem),
            payload=body,
        )

    @property
    def id(self) -> str:
        return str(self["id"])

    @property
    def ts(self) -> float:
        return float(self["ts"])

    @property
    def timestamp(self) -> float:
        return self.ts

    @property
    def evento(self) -> str:
        return str(self["evento"])

    @property
    def tipo(self) -> str:
        return self.evento

    @property
    def name(self) -> str:
        return self.evento

    @property
    def origem(self) -> str:
        return str(self["origem"])

    @property
    def payload(self) -> dict[str, Any]:
        return self["payload"]

    @property
    def dados(self) -> dict[str, Any]:
        return self.payload

    def to_dict(self) -> dict[str, Any]:
        return dict(self)


class EventBus:
    def __init__(
        self,
        logger: Any | str | Path | None = None,
        caminho: str | Path | None = None,
        max_memoria: int = 500,
    ):
        """Inicializa o barramento com compatibilidade entre gerações.

        Legado: EventBus(logger)
        Moderno: EventBus(caminho)
        Explícito: EventBus(logger, caminho, max_memoria)
        """
        # Compatibilidade com a API nova que usava o primeiro argumento como
        # caminho. Se o primeiro argumento é um caminho e não há caminho
        # explícito, trate-o como tal; caso contrário, considere-o um logger.
        if caminho is None and isinstance(logger, (str, Path)):
            caminho = logger
            logger = None

        # Algumas versões antigas usavam EventBus(logger, max_memoria).
        if isinstance(caminho, int):
            max_memoria = int(caminho)
            caminho = None

        self.logger = logger
        self.caminho = Path(caminho or ARQUIVO_EVENTOS)
        self._listeners: dict[str, list[Listener]] = defaultdict(list)
        self._eventos: deque[AlfredEvent] = deque(maxlen=max_memoria)
        self._lock = threading.RLock()

    def subscribe(self, evento: str, callback: Listener) -> Callable[[], None]:
        with self._lock:
            if callback not in self._listeners[evento]:
                self._listeners[evento].append(callback)

        def cancelar() -> None:
            self.unsubscribe(evento, callback)

        return cancelar

    def unsubscribe(self, evento: str, callback: Listener) -> None:
        with self._lock:
            if callback in self._listeners.get(evento, []):
                self._listeners[evento].remove(callback)

    def subscribers(self) -> dict[str, int]:
        with self._lock:
            return {evento: len(lista) for evento, lista in self._listeners.items() if lista}

    def publish(
        self,
        evento: str | AlfredEvent,
        origem: str = "system",
        **payload: Any,
    ) -> AlfredEvent:
        if isinstance(evento, AlfredEvent):
            item = evento
            if payload:
                item["payload"].update(payload)
        elif isinstance(evento, dict):
            item = AlfredEvent(
                evento=str(evento.get("evento") or evento.get("tipo") or evento.get("name") or "event"),
                origem=str(evento.get("origem") or origem),
                payload=dict(evento.get("payload") or evento.get("dados") or {}),
                id=evento.get("id"),
                ts=evento.get("ts", evento.get("timestamp", time.time())),
            )
            if payload:
                item["payload"].update(payload)
        else:
            item = AlfredEvent(evento=str(evento), origem=origem, payload=payload)

        with self._lock:
            self._eventos.append(item)
            self.caminho.parent.mkdir(parents=True, exist_ok=True)
            with self.caminho.open("a", encoding="utf-8") as f:
                f.write(json.dumps(item.to_dict(), ensure_ascii=False) + "\n")
            listeners = [
                *self._listeners.get("*", []),
                *self._listeners.get(item.evento, []),
            ]

        for callback in listeners:
            try:
                callback(item)
            except Exception:
                # Um listener nunca deve derrubar o runtime.
                pass
        return item

    def recent(self, limite: int = 50, evento: str | None = None) -> list[AlfredEvent]:
        with self._lock:
            itens = list(self._eventos)
        if evento:
            itens = [x for x in itens if x.evento == evento]
        return itens[-max(1, limite):]

    def snapshot(self) -> dict[str, Any]:
        recentes = self.recent(30)
        contagem: dict[str, int] = {}
        for item in recentes:
            nome = item.evento
            contagem[nome] = contagem.get(nome, 0) + 1
        return {
            "eventos_memoria": len(self._eventos),
            "ultimos": [x.to_dict() for x in recentes],
            "por_tipo": contagem,
        }


_BUS = EventBus()


def get_event_bus() -> EventBus:
    return _BUS


__all__ = ["AlfredEvent", "EventBus", "get_event_bus"]
