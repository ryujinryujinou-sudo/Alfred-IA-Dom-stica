from __future__ import annotations

import json
import os
import subprocess
import threading
import time
import urllib.request
from typing import Any

import psutil

# Use somente nomes exatos. Uma tarefa do kernel que não seja um jogo nunca deve
# pausar o listener de voz por coincidência parcial no nome do processo.
DEFAULT_GAME_PROCESSES = {
    "gamescope",
    "wine",
    "wine64",
    "proton",
    "proton-preloader",
    "wine-preloader",
}
DEFAULT_GAME_LAUNCHERS = {"steam", "steamwebhelper", "lutris", "heroic"}
IGNORED_PROCESS_NAMES = {"oom_reaper", "kworker", "ksoftirqd", "migration", "rcu_sched"}


def _env_set(name: str, default: str) -> set[str]:
    raw = os.environ.get(name, default)
    return {p.strip().casefold() for p in raw.split(",") if p.strip()}


class PerformanceState:
    def __init__(self) -> None:
        self.gaming = False
        self.constrained = False
        self.reason = "normal"
        self.changed_at = 0.0


class PerformanceManager:
    def __init__(self) -> None:
        self.game_processes = _env_set("ALFRED_GAME_PROCESSES", ",".join(sorted(DEFAULT_GAME_PROCESSES)))
        self.game_launchers = _env_set("ALFRED_GAME_LAUNCHERS", ",".join(sorted(DEFAULT_GAME_LAUNCHERS)))
        self.poll_seconds = max(2.0, float(os.environ.get("ALFRED_PERF_POLL_SECONDS", "3")))
        self.state = PerformanceState()
        self.state.changed_at = time.time()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _is_game_process(self, value: object) -> bool:
        if not value:
            return False
        stem = os.path.basename(str(value).strip()).casefold()
        if not stem or stem in IGNORED_PROCESS_NAMES:
            return False
        # Correspondência exata intencional: sem correspondência parcial.
        return stem in self.game_processes

    def snapshot(self) -> dict[str, Any]:
        return {
            "gaming": self.state.gaming,
            "constrained": self.state.constrained,
            "reason": self.state.reason,
            "changed_at": self.state.changed_at,
            "cpu_percent": psutil.cpu_percent(interval=None),
            "ram_percent": psutil.virtual_memory().percent,
            "game_processes": sorted(self.game_processes),
        }

    def detect_gaming(self) -> str | None:
        try:
            direct: list[str] = []
            launcher_seen = False
            for proc in psutil.process_iter(["name", "exe"]):
                info = proc.info
                for value in (info.get("name"), info.get("exe")):
                    if not value:
                        continue
                    stem = os.path.basename(str(value)).casefold()
                    if stem in self.game_launchers:
                        launcher_seen = True
                    if self._is_game_process(value):
                        direct.append(stem)
            if direct:
                return direct[0]

            # Um launcher sozinho não significa que há um jogo em execução.
            if launcher_seen:
                try:
                    for proc in psutil.process_iter(["name", "exe", "cmdline"]):
                        values = [proc.info.get("name"), proc.info.get("exe")]
                        values.extend(proc.info.get("cmdline") or [])
                        for value in values:
                            if self._is_game_process(value):
                                return os.path.basename(str(value)).casefold()
                except Exception:
                    pass
        except Exception:
            return None
        return None

    def set_gaming(self, enabled: bool, reason: str = "manual") -> None:
        enabled = bool(enabled)
        if enabled == self.state.gaming and reason == self.state.reason:
            return
        self.state.gaming = enabled
        self.state.reason = reason if enabled else "normal"
        self.state.changed_at = time.time()
        os.environ["ALFRED_GAMING_ATIVO"] = "1" if enabled else "0"
        if enabled:
            self._unload_ollama_models()
            self._lower_service_priority()
        else:
            self._restore_service_priority()

    def _unload_ollama_models(self) -> None:
        models = [
            os.environ.get("ALFRED_MODELO_TEXTO", "qwen2.5-coder:7b"),
            os.environ.get("ALFRED_FAST_MODEL", "qwen2.5:3b"),
        ]
        for model in dict.fromkeys(models):
            try:
                body = json.dumps({"model": model, "keep_alive": 0}).encode("utf-8")
                req = urllib.request.Request(
                    "http://127.0.0.1:11434/api/generate",
                    data=body,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=2.5):
                    pass
            except Exception:
                try:
                    subprocess.run(
                        ["ollama", "stop", model], timeout=5,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    )
                except Exception:
                    pass

    def _systemctl(self, cpu_weight: int, io_weight: int) -> None:
        try:
            subprocess.run(
                ["systemctl", "--user", "set-property", "alfred-agent.service", f"CPUWeight={cpu_weight}", f"IOWeight={io_weight}"],
                check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=4,
            )
        except Exception:
            pass

    def _lower_service_priority(self) -> None:
        self._systemctl(1, 1)

    def _restore_service_priority(self) -> None:
        self._systemctl(
            int(os.environ.get("ALFRED_CPU_WEIGHT_NORMAL", "15")),
            int(os.environ.get("ALFRED_IO_WEIGHT_NORMAL", "10")),
        )

    def poll_once(self) -> dict[str, Any]:
        game = self.detect_gaming()
        mem = psutil.virtual_memory().percent
        constrained = mem >= float(os.environ.get("ALFRED_RAM_CONSTRAINT_PERCENT", "92"))
        if game:
            self.set_gaming(True, f"processo:{game}")
        elif self.state.gaming and self.state.reason.startswith("processo:"):
            self.set_gaming(False, "normal")
        self.state.constrained = constrained
        if constrained and not self.state.gaming:
            self._unload_ollama_models()
        return self.snapshot()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="alfred-performance", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.poll_once()
            except Exception:
                pass
            self._stop.wait(self.poll_seconds)

    def stop(self) -> None:
        self._stop.set()
