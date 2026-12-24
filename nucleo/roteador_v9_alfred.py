"""Rotas determinísticas do ALFRED v13.0 (compatibilidade v9): memória, pesquisa profunda, monitores, agenda,
e-mail, documentos, perfil e diagnóstico. Sempre retorna ``handled``."""
from __future__ import annotations

import re
import sys
import unicodedata
from typing import Any


def _norm(texto: str) -> str:
    base = unicodedata.normalize("NFKD", str(texto or ""))
    base = "".join(ch for ch in base if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", base.lower()).strip()


def _sem_wake(texto: str) -> str:
    return re.sub(r"^(?:ol[aá]|oi|ei|alfred)\s*[,!.:;-]?\s*", "", str(texto or "").strip(), flags=re.I).strip()


def _resp(ok: bool, resposta: str, roteamento: str, **extra: Any) -> dict[str, Any]:
    return {"handled": True, "ok": bool(ok), "resposta": resposta, "roteamento": roteamento, **extra}


def _memoria(texto: str) -> dict[str, Any] | None:
    t = _sem_wake(texto)
    norm = _norm(t)
    m = re.match(r"^(?:lembre(?:-se)?|lembra|memorize|memoriza|guarde|guarda|anote|anota)\s+(?:que\s+|isto[: ]+|isso[: ]+)?(.+)$", t, flags=re.I)
    if m and not re.match(r"^me lembre", norm):
        conteudo = m.group(1).strip(" .,")
        if len(conteudo) >= 3:
            from v9_tools import memorizar_contexto
            return _resp(True, memorizar_contexto(conteudo, escopo="long_term"), "memoria_salvar")
    m = re.match(r"^(?:o que (?:voce|você) (?:lembra|sabe)|busque na mem(?:o|ó)ria|buscar na mem(?:o|ó)ria|consulte a mem(?:o|ó)ria|lembra (?:de|sobre))\s*(?:sobre\s+|de\s+|a\s+)?(.+)$", t, flags=re.I)
    if m:
        from v9_tools import buscar_memoria
        return _resp(True, buscar_memoria(m.group(1).strip(" ?."), limite=5), "memoria_buscar")
    if norm in {"minha memória", "minha memoria", "status da memória", "status da memoria", "estado da memória"}:
        from v9_tools import status_memoria
        return _resp(True, status_memoria(), "memoria_status")
    m = re.match(r"^(?:esque[cç]a|esquecer|apague da mem[oó]ria|remova da mem[oó]ria)\s+(?:a mem[oó]ria\s+)?(.+)$", t, flags=re.I)
    if m:
        from v9_tools import esquecer_memoria
        res = esquecer_memoria(consulta=m.group(1).strip(" ?."))
        return _resp(not res.startswith("0 "), res, "memoria_esquecer")
    return None


def _pesquisa_profunda(texto: str) -> dict[str, Any] | None:
    t = _sem_wake(texto)
    norm = _norm(t)
    if re.search(r"\b(?:continuar|continue|retomar)\s+(?:a\s+)?pesquisa(?:\s+profunda)?\b", norm):
        m = re.search(r"(?:sess[aã]o|id)\s+([a-z0-9]{4,})\s*[:\-]?\s*(.*)$", t, flags=re.I)
        sessao = m.group(1) if m else ""
        consulta = (m.group(2) if m and m.group(2) else _sem_wake(t)).strip()
        if not consulta:
            consulta = "continuar"
        from v9_tools import continuar_pesquisa_profunda
        res = continuar_pesquisa_profunda(consulta, sessao)
        return _resp(not res.startswith(("ERRO", "Não consegui")), res, "pesquisa_profunda_continuar")
    if re.search(r"\b(?:listar|liste|mostrar|mostre|minhas)\s+(?:as\s+)?sess[oõ]es\s+de\s+pesquisa\b", norm) or norm in {"sessões de pesquisa", "sessoes de pesquisa"}:
        from v9_tools import listar_sessoes_pesquisa
        return _resp(True, listar_sessoes_pesquisa(), "pesquisa_profunda_listar")
    if re.search(r"\b(?:pesquisa\s+profunda|pesquise\s+profundamente|pesquisar\s+profundamente|pesquise\s+e\s+compare|analise\s+e\s+compare|an[aá]lise\s+comparativa|compare\s+.+\s+e\s+.+)\b", norm):
        consulta = t
        consulta = re.sub(r"^(?:fa[cç]a\s+uma\s+|fazer\s+uma\s+)?(?:pesquisa\s+profunda\s+(?:sobre\s+)?|pesquise\s+profundamente\s+(?:sobre\s+)?|pesquisar\s+profundamente\s+(?:sobre\s+)?|pesquise\s+e\s+compare\s+(?:sobre\s+)?)", "", consulta, flags=re.I).strip(" .,:;!?")
        if not consulta:
            return None
        from v9_tools import pesquisar_profundo
        res = pesquisar_profundo(consulta)
        return _resp(not res.startswith(("ERRO", "Não consegui")), res, "pesquisa_profunda", consulta=consulta)
    return None


def _monitores(texto: str) -> dict[str, Any] | None:
    t = _sem_wake(texto)
    norm = _norm(t)
    if re.search(r"\b(?:verificar|verifique|checar|cheque)\s+(?:os\s+)?monitores\b", norm):
        from v9_tools import verificar_monitores_agora
        return _resp(True, verificar_monitores_agora(True), "monitores_verificar")
    if re.search(r"\b(?:listar|liste|mostrar|mostre|meus)\s+monitores\b", norm) or norm == "monitores":
        from v9_tools import listar_monitores_topicos
        return _resp(True, listar_monitores_topicos(), "monitores_listar")
    m = re.match(r"^(?:remover|remove|remova|desativar|desative|cancelar|cancele)\s+monitor\s+(?:de\s+|sobre\s+|do\s+t[oó]pico\s+)?(.+)$", t, flags=re.I)
    if m:
        from v9_tools import remover_monitor_topico
        res = remover_monitor_topico(m.group(1).strip(" .,?"))
        return _resp("encontrado" not in res.lower(), res, "monitores_remover")
    m = re.match(r"^(?:monitorar|monitore|monitor|acompanhar|acompanhe|fique de olho em|me avise sobre|me avise quando houver novidades sobre)\s+(?:o\s+t[oó]pico\s+|sobre\s+|novidades sobre\s+)?(.+)$", t, flags=re.I)
    if m:
        corpo = m.group(1).strip(" .,?")
        intervalo = 120
        m_int = re.search(r"\ba cada\s+(\d+)\s*(minuto|minutos|hora|horas)\b", norm)
        if m_int:
            n = int(m_int.group(1))
            intervalo = max(5, n * (60 if "hora" in m_int.group(2) else 1))
            corpo = re.sub(r"\s*(?:,|e)?\s*a cada\s+\d+\s*(?:minuto|minutos|hora|horas)\b.*$", "", corpo, flags=re.I).strip(" .,?")
        if not corpo:
            return None
        from v9_tools import adicionar_monitor_topico
        return _resp(True, adicionar_monitor_topico(corpo, intervalo_min=intervalo), "monitores_adicionar", topico=corpo)
    return None


def _agenda(texto: str) -> dict[str, Any] | None:
    try:
        from agenda_alfred import processar_comando_agenda
        res = processar_comando_agenda(texto)
    except Exception:
        return None
    if res.get("handled"):
        return {**res, "roteamento": "agenda"}
    t = _sem_wake(texto)
    m = re.match(r"^(?:criar|crie|adicionar|adicione|nova|novo)\s+rotina\s+(.+)$", t, flags=re.I)
    if m:
        from agenda_alfred import adicionar_rotina, interpretar_lembrete
        resto = m.group(1)
        m_h = re.search(r"\b(?:as|às)\s+(\d{1,2})(?:[:h](\d{2}))?\b", resto, flags=re.I)
        horario = f"{int(m_h.group(1)):02d}:{int(m_h.group(2) or 0):02d}" if m_h else "09:00"
        nome = re.sub(r"\b(?:todos os dias|todo dia|diariamente|as|às)\s+\d{1,2}(?:[:h]\d{2})?\b.*$", "", resto, flags=re.I).strip(" .,") or resto
        item = adicionar_rotina(nome, nome, horario=horario)
        return _resp(True, f"Rotina #{item['id']} criada para {item['horario']}: {item['nome']}.", "agenda_rotina", rotina=item)
    return None


def _periodo_calendario(norm: str) -> str:
    if "amanha" in norm:
        return "amanha"
    if "semana" in norm:
        return "semana"
    if re.search(r"\bmes\b", norm):
        return "mes"
    if "proximos" in norm or "30 dias" in norm:
        return "proximos"
    return "hoje"


def _calendario(texto: str) -> dict[str, Any] | None:
    t = _sem_wake(texto)
    norm = _norm(t)
    if re.search(r"\bsincronizar?\s+(?:o\s+)?calendario\b|\batualizar?\s+(?:o\s+)?calendario\b", norm):
        from v9_tools import sincronizar_calendario_alfred
        res = sincronizar_calendario_alfred()
        return _resp(not res.startswith("ERRO"), res, "calendario_sincronizar")
    m_exp = re.match(r"^(?:exportar|exporte)\s+(?:o\s+)?calendario(?:\s+(?:para|em)\s+(.+))?$", t, flags=re.I)
    if m_exp:
        from v9_tools import exportar_calendario_ics_alfred
        caminho = (m_exp.group(1) or "").strip(" \"'")
        res = exportar_calendario_ics_alfred(caminho)
        return _resp(not res.startswith("ERRO"), res, "calendario_exportar")
    m_add = re.match(
        r"^(?:adicionar|adicione|criar|crie|marcar|marque|novo|nova|agendar|agende)\s+(?:um\s+)?evento"
        r"(?:\s+no\s+calend[aá]rio)?\s*[:\-]?\s*(.+)$",
        t,
        flags=re.I,
    )
    if m_add:
        from datetime import datetime, timedelta
        from v9_tools import adicionar_evento_calendario_alfred
        resto = m_add.group(1).strip(" .,")
        norm_resto = _norm(resto)
        agora = datetime.now()
        m_data = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", resto)
        m_hora = re.search(r"\b(?:as|a partir das|para as|pelas)\s+(\d{1,2})(?:[:h](\d{2}))?\b", norm_resto)
        hora = int(m_hora.group(1)) if m_hora and 0 <= int(m_hora.group(1)) <= 23 else None
        minuto = int(m_hora.group(2) or 0) if m_hora and 0 <= int(m_hora.group(2) or 0) <= 59 else 0
        data_base = None
        if m_data:
            dia, mes = int(m_data.group(1)), int(m_data.group(2))
            ano_txt = m_data.group(3)
            ano = int(ano_txt) if ano_txt else agora.year
            if ano < 100:
                ano += 2000
            try:
                data_base = datetime(ano, mes, dia)
            except ValueError:
                data_base = None
        elif "amanha" in norm_resto:
            data_base = (agora + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        elif "hoje" in norm_resto:
            data_base = agora.replace(hour=0, minute=0, second=0, microsecond=0)
        if data_base is None:
            quando = (agora + timedelta(hours=1)).replace(second=0, microsecond=0)
            if hora is not None:
                data_base = agora.replace(hour=0, minute=0, second=0, microsecond=0)
                quando = data_base.replace(hour=hora, minute=minuto)
                if quando <= agora:
                    quando += timedelta(days=1)
        else:
            quando = data_base.replace(
                hour=hora if hora is not None else 9,
                minute=minuto if hora is not None else 0,
                second=0,
                microsecond=0,
            )
        titulo = resto
        titulo = re.sub(r"\b(?:hoje|amanha)\b", " ", titulo, flags=re.I)
        titulo = re.sub(r"\b(?:as|a partir das|para as|pelas)\s+\d{1,2}(?:[:h]\d{2})?\b", " ", titulo, flags=re.I)
        titulo = re.sub(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b", " ", titulo)
        titulo = re.sub(r"\s+", " ", titulo).strip(" .,:;-")
        if not titulo:
            return None
        res = adicionar_evento_calendario_alfred(titulo, quando.strftime("%d/%m/%Y %H:%M"))
        return _resp(not res.startswith("ERRO"), res, "calendario_adicionar", titulo=titulo)
    consulta = bool(re.search(r"\bcalendario\b", norm)) or bool(
        re.search(r"\b(?:eventos?|compromissos?)\b", norm)
    ) or bool(
        re.search(r"\bagenda\s+(?:de\s+)?(?:amanha|semana|mes|proximos)\b", norm)
    ) or bool(re.search(r"\bo que tenho\s+(?:amanha|na semana|no mes|nos proximos)\b", norm))
    if consulta:
        periodo = _periodo_calendario(norm)
        from v9_tools import consultar_calendario_alfred
        res = consultar_calendario_alfred(periodo)
        return _resp(not res.startswith("ERRO"), res, "calendario_consultar", periodo=periodo)
    return None


def _rotina(texto: str) -> dict[str, Any] | None:
    t = _sem_wake(texto)
    norm = _norm(t)
    if re.search(r"\b(?:limpar|apagar|apague|limpe|zerar|zere)\s+(?:a\s+|meus\s+)?(?:registros\s+de\s+)?rotina\b", norm):
        from v9_tools import limpar_rotina_alfred
        res = limpar_rotina_alfred()
        return _resp(not res.startswith("ERRO"), res, "rotina_limpar")
    if re.search(
        r"\b(?:minha rotina|analis(?:ar|e|a)\s+(?:a\s+)?(?:minha\s+)?rotina|rotina de uso|meu uso|"
        r"o que eu costumo|(?:apps?|aplicativos?)\s+que\s+(?:eu\s+)?(?:mais\s+)?uso|"
        r"(?:sites?|sites?\s+web)\s+que\s+(?:eu\s+)?(?:mais\s+)?visito|"
        r"quais\s+(?:apps|aplicativos|sites)\b.*\bmais)\b",
        norm,
    ):
        m_dias = re.search(r"\b(\d{1,3})\s+dias?\b", norm)
        dias = max(1, min(365, int(m_dias.group(1)))) if m_dias else 7
        from v9_tools import analisar_rotina_alfred
        res = analisar_rotina_alfred(dias)
        return _resp(not res.startswith("ERRO"), res, "rotina_analisar", dias=dias)
    return None


def _anexos(texto: str) -> dict[str, Any] | None:
    t = _sem_wake(texto)
    m = re.match(
        r"^(?:analisar|analise|descrever|descreva|inspecionar|inspecione|interpretar|interprete|"
        r"resumir|resuma|ler|leia|ver|veja)\s+(?:o\s+|a\s+|os\s+|as\s+|meu\s+|minha\s+)?"
        r"(?:anexos?|arquivos?|pastas?|diret[oó]rios?|v[ií]deos?|imagens?|documentos?)\s*[:\-]?\s*(.+)$",
        t,
        flags=re.I,
    )
    if not m:
        return None
    import os
    resto = m.group(1).strip()
    brutos = re.findall(r'"([^"]+)"|\'([^\']+)\'|([^\s,;]+)', resto)
    caminhos = []
    for a, b, c in brutos:
        valor = (a or b or c or "").strip(" .,;")
        if not valor:
            continue
        expandido = os.path.expanduser(valor)
        if os.path.exists(expandido) or "/" in valor or "\\" in valor or "." in valor:
            caminhos.append(valor)
    if not caminhos:
        return None
    pergunta = t
    from anexos_alfred import processar_anexos
    res = processar_anexos(caminhos, pergunta=pergunta, analisar_midias=True)
    if not res.get("ok") and not res.get("itens"):
        return _resp(False, "ERRO ao processar anexos: " + "; ".join(res.get("erros") or []), "anexos_analisar")
    from anexos_alfred import formatar_resultado_anexos
    resposta = f"{res.get('resumo', '')}\n{formatar_resultado_anexos(res)}".strip()
    return _resp(True, resposta, "anexos_analisar", caminhos=caminhos, contexto_anexos=res.get("contexto", ""))


def _links(texto: str) -> dict[str, Any] | None:
    t = _sem_wake(texto)
    m_ler = re.match(
        r"^(?:ler|leia|resumir|resuma|analisar|analise)\s+(?:o\s+)?(?:conte[uú]do\s+d[oa]\s+)?"
        r"(?:link|site|p[aá]gina|url)\s*[:\-]?\s*(\S+)\s*$",
        t,
        flags=re.I,
    )
    if m_ler:
        url = m_ler.group(1).strip(" \"'.,);]")
        from v9_tools import ler_link_alfred
        res = ler_link_alfred(url)
        return _resp(not res.startswith(("ERRO", "Erro")), res, "link_ler", url=url)
    m_abrir = re.match(
        r"^(?:abrir|abra|acessar|acesse|visitar|visite)\s+(?:o\s+)?(?:link|site|p[aá]gina|url)\s*[:\-]?\s*(\S+)\s*$",
        t,
        flags=re.I,
    )
    if m_abrir:
        url = m_abrir.group(1).strip(" \"'.,);]")
        from v9_tools import acessar_link_alfred
        res = acessar_link_alfred(url)
        return _resp(not res.startswith(("ERRO", "Erro")), res, "link_acessar", url=url)
    return None


def _email(texto: str) -> dict[str, Any] | None:
    t = _sem_wake(texto)
    norm = _norm(t)
    if re.search(r"\b(?:resumir|resuma|resumo|triagem|triar|ver|mostrar|mostre|ler|leia)\s+(?:meus\s+|os\s+|as\s+)?e-?mails?(?:\s+(?:de hoje|não lidos|nao lidos|importantes|recentes|da caixa de entrada))*\b", norm) or re.search(r"\b(?:caixa de entrada|inbox)\b", norm):
        from v9_tools import resumir_emails_alfred
        consulta = "in:inbox newer_than:7d"
        if "hoje" in norm:
            consulta = "in:inbox newer_than:1d"
        if "não lidos" in norm or "nao lidos" in norm:
            consulta = f"{consulta} is:unread"
        res = resumir_emails_alfred(consulta=consulta)
        return _resp(not res.startswith("ERRO"), res, "email_resumir")
    m = re.match(r"^(?:preparar|prepare|preparar\s+pr[eé]via\s+de|rascunho\s+para|criar\s+rascunho\s+para)\s+(?:um\s+)?(?:rascunho\s+de\s+)?e-?mail\s+para\s+([^\s,]+)\s*(?:assunto\s*[:\-]\s*([^;]+?))?\s*(?:corpo\s*[:\-]\s*(.+))?$", t, flags=re.I)
    if m:
        from v9_tools import preparar_rascunho_email_alfred
        para = m.group(1)
        assunto = (m.group(2) or "").strip()
        corpo = (m.group(3) or "").strip() or assunto
        if assunto:
            return _resp(True, preparar_rascunho_email_alfred(para, assunto, corpo), "email_preparar_rascunho")
    return None


def _perfil(texto: str) -> dict[str, Any] | None:
    t = _sem_wake(texto)
    norm = _norm(t)
    m = re.search(r"\b(?:perfil|modo)\s+(?:de\s+desempenho\s+)?(economico|econ[oô]mico|padrao|padr[aã]o|turbo)\b", norm)
    if m and re.search(r"\b(?:ativar|ative|aplicar|aplique|mudar para|use|usar|colocar|set|modo|perfil)\b", norm):
        perfil = m.group(1).replace("ô", "o")
        from v9_tools import aplicar_perfil_desempenho
        return _resp(True, aplicar_perfil_desempenho(perfil), "perfil_aplicar")
    if any(k in norm for k in ("qual o perfil", "perfil de desempenho", "status do perfil", "status do desempenho")):
        from v9_tools import status_perfil_desempenho
        return _resp(True, status_perfil_desempenho(), "perfil_status")
    return None


def _diagnostico(texto: str) -> dict[str, Any] | None:
    try:
        from diagnostico_pc_alfred import formatar_diagnostico_pc, parece_pedido_diagnostico_pc
        if parece_pedido_diagnostico_pc(texto):
            return _resp(True, formatar_diagnostico_pc(), "diagnostico_pc")
    except Exception:
        pass
    norm = _norm(_sem_wake(texto))
    if re.search(r"\b(?:diagnostico|diagnosticar|doctor)\b", norm) and re.search(r"\b(?:alfred|sistema|completo|local|executar|rode|rodar|fazer)\b", norm):
        from v9_tools import diagnosticar_alfred
        return _resp(True, diagnosticar_alfred(), "diagnostico")
    return None


def processar_comando_v9(texto: str, origem: str = "desktop") -> dict[str, Any]:
    """Tenta rotas determinísticas locais. Retorna handled=False se não reconhecer."""
    if not str(texto or "").strip():
        return {"handled": False}
    for funcao in (_calendario, _rotina, _anexos, _links, _agenda, _memoria, _monitores, _pesquisa_profunda, _email, _perfil, _diagnostico):
        try:
            resultado = funcao(texto)
        except Exception as exc:
            return {"handled": True, "ok": False, "resposta": f"Não consegui concluir a operação: {exc}", "roteamento": funcao.__name__.lstrip("_")}
        if resultado:
            return resultado
    return {"handled": False}

_ALIAS_PRONTO = sys.modules.get(__name__)
if _ALIAS_PRONTO is not None:
    sys.modules.setdefault("roteador_v9_alfred", _ALIAS_PRONTO)
    sys.modules.setdefault("nucleo.roteador_v9_alfred", _ALIAS_PRONTO)
