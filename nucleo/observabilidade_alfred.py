"""Observabilidade leve do runtime: eventos estruturados e métricas locais."""
from __future__ import annotations

import json
import os
import threading
import time
from collections import Counter, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import caminhos_alfred as _cam
from event_bus import AlfredEvent, EventBus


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
            elif isinstance(v, (str, int, float, bool)) or v is None:
                out[k] = v if not (isinstance(v, str) and len(v) > 4000) else v[:4000] + "…"
            else:
                out[k] = str(v)[:1000]
        return out

    def _on_event(self, event: AlfredEvent) -> None:
        registro = {
            "event_id": event.event_id,
            "event": event.name,
            "source": event.source,
            "created_at": event.created_at,
            "payload": self._sanitizar_payload(event.payload),
        }
        with self._lock:
            self._contadores[event.name] += 1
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
            self._unsubscribe()
        except Exception:
            pass
