from __future__ import annotations

import base64
import json
import os
from email.message import Message
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

BASE = Path(os.environ.get("ALFRED_BASE", Path(__file__).resolve().parent.parent))
EMAIL_DIR = BASE / "dados" / "email"
CLIENT_SECRET = EMAIL_DIR / "google_client_secret.json"
TOKEN_FILE = EMAIL_DIR / "token.json"
SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]


def status_email() -> dict[str, Any]:
    return {
        "provedor": "gmail",
        "client_secret": CLIENT_SECRET.exists(),
        "token": TOKEN_FILE.exists(),
        "configurado": CLIENT_SECRET.exists() and TOKEN_FILE.exists(),
        "escopo": SCOPES[0],
    }


def _service():
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
    except ImportError as exc:
        raise RuntimeError(
            "Dependências de Gmail não instaladas. Instale requirements-v10-email.txt."
        ) from exc
    EMAIL_DIR.mkdir(parents=True, exist_ok=True)
    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    if not creds or not creds.valid:
        if not CLIENT_SECRET.exists():
            raise RuntimeError(f"OAuth client ausente: {CLIENT_SECRET}")
        flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET), SCOPES)
        creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
        try:
            TOKEN_FILE.chmod(0o600)
        except OSError:
            pass
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def _header(headers: list[dict[str, str]], name: str) -> str:
    for item in headers:
        if item.get("name", "").lower() == name.lower():
            return item.get("value", "")
    return ""


def _decode_body(payload: dict[str, Any]) -> str:
    mime = str(payload.get("mimeType", ""))
    body = payload.get("body", {}) if isinstance(payload, dict) else {}
    data = body.get("data") if isinstance(body, dict) else None
    if data and mime.startswith("text/"):
        try:
            return base64.urlsafe_b64decode(data.encode()).decode("utf-8", errors="replace")
        except Exception:
            pass
    parts = payload.get("parts", []) if isinstance(payload, dict) else []
    for part in parts:
        result = _decode_body(part)
        if result:
            return result
    return ""


def ler_emails(query: str = "in:inbox", limite: int = 5, incluir_corpo: bool = False) -> dict[str, Any]:
    service = _service()
    limite = max(1, min(20, int(limite)))
    res = service.users().messages().list(userId="me", q=query, maxResults=limite).execute()
    items = []
    for item in res.get("messages", []):
        msg = service.users().messages().get(userId="me", id=item["id"], format="full").execute()
        payload = msg.get("payload", {})
        headers = payload.get("headers", [])
        date_raw = _header(headers, "Date")
        date_iso = date_raw
        if date_raw:
            try:
                date_iso = parsedate_to_datetime(date_raw).isoformat()
            except Exception:
                pass
        row = {
            "id": msg.get("id"),
            "thread_id": msg.get("threadId"),
            "from": _header(headers, "From"),
            "to": _header(headers, "To"),
            "subject": _header(headers, "Subject"),
            "date": date_iso,
            "snippet": msg.get("snippet", ""),
            "labels": msg.get("labelIds", []),
        }
        if incluir_corpo:
            row["body"] = _decode_body(payload)[:12000]
        items.append(row)
    return {"ok": True, "query": query, "emails": items, "quantidade": len(items)}
