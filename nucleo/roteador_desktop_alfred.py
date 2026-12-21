from __future__ import annotations

import re
from typing import Any


def _norm(texto: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", texto or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", re.sub(r"[^a-zA-Z0-9@._:/+-]+", " ", s.lower())).strip()


def interpretar_comando_rapido(texto: str) -> dict[str, Any] | None:
    """Roteia comandos cotidianos sem chamar LLM."""
    original = (texto or "").strip()
    norm = _norm(original)
    if not norm:
        return None
    norm = re.sub(r"^(?:ola|alo),? alfred[, ]*", "", norm).strip()
    norm = re.sub(r"^alfred[, ]*", "", norm).strip()

    m = re.match(r"^(?:abra|abrir|abre|inicie|iniciar|inicia|execute|executa) (?:o |a )?(.+)$", norm)
    if m:
        return {"acao": "abrir_aplicativo", "nome": m.group(1).strip()}

    m = re.match(r"^(?:abra|abre|abrir) (https?://\S+)$", norm)
    if m:
        return {"acao": "abrir_url", "url": m.group(1)}

    if any(p in norm for p in (
        "leia meus emails", "leia meus e mails", "leia meus e-mails", "ler meus emails", "ler meus e-mails", "ver meus emails",
        "tem email novo", "tenho email novo", "novos emails", "meus emails",
    )):
        return {"acao": "ler_emails"}

    if norm in {"ativar modo jogo", "modo jogo", "modo gaming", "ativar modo gaming", "pause o alfred para jogar"}:
        return {"acao": "gaming", "enabled": True}
    if norm in {"desativar modo jogo", "desligar modo jogo", "sair do modo jogo", "modo normal"}:
        return {"acao": "gaming", "enabled": False}

    if any(p in norm for p in ("status do alfred", "status do sistema", "como esta o alfred", "como está o alfred")):
        return {"acao": "status"}

    if norm in {"ativar wake word", "ativar palavra de ativacao", "ativar palavra de ativação"}:
        return {"acao": "wake", "enabled": True}
    if norm in {"desativar wake word", "desativar palavra de ativacao", "desativar palavra de ativação"}:
        return {"acao": "wake", "enabled": False}

    return None
