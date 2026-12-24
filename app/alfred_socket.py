from __future__ import annotations

import json
import os
import socket
import sys
from pathlib import Path
from typing import Any


def socket_path() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / ".alfred")) / "Alfred" / "run"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "Alfred" / "run"
    else:
        base = Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp") / "alfred"
    base.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        try:
            os.chmod(base, 0o700)
        except Exception:
            pass
    return base / "alfred.sock"


def send_request(action: str, **payload: Any) -> dict[str, Any]:
    if not hasattr(socket, "AF_UNIX"):
        raise RuntimeError("Socket local (AF_UNIX) não é suportado nesta plataforma.")
    path = socket_path()
    if not path.exists():
        raise RuntimeError("Daemon do ALFRED não está ativo.")
    data = {"action": action, **payload}
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(float(os.environ.get("ALFRED_SOCKET_TIMEOUT", "60")))
        sock.connect(str(path))
        sock.sendall((json.dumps(data, ensure_ascii=False) + "\n").encode("utf-8"))
        buf = bytearray()
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            buf.extend(chunk)
            if b"\n" in chunk:
                break
    if not buf:
        raise RuntimeError("Daemon fechou o canal sem resposta.")
    return json.loads(bytes(buf).split(b"\n", 1)[0].decode("utf-8"))
