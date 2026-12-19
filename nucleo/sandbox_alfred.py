"""Camada de execução isolada/hardened para código gerado.

Não promete isolamento perfeito em todos os sistemas. Em Linux, quando bubblewrap
está disponível, a execução pode usar namespace de rede isolado e filesystem de
trabalho separado. Caso contrário, aplica limites de CPU/memória/processos e usa
um diretório temporário descartável.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

try:
    import resource  # type: ignore
except ImportError:  # Windows
    resource = None


@dataclass(frozen=True)
class SandboxResult:
    returncode: int
    stdout: str
    stderr: str
    duration: float
    backend: str
    network_isolated: bool


def _limitar_recursos():
    if resource is None:
        return
    try:
        cpu = int(os.environ.get("ALFRED_SANDBOX_CPU_SECONDS", "10"))
        mem = int(os.environ.get("ALFRED_SANDBOX_MEMORY_MB", "512")) * 1024 * 1024
        files = int(os.environ.get("ALFRED_SANDBOX_FILE_MB", "16")) * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
        resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
        resource.setrlimit(resource.RLIMIT_FSIZE, (files, files))
        resource.setrlimit(resource.RLIMIT_NPROC, (32, 32))
    except Exception:
        pass


def capacidades_sandbox() -> dict[str, object]:
    bwrap = shutil.which("bwrap") if os.name != "nt" else None
    return {
        "plataforma": sys.platform,
        "resource_limits": resource is not None,
        "bubblewrap": bool(bwrap),
        "network_isolation": bool(bwrap),
        "backend_padrao": "bubblewrap" if bwrap else "rlimit+workspace",
    }


def executar_isolado(
    comando: Sequence[str],
    *,
    timeout: int = 12,
    cwd_base: str | None = None,
    env_extra: dict[str, str] | None = None,
    max_output: int = 200_000,
) -> SandboxResult:
    import time

    inicio = time.perf_counter()
    base = Path(cwd_base or tempfile.gettempdir()).resolve()
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="alfred_sandbox_", dir=str(base)) as work:
        workdir = Path(work).resolve()
        env = {"PATH": os.environ.get("PATH", ""), "PYTHONNOUSERSITE": "1", "PYTHONUTF8": "1"}
        for key in ("SYSTEMROOT", "WINDIR", "HOME", "TMP", "TEMP"):
            if key in os.environ:
                env[key] = os.environ[key]
        if env_extra:
            env.update({str(k): str(v) for k, v in env_extra.items()})

        backend = "rlimit+workspace"
        network_isolated = False
        original_cmd = list(map(str, comando))
        cmd = list(original_cmd)
        bwrap = shutil.which("bwrap") if os.name != "nt" else None
        use_bwrap = bool(bwrap and os.environ.get("ALFRED_SANDBOX_BWRAP", "0") == "1")
        if use_bwrap:
            backend = "bubblewrap"
            network_isolated = True
            cmd = [bwrap, "--die-with-parent", "--new-session", "--unshare-net", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"]
            for base_path in ("/usr", "/usr/local", "/bin", "/lib", "/lib64"):
                if Path(base_path).exists():
                    cmd.extend(["--ro-bind", base_path, base_path])
            cmd.extend(["--bind", str(workdir), "/workspace", "--chdir", "/workspace", *original_cmd])

        creationflags = 0
        if os.name == "nt":
            creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)

        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=max(1, min(int(timeout), 120)),
            cwd=str(workdir) if not use_bwrap else str(workdir),
            env=env,
            preexec_fn=_limitar_recursos if (resource is not None and not use_bwrap) else None,
            creationflags=creationflags,
        )
        stdout = (proc.stdout or "")[:max_output]
        stderr = (proc.stderr or "")[:max_output]
        return SandboxResult(
            returncode=proc.returncode,
            stdout=stdout,
            stderr=stderr,
            duration=round(time.perf_counter() - inicio, 4),
            backend=backend,
            network_isolated=network_isolated,
        )
