"""Runtime central do ALFRED.

É uma camada de composição, não substitui a GUI nem os serviços existentes.
Ela fornece um ponto único para ciclo de vida, eventos e telemetria básica.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import logging
import os
import threading
from typing import Any

from event_bus import EventBus, AlfredEvent
from observabilidade_alfred import ObservabilidadeAlfred


@dataclass
class RuntimeStatus:
    state: str = "created"
    started_at: str | None = None
    stopped_at: str | None = None
    pid: int = os.getpid()


class AlfredRuntime:
    def __init__(self, *, logger: logging.Logger | None = None) -> None:
        self.logger = logger or logging.getLogger("alfred.runtime")
        self.events = EventBus(self.logger)
        self.observabilidade = ObservabilidadeAlfred(self.events)
        self.status = RuntimeStatus()
        self._lock = threading.RLock()
        self._started = False

    @property
    def started(self) -> bool:
        with self._lock:
            return self._started

    def start(self) -> RuntimeStatus:
        with self._lock:
            if self._started:
                return self.status
            self._started = True
            self.status.state = "running"
            self.status.started_at = datetime.now(timezone.utc).isoformat()
        self.events.publish(AlfredEvent("SystemStarted", {"pid": os.getpid()}, source="runtime"))
        self.logger.info("ALFRED runtime iniciado (pid=%s)", os.getpid())
        return self.status

    def stop(self, reason: str = "shutdown") -> RuntimeStatus:
        with self._lock:
            if not self._started:
                self.status.state = "stopped"
                return self.status
            self._started = False
            self.status.state = "stopped"
            self.status.stopped_at = datetime.now(timezone.utc).isoformat()
        self.events.publish(AlfredEvent("SystemStopped", {"reason": reason}, source="runtime"))
        self.logger.info("ALFRED runtime finalizado: %s", reason)
        self.observabilidade.close()
        return self.status

    def publish(self, name: str, **payload: Any) -> AlfredEvent:
        return self.events.publish(name, **payload)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "state": self.status.state,
                "started_at": self.status.started_at,
                "stopped_at": self.status.stopped_at,
                "pid": self.status.pid,
                "started": self._started,
                "subscribers": self.events.subscribers(),
                "observabilidade": self.observabilidade.snapshot(),
            }
