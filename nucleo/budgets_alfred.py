"""Perfis de desempenho e orçamentos por tarefa do ALFRED.

Perfis ajustam variáveis de ambiente já consumidas pelos módulos existentes,
sem alterar a interface visual nem a arquitetura residente.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from armazenamento_alfred import trava_armazenamento

ARQUIVO_PERFIL = Path(
    os.environ.get(
        "ALFRED_PERFIL_FILE",
        str(Path(__file__).resolve().parent.parent / "dados" / "runtime" / "perfil_desempenho.json"),
    )
)
_PERFIL_CARREGADO: dict[str, Any] | None = None


def _perfil_salvo() -> dict[str, Any]:
    global _PERFIL_CARREGADO
    if _PERFIL_CARREGADO is not None:
        return _PERFIL_CARREGADO
    _PERFIL_CARREGADO = {}
    try:
        with trava_armazenamento(ARQUIVO_PERFIL):
            if ARQUIVO_PERFIL.exists():
                dados = json.loads(ARQUIVO_PERFIL.read_text(encoding="utf-8"))
                if isinstance(dados, dict):
                    _PERFIL_CARREGADO = dados
    except Exception:
        pass
    return _PERFIL_CARREGADO


def _salvar_perfil_salvo(chave: str) -> None:
    global _PERFIL_CARREGADO
    _PERFIL_CARREGADO = {"perfil": chave}
    try:
        with trava_armazenamento(ARQUIVO_PERFIL):
            ARQUIVO_PERFIL.parent.mkdir(parents=True, exist_ok=True)
            tmp = ARQUIVO_PERFIL.with_suffix(".tmp")
            tmp.write_text(json.dumps({"perfil": chave}, ensure_ascii=False), encoding="utf-8")
            tmp.replace(ARQUIVO_PERFIL)
    except Exception:
        pass

PERFIS: dict[str, dict[str, Any]] = {
    "economico": {
        "ALFRED_STT_MODEL": "tiny",
        "ALFRED_STT_BEAM_SIZE": "1",
        "ALFRED_NUM_CTX": "3072",
        "ALFRED_FAST_CTX": "2048",
        "ALFRED_FAST_PREDICT": "80",
        "ALFRED_AGENT_MAX_ROUNDS": "2",
        "ALFRED_RESEARCH_PAGES": "2",
        "ALFRED_RESEARCH_RESULTS": "4",
        "ALFRED_TTS_MAX_CHARS": "160",
        "ALFRED_MAX_WORKERS": "2",
    },
    "padrao": {
        "ALFRED_STT_MODEL": "base",
        "ALFRED_STT_BEAM_SIZE": "1",
        "ALFRED_NUM_CTX": "4096",
        "ALFRED_FAST_CTX": "3072",
        "ALFRED_FAST_PREDICT": "96",
        "ALFRED_AGENT_MAX_ROUNDS": "4",
        "ALFRED_RESEARCH_PAGES": "4",
        "ALFRED_RESEARCH_RESULTS": "6",
        "ALFRED_TTS_MAX_CHARS": "180",
        "ALFRED_MAX_WORKERS": "2",
    },
    "turbo": {
        "ALFRED_STT_MODEL": "base",
        "ALFRED_STT_BEAM_SIZE": "2",
        "ALFRED_NUM_CTX": "8192",
        "ALFRED_FAST_CTX": "4096",
        "ALFRED_FAST_PREDICT": "160",
        "ALFRED_AGENT_MAX_ROUNDS": "6",
        "ALFRED_RESEARCH_PAGES": "6",
        "ALFRED_RESEARCH_RESULTS": "8",
        "ALFRED_TTS_MAX_CHARS": "220",
        "ALFRED_MAX_WORKERS": "3",
    },
}

ORCAMENTOS_TAREFA: dict[str, dict[str, Any]] = {
    "chat_rapido": {"timeout_s": 12.0, "num_ctx": 2048, "num_predict": 96, "max_rounds": 0, "max_fontes": 0},
    "pesquisa": {"timeout_s": 25.0, "num_ctx": 4096, "num_predict": 320, "max_rounds": 2, "max_fontes": 4},
    "pesquisa_profunda": {"timeout_s": 40.0, "num_ctx": 4096, "num_predict": 520, "max_rounds": 3, "max_fontes": 6},
    "programacao": {"timeout_s": 35.0, "num_ctx": 8192, "num_predict": 700, "max_rounds": 2, "max_fontes": 0},
    "ferramentas": {"timeout_s": 30.0, "num_ctx": 4096, "num_predict": 420, "max_rounds": 4, "max_fontes": 2},
    "voz": {"timeout_s": 20.0, "num_ctx": 3072, "num_predict": 220, "max_rounds": 1, "max_fontes": 2},
}


def perfil_atual() -> str:
    nome = (os.environ.get("ALFRED_PERFIL") or _perfil_salvo().get("perfil") or "padrao").strip().lower()
    if nome == "auto":
        return "economico" if os.environ.get("ALFRED_GAMING_ATIVO") == "1" else "padrao"
    return nome if nome in PERFIS else "padrao"


def obter_perfil(nome: str | None = None) -> dict[str, Any]:
    chave = (nome or perfil_atual()).strip().lower()
    if chave not in PERFIS:
        chave = "padrao"
    dados = dict(PERFIS[chave])
    for k in list(dados):
        if k in os.environ and os.environ[k] != "":
            dados[k] = os.environ[k]
    return {"nome": chave, "valores": dados}


def aplicar_perfil(nome: str) -> dict[str, Any]:
    """Aplica o perfil no processo atual e persiste em os.environ."""
    chave = (nome or "padrao").strip().lower()
    if chave not in PERFIS:
        return {"ok": False, "erro": f"Perfil desconhecido: {nome}", "perfis": sorted(PERFIS)}
    for k, v in PERFIS[chave].items():
        os.environ[k] = str(v)
    os.environ["ALFRED_PERFIL"] = chave
    _salvar_perfil_salvo(chave)
    return {"ok": True, "perfil": chave, "valores": dict(PERFIS[chave])}


def orcamento_tarefa(tipo: str) -> dict[str, Any]:
    base = dict(ORCAMENTOS_TAREFA.get(tipo, ORCAMENTOS_TAREFA["ferramentas"]))
    perfil = obter_perfil()["valores"]
    if tipo in {"chat_rapido", "voz"}:
        base["num_ctx"] = min(int(base["num_ctx"]), int(perfil.get("ALFRED_FAST_CTX", base["num_ctx"])))
    else:
        base["num_ctx"] = min(int(base["num_ctx"]), int(perfil.get("ALFRED_NUM_CTX", base["num_ctx"])))
    if "max_rounds" in base:
        base["max_rounds"] = min(int(base["max_rounds"]), int(perfil.get("ALFRED_AGENT_MAX_ROUNDS", base["max_rounds"])))
    if tipo in {"pesquisa", "pesquisa_profunda"}:
        base["max_fontes"] = min(int(base["max_fontes"]), int(perfil.get("ALFRED_RESEARCH_PAGES", base["max_fontes"])))
    base["tipo"] = tipo
    return base


def estimar_tokens(texto: str) -> int:
    return max(0, len(str(texto or "")) // 4)


def limitar_contexto(texto: str, max_chars: int = 8000) -> str:
    """Mantém início e fim de um texto longo dentro do orçamento de caracteres."""
    base = str(texto or "")
    if max_chars <= 0 or len(base) <= max_chars:
        return base
    marca = "\n[... contexto reduzido pelo orçamento ...]\n"
    util = max(80, max_chars - len(marca))
    inicio = int(util * 0.65)
    fim = util - inicio
    return base[:inicio].rstrip() + marca + base[-fim:].lstrip()
