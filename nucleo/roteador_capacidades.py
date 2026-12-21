# NETRUNNER OS v12.5 :: capability-routing-hotfix
"""Roteamento determinístico das capacidades rápidas do A.L.F.R.E.D.

Esta camada fica antes do LLM/orquestrador para comandos que não precisam de
raciocínio generativo: relógio local e pesquisa web. O objetivo é reduzir
latência e impedir que essas capacidades dependam do timeout do orquestrador.
"""
from __future__ import annotations

import os
import re
from typing import Any


_SEARCH_TERMS = (
    "pesquis", "pesquisa", "pesquise", "buscar", "busque", "procura", "procure",
    "internet", "na web", "web", "online", "site", "sites", "notícia", "noticias",
    "novidade", "novidades", "atualização", "atualizações", "atualizacoes", "fontes",
)
_TIME_TERMS = (
    "que horas", "qual a hora", "qual é a hora", "qual e a hora", "horário atual",
    "horario atual", "hora atual", "me diga a hora", "me fala a hora", "me fale a hora",
    "horas são", "horas sao", "hora agora", "agora são", "agora sao",
)
_NEWS_TERMS = ("notícia", "noticias", "novidade", "novidades", "atualizações", "atualizacoes", "últimas notícias", "ultimas noticias")


def _normalizar(texto: str) -> str:
    return " ".join((texto or "").strip().lower().split())


def _hora_local() -> str:
    try:
        from tempo_alfred import obter_data_hora_local
    except Exception:
        obter_data_hora_local = None
    if obter_data_hora_local is not None:
        try:
            valor = obter_data_hora_local()
            if isinstance(valor, dict):
                for chave in ("texto", "resposta", "data_hora", "datetime", "hora"):
                    if valor.get(chave):
                        return str(valor[chave]).strip()
            if valor:
                return str(valor).strip()
        except Exception:
            pass
    try:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        tz = os.environ.get("TZ", "America/Belem")
        agora = datetime.now(ZoneInfo(tz))
        return agora.strftime("Agora são %H:%M, em %d/%m/%Y.")
    except Exception:
        from datetime import datetime
        return datetime.now().strftime("Agora são %H:%M, em %d/%m/%Y.")


def _pesquisa_web(consulta: str, noticias: bool) -> str:
    try:
        from servicos.internet_alfred import pesquisar_noticias_web, pesquisar_e_aprofundar, pesquisar_internet
    except Exception as exc:
        raise RuntimeError(f"Módulo de pesquisa web indisponível: {exc}") from exc

    texto = (consulta or "").strip()
    if not texto:
        raise RuntimeError("Consulta de pesquisa vazia.")

    if noticias:
        resposta = pesquisar_noticias_web(texto, max_resultados=5)
    else:
        # O modo aprofundado já existente faz a busca e tenta ler páginas-fonte,
        # sem passar pelo orquestrador/LLM. Caímos para a busca simples se ele
        # estiver indisponível na versão instalada.
        try:
            resposta = pesquisar_e_aprofundar(texto)
        except TypeError:
            resposta = pesquisar_internet(texto, max_resultados=5)
        except Exception:
            resposta = pesquisar_internet(texto, max_resultados=5)

    resposta = str(resposta or "").strip()
    if not resposta:
        return "Não encontrei resultados para essa pesquisa."
    limite = max(2000, int(os.environ.get("ALFRED_CAPABILITY_RESULT_MAX_CHARS", "9000")))
    if len(resposta) > limite:
        resposta = resposta[:limite].rstrip() + "\n\n[resultado truncado pelo limite de transporte]"
    return resposta


def classificar_capacidade(texto: str) -> str | None:
    t = _normalizar(texto)
    if not t:
        return None
    if any(term in t for term in _TIME_TERMS):
        # Não confundir previsão meteorológica nem horário explicitamente pedido
        # para outra cidade/país com o relógio local.
        if any(k in t for k in ("clima", "tempo", "previsão", "previsao", "meteorolog")):
            return None
        local_cues = ("em casa", "aqui", "por aqui", "local", "daqui")
        external_location = re.search(r"\b(?:em|no|na)\s+[a-zà-ÿ][a-zà-ÿ -]{1,40}", t)
        if external_location and not any(cue in t for cue in local_cues):
            return None
        return "horario"
    if any(term in t for term in _SEARCH_TERMS):
        return "pesquisa_noticias" if any(term in t for term in _NEWS_TERMS) else "pesquisa"
    return None


def executar_capacidade(texto: str, origem: str = "desktop") -> dict[str, Any]:
    capacidade = classificar_capacidade(texto)
    if capacidade is None:
        return {"handled": False}

    try:
        if capacidade == "horario":
            resposta = _hora_local()
        else:
            consulta = (texto or "").strip()
            # Remove prefixos conversacionais sem destruir o assunto.
            consulta = re.sub(r"^(por favor[,:]?\s+)?", "", consulta, flags=re.I)
            consulta = re.sub(r"^(pesquise|pesquisa|buscar|busque|procure|procura)\s+(na\s+internet|na\s+web|na\s+rede|online)?\s*", "", consulta, flags=re.I)
            consulta = consulta.strip(" .,:;-") or texto
            resposta_bruta = _pesquisa_web(consulta, capacidade == "pesquisa_noticias")
            if capacidade == "pesquisa_noticias":
                resposta = f"Pesquisa web concluída para: {consulta}\n\n{resposta_bruta}"
            else:
                resposta = f"Pesquisa web concluída para: {consulta}\n\n{resposta_bruta}"
        return {
            "handled": True,
            "ok": True,
            "capacidade": capacidade,
            "origem": origem,
            "resposta": str(resposta).strip(),
        }
    except Exception as exc:
        return {
            "handled": True,
            "ok": False,
            "capacidade": capacidade,
            "origem": origem,
            "erro": f"Falha na capacidade {capacidade}: {exc}",
            "resposta": f"Não consegui concluir a capacidade {capacidade}: {exc}",
        }


# NETRUNNER OS v12.5.2 :: compatibility alias
def resolver_capacidade(texto: str) -> str | None:
    """Compatibilidade para consumidores que esperam resolver_capacidade()."""
    return classificar_capacidade(texto)


__all__ = ["classificar_capacidade", "resolver_capacidade", "executar_capacidade"]
