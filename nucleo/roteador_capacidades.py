# NETRUNNER OS v12.8 :: capability-routing + pesquisa sintetizada
"""Roteamento determinístico das capacidades rápidas do A.L.F.R.E.D.

Esta camada fica antes do LLM/orquestrador para comandos que não precisam de
raciocínio generativo: relógio local e pesquisa web. A pesquisa web retorna uma
resposta curta e fundamentada em fontes, adequada ao chat e ao Voice Link.
"""
from __future__ import annotations

import os
import re
from typing import Any


_SEARCH_TERMS = (
    "pesquis", "pesquisa", "pesquise", "buscar", "busque", "procura", "procure",
    "investigue", "investigar", "internet", "na web", "web", "online", "site",
    "sites", "notícia", "noticia", "notícias", "noticias", "novidade", "novidades",
    "atualização", "atualizações", "atualizacao", "atualizacoes", "fontes",
    "wikipedia", "google", "o que é", "o que e", "quem é", "quem e",
    "como funciona", "qual a diferença", "qual a diferenca", "me explique",
    "me explica", "explique", "definição de", "definicao de", "significado de",
    "me fale sobre", "fale sobre", "estude sobre", "estudar sobre",
)
_TIME_TERMS = (
    "que horas", "qual a hora", "qual é a hora", "qual e a hora", "horário atual",
    "horario atual", "hora atual", "me diga a hora", "me fala a hora", "me fale a hora",
    "horas são", "horas sao", "hora agora", "agora são", "agora sao",
)
_NEWS_TERMS = (
    "notícia", "noticia", "noticias", "notícias", "novidade", "novidades",
    "atualizações", "atualizacoes", "últimas notícias", "ultimas noticias",
    "últimas", "ultimas", "hoje",
)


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


def _extrair_consulta(texto: str) -> str:
    t = " ".join((texto or "").strip().split())
    if not t:
        return ""
    t = re.sub(r"^(?:(?:olá|ola|oi|ei|alô|alo)[,\s]+)?alfred[,\s!.:;-]*", "", t, flags=re.I)
    t = re.sub(r"^(?:por favor|pode me dizer|você pode|voce pode|me ajuda a|me ajude a)[,\s:]+", "", t, flags=re.I)
    t = re.sub(
        r"^(?:pesquise|pesquisar|pesquisa|busque|buscar|procure|procurar|investigue|investigar|"
        r"estude|estudar|veja|verifique|consulte|consultar)\s+",
        "",
        t,
        flags=re.I,
    )
    t = re.sub(r"^(?:me\s+)?(?:explique|explica|fale|diga)\s+(?:sobre\s+|a respeito de\s+|acerca de\s+)?", "", t, flags=re.I)
    t = re.sub(r"^(?:na\s+internet|na\s+web|na\s+rede|online|no\s+google)\s+", "", t, flags=re.I)
    t = re.sub(r"^(?:sobre|a\s+respeito\s+de|acerca\s+de)\s+", "", t, flags=re.I)
    t = re.sub(r"\s+(?:na\s+internet|na\s+web|online|para\s+mim)$", "", t, flags=re.I)
    return t.strip(" .,:;-") or texto.strip()


def _resumir_resultados(consulta: str, bruto: str, para_voz: bool = False) -> str:
    material = str(bruto or "").strip()
    if not material:
        return "Não encontrei resultados suficientes na web para responder com segurança."
    try:
        from pesquisa_web_alfred import sintetizar_resposta_web
        return sintetizar_resposta_web(
            consulta,
            material,
            noticias=("Notícias recentes" in material),
            para_voz=para_voz,
        )
    except Exception:
        limite = 1400 if para_voz else 3000
        if len(material) > limite:
            material = material[:limite].rstrip() + "…"
        return material


def _pesquisa_web(consulta: str, noticias: bool, para_voz: bool = False) -> str:
    texto = (consulta or "").strip()
    if not texto:
        raise RuntimeError("Consulta de pesquisa vazia.")

    bruto = ""
    try:
        import ferramentas_alfred as _ft
    except Exception:
        _ft = None
    if _ft is not None:
        try:
            if noticias and hasattr(_ft, "pesquisar_noticias_web"):
                bruto = str(_ft.pesquisar_noticias_web(texto, max_resultados=6) or "")
            elif not noticias and hasattr(_ft, "pesquisar_e_aprofundar"):
                bruto = str(_ft.pesquisar_e_aprofundar(texto) or "")
        except Exception:
            bruto = ""
    if not bruto:
        try:
            from internet_alfred import pesquisar_e_aprofundar, pesquisar_internet, pesquisar_noticias_web
        except Exception:
            from servicos.internet_alfred import pesquisar_e_aprofundar, pesquisar_internet, pesquisar_noticias_web
        if noticias:
            bruto = pesquisar_noticias_web(texto, max_resultados=6)
        else:
            try:
                bruto = pesquisar_e_aprofundar(texto)
            except Exception:
                bruto = pesquisar_internet(texto, max_resultados=6)

    bruto = str(bruto or "").strip()
    if not bruto:
        return "Não encontrei resultados para essa pesquisa."
    if para_voz:
        try:
            return _resumir_resultados(texto, bruto, para_voz=True)
        except TypeError:
            return _resumir_resultados(texto, bruto)
    return _resumir_resultados(texto, bruto)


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
    try:
        from diagnostico_pc_alfred import parece_pedido_diagnostico_pc
        if parece_pedido_diagnostico_pc(texto):
            return "diagnostico_pc"
    except Exception:
        pass
    if any(term in t for term in _SEARCH_TERMS):
        if any(term in t for term in _NEWS_TERMS):
            return "pesquisa_noticias"
        return "pesquisa"
    return None


def resolver_capacidade(texto: str) -> dict[str, Any] | None:
    """Resolve a capacidade e devolve metadados estruturados (contrato v12.4+)."""
    capacidade = classificar_capacidade(texto)
    if capacidade is None:
        return None
    consulta = _extrair_consulta(texto) if capacidade != "horario" else (texto or "").strip()
    if capacidade == "horario":
        return {"capacidade": "horario_atual", "tipo": "local", "consulta": consulta}
    if capacidade == "diagnostico_pc":
        return {"capacidade": "diagnostico_pc", "tipo": "local", "consulta": (texto or "").strip()}
    tipo = "noticias" if capacidade == "pesquisa_noticias" else "geral"
    return {"capacidade": "pesquisa_web", "tipo": tipo, "consulta": consulta or (texto or "").strip()}


def executar_capacidade(texto: str, origem: str | dict[str, Any] = "desktop") -> dict[str, Any]:
    info: dict[str, Any] | None
    if isinstance(origem, dict):
        info = dict(origem)
        origem_nome = str(info.get("origem") or "desktop")
    else:
        origem_nome = str(origem or "desktop")
        info = resolver_capacidade(texto)
    if not info:
        return {"handled": False}

    tipo_cap = str(info.get("capacidade") or "")
    consulta = str(info.get("consulta") or "").strip() or _extrair_consulta(texto)
    eh_horario = tipo_cap in {"horario", "horario_atual"}
    eh_diag_pc = tipo_cap in {"diagnostico_pc", "diagnosticar_pc", "diagnostico"} and str(info.get("tipo") or "") == "local"
    eh_noticias = tipo_cap in {"pesquisa_noticias", "noticias"} or info.get("tipo") == "noticias"
    publica = "horario_atual" if eh_horario else ("diagnostico_pc" if eh_diag_pc else "pesquisa_web")
    legado = "horario" if eh_horario else ("diagnostico_pc" if eh_diag_pc else ("pesquisa_noticias" if eh_noticias else "pesquisa"))

    try:
        if eh_horario:
            resposta = _hora_local()
        elif eh_diag_pc:
            from diagnostico_pc_alfred import formatar_diagnostico_pc
            resposta = formatar_diagnostico_pc()
        else:
            resposta_bruta = _pesquisa_web(consulta, eh_noticias, para_voz=(origem_nome == "voice"))
            resposta = str(resposta_bruta or "").strip()
            limite = max(2000, int(os.environ.get("ALFRED_CAPABILITY_RESULT_MAX_CHARS", "9000")))
            if len(resposta) > limite:
                resposta = resposta[:limite].rstrip() + "\n\n[resultado truncado pelo limite de transporte]"
        return {
            "handled": True,
            "ok": True,
            "capacidade": legado,
            "capacidade_publica": publica,
            "tipo": "noticias" if eh_noticias else ("local" if (eh_horario or eh_diag_pc) else "geral"),
            "consulta": consulta,
            "origem": origem_nome,
            "resposta": str(resposta).strip(),
        }
    except Exception as exc:
        return {
            "handled": True,
            "ok": False,
            "capacidade": legado,
            "capacidade_publica": publica,
            "tipo": "noticias" if eh_noticias else ("local" if (eh_horario or eh_diag_pc) else "geral"),
            "consulta": consulta,
            "origem": origem_nome,
            "erro": f"Falha na capacidade {legado}: {exc}",
            "resposta": f"Não consegui concluir a capacidade {legado}: {exc}",
        }


__all__ = [
    "classificar_capacidade",
    "resolver_capacidade",
    "executar_capacidade",
    "extrair_consulta_pesquisa",
]


def extrair_consulta_pesquisa(texto: str) -> str:
    return _extrair_consulta(texto)
