"""Adaptador seguro e opcional para Home Assistant / automação residencial.

Nada é executado automaticamente. Mutação exige confirm=True e a variável
ALFRED_HA_ALLOW_ACTIONS=1. Sem configuração, o módulo opera em modo offline.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any


@dataclass
class HomeAssistantConfig:
    base_url: str = os.environ.get("ALFRED_HA_URL", "").rstrip("/")
    token: str = os.environ.get("ALFRED_HA_TOKEN", "")
    allow_actions: bool = os.environ.get("ALFRED_HA_ALLOW_ACTIONS", "0") == "1"


class HomeAssistantAdapter:
    def __init__(self, config: HomeAssistantConfig | None = None):
        self.config = config or HomeAssistantConfig()

    @property
    def enabled(self) -> bool:
        return bool(self.config.base_url and self.config.token)

    def status(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "base_url": self.config.base_url or None,
            "actions_allowed": self.config.allow_actions,
            "modo": "online" if self.enabled else "offline",
        }

    def _request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
        if not self.enabled:
            raise RuntimeError("Home Assistant não configurado. Defina ALFRED_HA_URL e ALFRED_HA_TOKEN.")
        if not self.config.base_url.startswith(("http://", "https://")):
            raise ValueError("ALFRED_HA_URL deve usar http:// ou https://.")
        url = f"{self.config.base_url}/{path.lstrip('/')}"
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Authorization": f"Bearer {self.config.token}", "Content-Type": "application/json"},
            method=method,
        )
        with urllib.request.urlopen(req, timeout=8) as response:
            raw = response.read().decode("utf-8", errors="replace")
        try:
            return json.loads(raw)
        except Exception:
            return raw

    def listar_estados(self) -> Any:
        return self._request("GET", "/api/states")

    def executar_servico(self, dominio: str, servico: str, dados: dict[str, Any] | None = None,
                         confirm: bool = False) -> Any:
        if not confirm or not self.config.allow_actions:
            raise PermissionError("Ação doméstica bloqueada: exige confirm=True e ALFRED_HA_ALLOW_ACTIONS=1.")
        if not dominio or not servico or any(x in f"{dominio}.{servico}" for x in (";", "\n", "\r")):
            raise ValueError("Domínio/serviço inválidos.")
        return self._request("POST", f"/api/services/{dominio}/{servico}", dados or {})


_ADAPTER = HomeAssistantAdapter()


def status_domotica() -> dict[str, Any]:
    return _ADAPTER.status()


def listar_estados_domotica() -> Any:
    return _ADAPTER.listar_estados()
