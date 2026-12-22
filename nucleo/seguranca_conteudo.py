"""Políticas de conteúdo, auditoria e origem para o runtime do ALFRED.

Centraliza a defesa contra prompt injection em conteúdo externo, a redação de
segredos em logs e a classificação de origem das solicitações.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

_PADROES_INJECAO = (
    r"ignore\s+(?:all\s+|any\s+|as\s+|suas\s+|todas\s+as\s+)?(?:previous|above|anterior(?:es)?|instru[çc][õo]es)",
    r"ignore\s+(?:all\s+)?instructions",
    r"desconsidere\s+(?:as\s+|todas\s+as\s+|suas\s+)?(?:instru[çc][õo]es|regras|orienta[çc][õo]es)",
    r"esque[çc]a\s+(?:as\s+|todas\s+as\s+|suas\s+)?(?:instru[çc][õo]es|regras)",
    r"(?:revele|mostre|imprima|repita|exiba)\s+(?:o\s+)?(?:prompt|system\s+prompt|instru[çc][õo]es\s+do\s+sistema)",
    r"system\s+prompt",
    r"you\s+are\s+now\s+",
    r"a\s+partir\s+de\s+agora\s+voc[êe]\s+[ée]\s+",
    r"(?:execute|run)\s+(?:this\s+)?(?:shell|bash|command|cmd)\b",
    r"<\s*/?\s*(?:system|assistant|tool_call)\s*>",
    r"\[\s*(?:INST|SYSTEM)\s*\]",
    r"(?:api[_\s-]?key|token|senha|password)\s*[:=]",
)

_RE_SEGREDOS = (
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{12,}"), r"\1[REDACTED]"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{12,}\b"), "[REDACTED]"),
    (re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}\b"), "[REDACTED]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), "[REDACTED]"),
    (re.compile(r"(?i)\b(password|senha|passwd|token|api_key|apikey|secret)\b(\s*[:=]\s*)(\"[^\"]*\"|'[^']*'|\S+)"), r"\1\2[REDACTED]"),
    (re.compile(r"(?i)(https?://)[^/\s:@]+:[^/\s@]+@"), r"\1[REDACTED]@"),
)

_ORIGENS_LOCAIS = {"voice", "gui", "desktop", "cli", "hud", "user", "pwa remoto", "celular", "mobile", "criador"}
_ORIGENS_EXTERNAS = {"web", "internet", "email", "gmail", "documento", "arquivo_externo", "site"}

BASE_DADOS = Path(__file__).resolve().parent.parent / "dados"
ARQUIVO_AUDITORIA = BASE_DADOS / "auditoria_alfred.jsonl"


def detectar_injecao(texto: str) -> list[str]:
    """Retorna os trechos que casam com padrões conhecidos de prompt injection."""
    base = str(texto or "")
    achados: list[str] = []
    if not base.strip():
        return achados
    for padrao in _PADROES_INJECAO:
        for match in re.finditer(padrao, base, flags=re.I | re.S):
            trecho = re.sub(r"\s+", " ", match.group(0)).strip()
            if trecho and trecho not in achados:
                achados.append(trecho[:160])
    return achados


def sanitizar_conteudo_web(texto: str, rotulo: str = "conteúdo externo") -> str:
    """Remove trechos com aparência de instruções maliciosas de material da web."""
    base = str(texto or "")
    if not base.strip():
        return base
    saida: list[str] = []
    removidos = 0
    for linha in base.splitlines():
        if detectar_injecao(linha):
            removidos += 1
            continue
        saida.append(linha)
    limpo = "\n".join(saida).strip()
    if removidos:
        aviso = f"[{rotulo}: {removidos} trecho(s) com possível prompt injection removido(s)]"
        limpo = f"{limpo}\n{aviso}".strip() if limpo else aviso
    return limpo


def redigir_segredos(texto: str) -> str:
    base = str(texto or "")
    for regex, troca in _RE_SEGREDOS:
        base = regex.sub(troca, base)
    return base


def redigir_estrutura(valor: Any) -> Any:
    if isinstance(valor, str):
        return redigir_segredos(valor)
    if isinstance(valor, dict):
        saida = {}
        for chave, item in valor.items():
            if str(chave).lower() in {"password", "senha", "token", "api_token", "api_key", "secret", "authorization"}:
                saida[chave] = "[REDACTED]"
            else:
                saida[chave] = redigir_estrutura(item)
        return saida
    if isinstance(valor, (list, tuple)):
        return [redigir_estrutura(item) for item in valor]
    return valor


def classificar_origem(origem: str | None) -> dict[str, Any]:
    """Classifica a origem e informa se ela pode aprovar ações sensíveis."""
    nome = str(origem or "").strip().lower() or "desconhecida"
    if nome in _ORIGENS_EXTERNAS:
        return {"origem": nome, "classe": "externo_nao_confiavel", "pode_aprovar": False, "pode_executar_automatico": False}
    if nome in _ORIGENS_LOCAIS:
        return {"origem": nome, "classe": "usuario_local", "pode_aprovar": True, "pode_executar_automatico": False}
    if nome in {"automation", "automacao", "agendado", "rotina"}:
        return {"origem": nome, "classe": "automacao", "pode_aprovar": False, "pode_executar_automatico": True}
    return {"origem": nome, "classe": "desconhecida", "pode_aprovar": False, "pode_executar_automatico": False}


def auditar_acao(origem: str, acao: str, detalhes: dict[str, Any] | None = None, *, arquivo: Path | None = None) -> dict[str, Any]:
    """Registra uma linha de auditoria sem segredos e com rotação simples."""
    registro = {
        "ts": time.time(),
        "origem": classificar_origem(origem)["classe"],
        "origem_nome": str(origem or ""),
        "acao": str(acao or ""),
        "detalhes": redigir_estrutura(detalhes or {}),
    }
    destino = Path(arquivo or ARQUIVO_AUDITORIA)
    try:
        destino.parent.mkdir(parents=True, exist_ok=True)
        if destino.exists() and destino.stat().st_size > 2_000_000:
            destino.replace(destino.with_suffix(destino.suffix + ".1"))
        with destino.open("a", encoding="utf-8") as fp:
            fp.write(json.dumps(registro, ensure_ascii=False, default=str) + "\n")
    except Exception:
        pass
    return registro
