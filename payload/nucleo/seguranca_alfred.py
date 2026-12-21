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
    "executar_codigo_universal": NivelRisco.CRITICO,
    "executar_acao_administrativa": NivelRisco.CRITICO,
    "status_elevacao_sistema": NivelRisco.BAIXO,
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
