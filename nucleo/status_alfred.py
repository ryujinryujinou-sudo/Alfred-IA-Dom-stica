"""Frases de atividade exibidas enquanto o Alfred trabalha."""
from __future__ import annotations

import re
import unicodedata

STATUS = {
    "pensando": "Alfred está pensando",
    "estruturando": "Alfred está estruturando",
    "buscando_fontes": "Alfred está buscando fontes",
    "pesquisando": "Alfred está pesquisando",
    "lendo": "Alfred está lendo as fontes",
    "sintetizando": "Alfred está sintetizando os resultados",
    "digitando_codigo": "Alfred está digitando código",
    "revisando_codigo": "Alfred está revisando o código",
    "dissertando": "Alfred está dissertando sobre",
    "olhando_tela": "Alfred está olhando a tela",
    "analisando_contexto": "Alfred está analisando o contexto",
    "preparando_acao": "Alfred está preparando a ação",
    "executando": "Alfred está executando",
    "executando_terminal": "Alfred está executando comando no terminal",
    "executando_testes": "Alfred está executando os testes",
    "diagnosticando_pc": "Alfred está diagnosticando o PC",
    "aplicando_alteracoes": "Alfred está aplicando as alterações",
    "lendo_arquivos": "Alfred está lendo os arquivos",
    "ferramentas": "Alfred está usando ferramentas",
    "organizando": "Alfred está organizando as ideias",
    "programacao": "Alfred está analisando o código",
    "preparando_resposta": "Alfred está preparando a resposta",
    "voz": "Alfred está preparando a resposta de voz",
    "concluido": "Alfred está pronto",
    "erro": "Alfred encontrou um problema",
}

_PADROES_TELA = (
    "minha tela", "na tela", "nesta tela", "nessa tela", "tela atual", "aba aberta",
    "janela ativa", "janela aberta", "o que estou vendo", "o que eu estou vendo",
    "olha a tela", "olhar a tela", "ve a tela", "ver a tela",
)
_PADROES_CODIGO_ACAO = (
    "crie um codigo", "crie um script", "crie uma funcao", "crie um programa",
    "crie um algoritmo", "escreva um codigo", "escreva um script", "escreva uma funcao",
    "escreva um programa", "programe", "programar", "implemente", "implementar",
    "desenvolva", "desenvolver", "refator", "corrija o codigo", "corrigir o codigo",
    "corrija esse codigo", "corrigir esse codigo", "corrija este codigo",
    "debug", "depurar", "compile", "compilar", "rode o codigo", "executar o codigo",
    "escreva em python", "faca em python", "crie em python", "analise o codigo",
    "analisar o codigo", "revise o codigo", "revisar o codigo", "teste o codigo",
    "testar o codigo", "crie testes", "escreva testes",
)
_PADROES_CODIGO_TOPICO = (
    "codigo", "script", "funcao", "classe", "algoritmo", "python", "javascript",
    "typescript", "html", "css", "sql", "api", "bug", "programacao",
)
_PADROES_PESQUISA = (
    "pesquis", "pesquise", "buscar", "busque", "busca", "procur", "procure",
    "investigue", "investigar", "internet", "na web", "online", "fontes",
    "noticia", "noticias", "ultimas", "clima", "previsao", "cotacao", "google",
    "wikipedia", "consulte", "consultar", "verifique na web",
)
_PADROES_ESTUDO = (
    "explique", "explica", "explicar", "o que e", "o que sao", "quem e", "quem sao",
    "como funciona", "me fale sobre", "fale sobre", "disserte", "dissertar",
    "discorra", "discorrer", "resuma", "resumir", "resumo", "estude", "estudar",
    "defina", "definicao", "significado", "diferenca", "por que", "porque",
    "me explique", "me explica", "me diga", "me fala",
)
_PADROES_TERMINAL = (
    "no terminal", "do terminal", "pelo terminal", "comando", "comandos", "shell", "bash",
)
_PADROES_TERMINAL_VERBO = (
    "execute", "executar", "rode", "rodar", "run", "roda", "dispare", "disparar",
)
_PADROES_ACAO = (
    "abra", "abrir", "execute", "executar", "rode", "rodar", "crie", "criar",
    "gere", "gerar", "anote", "anotar", "lembre", "lembrar", "volume", "captura",
    "screenshot", "modo jogo", "modo gaming", "status", "wake word", "terminal",
)

_DETALHES = {
    "tela": "captura sob demanda // contexto local",
    "pesquisa": "fontes web // síntese local",
    "codigo": "code studio // agente de programação",
    "dissertando": "núcleo neural // síntese",
    "acao": "núcleo de ferramentas // execução direta",
    "diagnostico_pc": "hardware // RAM, discos e espaço livre",
    "terminal": "terminal // execução registrada",
    "pensando": "roteador de capacidades // núcleo",
}


def _normalizar(texto: str) -> str:
    base = unicodedata.normalize("NFKD", str(texto or ""))
    base = "".join(ch for ch in base if not unicodedata.combining(ch)).lower()
    return re.sub(r"\s+", " ", base).strip()


def classificar_solicitacao(texto: str) -> str:
    """Associa a solicitação a uma categoria de atividade da UI."""
    t = _normalizar(texto)
    if not t:
        return "pensando"
    if any(p in t for p in _PADROES_TELA):
        return "tela"
    try:
        from diagnostico_pc_alfred import parece_pedido_diagnostico_pc
        if parece_pedido_diagnostico_pc(texto):
            return "diagnostico_pc"
    except Exception:
        if re.search(r"\b(?:pc|computador|maquina|ram|memoria|disco|ssd|particao|espaco livre)\b", t) and re.search(
            r"\b(?:diagnostico|diagnosticar|quanto|quantos|usando|livre|status|verificar)\b", t
        ) and not re.search(r"diagnostico\s+do\s+alfred", t):
            return "diagnostico_pc"
    if any(p in t for p in _PADROES_CODIGO_ACAO):
        return "codigo"
    if any(p in t for p in _PADROES_CODIGO_TOPICO) and any(
        verbo in t
        for verbo in (
            "crie", "criar", "escreva", "escrever", "corrija", "corrigir", "revise",
            "revisar", "analise", "analisar", "teste", "testar", "execute", "executar",
            "rode", "rodar",
        )
    ):
        return "codigo"
    if any(p in t for p in _PADROES_TERMINAL) and any(v in t for v in _PADROES_TERMINAL_VERBO):
        return "terminal"
    if any(p in t for p in _PADROES_PESQUISA):
        return "pesquisa"
    if any(p in t for p in _PADROES_ESTUDO):
        return "dissertando"
    if any(p in t for p in _PADROES_ACAO):
        return "acao"
    return "pensando"


def detalhe_atividade(texto: str) -> str:
    return _DETALHES.get(classificar_solicitacao(texto), _DETALHES["pensando"])


def extrair_tema(texto: str) -> str:
    """Extrai um tema curto para a frase 'dissertando sobre …'."""
    t = " ".join(str(texto or "").split()).strip()
    if not t:
        return ""
    t = re.sub(
        r"^(?:(?:ol[aá]|oi|ei|al[oô])\s*[,!.:;-]?\s*)?alfred\s*[,!.:;-]*\s*",
        "",
        t,
        flags=re.I,
    )
    padroes = (
        r"^(?:por favor[,\s]+)?(?:pode\s+)?(?:me\s+)?(?:explicar|explique|explica|falar|fale|dizer|diga)\s+(?:sobre\s+|a respeito de\s+|acerca de\s+)?",
        r"^(?:por favor[,\s]+)?(?:pesquise|pesquisar|pesquisa|busque|buscar|procure|procurar|investigue|investigar|estude|estudar|consulte|consultar)\s+(?:sobre\s+|a respeito de\s+)?",
        r"^(?:por favor[,\s]+)?(?:disserte|dissertar|discorra|discorrer|resuma|resumir|resume)\s+(?:sobre\s+)?",
        r"^(?:o que (?:[ée]|s[ãa]o)|quem (?:[ée]|s[ãa]o)|como funciona|qual (?:[ée] )?(?:a )?(?:diferen[çc]a|defini[çc][ãa]o|significado)|defina|significado de|fale sobre)\s+",
    )
    for _ in range(3):
        antes = t
        for padrao in padroes:
            t = re.sub(padrao, "", t, flags=re.I).strip()
        if t == antes:
            break
    t = re.sub(r"^entre\s+", "", t, flags=re.I)
    t = t.strip(" .,:;!?\"'")
    if len(t) > 52:
        corte = t[:52]
        if " " in corte:
            corte = corte.rsplit(" ", 1)[0]
        t = corte.rstrip(" .,:;") + "…"
    return t


def sequencia_atividade(texto: str) -> list[str]:
    """Frases que a UI reveza enquanto aguarda a resposta."""
    categoria = classificar_solicitacao(texto)
    tema = extrair_tema(texto) or "o tema"
    if categoria == "tela":
        estados = ("olhando_tela", "analisando_contexto", "preparando_resposta")
    elif categoria == "diagnostico_pc":
        estados = ("pensando", "diagnosticando_pc", "preparando_resposta")
    elif categoria == "terminal":
        estados = ("pensando", "executando_terminal", "preparando_resposta")
    elif categoria == "pesquisa":
        return [
            STATUS["pensando"],
            STATUS["buscando_fontes"],
            STATUS["pesquisando"],
            STATUS["lendo"],
            f"{STATUS['dissertando']} {tema}",
        ]
    elif categoria == "codigo":
        estados = ("pensando", "digitando_codigo", "revisando_codigo", "preparando_resposta")
    elif categoria == "dissertando":
        return [
            STATUS["pensando"],
            f"{STATUS['dissertando']} {tema}",
            STATUS["preparando_resposta"],
        ]
    elif categoria == "acao":
        estados = ("preparando_acao", "executando", "preparando_resposta")
    else:
        estados = ("pensando", "organizando", "preparando_resposta")
    return [STATUS[estado] for estado in estados]


def frase_com_animacao(frase: str, passo: int = 0) -> str:
    base = str(frase or "").rstrip(".… ").strip()
    if not base:
        return ""
    return f"{base}{'.' * (1 + int(passo) % 3)}"


def texto(estado: str, detalhe: str = "") -> str:
    base = STATUS.get(estado, "Alfred está processando")
    return f"{base} {detalhe}".strip()
