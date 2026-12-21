from __future__ import annotations

import json
import os
import socket
from pathlib import Path
from typing import Any


def socket_path() -> Path:
    base = Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp") / "alfred"
    base.mkdir(parents=True, exist_ok=True)
    return base / "alfred.sock"


def send_request(action: str, **payload: Any) -> dict[str, Any]:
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
