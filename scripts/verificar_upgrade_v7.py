"""Verificação local do NETRUNNER OS v7."""
from __future__ import annotations

import compileall
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    ok = compileall.compile_dir(str(ROOT), quiet=1)
    print(f"compileall: {'OK' if ok else 'FALHOU'}")
    if not ok:
        return 2
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([str(ROOT / "nucleo"), str(ROOT / "servicos"), env.get("PYTHONPATH", "")]).strip(os.pathsep)
    result = subprocess.run([sys.executable, "-m", "pytest", "-q", str(ROOT / "tests" / "test_v7_runtime.py")], cwd=ROOT, env=env, check=False)
    print(f"v7 tests: {'OK' if result.returncode == 0 else 'FALHOU'}")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
