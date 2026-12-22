#!/usr/bin/env python3
"""Executa o benchmark determinístico do ALFRED."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for extra in (ROOT, ROOT / "nucleo", ROOT / "servicos", ROOT / "interface", ROOT / "servidor"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark local do ALFRED")
    parser.add_argument("--completo", action="store_true", help="inclui diagnóstico completo")
    parser.add_argument("--doctor", action="store_true", help="executa apenas o diagnóstico")
    args = parser.parse_args()
    if args.doctor:
        from diagnostico_alfred import executar_diagnostico
        resultado = executar_diagnostico()
    else:
        from diagnostico_alfred import executar_benchmark, rotacionar_logs
        rotacionar_logs()
        resultado = executar_benchmark(rapido=not args.completo)
    print(json.dumps(resultado, ensure_ascii=False, indent=2, default=str))
    return 0 if resultado.get("diagnostico_ok") is not False else 1


if __name__ == "__main__":
    raise SystemExit(main())
