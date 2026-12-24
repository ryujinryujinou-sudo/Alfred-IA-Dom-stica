"""Ferramentas do ALFRED v13.0 (compatibilidade v9): memória unificada, pesquisa profunda, agenda,
monitoramento, documentos, e-mail, Code Studio, desktop e perfis."""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any


def _json_resumo(dados: dict[str, Any]) -> str:
    return json.dumps(dados, ensure_ascii=False, indent=2, default=str)


# --------------------------------------------------------------------------- #
# Memória e conhecimento
# --------------------------------------------------------------------------- #
def memorizar_contexto(conteudo: str, escopo: str = "session", tags: str = "", importancia: float = 0.6) -> str:
    """Salva uma informação na memória unificada do ALFRED."""
    from memoria_2 import get_memoria_contextual
    lista_tags = [t.strip() for t in str(tags or "").split(",") if t.strip()]
    item = get_memoria_contextual().lembrar(
        conteudo, scope=escopo or "session", tags=lista_tags, importance=float(importancia), source="agent"
    )
    return f"Memória salva [{item.get('scope')}] id={item.get('id')}: {item.get('content')}"


def buscar_memoria(consulta: str, escopo: str = "", limite: int = 5) -> str:
    """Busca memórias e conhecimentos indexados relevantes para a consulta."""
    from memoria_2 import get_memoria_contextual
    mem = get_memoria_contextual()
    achados = mem.buscar(consulta, scope=escopo or None, limite=max(1, min(20, int(limite))))
    if not achados:
        return "Nenhuma memória relevante encontrada."
    linhas = [f"- [{a.get('scope')}] {a.get('content')} (score {a.get('score', 0):.2f})" for a in achados]
    return "Memórias relevantes:\n" + "\n".join(linhas)


def esquecer_memoria(consulta: str = "", escopo: str = "", id: str = "") -> str:
    """Esquece (desativa) memórias que correspondem ao id, consulta ou escopo."""
    from memoria_2 import get_memoria_contextual
    if not any([consulta.strip(), escopo.strip(), id.strip()]):
        return "ERRO: informe consulta, escopo ou id para esquecer."
    removidas = get_memoria_contextual().esquecer(consulta=consulta or None, scope=escopo or None, id=id or None)
    return f"{removidas} memória(s) esquecida(s)."


def status_memoria() -> str:
    """Mostra o estado da memória unificada e do índice de conhecimento."""
    from memoria_2 import get_memoria_contextual
    return _json_resumo(get_memoria_contextual().status())


def indexar_conhecimento(caminho: str, extensoes: str = "") -> str:
    """Indexa um arquivo ou diretório na base de conhecimento local (SQLite/FTS5)."""
    from pathlib import Path
    from memoria_unificada import MemoriaUnificada
    p = Path(caminho).expanduser()
    exts = [e.strip() for e in str(extensoes or "").split(",") if e.strip()] or None
    mem = MemoriaUnificada()
    try:
        if p.is_dir():
            res = mem.indexar_diretorio(p, extensoes=exts)
        elif p.is_file():
            res = mem.indexar_documento(p)
        else:
            res = {"ok": False, "erro": f"caminho não encontrado: {p}"}
    finally:
        mem.fechar()
    if not res.get("ok"):
        return f"ERRO: {res.get('erro')}"
    return _json_resumo(res)


def buscar_conhecimento(consulta: str, limite: int = 5) -> str:
    """Busca trechos nos documentos indexados na base de conhecimento."""
    from memoria_unificada import MemoriaUnificada
    mem = MemoriaUnificada()
    try:
        achados = mem.buscar_conhecimento(consulta, limite=max(1, min(15, int(limite))))
    finally:
        mem.fechar()
    if not achados:
        return "Nenhum trecho relevante encontrado no conhecimento indexado."
    linhas = []
    for a in achados:
        linhas.append(f"- {a.get('titulo')} ({a.get('caminho')}) [score {a.get('score')}]: {a.get('trecho', '')[:400]}")
    return "Conhecimento relevante:\n" + "\n".join(linhas)


# --------------------------------------------------------------------------- #
# Pesquisa profunda e monitores
# --------------------------------------------------------------------------- #
def pesquisar_profundo(consulta: str, exportar_pdf: bool = True) -> str:
    """Executa pesquisa profunda multi-consulta com fontes validadas, contradições e relatório PDF."""
    from pesquisa_profunda_alfred import executar_pesquisa_profunda, formatar_resposta_pesquisa
    res = executar_pesquisa_profunda(consulta, exportar_pdf=bool(exportar_pdf))
    if not res.get("ok"):
        return str(res.get("erro") or "Não consegui concluir a pesquisa profunda.")
    return formatar_resposta_pesquisa(res)


def continuar_pesquisa_profunda(consulta: str, sessao_id: str = "") -> str:
    """Continua uma pesquisa profunda anterior reaproveitando fontes e histórico."""
    from pesquisa_profunda_alfred import continuar_pesquisa, formatar_resposta_pesquisa
    res = continuar_pesquisa(consulta, sessao_id=sessao_id or None)
    return formatar_resposta_pesquisa(res)


def listar_sessoes_pesquisa() -> str:
    """Lista sessões persistentes de pesquisa profunda."""
    from pesquisa_profunda_alfred import listar_sessoes
    sessoes = listar_sessoes(10)
    if not sessoes:
        return "Nenhuma sessão de pesquisa salva."
    linhas = []
    for s in sessoes:
        dt = datetime.fromtimestamp(float(s.get("criado_em") or 0)).strftime("%d/%m %H:%M")
        linhas.append(f"- [{s['id']}] {dt} — {s.get('consulta')} (PDF: {s.get('relatorio_pdf') or 'não'})")
    return "Sessões de pesquisa:\n" + "\n".join(linhas)


def adicionar_monitor_topico(topico: str, intervalo_min: int = 120, palavras_chave: str = "") -> str:
    """Adiciona um monitor persistente de notícias/novidades sobre um tópico."""
    from monitoramento_alfred import adicionar_monitor
    chaves = [p.strip() for p in str(palavras_chave or "").split(",") if p.strip()]
    item = adicionar_monitor(topico, intervalo_min=intervalo_min, palavras_chave=chaves or None)
    return f"Monitor #{item['id']} ativo para '{item['topico']}' a cada {item['intervalo_min']} min."


def listar_monitores_topicos() -> str:
    """Lista monitores de tópicos ativos."""
    from monitoramento_alfred import listar_monitores
    itens = listar_monitores()
    if not itens:
        return "Nenhum monitor de tópico ativo."
    return "Monitores ativos:\n" + "\n".join(
        f"- [{m['id']}] {m['topico']} (cada {m['intervalo_min']} min, {len(m.get('ultimas_novidades', []))} novidade(s) recentes)" for m in itens
    )


def remover_monitor_topico(identificador: str) -> str:
    """Remove (desativa) um monitor de tópico pelo id ou tema."""
    from monitoramento_alfred import remover_monitor
    return "Monitor removido." if remover_monitor(identificador) else "Monitor não encontrado."


def verificar_monitores_agora(forcar: bool = True) -> str:
    """Verifica os monitores ativos e notifica novidades encontradas."""
    from monitoramento_alfred import verificar_monitores
    res = verificar_monitores(forcar=bool(forcar))
    linhas = [f"Monitores verificados: {res.get('verificados', 0)} // novidades: {res.get('novidades', 0)}"]
    for r in res.get("resultados", []):
        for n in r.get("novidades", [])[:3]:
            linhas.append(f"- [{r.get('topico')}] {n.get('titulo')} — {n.get('url')}")
    return "\n".join(linhas)


# --------------------------------------------------------------------------- #
# Agenda e lembretes
# --------------------------------------------------------------------------- #
def adicionar_lembrete_agenda(texto: str, quando: str = "", recorrencia: str = "") -> str:
    """Adiciona um lembrete/compromisso à agenda (quando ISO opcional)."""
    from agenda_alfred import adicionar_lembrete, interpretar_lembrete
    quando_ts = None
    if quando.strip():
        try:
            quando_ts = datetime.fromisoformat(quando.strip().replace("Z", "+00:00")).timestamp()
        except Exception:
            interpretado = interpretar_lembrete(f"me lembre de {texto} {quando}")
            quando_ts = interpretado.get("quando_ts") if interpretado else None
            if interpretado and not recorrencia:
                recorrencia = interpretado.get("recorrencia") or ""
    item = adicionar_lembrete(texto, quando_ts=quando_ts, recorrencia=recorrencia or None)
    dt = datetime.fromtimestamp(float(item["quando_ts"])).strftime("%d/%m/%Y %H:%M")
    return f"Lembrete #{item['id']} agendado para {dt}: {item['texto']}" + (f" (repete: {item['recorrencia']})" if item.get("recorrencia") else "")


def listar_agenda_alfred() -> str:
    """Lista lembretes e rotinas ativos na agenda."""
    from agenda_alfred import listar_agenda
    agenda = listar_agenda()
    if not agenda["lembretes"] and not agenda["rotinas"]:
        return "Agenda vazia."
    linhas = []
    for l in agenda["lembretes"]:
        dt = datetime.fromtimestamp(float(l["quando_ts"])).strftime("%d/%m %H:%M")
        linhas.append(f"- [{l['id']}] {dt} — {l['texto']}" + (f" (repete: {l['recorrencia']})" if l.get("recorrencia") else ""))
    for r in agenda["rotinas"]:
        linhas.append(f"- rotina [{r['id']}] {r['horario']} — {r['nome']}")
    return "Agenda:\n" + "\n".join(linhas)


def concluir_lembrete_agenda(identificador: str) -> str:
    """Marca um lembrete como concluído."""
    from agenda_alfred import concluir_lembrete
    item = concluir_lembrete(identificador)
    return f"Lembrete concluído: {item['texto']}" if item else "Lembrete não encontrado."


def remover_lembrete_agenda(identificador: str) -> str:
    """Remove um lembrete da agenda."""
    from agenda_alfred import remover_lembrete
    return "Lembrete removido." if remover_lembrete(identificador) else "Lembrete não encontrado."


# --------------------------------------------------------------------------- #
# Documentos
# --------------------------------------------------------------------------- #
def ler_documento_alfred(caminho: str, max_chars: int = 8000) -> str:
    """Lê documentos TXT, MD, CSV, JSON, DOCX, XLSX e PDF."""
    from documentos_alfred import ler_documento
    res = ler_documento(caminho, max_chars=max(500, min(60000, int(max_chars))))
    if not res.get("ok"):
        return f"ERRO ao ler documento: {res.get('erro')}"
    return f"DOCUMENTO: {res['caminho']} // FORMATO: {res['formato']}\n\n{res['texto']}"


def criar_documento_alfred(caminho: str, conteudo: str, titulo: str = "") -> str:
    """Cria documento DOCX, PDF, Markdown, TXT ou JSON a partir do conteúdo informado."""
    from documentos_alfred import gerar_documento
    res = gerar_documento(caminho, conteudo, titulo=titulo)
    if not res.get("ok"):
        return f"ERRO ao criar documento: {res.get('erro')}"
    return f"Documento criado com sucesso ({res.get('formato')}): {res.get('caminho')}"


def criar_planilha_alfred(caminho: str, dados: str, titulo: str = "") -> str:
    """Cria planilha XLSX a partir de linhas JSON ou texto separado por ; ou tabulação."""
    from documentos_alfred import criar_planilha_xlsx
    res = criar_planilha_xlsx(caminho, dados, nome_aba=titulo or "Planilha")
    if not res.get("ok"):
        return f"ERRO ao criar planilha: {res.get('erro')}"
    return f"Planilha criada com sucesso: {res['caminho']} ({res.get('linhas')} linha(s), {res.get('colunas')} coluna(s))"


# --------------------------------------------------------------------------- #
# E-mail
# --------------------------------------------------------------------------- #
def resumir_emails_alfred(consulta: str = "in:inbox newer_than:7d", limite: int = 8) -> str:
    """Faz triagem local dos e-mails: categorias, urgência e resumo."""
    from email_alfred import resumir_emails
    res = resumir_emails(query=consulta or "in:inbox newer_than:7d", limite=max(1, min(20, int(limite))))
    if not res.get("ok"):
        return f"ERRO ao resumir e-mails: {res.get('erro')}"
    return res.get("resumo", "Sem e-mails.")


def preparar_rascunho_email_alfred(para: str, assunto: str, corpo: str, cc: str = "") -> str:
    """Prepara a prévia de um rascunho de e-mail sem criar nada no Gmail."""
    from email_alfred import preparar_rascunho_email
    res = preparar_rascunho_email(para, assunto, corpo, cc=cc)
    if not res.get("ok"):
        return f"ERRO: {res.get('erro')}"
    return json.dumps(res, ensure_ascii=False, indent=2)


def criar_rascunho_email_alfred(para: str, assunto: str, corpo: str, confirmar: bool = False, cc: str = "") -> str:
    """Cria rascunho no Gmail (ação externa) somente com confirmação explícita."""
    from email_alfred import criar_rascunho_email
    res = criar_rascunho_email(para, assunto, corpo, confirmar=bool(confirmar), cc=cc)
    return json.dumps(res, ensure_ascii=False, indent=2)


# --------------------------------------------------------------------------- #
# Code Studio
# --------------------------------------------------------------------------- #
def diagnosticar_projeto_alfred(caminho: str = ".") -> str:
    """Diagnostica um projeto: linguagens, testes, arquivos de configuração e git."""
    from codigo_studio_alfred import diagnosticar_projeto
    res = diagnosticar_projeto(caminho)
    return _json_resumo(res)


def git_status_alfred(caminho: str = ".") -> str:
    """Mostra branch e arquivos modificados de um repositório git."""
    from codigo_studio_alfred import git_status
    res = git_status(caminho)
    if not res.get("ok"):
        return f"ERRO: {res.get('erro')}"
    linhas = [f"Branch: {res.get('branch') or '(detached)'} // alterações: {res.get('total_alteracoes', 0)}"]
    linhas += [f"  {a['status']} {a['caminho']}" for a in res.get("arquivos", [])[:40]]
    return "\n".join(linhas)


def git_diff_alfred(caminho: str = ".", arquivo: str = "", staged: bool = False) -> str:
    """Mostra o diff do git (opcionalmente de um arquivo ou apenas staged)."""
    from codigo_studio_alfred import git_diff
    res = git_diff(caminho, arquivo=arquivo or None, staged=bool(staged))
    if not res.get("ok"):
        return f"ERRO: {res.get('erro')}"
    return res.get("diff") or "(sem diferenças)"


def executar_testes_projeto(caminho: str = ".", comando: str = "", timeout: int = 120) -> str:
    """Executa os testes do projeto (pytest/unittest ou comando de teste permitido)."""
    from codigo_studio_alfred import executar_testes
    res = executar_testes(caminho, comando=comando or None, timeout=int(timeout))
    return f"[{'OK' if res.get('ok') else 'FALHOU'}] {res.get('resumo', '')}\n{res.get('saida', '')}".strip()


def executar_comando_terminal_alfred(caminho: str, comando: str, timeout: int = 60, aprovado: bool = False) -> str:
    """Executa comando no terminal integrado do Code Studio (exige aprovação explícita)."""
    from codigo_studio_alfred import executar_comando_terminal
    return executar_comando_terminal(caminho, comando, timeout=int(timeout), aprovado=bool(aprovado))


# --------------------------------------------------------------------------- #
# Desktop e sistema
# --------------------------------------------------------------------------- #
def capturar_tela_anotada_alfred(nome_arquivo: str = "", texto: str = "") -> str:
    """Captura a tela e adiciona uma anotação curta na paleta NETRUNNER."""
    from acoes_desktop_alfred import capturar_tela_anotada
    return capturar_tela_anotada(nome_arquivo, texto)


def ler_area_transferencia_alfred() -> str:
    """Lê o texto atual da área de transferência."""
    from acoes_desktop_alfred import ler_area_transferencia
    return ler_area_transferencia()


def definir_area_transferencia_alfred(texto: str) -> str:
    """Copia um texto para a área de transferência."""
    from acoes_desktop_alfred import definir_area_transferencia
    return definir_area_transferencia(texto)


def aplicar_perfil_desempenho(perfil: str) -> str:
    """Aplica um perfil de desempenho: economico, padrao ou turbo."""
    from budgets_alfred import aplicar_perfil
    res = aplicar_perfil(perfil)
    return _json_resumo(res)


def status_perfil_desempenho() -> str:
    """Mostra o perfil de desempenho ativo e seus orçamentos."""
    from budgets_alfred import obter_perfil, orcamento_tarefa
    return _json_resumo({"perfil": obter_perfil(), "orcamentos": {t: orcamento_tarefa(t) for t in ("chat_rapido", "pesquisa", "ferramentas", "voz")}})


def diagnosticar_alfred() -> str:
    """Executa o diagnóstico local do ALFRED (dependências, arquivos, daemon, Ollama)."""
    from diagnostico_alfred import executar_diagnostico
    res = executar_diagnostico()
    return _json_resumo(res)


# --------------------------------------------------------------------------- #
# Rotina, calendário e links
# --------------------------------------------------------------------------- #
def _uid_rota() -> str:
    try:
        from personalidade import usuario_ativo
        return str(usuario_ativo() or "")
    except Exception:
        return ""


def analisar_rotina_alfred(dias: int = 7, usuario_id: str = "") -> str:
    """Analisa a rotina local do operador: apps mais usados, sites mais visitados e período ativo."""
    from rotina_alfred import analisar_rotina
    dados = analisar_rotina(usuario_id or _uid_rota(), dias=int(dias or 7))
    return str(dados.get("resumo") or "")


def limpar_rotina_alfred(usuario_id: str = "") -> str:
    """Remove os registros locais de rotina do operador."""
    from rotina_alfred import limpar_rotina
    removidos = limpar_rotina(usuario_id or _uid_rota())
    return f"Rotina limpa: {removidos} registros removidos."


def consultar_calendario_alfred(periodo: str = "hoje", usuario_id: str = "") -> str:
    """Consulta eventos do calendário local em hoje, amanhã, semana, mês ou próximos 30 dias."""
    from calendario_alfred import resumo_eventos
    return str(resumo_eventos(usuario_id or _uid_rota(), periodo=periodo).get("resumo") or "")


def adicionar_evento_calendario_alfred(
    titulo: str,
    inicio: str,
    fim: str = "",
    descricao: str = "",
    local: str = "",
    usuario_id: str = "",
) -> str:
    """Adiciona um evento ao calendário local."""
    from calendario_alfred import adicionar_evento
    evento = adicionar_evento(
        titulo,
        inicio,
        fim=fim or None,
        descricao=descricao,
        local=local,
        usuario_id=usuario_id or _uid_rota(),
    )
    return f"Evento adicionado: {evento['titulo']} em {evento['inicio_formatado']}."


def importar_calendario_ics_alfred(fonte: str, usuario_id: str = "") -> str:
    """Importa agenda ICS de arquivo local ou conteúdo textual."""
    from calendario_alfred import importar_ics
    resultado = importar_ics(fonte, usuario_id=usuario_id or _uid_rota())
    if not resultado.get("ok"):
        return f"ERRO ao importar ICS: {resultado.get('erro')}"
    return f"Calendário importado: {resultado.get('importados', 0)} eventos novos."


def sincronizar_calendario_alfred(usuario_id: str = "") -> str:
    """Sincroniza as fontes ICS configuradas nas Configurações."""
    from calendario_alfred import importar_fontes_configuradas
    resultado = importar_fontes_configuradas(usuario_id or _uid_rota())
    total = int(resultado.get("importados") or 0)
    erros = resultado.get("erros") or []
    if erros:
        return f"Calendário sincronizado com {total} eventos novos. Avisos: " + "; ".join(erros)
    return f"Calendário sincronizado: {total} eventos novos."


def exportar_calendario_ics_alfred(caminho: str = "", usuario_id: str = "") -> str:
    """Exporta o calendário local para ICS."""
    from calendario_alfred import exportar_ics
    texto = exportar_ics(usuario_id or _uid_rota(), caminho_destino=caminho or None)
    return f"Calendário exportado para: {caminho}" if caminho else texto


def ler_link_alfred(url: str, max_chars: int = 8000) -> str:
    """Lê um link com validação SSRF retornando texto e links internos."""
    from internet_alfred import navegar_pagina_web
    return navegar_pagina_web(url, max_chars=int(max_chars or 8000))


def acessar_link_alfred(url: str) -> str:
    """Valida o link contra SSRF e abre no navegador padrão."""
    from internet_alfred import validar_url_web
    ok, motivo, url_limpa = validar_url_web(url)
    if not ok:
        return f"ERRO DE SEGURANÇA: {motivo}"
    from acoes_desktop_alfred import abrir_url_sistema
    return abrir_url_sistema(url_limpa)


def analisar_anexos_alfred(caminhos: list[str] | tuple[str, ...] | str, pergunta: str = "") -> str:
    """Inspeciona arquivos e pastas anexados (texto, documento, imagem, vídeo e binário)."""
    from anexos_alfred import analisar_anexos
    return analisar_anexos(caminhos, pergunta=pergunta)


MAPA_FERRAMENTAS_V9 = {
    "memorizar_contexto": memorizar_contexto,
    "buscar_memoria": buscar_memoria,
    "esquecer_memoria": esquecer_memoria,
    "status_memoria": status_memoria,
    "indexar_conhecimento": indexar_conhecimento,
    "buscar_conhecimento": buscar_conhecimento,
    "pesquisar_profundo": pesquisar_profundo,
    "continuar_pesquisa_profunda": continuar_pesquisa_profunda,
    "listar_sessoes_pesquisa": listar_sessoes_pesquisa,
    "adicionar_monitor_topico": adicionar_monitor_topico,
    "listar_monitores_topicos": listar_monitores_topicos,
    "remover_monitor_topico": remover_monitor_topico,
    "verificar_monitores_agora": verificar_monitores_agora,
    "adicionar_lembrete_agenda": adicionar_lembrete_agenda,
    "listar_agenda_alfred": listar_agenda_alfred,
    "concluir_lembrete_agenda": concluir_lembrete_agenda,
    "remover_lembrete_agenda": remover_lembrete_agenda,
    "ler_documento_alfred": ler_documento_alfred,
    "criar_documento_alfred": criar_documento_alfred,
    "criar_planilha_alfred": criar_planilha_alfred,
    "resumir_emails_alfred": resumir_emails_alfred,
    "preparar_rascunho_email_alfred": preparar_rascunho_email_alfred,
    "criar_rascunho_email_alfred": criar_rascunho_email_alfred,
    "diagnosticar_projeto_alfred": diagnosticar_projeto_alfred,
    "git_status_alfred": git_status_alfred,
    "git_diff_alfred": git_diff_alfred,
    "executar_testes_projeto": executar_testes_projeto,
    "executar_comando_terminal_alfred": executar_comando_terminal_alfred,
    "capturar_tela_anotada_alfred": capturar_tela_anotada_alfred,
    "ler_area_transferencia_alfred": ler_area_transferencia_alfred,
    "definir_area_transferencia_alfred": definir_area_transferencia_alfred,
    "aplicar_perfil_desempenho": aplicar_perfil_desempenho,
    "status_perfil_desempenho": status_perfil_desempenho,
    "diagnosticar_alfred": diagnosticar_alfred,
    "analisar_rotina_alfred": analisar_rotina_alfred,
    "limpar_rotina_alfred": limpar_rotina_alfred,
    "consultar_calendario_alfred": consultar_calendario_alfred,
    "adicionar_evento_calendario_alfred": adicionar_evento_calendario_alfred,
    "importar_calendario_ics_alfred": importar_calendario_ics_alfred,
    "sincronizar_calendario_alfred": sincronizar_calendario_alfred,
    "exportar_calendario_ics_alfred": exportar_calendario_ics_alfred,
    "ler_link_alfred": ler_link_alfred,
    "acessar_link_alfred": acessar_link_alfred,
    "analisar_anexos_alfred": analisar_anexos_alfred,
}

LISTA_FERRAMENTAS_V9 = sorted(MAPA_FERRAMENTAS_V9)
