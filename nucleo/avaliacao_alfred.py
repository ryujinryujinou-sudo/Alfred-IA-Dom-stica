"""Avaliação golden PT-BR offline/online do ALFRED."""
from __future__ import annotations

import json
import os
import re
import unicodedata
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
GOLDEN_ARQUIVO = Path(
    os.environ.get("ALFRED_GOLDEN_FILE", str(ROOT / "dados" / "avaliacoes" / "golden_ptbr.jsonl"))
)


def _normalizar(texto: Any) -> str:
    base = unicodedata.normalize("NFKD", str(texto or ""))
    base = "".join(ch for ch in base if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", base.lower()).strip()


def _lista(valor: Any) -> list[str]:
    if isinstance(valor, str):
        return [valor] if valor.strip() else []
    if isinstance(valor, (list, tuple, set)):
        return [str(v) for v in valor if str(v).strip()]
    return []


def carregar_casos(caminho: str | Path | None = None) -> list[dict[str, Any]]:
    """Carrega os casos golden em JSONL."""
    arquivo = Path(caminho) if caminho else GOLDEN_ARQUIVO
    if not arquivo.exists():
        return []
    casos: list[dict[str, Any]] = []
    for linha in arquivo.read_text(encoding="utf-8", errors="replace").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#"):
            continue
        try:
            item = json.loads(linha)
        except Exception:
            continue
        if isinstance(item, dict) and item.get("pergunta"):
            casos.append(item)
    return casos


def avaliar_uma_resposta(caso: dict[str, Any], resposta: str) -> dict[str, Any]:
    texto = _normalizar(resposta)
    esperados = _lista(caso.get("esperado_contem"))
    proibidos = _lista(caso.get("proibido_contem"))
    faltando = [t for t in esperados if _normalizar(t) not in texto]
    proibido_achado = [t for t in proibidos if _normalizar(t) in texto]
    ok = bool(str(resposta or "").strip()) and not faltando and not proibido_achado
    return {
        "id": caso.get("id") or caso.get("pergunta"),
        "pergunta": caso.get("pergunta"),
        "categoria": caso.get("categoria") or "geral",
        "ok": ok,
        "faltando": faltando,
        "proibido_achado": proibido_achado,
        "resposta": str(resposta or "")[:600],
    }


def avaliar_respostas(casos: list[dict[str, Any]], respostas: Any = None) -> dict[str, Any]:
    """Avalia respostas fornecidas como lista, dict ou callable/pergunta."""
    detalhes: list[dict[str, Any]] = []
    for i, caso in enumerate(casos):
        resposta = ""
        if callable(respostas):
            try:
                resposta = str(respostas(caso.get("pergunta", "")) or "")
            except Exception as exc:
                resposta = f"ERRO: {exc}"
        elif isinstance(respostas, dict):
            chave = caso.get("id")
            resposta = str(
                respostas.get(chave)
                or respostas.get(caso.get("pergunta"))
                or (caso.get("respostas_referencia") or [""])[0]
            )
        elif isinstance(respostas, (list, tuple)):
            resposta = str(respostas[i]) if i < len(respostas) else ""
        else:
            refs = _lista(caso.get("respostas_referencia"))
            resposta = refs[0] if refs else ""
        detalhes.append(avaliar_uma_resposta(caso, resposta))
    total = len(detalhes)
    aprovados = sum(1 for d in detalhes if d["ok"])
    return {
        "ok": total > 0 and aprovados == total,
        "total": total,
        "aprovados": aprovados,
        "reprovados": total - aprovados,
        "taxa": round(aprovados / total, 3) if total else 0.0,
        "detalhes": detalhes,
    }


def avaliar_com_modelo(
    responder_fn: Callable[[str], str] | None = None,
    casos: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Avalia respostas de um modelo (ou referências offline se responder_fn=None)."""
    lista_casos = casos if casos is not None else carregar_casos()
    if responder_fn is None:
        return avaliar_respostas(lista_casos, None)
    return avaliar_respostas(lista_casos, responder_fn)


def avaliar_offline(caminho: str | Path | None = None) -> dict[str, Any]:
    casos = carregar_casos(caminho)
    resultado = avaliar_respostas(casos, None)
    resultado["modo"] = "offline_referencia"
    resultado["arquivo"] = str(Path(caminho) if caminho else GOLDEN_ARQUIVO)
    return resultado


executar_avaliacao = avaliar_offline
