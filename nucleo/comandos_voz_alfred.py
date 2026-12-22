"""Execução de comandos de terminal por voz com confirmação explícita.

Comandos são preparados em um estado pendente e só rodam após uma segunda fala
de confirmação, reduzindo o risco de erros de transcrição. Comandos destrutivos
ou de escalação de privilégio são bloqueados nessa via.
"""
from __future__ import annotations

import os
import re
import threading
import time
from typing import Any

_LOCK = threading.RLock()
_PENDENTE: dict[str, Any] | None = None

_PADROES_BLOQUEADOS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\brm\s+-[a-z]*[rf][a-z]*\b", re.I), "remoção recursiva/forçada de arquivos"),
    (re.compile(r"\b(?:mkfs|fdisk|parted|wipefs)\b", re.I), "formatação/particionamento de disco"),
    (re.compile(r"\bdd\s+if=", re.I), "escrita direta em dispositivo"),
    (re.compile(r"\b(?:shutdown|reboot|poweroff|halt)\b", re.I), "desligamento/reinicialização"),
    (re.compile(r"\binit\s+[06]\b", re.I), "desligamento/reinicialização"),
    (re.compile(r"\bsudo\b|\bsu\s+-|\bpkexec\b|\bdoas\b", re.I), "escalação de privilégio"),
    (re.compile(r"\b(?:passwd|useradd|userdel|usermod|visudo)\b", re.I), "alteração de usuários/senhas"),
    (re.compile(r"\b(?:iptables|nft|ufw\s+(?:disable|reset)|firewall-cmd)\b", re.I), "alteração de firewall"),
    (re.compile(r"\bcrontab\s+-r\b", re.I), "remoção de agendamentos"),
    (re.compile(r"\bchmod\s+-R\s+777\s+/", re.I), "permissão insegura na raiz"),
    (re.compile(r"\bchown\s+-R\b.*\s+/\s*$", re.I), "alteração de dono na raiz"),
    (re.compile(r">\s*/dev/(?:sd|nvme|hd)", re.I), "escrita direta em disco"),
    (re.compile(r":\s*\(\s*\)\s*\{", re.I), "fork bomb"),
    (re.compile(r"\b(?:curl|wget|base64)\b[^|\n]*\|\s*(?:ba|z|da)?sh\b", re.I), "execução de script baixado direto no shell"),
    (re.compile(r"\bnc\s+.*-e\b|\bncat\s+.*-e\b", re.I), "shell remoto"),
)


def _ttl() -> float:
    try:
        return max(15.0, min(float(os.environ.get("ALFRED_VOICE_CMD_TTL_S", "90")), 300.0))
    except Exception:
        return 90.0


def comando_bloqueado(comando: str) -> str:
    """Retorna o motivo do bloqueio, ou string vazia se o comando for permitido."""
    cmd = " ".join(str(comando or "").split())
    if not cmd:
        return "comando vazio"
    if len(cmd) > 600:
        return "comando muito longo"
    if any(ch in cmd for ch in ("\x00", "\n", "\r")):
        return "comando com quebra de linha/caractere de controle"
    for padrao, motivo in _PADROES_BLOQUEADOS:
        if padrao.search(cmd):
            return motivo
    return ""


def preparar_comando(comando: str, origem: str = "desktop") -> dict[str, Any]:
    global _PENDENTE
    cmd = str(comando or "").strip()
    if cmd.lower().startswith("comando "):
        cmd = cmd[8:].strip()
    if not cmd:
        return {"ok": False, "erro": "Informe o comando que deseja executar."}
    bloqueio = comando_bloqueado(cmd)
    if bloqueio:
        return {
            "ok": False,
            "erro": f"Comando bloqueado na via de voz por segurança ({bloqueio}). Use o terminal ou aprove pela interface.",
        }
    with _LOCK:
        _PENDENTE = {"comando": cmd, "origem": origem, "criado_em": time.time()}
    preview = cmd if len(cmd) <= 160 else cmd[:160] + "…"
    return {
        "ok": True,
        "pendente": True,
        "comando": cmd,
        "mensagem": f"Vou executar o comando: {preview}. Diga 'confirmar comando' para autorizar ou 'cancelar comando' para desistir.",
    }


def comando_pendente() -> dict[str, Any] | None:
    with _LOCK:
        return dict(_PENDENTE) if _PENDENTE else None


def cancelar_comando() -> dict[str, Any]:
    global _PENDENTE
    with _LOCK:
        tinha = _PENDENTE is not None
        _PENDENTE = None
    return {
        "ok": True,
        "mensagem": "Comando pendente cancelado." if tinha else "Não há comando pendente para cancelar.",
    }


def confirmar_comando(origem: str = "desktop") -> dict[str, Any]:
    global _PENDENTE
    with _LOCK:
        pend = dict(_PENDENTE) if _PENDENTE else None
        _PENDENTE = None
    if not pend:
        return {"ok": False, "erro": "Não há nenhum comando pendente. Peça para executar o comando primeiro."}
    if (time.time() - float(pend.get("criado_em", 0.0))) > _ttl():
        return {"ok": False, "erro": "O comando pendente expirou. Repita o pedido do comando."}
    cmd = str(pend.get("comando") or "")
    bloqueio = comando_bloqueado(cmd)
    if bloqueio:
        return {"ok": False, "erro": f"Comando bloqueado por segurança ({bloqueio})."}
    try:
        import ferramentas_alfred as fa
        from seguranca_alfred import executar_ferramenta
        resultado = str(executar_ferramenta(
            "executar_comando_sistema",
            {"executar_comando_sistema": fa.executar_comando_sistema},
            {"comando": cmd, "timeout": int(os.environ.get("ALFRED_VOICE_CMD_TIMEOUT_S", "20"))},
            aprovado=True,
        ) or "")
    except Exception as exc:
        return {"ok": False, "erro": f"Falha ao executar o comando: {exc}"}
    limite = 1400 if origem == "voice" else 4000
    if len(resultado) > limite:
        resultado = resultado[:limite].rstrip() + "\n... [saída truncada]"
    return {"ok": True, "comando": cmd, "resposta": resultado}


__all__ = [
    "comando_bloqueado",
    "preparar_comando",
    "confirmar_comando",
    "cancelar_comando",
    "comando_pendente",
]
