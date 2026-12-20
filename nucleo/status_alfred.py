"""Estados conversacionais para a UI do ALFRED."""
from __future__ import annotations

STATUS = {
    "pensando": "ALFRED está pensando…",
    "estruturando": "ALFRED está estruturando…",
    "pesquisando": "ALFRED está pesquisando na internet…",
    "lendo": "ALFRED está lendo as fontes…",
    "sintetizando": "ALFRED está sintetizando os resultados…",
    "ferramentas": "ALFRED está usando ferramentas…",
    "programacao": "ALFRED está analisando o código…",
    "voz": "ALFRED está preparando a resposta de voz…",
    "concluido": "ALFRED está pronto.",
    "erro": "ALFRED encontrou um problema.",
}


def texto(estado: str, detalhe: str = "") -> str:
    base = STATUS.get(estado, "ALFRED está processando…")
    return f"{base} {detalhe}".strip()
