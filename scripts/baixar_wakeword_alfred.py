from __future__ import annotations

import argparse
import hashlib
import os
import sys
import urllib.request
from pathlib import Path

URLS = [
    "https://raw.githubusercontent.com/fwartner/home-assistant-wakewords-collection/main/en/alfred/alfred.tflite",
    "https://raw.githubusercontent.com/The-Blackstone/HeyAlfredWakeWord/main/hey_alfred_sensitivity_3.tflite",
]


def download(url: str, target: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "ALFRED-NETRUNNER/11"})
    with urllib.request.urlopen(req, timeout=30) as response:
        data = response.read()
    if len(data) < 10_000:
        raise RuntimeError("Download retornou um arquivo pequeno demais para ser um modelo TFLite.")
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(target)


def main() -> int:
    ap = argparse.ArgumentParser(description="Instala o wake-word comunitário 'Alfred' no NETRUNNER OS")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    root = Path(args.root).expanduser().resolve()
    target = root / "dados" / "voz" / "wakeword" / "alfred.tflite"
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and target.stat().st_size > 10_000 and not args.force:
        print(f"Wake-word já instalado: {target}")
        return 0
    last_error = None
    for url in URLS:
        try:
            if not args.quiet:
                print(f"Baixando modelo wake-word de {url}")
            download(url, target)
            digest = hashlib.sha256(target.read_bytes()).hexdigest()
            print(f"OK: {target}")
            print(f"SHA-256: {digest}")
            return 0
        except Exception as exc:
            last_error = exc
    print(f"ERRO: não foi possível baixar o modelo wake-word: {last_error}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
