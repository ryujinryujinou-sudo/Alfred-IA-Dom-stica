from __future__ import annotations

import argparse
import subprocess
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="Diagnóstico do wake-word v11.1")
    ap.add_argument("--root", required=True)
    args = ap.parse_args()
    root = Path(args.root).expanduser().resolve()
    py = root / ".venv" / "bin" / "python"
    model = root / "dados" / "voz" / "wakeword" / "alfred.tflite"
    if not py.exists():
        print(f"ERRO: venv ausente: {py}")
        return 2
    code = (
        "import openwakeword; import ai_edge_litert.interpreter; import onnxruntime; "
        "print('openwakeword=', getattr(openwakeword,'__version__','source')); "
        "print('litert=OK'); print('onnxruntime=', onnxruntime.__version__)"
    )
    proc = subprocess.run([str(py), "-c", code], text=True)
    print(f"modelo={model}")
    print(f"modelo_existe={model.exists()}")
    if model.exists():
        print(f"modelo_bytes={model.stat().st_size}")
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
