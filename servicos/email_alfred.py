from __future__ import annotations

import base64
import json
import os
import re
from email.header import Header
from email.message import Message
from email.mime.text import MIMEText
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

BASE = Path(os.environ.get("ALFRED_BASE", Path(__file__).resolve().parent.parent))
EMAIL_DIR = BASE / "dados" / "email"
CLIENT_SECRET = EMAIL_DIR / "google_client_secret.json"
TOKEN_FILE = EMAIL_DIR / "token.json"
SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
SCOPE_RASCUNHOS = "https://www.googleapis.com/auth/gmail.compose"


def escopos_email() -> list[str]:
    escopos = list(SCOPES)
    if os.environ.get("ALFRED_EMAIL_ALLOW_DRAFTS", "0") == "1":
        escopos.append(SCOPE_RASCUNHOS)
    return escopos


def status_email() -> dict[str, Any]:
    return {
        "provedor": "gmail",
        "client_secret": CLIENT_SECRET.exists(),
        "token": TOKEN_FILE.exists(),
        "configurado": CLIENT_SECRET.exists() and TOKEN_FILE.exists(),
        "escopo": SCOPES[0],
        "rascunhos_habilitados": os.environ.get("ALFRED_EMAIL_ALLOW_DRAFTS", "0") == "1",
    }


def _service(escopos: list[str] | None = None):
    escopos = escopos or SCOPES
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
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), escopos)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    if not creds or not creds.valid:
        if not CLIENT_SECRET.exists():
            raise RuntimeError(f"OAuth client ausente: {CLIENT_SECRET}")
        flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET), escopos)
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


# --------------------------------------------------------------------------- #
# Triagem e rascunhos (com confirmação explícita)
# --------------------------------------------------------------------------- #
_PRIORIDADE_ALTA = re.compile(r"\b(urgente|asap|prazo|hoje|agora|atrasad|venc|fatura|boleto|contrato|confirma[çc][ãa]o|importante|action required)\b", re.I)
_CATEGORIAS = (
    ("Promoções", re.compile(r"\b(promo[çc][ãa]o|oferta|desconto|newsletter|cupom|sale|imperd[íi]vel|marketing)\b", re.I)),
    ("Financeiro", re.compile(r"\b(boleto|fatura|pagamento|pix|banco|extrato|nota fiscal|cobran[çc]a|d[ée]bito)\b", re.I)),
    ("Trabalho/Estudo", re.compile(r"\b(reuni[ãa]o|projeto|prazo|relat[óo]rio|aula|prova|trabalho|equipe|cliente|contrato|briefing)\b", re.I)),
)


def _categorizar_email(email: dict[str, Any]) -> tuple[str, str]:
    texto = f"{email.get('subject', '')} {email.get('snippet', '')} {email.get('body', '')[:500]}"
    labels = {str(l).upper() for l in email.get("labels", [])}
    for nome, padrao in _CATEGORIAS:
        if padrao.search(texto) or (nome == "Promoções" and "CATEGORY_PROMOTIONS" in labels):
            prioridade = "alta" if _PRIORIDADE_ALTA.search(texto) or "IMPORTANT" in labels or "STARRED" in labels else "normal"
            return nome, prioridade
    prioridade = "alta" if _PRIORIDADE_ALTA.search(texto) or "IMPORTANT" in labels or "STARRED" in labels else "normal"
    return "Geral", prioridade


def resumir_emails(query: str = "in:inbox newer_than:7d", limite: int = 8) -> dict[str, Any]:
    """Triagem local: categoriza, prioriza e resume e-mails sem enviar nada."""
    try:
        dados = ler_emails(query=query, limite=limite, incluir_corpo=True)
    except Exception as exc:
        return {"ok": False, "erro": str(exc), "emails": [], "resumo": ""}
    if not dados.get("ok"):
        return dados
    categorias: dict[str, list[dict[str, Any]]] = {}
    urgentes: list[dict[str, Any]] = []
    linhas = []
    itens = []
    for e in dados.get("emails", []):
        categoria, prioridade = _categorizar_email(e)
        resumo_curto = re.sub(r"\s+", " ", str(e.get("snippet") or e.get("body") or "")).strip()[:180]
        item = {
            "id": e.get("id"), "de": e.get("from", ""), "assunto": e.get("subject") or "(sem assunto)",
            "data": e.get("date", ""), "categoria": categoria, "prioridade": prioridade,
            "resumo": resumo_curto,
        }
        itens.append(item)
        categorias.setdefault(categoria, []).append(item)
        if prioridade == "alta":
            urgentes.append(item)
        linhas.append(f"[{categoria}{' / URGENTE' if prioridade == 'alta' else ''}] {item['de']} — {item['assunto']}: {resumo_curto}")
    total = len(itens)
    texto = f"{total} e-mail(s) analisado(s). {len(urgentes)} urgente(s).\n" + "\n".join(linhas) if total else "Nenhum e-mail encontrado no período."
    return {
        "ok": True, "query": query, "quantidade": total, "urgentes": urgentes,
        "por_categoria": {k: len(v) for k, v in categorias.items()}, "emails": itens, "resumo": texto,
    }


def _validar_email(endereco: str) -> bool:
    return bool(re.match(r"^[^@\s<>()\[\],;:]+@[^@\s<>()\[\],;:]+\.[A-Za-z]{2,}$", str(endereco or "").strip()))


def _montar_mensagem_mime(para: str, assunto: str, corpo: str, cc: str = "", responder_a: str = "") -> Message:
    msg = MIMEText(str(corpo or ""), "plain", "utf-8")
    msg["To"] = para
    msg["Subject"] = str(Header(str(assunto or "(sem assunto)"), "utf-8"))
    if cc:
        msg["Cc"] = cc
    if responder_a:
        msg["In-Reply-To"] = responder_a
        msg["References"] = responder_a
    return msg


def criar_rascunho_email(para: str, assunto: str, corpo: str, *, confirmar: bool = False, cc: str = "") -> dict[str, Any]:
    """Cria rascunho no Gmail somente com confirmação e flag de ambiente habilitada."""
    destinos = [p.strip() for p in str(para or "").replace(";", ",").split(",") if p.strip()]
    if not destinos or not all(_validar_email(d) for d in destinos):
        return {"ok": False, "erro": "Endereço de e-mail inválido.", "rascunho": None}
    if cc:
        ccs = [p.strip() for p in str(cc).replace(";", ",").split(",") if p.strip()]
        if not all(_validar_email(d) for d in ccs):
            return {"ok": False, "erro": "Endereço em Cc inválido.", "rascunho": None}
    rascunho = {
        "para": ", ".join(destinos),
        "cc": cc,
        "assunto": str(assunto or "").strip() or "(sem assunto)",
        "corpo": str(corpo or "").strip(),
    }
    if not rascunho["corpo"]:
        return {"ok": False, "erro": "Corpo do e-mail vazio.", "rascunho": None}
    if not confirmar:
        return {
            "ok": True, "requer_confirmacao": True, "enviado": False, "criado": False,
            "rascunho": rascunho,
            "mensagem": f"Rascunho pronto para {rascunho['para']} — '{rascunho['assunto']}'. Confirme explicitamente para salvar no Gmail.",
        }
    if os.environ.get("ALFRED_EMAIL_ALLOW_DRAFTS", "0") != "1":
        return {
            "ok": False, "bloqueado": True, "criado": False, "rascunho": rascunho,
            "erro": "Criação de rascunhos desabilitada. Defina ALFRED_EMAIL_ALLOW_DRAFTS=1 e reautorize o Gmail com escopo gmail.compose.",
        }
    try:
        service = _service(escopos_email())
        mime = _montar_mensagem_mime(rascunho["para"], rascunho["assunto"], rascunho["corpo"], cc=cc)
        raw = base64.urlsafe_b64encode(mime.as_bytes()).decode("ascii")
        res = service.users().drafts().create(userId="me", body={"message": {"raw": raw}}).execute()
        return {"ok": True, "criado": True, "enviado": False, "rascunho": rascunho, "draft_id": res.get("id"), "mensagem": res.get("message", {})}
    except Exception as exc:
        return {"ok": False, "criado": False, "rascunho": rascunho, "erro": f"Falha ao criar rascunho: {exc}"}


def preparar_rascunho_email(para: str, assunto: str, corpo: str, cc: str = "") -> dict[str, Any]:
    """Sempre retorna prévia sem efeito externo (usar criar_rascunho_email para confirmar)."""
    return criar_rascunho_email(para, assunto, corpo, confirmar=False, cc=cc)
