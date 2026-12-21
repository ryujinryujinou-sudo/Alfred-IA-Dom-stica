from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
from typing import Any

# Modelos auxiliares oficiais do openWakeWord v0.5.1.
OFFICIAL_FEATURE_URLS = {
    "melspectrogram.tflite": "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/melspectrogram.tflite",
    "embedding_model.tflite": "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/embedding_model.tflite",
}


def _service_python(root: Path) -> Path | None:
    """Use the interpreter configured in systemd, if it belongs to this project."""
    try:
        output = subprocess.check_output(
            ["systemctl", "--user", "show", "alfred-agent.service", "-p", "ExecStart", "--value"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        match = re.search(r"(?:path=)?([^ ;{}]+/python(?:3(?:\.\d+)?)?)", output)
        if match:
            candidate = Path(match.group(1)).expanduser()
            if candidate.is_file() and candidate.resolve().is_relative_to(root.resolve()):
                return candidate
    except Exception:
        pass
    return None


def choose_python(root: Path) -> Path:
    service_python = _service_python(root)
    if service_python:
        return service_python
    # Prefer the environment used by the existing desktop service.
    candidates = [root / ".venv/bin/python", root / "venv/bin/python"]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise SystemExit("Ambiente virtual não encontrado. Esperado .venv/bin/python ou venv/bin/python.")


def download(url: str, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": "ALFRED-WakeWord-Repair/1.2"})
    fd, temp_name = tempfile.mkstemp(prefix=destination.name + ".", suffix=".part", dir=str(destination.parent))
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        with urllib.request.urlopen(request, timeout=60) as response, temp_path.open("wb") as output:
            while True:
                chunk = response.read(256 * 1024)
                if not chunk:
                    break
                output.write(chunk)
        data = temp_path.read_bytes()
        if len(data) < 4096 or data[4:8] != b"TFL3":
            raise RuntimeError(f"Download inválido para {destination.name}: arquivo não parece ser TFLite.")
        temp_path.replace(destination)
    finally:
        temp_path.unlink(missing_ok=True)


def prepare_tflite_interpreter(interpreter: Any, filename: str) -> None:
    """Mirror openWakeWord's actual tensor setup before allocation.

    The mel model has a dynamic input and MUST be resized to [1, 1280]
    before allocate_tensors(). Calling allocate_tensors() first can trigger
    an XNNPACK reshape/prepare failure even when the downloaded model is valid.
    The embedding model uses its fixed exported shape and is allocated directly.
    """
    if filename == "melspectrogram.tflite":
        interpreter.resize_tensor_input(0, [1, 1280], strict=True)
    interpreter.allocate_tensors()


def _validate_tflite_assets(model_dir: Path, filenames: list[str]) -> None:
    from ai_edge_litert.interpreter import Interpreter

    for filename in filenames:
        model_file = model_dir / filename
        interpreter = Interpreter(model_path=str(model_file), num_threads=1)
        prepare_tflite_interpreter(interpreter, filename)
        input_details = interpreter.get_input_details()
        output_details = interpreter.get_output_details()
        if not input_details or not output_details:
            raise RuntimeError(f"Modelo auxiliar sem entrada/saída reconhecível: {model_file}")
        print(f"[VALIDADO] LiteRT: {filename} | input={input_details[0].get('shape')} | output={output_details[0].get('shape')}")
        del interpreter


def main() -> int:
    parser = argparse.ArgumentParser(description="Repara os assets auxiliares do openWakeWord (Python 3.12/LiteRT).")
    parser.add_argument("--root", required=True, help="Raiz do projeto ALFRED")
    parser.add_argument("--framework", choices=("tflite",), default="tflite")
    args = parser.parse_args()
    root = Path(args.root).expanduser().resolve()
    if not root.is_dir():
        raise SystemExit(f"Raiz inexistente: {root}")

    python = choose_python(root)
    current = Path(sys.executable)
    if current.resolve() != python.resolve():
        print(f"[WAKEWORD] usando o Python configurado no serviço: {python}", flush=True)
        os.execv(str(python), [str(python), str(Path(__file__).resolve()), "--root", str(root), "--framework", args.framework])

    import openwakeword
    package_dir = Path(openwakeword.__file__).resolve().parent
    model_dir = package_dir / "resources" / "models"
    model_dir.mkdir(parents=True, exist_ok=True)

    try:
        import ai_edge_litert
    except Exception as exc:
        raise SystemExit(f"LiteRT não está instalado no Python do serviço ({python}): {exc}") from exc

    print(f"[WAKEWORD] python: {sys.executable}")
    print(f"[WAKEWORD] openwakeword: {openwakeword.__file__}")
    print(f"[WAKEWORD] LiteRT: {ai_edge_litert.__file__}")
    print(f"[WAKEWORD] assets: {model_dir}")

    for filename, url in OFFICIAL_FEATURE_URLS.items():
        target = model_dir / filename
        valid = target.is_file() and target.stat().st_size > 4096 and target.read_bytes()[4:8] == b"TFL3"
        if valid:
            print(f"[OK] {filename} já existe ({target.stat().st_size} bytes)")
            continue
        print(f"[DOWNLOAD] {filename}")
        download(url, target)
        print(f"[OK] {filename} ({target.stat().st_size} bytes)")

    model_path = root / "dados/voz/wakeword/alfred.tflite"
    if not model_path.is_file():
        raise SystemExit(f"Modelo Alfred não encontrado: {model_path}")

    # Validation now follows the same input resizing sequence as openWakeWord.
    _validate_tflite_assets(model_dir, list(OFFICIAL_FEATURE_URLS))

    from openwakeword.model import Model
    import numpy as np
    print("[WAKEWORD] validando o modelo Alfred com o pipeline completo...")
    wake_model = Model(wakeword_models=[str(model_path)], inference_framework="tflite", ncpu=1)
    scores = wake_model.predict(np.zeros(1280, dtype=np.int16))
    print(f"[VALIDADO] modelo Alfred carregado; scores iniciais={scores}")
    print("OK: modelos auxiliares, LiteRT e modelo Alfred foram inicializados.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
