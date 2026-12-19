from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "nucleo") not in sys.path:
    sys.path.insert(0, str(ROOT / "nucleo"))


def main() -> int:
    print("== NETRUNNER OS v5 / runtime check ==")
    print(f"Python: {sys.version.split()[0]}")
    try:
        import caminhos_alfred  # noqa: F401
        from sandbox_alfred import capacidades_sandbox
        from ferramentas_alfred import MAPA_FERRAMENTAS
        from tool_registry import ToolRegistry
        registry = ToolRegistry(MAPA_FERRAMENTAS)
        print(f"Ferramentas registradas: {len(registry.names())}")
        print(f"Sandbox: {capacidades_sandbox()}")
    except Exception as exc:
        print(f"Falha ao importar runtime: {exc}")
        return 1
    proc = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=ROOT)
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
