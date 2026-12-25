"""Governança de ferramentas do ALFRED.

A camada é deliberadamente independente da UI e do LLM. Isso permite evoluir a
política de autonomia sem reescrever o executor de ferramentas.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
import os
from typing import Any, Callable


class NivelRisco(IntEnum):
    SEGURO = 0
    BAIXO = 1
    MEDIO = 2
    ALTO = 3
    CRITICO = 4


@dataclass(frozen=True)
class ToolSpec:
    name: str
    handler: Callable[..., Any]
    risk: NivelRisco = NivelRisco.SEGURO
    description: str = ""
    autonomous: bool = True


class ToolPermissionError(PermissionError):
    """Indica que a política de autonomia bloqueou uma ferramenta."""


# Política conservadora para ações com efeitos externos.
RISCO_FERRAMENTAS: dict[str, NivelRisco] = {
    "registrar_log": NivelRisco.SEGURO,
    "carregar_log": NivelRisco.SEGURO,
    "obter_licoes_recentes": NivelRisco.SEGURO,
    "carregar_anotacoes": NivelRisco.SEGURO,
    "carregar_pensamentos": NivelRisco.SEGURO,
    "obter_skill_ecc": NivelRisco.SEGURO,
    "montar_prompt_sistema": NivelRisco.SEGURO,
    "validar_sintaxe_python": NivelRisco.SEGURO,
    "analisar_codigo_profundo": NivelRisco.BAIXO,
    "precisa_ferramentas": NivelRisco.SEGURO,
    "pesquisar_e_aprofundar": NivelRisco.BAIXO,
    "ler_pagina_web": NivelRisco.BAIXO,
    "extrair_texto_html": NivelRisco.SEGURO,
    "pesquisar_noticias_web": NivelRisco.BAIXO,
    "buscar_informacao": NivelRisco.BAIXO,
    "navegar_pagina_web": NivelRisco.BAIXO,
    "validar_ip": NivelRisco.SEGURO,
    "obter_tempo_legivel": NivelRisco.SEGURO,
    "obter_horario_atual": NivelRisco.SEGURO,
    "realizar_estudo_autonomo": NivelRisco.BAIXO,
    "preparar_imagem": NivelRisco.SEGURO,
    "preparar_voice_call_sessao": NivelRisco.BAIXO,
    "criar_backup_arquivo": NivelRisco.BAIXO,
    "salvar_anotacao": NivelRisco.BAIXO,
    "registrar_pensamento_pesquisa": NivelRisco.BAIXO,
    "registrar_licao_aprendida": NivelRisco.BAIXO,
    "propor_sugestao_atualizacao": NivelRisco.MEDIO,
    "atualizar_status_sugestao": NivelRisco.MEDIO,
    "inspecionar_arquitetura_sistema": NivelRisco.BAIXO,
    "abrir_no_vscode": NivelRisco.MEDIO,
    "corrigir_codigo_com_ia": NivelRisco.MEDIO,
    "chat_ollama_seguro": NivelRisco.BAIXO,
    "criar_arquivo": NivelRisco.ALTO,
    "editar_arquivo": NivelRisco.ALTO,
    "ler_arquivo": NivelRisco.SEGURO,
    "listar_diretorio": NivelRisco.SEGURO,
    "buscar_em_arquivos": NivelRisco.SEGURO,
    "validar_sintaxe_arquivo": NivelRisco.SEGURO,
    "aplicar_patch": NivelRisco.ALTO,
    "previsualizar_patch": NivelRisco.BAIXO,
    "reverter_patch": NivelRisco.ALTO,
    "verificar_projeto": NivelRisco.BAIXO,
    "indexar_projeto": NivelRisco.BAIXO,
    "buscar_no_indice": NivelRisco.SEGURO,
    "status_indice": NivelRisco.SEGURO,
    "listar_aplicativos_sistema": NivelRisco.SEGURO,
    "abrir_aplicativo_sistema": NivelRisco.MEDIO,
    "abrir_url_sistema": NivelRisco.MEDIO,
    "controlar_volume": NivelRisco.BAIXO,
    "capturar_tela": NivelRisco.MEDIO,
    "analisar_tela": NivelRisco.MEDIO,
    "salvar_relatorio_pesquisa": NivelRisco.BAIXO,
    "executar_comando_sistema": NivelRisco.CRITICO,
    "executar_codigo_universal": NivelRisco.CRITICO,
    "executar_acao_administrativa": NivelRisco.CRITICO,
    "status_elevacao_sistema": NivelRisco.BAIXO,
    # v13.0: memória unificada, pesquisa profunda, agenda, monitoramento, documentos,
    # e-mail, Code Studio, desktop e perfis.
    "memorizar_contexto": NivelRisco.BAIXO,
    "buscar_memoria": NivelRisco.SEGURO,
    "esquecer_memoria": NivelRisco.MEDIO,
    "status_memoria": NivelRisco.SEGURO,
    "indexar_conhecimento": NivelRisco.BAIXO,
    "buscar_conhecimento": NivelRisco.SEGURO,
    "pesquisar_profundo": NivelRisco.BAIXO,
    "continuar_pesquisa_profunda": NivelRisco.BAIXO,
    "listar_sessoes_pesquisa": NivelRisco.SEGURO,
    "adicionar_monitor_topico": NivelRisco.BAIXO,
    "listar_monitores_topicos": NivelRisco.SEGURO,
    "remover_monitor_topico": NivelRisco.BAIXO,
    "verificar_monitores_agora": NivelRisco.BAIXO,
    "adicionar_lembrete_agenda": NivelRisco.BAIXO,
    "listar_agenda_alfred": NivelRisco.SEGURO,
    "concluir_lembrete_agenda": NivelRisco.BAIXO,
    "remover_lembrete_agenda": NivelRisco.BAIXO,
    "ler_documento_alfred": NivelRisco.BAIXO,
    "criar_documento_alfred": NivelRisco.ALTO,
    "criar_planilha_alfred": NivelRisco.ALTO,
    "resumir_emails_alfred": NivelRisco.BAIXO,
    "preparar_rascunho_email_alfred": NivelRisco.BAIXO,
    "criar_rascunho_email_alfred": NivelRisco.CRITICO,
    "diagnosticar_projeto_alfred": NivelRisco.SEGURO,
    "git_status_alfred": NivelRisco.SEGURO,
    "git_diff_alfred": NivelRisco.SEGURO,
    "executar_testes_projeto": NivelRisco.MEDIO,
    "executar_comando_terminal_alfred": NivelRisco.CRITICO,
    "capturar_tela_anotada_alfred": NivelRisco.MEDIO,
    "ler_area_transferencia_alfred": NivelRisco.BAIXO,
    "definir_area_transferencia_alfred": NivelRisco.MEDIO,
    "aplicar_perfil_desempenho": NivelRisco.BAIXO,
    "status_perfil_desempenho": NivelRisco.SEGURO,
    "diagnosticar_alfred": NivelRisco.SEGURO,
    # v13: rotina, calendário e leitura/acesso seguro de links.
    "ler_link": NivelRisco.BAIXO,
    "acessar_link": NivelRisco.MEDIO,
    "analisar_rotina": NivelRisco.BAIXO,
    "limpar_minha_rotina": NivelRisco.MEDIO,
    "consultar_calendario": NivelRisco.BAIXO,
    "adicionar_evento_calendario": NivelRisco.BAIXO,
    "importar_calendario_ics": NivelRisco.BAIXO,
    "sincronizar_calendario": NivelRisco.BAIXO,
    "exportar_calendario_ics": NivelRisco.BAIXO,
    "analisar_rotina_alfred": NivelRisco.BAIXO,
    "limpar_rotina_alfred": NivelRisco.MEDIO,
    "consultar_calendario_alfred": NivelRisco.BAIXO,
    "adicionar_evento_calendario_alfred": NivelRisco.BAIXO,
    "importar_calendario_ics_alfred": NivelRisco.BAIXO,
    "sincronizar_calendario_alfred": NivelRisco.BAIXO,
    "exportar_calendario_ics_alfred": NivelRisco.BAIXO,
    "ler_link_alfred": NivelRisco.BAIXO,
    "acessar_link_alfred": NivelRisco.MEDIO,
    "analisar_anexos": NivelRisco.BAIXO,
    "analisar_anexos_alfred": NivelRisco.BAIXO,
    # v13.1: navegador headless Obscura para páginas dinâmicas/SPAs.
    "navegar_com_obscura": NivelRisco.BAIXO,
    "avaliar_js_obscura": NivelRisco.BAIXO,
    "capturar_tela_obscura": NivelRisco.MEDIO,
    "status_obscura": NivelRisco.SEGURO,
}


# 0 = apenas leitura; 1 = ações leves; 2 = ações de escrita controladas;
# 3 = ações de sistema. Mantemos 2 como padrão para preservar compatibilidade.
NIVEL_AUTONOMIA_PADRAO = int(os.environ.get("ALFRED_AUTONOMIA", "2"))


def especificacao_ferramenta(nome: str, handler: Callable[..., Any]) -> ToolSpec:
    risco = RISCO_FERRAMENTAS.get(nome, NivelRisco.MEDIO)
    return ToolSpec(name=nome, handler=handler, risk=risco)


def pode_executar(nome: str, *, autonomia: int | None = None, aprovado: bool = False) -> tuple[bool, str]:
    nivel = NIVEL_AUTONOMIA_PADRAO if autonomia is None else int(autonomia)
    risco = RISCO_FERRAMENTAS.get(nome, NivelRisco.MEDIO)

    if aprovado:
        return True, "aprovado explicitamente"
    if nivel < 0 or nivel > 3:
        return False, f"nível de autonomia inválido: {nivel}"
    if risco >= NivelRisco.CRITICO:
        return False, f"ferramenta '{nome}' exige aprovação explícita"
    if risco == NivelRisco.ALTO and nivel < 3:
        return False, f"ferramenta '{nome}' exige autonomia 3 ou aprovação explícita"
    if risco == NivelRisco.MEDIO and nivel < 2:
        return False, f"ferramenta '{nome}' exige autonomia 2 ou aprovação explícita"
    if risco == NivelRisco.BAIXO and nivel < 1:
        return False, f"ferramenta '{nome}' exige autonomia 1 ou aprovação explícita"
    return True, "permitido pela política"


def executar_ferramenta(
    nome: str,
    mapa: dict[str, Callable[..., Any]],
    argumentos: dict[str, Any] | None = None,
    *,
    autonomia: int | None = None,
    aprovado: bool = False,
) -> Any:
    handler = mapa.get(nome)
    if handler is None:
        raise KeyError(f"Ferramenta não encontrada: {nome}")
    permitido, motivo = pode_executar(nome, autonomia=autonomia, aprovado=aprovado)
    if not permitido:
        raise ToolPermissionError(motivo)
    args = argumentos if isinstance(argumentos, dict) else {}
    return handler(**args)


def riscos_ferramentas(mapa: dict[str, Callable[..., Any]]) -> dict[str, int]:
    return {nome: int(RISCO_FERRAMENTAS.get(nome, NivelRisco.MEDIO)) for nome in mapa}
