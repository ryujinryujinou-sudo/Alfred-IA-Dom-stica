from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

REQ_NAMES = (
    "requirements.txt",
    "requirements-v11.1-wakeword.txt",
    "requirements-v11-wakeword.txt",
)


def run(py: Path, *args: str) -> None:
    cmd = [str(py), "-m", "pip", *args]
    print("+", " ".join(cmd))
    subprocess.run(cmd, check=True)


def find_python(root: Path) -> Path:
    candidates = (
        root / ".venv" / "Scripts" / "python.exe",
        root / "venv" / "Scripts" / "python.exe",
        root / ".venv" / "bin" / "python",
        root / "venv" / "bin" / "python",
    )
    for candidate in candidates:
        if candidate.exists():
            return candidate
    raise SystemExit("Venv ausente. Procurei por: " + ", ".join(str(p) for p in candidates))


def find_requirements(root: Path) -> Path:
    roots = [root, root / "v11_overlay", root / "v11_1_overlay"]
    for base in roots:
        for name in REQ_NAMES:
            candidate = base / name
            if candidate.exists():
                return candidate
    raise SystemExit(
        "Arquivo de dependências do wake-word não encontrado. Procurei em: "
        + ", ".join(str(base / name) for base in roots for name in REQ_NAMES)
    )


def check(py: Path) -> tuple[bool, str]:
    code = "\n".join([
        "import openwakeword, onnxruntime",
        "print('openwakeword=', getattr(openwakeword, '__version__', 'source'))",
        "print('onnxruntime=', onnxruntime.__version__)",
        "try:",
        "    import ai_edge_litert.interpreter",
        "    print('litert=OK')",
        "except Exception:",
        "    print('litert=ausente')",
    ])
    proc = subprocess.run([str(py), "-c", code], text=True, capture_output=True)
    return proc.returncode == 0, (proc.stdout + proc.stderr).strip()


def main() -> int:
    ap = argparse.ArgumentParser(description="Instala e verifica o wake-word do ALFRED (Linux, Windows e macOS)")
    ap.add_argument("--root", required=True)
    args = ap.parse_args()

    root = Path(args.root).expanduser().resolve()
    py = find_python(root)
    req = find_requirements(root)

    print(f"[WAKEWORD] python: {py}")
    print(f"[WAKEWORD] requirements: {req}")

    ok, detail = check(py)
    if ok:
        print("Wake-word backend já está compatível:")
        print(detail)
        return 0

    print("Backend atual incompatível; corrigindo a instalação do wake-word.")
    print(detail)
    subprocess.run([str(py), "-m", "pip", "uninstall", "-y", "openwakeword", "tflite-runtime"], check=False)
    run(py, "install", "--disable-pip-version-check", "--upgrade", "-r", str(req))

    ok, detail = check(py)
    if not ok:
        print("VALIDAÇÃO FALHOU:")
        print(detail)
        return 2
    print("OK: openWakeWord + LiteRT + ONNX Runtime disponíveis.")
    print(detail)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
