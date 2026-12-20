from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EMAIL_DIR = ROOT / "dados" / "email"
DEST = EMAIL_DIR / "google_client_secret.json"


def main() -> int:
    parser = argparse.ArgumentParser(description="Configura o client OAuth do Gmail para o ALFRED")
    parser.add_argument("--source", help="Arquivo JSON OAuth baixado do Google Cloud")
    args = parser.parse_args()
    EMAIL_DIR.mkdir(parents=True, exist_ok=True)
    source = Path(args.source).expanduser().resolve() if args.source else None
    if not source or not source.exists():
        print("Use: python scripts/configurar_email_gmail.py --source /caminho/client_secret.json")
        return 2
    data = json.loads(source.read_text(encoding="utf-8"))
    if "installed" not in data and "web" not in data:
        raise SystemExit("O JSON não parece ser um OAuth client do Google.")
    DEST.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        DEST.chmod(0o600)
    except OSError:
        pass
    print(f"OAuth client instalado em: {DEST}")
    print("Agora execute: python -c 'from servicos.email_alfred import ler_emails; print(ler_emails())'")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
