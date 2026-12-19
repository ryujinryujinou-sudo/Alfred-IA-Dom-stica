"""Valida a instalação local do NETRUNNER OS v6.

Executa apenas verificações locais: arquivos, compilação e testes do foundation.
Não inicia áudio, Ollama, Piper ou Home Assistant automaticamente.
"""
from __future__ import annotations

import compileall
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ARQUIVOS = [
    ROOT / "nucleo" / "event_bus.py",
    ROOT / "nucleo" / "tool_registry.py",
    ROOT / "nucleo" / "memoria_2.py",
    ROOT / "nucleo" / "agent_runtime.py",
    ROOT / "nucleo" / "v6_tools.py",
    ROOT / "servicos" / "voz_alfred.py",
    ROOT / "servicos" / "wakeword_alfred.py",
    ROOT / "servicos" / "observabilidade_alfred.py",
    ROOT / "servicos" / "domotica_alfred.py",
]


def main() -> int:
    missing = [str(p.relative_to(ROOT)) for p in ARQUIVOS if not p.is_file()]
    if missing:
        print("ARQUIVOS AUSENTES:")
        print("\n".join(f"- {x}" for x in missing))
        return 2

    ok_compile = compileall.compile_dir(str(ROOT), quiet=1)
    print(f"compileall: {'OK' if ok_compile else 'FALHOU'}")
    if not ok_compile:
        return 3

    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([
        str(ROOT / "nucleo"),
        str(ROOT / "servicos"),
        env.get("PYTHONPATH", ""),
    ]).strip(os.pathsep)
    teste = ROOT / "tests" / "test_v6_foundation.py"
    if teste.is_file():
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", str(teste)],
            cwd=ROOT,
            env=env,
            check=False,
        )
        if result.returncode:
            print("foundation tests: FALHARAM")
            return result.returncode
        print("foundation tests: OK")
    else:
        print("foundation tests: não encontrados; somente compilação foi executada")

    print("NETRUNNER OS v6: verificação estrutural concluída.")
    print("Para teste real de áudio, use /api/v6/voz ou abra o Voice Call no desktop.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
