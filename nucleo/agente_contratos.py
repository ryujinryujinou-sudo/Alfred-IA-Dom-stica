"""Contratos, verificação e retry limitado para ferramentas do agente."""
from __future__ import annotations

import time
from typing import Any, Callable

from seguranca_conteudo import auditar_acao
from seguranca_alfred import RISCO_FERRAMENTAS, NivelRisco, ToolPermissionError

_CONTRATOS_ESPECIAIS: dict[str, dict[str, Any]] = {
    "criar_arquivo": {"custo": "disco", "reversivel": True, "timeout_s": 10, "rollback": "remover_arquivo_criado"},
    "editar_arquivo": {"custo": "disco", "reversivel": True, "timeout_s": 10, "rollback": "reverter_patch"},
    "aplicar_patch": {"custo": "disco", "reversivel": True, "timeout_s": 15, "rollback": "reverter_patch"},
    "executar_comando_sistema": {"custo": "sistema", "reversivel": False, "timeout_s": 60, "rollback": "manual"},
    "executar_codigo_universal": {"custo": "cpu", "reversivel": True, "timeout_s": 30, "rollback": "sandbox_descartado"},
    "pesquisar_e_aprofundar": {"custo": "rede", "reversivel": True, "timeout_s": 20, "rollback": "nenhum"},
    "buscar_informacao": {"custo": "rede", "reversivel": True, "timeout_s": 25, "rollback": "nenhum"},
    "navegar_pagina_web": {"custo": "rede", "reversivel": True, "timeout_s": 25, "rollback": "nenhum"},
    "pesquisar_profundo": {"custo": "rede", "reversivel": True, "timeout_s": 40, "rollback": "nenhum"},
    "criar_documento": {"custo": "disco", "reversivel": True, "timeout_s": 15, "rollback": "remover_arquivo_criado"},
    "enviar_email": {"custo": "externo", "reversivel": False, "timeout_s": 20, "rollback": "manual"},
    "criar_rascunho_email": {"custo": "externo", "reversivel": True, "timeout_s": 20, "rollback": "excluir_rascunho"},
    "criar_documento_alfred": {"custo": "disco", "reversivel": True, "timeout_s": 20, "rollback": "remover_arquivo_criado"},
    "criar_planilha_alfred": {"custo": "disco", "reversivel": True, "timeout_s": 20, "rollback": "remover_arquivo_criado"},
    "executar_comando_terminal_alfred": {"custo": "sistema", "reversivel": False, "timeout_s": 60, "rollback": "manual"},
    "executar_testes_projeto": {"custo": "cpu", "reversivel": True, "timeout_s": 120, "rollback": "nenhum"},
    "criar_rascunho_email_alfred": {"custo": "externo", "reversivel": True, "timeout_s": 20, "rollback": "excluir_rascunho"},
    "pesquisar_profundo": {"custo": "rede", "reversivel": True, "timeout_s": 90, "rollback": "nenhum"},
    "navegar_com_obscura": {"custo": "rede", "reversivel": True, "timeout_s": 75, "rollback": "nenhum"},
    "avaliar_js_obscura": {"custo": "rede", "reversivel": True, "timeout_s": 75, "rollback": "nenhum"},
    "capturar_tela_obscura": {"custo": "rede", "reversivel": True, "timeout_s": 75, "rollback": "nenhum"},
    "status_obscura": {"custo": "baixo", "reversivel": True, "timeout_s": 10, "rollback": "nenhum"},
}


def contrato_ferramenta(nome: str) -> dict[str, Any]:
    risco = RISCO_FERRAMENTAS.get(nome, NivelRisco.MEDIO)
    base = {
        "nome": nome,
        "risco": risco.name.lower(),
        "nivel_risco": int(risco),
        "custo": "baixo",
        "reversivel": risco <= NivelRisco.BAIXO,
        "timeout_s": 20,
        "rollback": "nenhum",
        "aprovacao_obrigatoria": risco >= NivelRisco.CRITICO,
    }
    if any(k in nome for k in ("pesquis", "buscar_resultados", "buscar_informacao", "ler_pagina", "ler_pagina_web", "navegar_pagina", "obscura")):
        base.update({"custo": "rede", "timeout_s": 25})
    elif any(k in nome for k in ("arquivo", "documento", "patch", "salvar")):
        base.update({"custo": "disco", "reversivel": risco <= NivelRisco.ALTO})
    elif any(k in nome for k in ("executar_comando", "executar_codigo")):
        base.update({"custo": "sistema", "reversivel": False, "timeout_s": 60})
    elif any(k in nome for k in ("email",)):
        base.update({"custo": "externo", "timeout_s": 25})
    elif any(k in nome for k in ("tela", "captura")):
        base["custo"] = "captura"
    base.update(_CONTRATOS_ESPECIAIS.get(nome, {}))
    return base


def _prefixos_falha() -> tuple[str, ...]:
    return (
        "ERRO", "Erro ao ", "ERROR", "FALHA", "Falha ao ", "AÇÃO BLOQUEADA", "Acao bloqueada",
        "Traceback (most recent call last)", "Exception:", "não foi possível", "Não foi possível",
    )


def verificar_resultado(nome: str, resultado: Any, contrato: dict[str, Any] | None = None) -> tuple[bool, str]:
    """Verifica se o resultado da ferramenta indica sucesso plausível.

    Para ferramentas destrutivas, a presença de aprovação é validada antes da
    execução; aqui avaliamos o conteúdo retornado.
    """
    if resultado is None:
        return False, "resultado vazio"
    if isinstance(resultado, dict):
        if resultado.get("ok") is False or resultado.get("sucesso") is False or resultado.get("erro"):
            return False, str(resultado.get("erro") or "resultado indicou falha")
        return True, "dicionário sem erro"
    texto = str(resultado).strip()
    if not texto:
        return False, "resultado vazio"
    if any(texto.startswith(p) for p in _prefixos_falha()):
        return False, texto[:240]
    baixo = texto.lower()
    if "traceback (most recent call last)" in baixo:
        return False, "traceback detectado"
    if "erro de sintaxe" in baixo or "syntaxerror" in baixo:
        return False, "erro de sintaxe"
    return True, "resultado válido"


def executar_com_verificacao(
    nome: str,
    executar: Callable[[str, dict[str, Any]], Any],
    params: dict[str, Any] | None = None,
    *,
    max_tentativas: int = 2,
    origem: str = "agent",
    publicar: Callable[[str, dict[str, Any]], Any] | None = None,
    contrato: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Executa uma ferramenta, verifica o resultado e tenta novamente com limite.

    ``executar`` recebe (nome, params) e é responsável pela política de segurança.
    Ferramentas críticas ou irreversíveis nunca são repetidas automaticamente.
    """
    contrato_base = contrato_ferramenta(nome)
    if isinstance(contrato, dict):
        contrato_base = {**contrato_base, **contrato}
    contrato = contrato_base
    tentativas_permitidas = max(1, int(max_tentativas))
    if contrato["nivel_risco"] >= int(NivelRisco.CRITICO) or not contrato["reversivel"]:
        tentativas_permitidas = 1
    params = dict(params or {})
    ultimo_erro = ""
    tentativas = 0
    inicio = time.perf_counter()
    for tentativa in range(1, tentativas_permitidas + 1):
        tentativas = tentativa
        if publicar:
            publicar("ToolStarted", {"tool": nome, "tentativa": tentativa, "origem": origem})
        t0 = time.perf_counter()
        try:
            resultado = executar(nome, params)
        except ToolPermissionError as exc:
            erro = f"política de segurança bloqueou: {exc}"
            if publicar:
                publicar("ToolBlocked", {"tool": nome, "motivo": str(exc), "origem": origem})
            auditar_acao(origem, f"tool:{nome}", {"bloqueado": True, "motivo": str(exc), "params": params})
            return {
                "ok": False, "bloqueado": True, "resultado": str(exc), "erro": erro,
                "tentativas": tentativa, "verificado": False, "contrato": contrato,
                "duracao_s": round(time.perf_counter() - inicio, 4),
            }
        except Exception as exc:
            resultado = f"ERRO NA FERRAMENTA {nome}: {exc}"
        ok, motivo = verificar_resultado(nome, resultado, contrato)
        if publicar:
            publicar(
                "ToolCompleted" if ok else "ToolFailed",
                {"tool": nome, "tentativa": tentativa, "sucesso": ok, "motivo": motivo,
                 "duracao": round(time.perf_counter() - t0, 4), "origem": origem},
            )
        auditar_acao(origem, f"tool:{nome}", {"params": params, "sucesso": ok, "tentativa": tentativa})
        if ok:
            return {
                "ok": True, "bloqueado": False, "resultado": resultado, "erro": "",
                "tentativas": tentativa, "verificado": True, "contrato": contrato,
                "duracao_s": round(time.perf_counter() - inicio, 4),
            }
        ultimo_erro = motivo
    return {
        "ok": False, "bloqueado": False, "resultado": resultado, "erro": ultimo_erro,
        "tentativas": tentativas, "verificado": False, "contrato": contrato,
        "duracao_s": round(time.perf_counter() - inicio, 4),
    }
