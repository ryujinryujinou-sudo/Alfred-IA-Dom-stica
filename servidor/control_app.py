import os
from pathlib import Path
import uvicorn
from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

import sys

# Este arquivo mora em servidor/: garante a raiz do projeto no sys.path para achar caminhos_alfred.
_RAIZ_PROJETO = Path(__file__).resolve().parent.parent
if str(_RAIZ_PROJETO) not in sys.path:
    sys.path.insert(0, str(_RAIZ_PROJETO))

import caminhos_alfred  # noqa: E402

from server_controller import (  # noqa: E402
    _token_parece_palavras,
    get_status,
    restart_server,
    start_server,
    stop_server,
    tail_log,
)

PASTA_BASE = caminhos_alfred.PASTA_BASE
MANAGER_HTML_PATH = caminhos_alfred.PASTA_WEB / "manager_ui.html"

CTRL_HOST = os.environ.get("ALFRED_CTRL_HOST", "127.0.0.1").strip() or "127.0.0.1"
CTRL_PORT = int(os.environ.get("ALFRED_CTRL_PORT", "8001"))
CTRL_TOKEN = os.environ.get("ALFRED_CTRL_TOKEN", os.environ.get("ALFRED_API_TOKEN", "")).strip()

def _is_loopback_host(host: str) -> bool:
    return host in {"127.0.0.1", "localhost", "::1"}

if not _is_loopback_host(CTRL_HOST) and not _token_parece_palavras(CTRL_TOKEN):
    raise RuntimeError("ALFRED_CTRL_TOKEN/ALFRED_API_TOKEN deve conter exatamente 3 palavras válidas para controle remoto.")

_origins = [x.strip() for x in os.environ.get("ALFRED_CORS_ORIGINS", "").split(",") if x.strip()]
if not _origins:
    _origins = [f"http://127.0.0.1:{CTRL_PORT}", f"http://localhost:{CTRL_PORT}"]

app = FastAPI(title="A.L.F.R.E.D. Server Control")

app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Token", "X-Alfred-Token"],
)

def _validar_controle(x_token: str | None = None, x_alfred_token: str | None = None) -> None:
    if not CTRL_TOKEN:
        if not _is_loopback_host(CTRL_HOST):
            raise HTTPException(status_code=503, detail="Controle remoto sem token configurado.")
        return
    recebido = (x_token or x_alfred_token or "").strip()
    if recebido != CTRL_TOKEN:
        raise HTTPException(status_code=401, detail="Token inválido ou ausente.")


@app.get("/", response_class=HTMLResponse)
def painel_controle():
    if MANAGER_HTML_PATH.exists():
        return MANAGER_HTML_PATH.read_text(encoding="utf-8")
    return "<h1>A.L.F.R.E.D. Cyberdeck Control</h1>"


@app.get("/status")
def api_status(x_token: str | None = Header(default=None), x_alfred_token: str | None = Header(default=None)):
    _validar_controle(x_token, x_alfred_token)
    return get_status()


@app.post("/start")
def api_start(x_token: str | None = Header(default=None), x_alfred_token: str | None = Header(default=None)):
    _validar_controle(x_token, x_alfred_token)
    return start_server()


@app.post("/stop")
def api_stop(x_token: str | None = Header(default=None), x_alfred_token: str | None = Header(default=None)):
    _validar_controle(x_token, x_alfred_token)
    return stop_server()


@app.post("/restart")
def api_restart(x_token: str | None = Header(default=None), x_alfred_token: str | None = Header(default=None)):
    _validar_controle(x_token, x_alfred_token)
    return restart_server()


@app.get("/log")
def api_log(lines: int = Query(default=45, ge=1, le=300), x_token: str | None = Header(default=None), x_alfred_token: str | None = Header(default=None)):
    _validar_controle(x_token, x_alfred_token)
    return {"log": tail_log(lines)}


if __name__ == "__main__":
    uvicorn.run(app, host=CTRL_HOST, port=CTRL_PORT, reload=False, log_level="warning")
