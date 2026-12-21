"""Roteamento determinístico das capacidades de consulta do ALFRED.

Centraliza intenções que não devem depender da decisão probabilística do LLM:
horário local e pesquisa web/notícias. A interface não é importada aqui.
"""
from __future__ import annotations

import os
import re
import unicodedata
from typing import Any


def _sem_acentos(texto: str) -> str:
    base = unicodedata.normalize("NFKD", texto or "")
    return "".join(ch for ch in base if not unicodedata.combining(ch))


def _normalizar(texto: str) -> str:
    texto = _sem_acentos(texto).casefold()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9@._:/+-]+", " ", texto)).strip()


def _extrair_consulta(texto: str) -> str:
    consulta = (texto or "").strip()
    # Remove wake phrase e formas de tratamento sem alterar o assunto pesquisado.
    consulta = re.sub(r"^\s*(?:ola|olá|alo)\s*,?\s*alfred\s*[,;:!.-]?\s*", "", consulta, flags=re.I)
    consulta = re.sub(r"^\s*alfred\s*[,;:!.-]?\s*", "", consulta, flags=re.I)
    consulta = re.sub(r"^\s*(?:por favor\s*[,;:]?\s*)", "", consulta, flags=re.I)
    consulta = re.sub(
        r"^\s*(?:me atualize|atualize-me|atualiza-me|pesquise|pesquisa|pesquisar|procure|procurar|busque|buscar|investigue|investigar|veja|verifique|encontre)\s*",
        "",
        consulta,
        flags=re.I,
    )
    consulta = re.sub(r"^\s*(?:na|pela|na propria|na própria)\s+internet\s*", "", consulta, flags=re.I)
    consulta = re.sub(r"^\s*(?:na web|online|na rede)\s*", "", consulta, flags=re.I)
    consulta = re.sub(r"^\s*(?:sobre|a respeito de)\s+", "", consulta, flags=re.I)
    consulta = re.sub(r"^\s*(?:o que ha de novo|o que há de novo|novidades|noticias|notícias)\s+(?:sobre|em|de)\s+", "", consulta, flags=re.I)
    consulta = re.sub(r"\s+", " ", consulta).strip(" \t\r\n.,;:!?-")
    return consulta


def resolver_capacidade(texto: str) -> dict[str, Any] | None:
    """Identifica apenas pedidos determinísticos de hora e pesquisa atual."""
    norm = _normalizar(texto)
    if not norm:
        return None

    # Evita confundir perguntas sobre duração/prazos com consulta do relógio.
    fala_de_duracao = any(p in norm for p in (
        "daqui a", "quanto tempo falta", "quanto falta", "em quantas horas",
        "durante quantas horas", "por quantas horas", "prazo", "cronometro",
    ))
    padroes_hora = (
        r"\bque horas (sao|e)( agora)?\b",
        r"\bqual (e )?(o )?(horario|hora)( atual| agora)?\b",
        r"\b(horario|hora) (atual|agora)\b",
        r"\bme (diga|diz|fale|fala|informe) (o )?(horario|a hora)\b",
        r"\bque horario (e|esta) agora\b",
    )
    consulta_fuso_externo = bool(re.search(r"\b(em|no|na)\s+[a-z][a-z -]{1,35}\b", norm))
    if not fala_de_duracao and not consulta_fuso_externo and any(re.search(p, norm) for p in padroes_hora):
        return {"capacidade": "horario_atual", "consulta": "", "tipo": "local"}

    verbos_pesquisa = (
        "pesquise", "pesquisar", "pesquisa", "procure", "procurar", "busque", "buscar",
        "investigue", "investigar", "me atualize", "atualize-me", "atualiza-me",
        "encontre na internet", "veja na internet", "busca na internet",
    )
    marcadores_web = ("internet", "na web", "online", "noticias", "novidades", "ultimas noticias", "ultimas novidades", "mais recentes")
    marcadores_noticias = (
        "noticias", "novidades", "ultimas noticias", "ultimas novidades",
        "mais recentes", "atualizacoes", "lancamentos", "anuncios", "hoje",
    )
    acao_pesquisa = any(v in norm for v in verbos_pesquisa)
    interesse_web = any(v in norm for v in marcadores_web)
    if not acao_pesquisa and not interesse_web:
        return None

    consulta = _extrair_consulta(texto)
    if not consulta:
        return {
            "capacidade": "pesquisa_web",
            "consulta": "",
            "tipo": "noticias" if any(v in norm for v in marcadores_noticias) else "geral",
        }

    tipo = "noticias" if any(v in norm for v in marcadores_noticias) else "geral"
    return {"capacidade": "pesquisa_web", "consulta": consulta, "tipo": tipo}


def _resumir_resultados(consulta: str, bruto: str) -> str:
    """Tenta sintetizar resultados reais sem perder URLs e datas; mantém fallback bruto."""
    dados = (bruto or "").strip()
    if not dados:
        return "A pesquisa não retornou conteúdo utilizável. Tente reformular o assunto."
    if dados.casefold().startswith(("erro", "error")):
        return f"Identifiquei seu pedido de pesquisa, mas a ferramenta web retornou uma falha: {dados[:900]}"
    if "nenhum resultado encontrado" in dados.casefold():
        return dados[:1800]

    try:
        from ferramentas_alfred import MODELO_TEXTO, KEEP_ALIVE_PADRAO, chat_ollama_seguro

        modelo = os.environ.get("ALFRED_PESQUISA_MODELO_RESUMO", MODELO_TEXTO).strip() or MODELO_TEXTO
        resposta = chat_ollama_seguro(
            modelo=modelo,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Você é o módulo de síntese web do ALFRED. Responda em português brasileiro. "
                        "Use exclusivamente os resultados e trechos fornecidos; não invente fatos, datas, "
                        "nomes ou links. Para notícias, diferencie data de publicação de data do evento "
                        "quando ambas existirem. Dê uma síntese concisa em tópicos e termine com Fontes, "
                        "preservando URLs presentes nos dados. Se os dados não sustentarem uma conclusão, "
                        "declare a limitação."
                    ),
                },
                {
                    "role": "user",
                    "content": f"Consulta: {consulta}\n\nResultados coletados na internet:\n{dados[:10500]}",
                },
            ],
            options={"temperature": 0.15, "num_ctx": 4096, "num_predict": 420},
            keep_alive=KEEP_ALIVE_PADRAO,
        )
        msg = resposta.get("message", {}) if isinstance(resposta, dict) else getattr(resposta, "message", {})
        conteudo = msg.get("content", "") if isinstance(msg, dict) else getattr(msg, "content", "")
        conteudo = str(conteudo or "").strip()
        if conteudo:
            return conteudo
    except Exception:
        pass

    # A falha do modelo de síntese não apaga a pesquisa que já foi feita.
    return dados[:5200]


def executar_capacidade(texto: str, capacidade: dict[str, Any] | None = None) -> dict[str, Any]:
    """Executa a capacidade reconhecida e retorna metadados para eventos/status."""
    rota = capacidade or resolver_capacidade(texto)
    if not rota:
        return {"ok": False, "erro": "Nenhuma capacidade determinística foi identificada."}

    nome = str(rota.get("capacidade") or "")
    if nome == "horario_atual":
        try:
            from tempo_alfred import obter_data_hora_local
            agora = obter_data_hora_local()
            resposta = f"Agora são {agora['hora']} de {agora['data']} ({agora['dia_semana']})."
            return {"ok": True, "capacidade": nome, "resposta": resposta, "dados": agora}
        except Exception as exc:
            return {"ok": False, "capacidade": nome, "erro": f"Não consegui consultar o relógio local: {exc}"}

    if nome == "pesquisa_web":
        consulta = str(rota.get("consulta") or "").strip()
        if not consulta:
            return {
                "ok": False,
                "capacidade": nome,
                "erro": "Qual assunto você gostaria que eu pesquisasse na internet?",
            }
        try:
            from ferramentas_alfred import pesquisar_e_aprofundar, pesquisar_noticias_web
            if rota.get("tipo") == "noticias":
                bruto = pesquisar_noticias_web(consulta, max_resultados=6)
            else:
                bruto = pesquisar_e_aprofundar(consulta, max_resultados=5)
            texto_resposta = _resumir_resultados(consulta, str(bruto or ""))
            falhou = texto_resposta.casefold().startswith(("erro", "identifiquei seu pedido de pesquisa, mas a ferramenta web retornou uma falha"))
            return {
                "ok": not falhou,
                "capacidade": nome,
                "tipo": rota.get("tipo", "geral"),
                "consulta": consulta,
                "resposta": texto_resposta,
                "dados_brutos": str(bruto or "")[:12000],
            }
        except Exception as exc:
            return {
                "ok": False,
                "capacidade": nome,
                "consulta": consulta,
                "erro": f"A ferramenta de pesquisa na internet falhou: {exc}",
            }

    return {"ok": False, "erro": f"Capacidade desconhecida: {nome}"}
