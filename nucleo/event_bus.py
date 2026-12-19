"""Event bus leve e thread-safe para desacoplar os subsistemas do ALFRED."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from threading import RLock
from typing import Any, Callable
import logging
import traceback
import uuid


@dataclass(frozen=True)
class AlfredEvent:
    """Evento interno do runtime.

    O payload deve conter dados serializáveis sempre que possível. O bus não conhece
    regras de negócio; ele apenas publica e entrega eventos aos inscritos.
    """

    name: str
    payload: dict[str, Any] = field(default_factory=dict)
    event_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    source: str = "runtime"


Handler = Callable[[AlfredEvent], Any]


class EventBus:
    """Barramento síncrono, thread-safe e tolerante a falhas de handlers."""

    def __init__(self, logger: logging.Logger | None = None) -> None:
        self._handlers: dict[str, list[Handler]] = {}
        self._lock = RLock()
        self._logger = logger or logging.getLogger("alfred.event_bus")

    def subscribe(self, event_name: str, handler: Handler) -> Callable[[], None]:
        name = str(event_name).strip()
        if not name:
            raise ValueError("event_name não pode ser vazio")
        with self._lock:
            self._handlers.setdefault(name, []).append(handler)

        def unsubscribe() -> None:
            with self._lock:
                handlers = self._handlers.get(name, [])
                if handler in handlers:
                    handlers.remove(handler)
                if not handlers:
                    self._handlers.pop(name, None)

        return unsubscribe

    def publish(self, event: AlfredEvent | str, **payload: Any) -> AlfredEvent:
        if isinstance(event, str):
            event = AlfredEvent(name=event, payload=payload)
        elif payload:
            event = AlfredEvent(
                name=event.name,
                payload={**event.payload, **payload},
                event_id=event.event_id,
                created_at=event.created_at,
                source=event.source,
            )

        with self._lock:
            handlers = list(self._handlers.get(event.name, ()))
            handlers += list(self._handlers.get("*", ()))

        for handler in handlers:
            try:
                handler(event)
            except Exception:
                self._logger.error(
                    "Falha em handler do evento %s (%s)",
                    event.name,
                    getattr(handler, "__name__", repr(handler)),
                    exc_info=True,
                )
        return event

    def subscribers(self, event_name: str | None = None) -> int:
        with self._lock:
            if event_name is None:
                return sum(len(v) for v in self._handlers.values())
            return len(self._handlers.get(event_name, ()))
