"""Motor local de automações orientadas por eventos.

Regras são persistentes em JSON e podem disparar somente ferramentas SAFE/Caution.
Ferramentas CRITICAL nunca são executadas automaticamente.
"""
from __future__ import annotations

import json
import threading
import uuid
from pathlib import Path
from typing import Any

from event_bus import get_event_bus
from tool_registry import RiskLevel, get_tool_registry

ARQUIVO_REGRAS = Path(__file__).resolve().parent.parent / "dados" / "automacoes_alfred.json"


class AutomationEngine:
    def __init__(self, caminho: Path | None = None):
        self.caminho = Path(caminho or ARQUIVO_REGRAS)
        self._lock = threading.RLock()
        self._regras = self._load()
        self._subscribed = False

    def _load(self) -> list[dict[str, Any]]:
        try:
            return json.loads(self.caminho.read_text(encoding="utf-8"))
        except Exception:
            return []

    def _save(self) -> None:
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        self.caminho.write_text(json.dumps(self._regras[-1000:], ensure_ascii=False, indent=2), encoding="utf-8")

    def start(self) -> None:
        if self._subscribed:
            return
        get_event_bus().subscribe("*", self._on_event)
        self._subscribed = True

    def add_rule(self, evento: str, tool: str, params: dict[str, Any] | None = None,
                 enabled: bool = True, max_runs: int | None = None) -> dict[str, Any]:
        registry = get_tool_registry()
        spec = registry.get(tool)
        if spec.risk != RiskLevel.SAFE:
            raise PermissionError("Automações automáticas só podem usar ferramentas SAFE; ações de maior risco exigem aprovação explícita.")
        item = {
            "id": uuid.uuid4().hex,
            "evento": str(evento),
            "tool": str(tool),
            "params": dict(params or {}),
            "enabled": bool(enabled),
            "runs": 0,
            "max_runs": int(max_runs) if max_runs is not None else None,
        }
        with self._lock:
            self._regras.append(item)
            self._save()
        self.start()
        return item

    def list_rules(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(x) for x in self._regras]

    def set_enabled(self, rule_id: str, enabled: bool) -> dict[str, Any]:
        with self._lock:
            for item in self._regras:
                if item.get("id") == rule_id:
                    item["enabled"] = bool(enabled)
                    self._save()
                    return dict(item)
        raise KeyError(f"Automação não encontrada: {rule_id}")

    def _on_event(self, evento: dict[str, Any]) -> None:
        nome = str(evento.get("evento", ""))
        with self._lock:
            regras = [dict(x) for x in self._regras if x.get("enabled") and x.get("evento") == nome]
        for regra in regras:
            if regra.get("max_runs") is not None and regra.get("runs", 0) >= regra["max_runs"]:
                continue
            try:
                resultado = get_tool_registry().call(regra["tool"], regra.get("params") or {}, approved=False)
                with self._lock:
                    for item in self._regras:
                        if item.get("id") == regra.get("id"):
                            item["runs"] = int(item.get("runs", 0)) + 1
                            self._save()
                            break
                get_event_bus().publish(
                    "AutomationExecuted",
                    origem="automacao",
                    regra_id=regra.get("id"),
                    tool=regra.get("tool"),
                    resultado=str(resultado)[:2000],
                )
            except Exception as exc:
                get_event_bus().publish(
                    "AutomationFailed",
                    origem="automacao",
                    regra_id=regra.get("id"),
                    tool=regra.get("tool"),
                    erro=str(exc)[:1000],
                )

    def status(self) -> dict[str, Any]:
        return {
            "rules": len(self._regras),
            "enabled": sum(1 for item in self._regras if item.get("enabled")),
            "running": self._subscribed,
            "file": str(self.caminho),
        }


_AUTOMATION = AutomationEngine()


def get_automation_engine() -> AutomationEngine:
    return _AUTOMATION
