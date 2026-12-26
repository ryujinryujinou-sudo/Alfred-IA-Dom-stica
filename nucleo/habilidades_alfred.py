"""Habilidades adaptadas de skills abertas para o Code Studio do ALFRED.

Fontes e licenças:
- Ponytail (MIT) — https://github.com/DietrichGebert/ponytail
- Unslop (CC BY 4.0, Damir Sokolovsky) — https://github.com/heydamir/unslop

Os textos foram traduzidos, condensados e ajustados ao runtime local-first e ao
formato JSON do Code Studio. Atribuições completas em ATRIBUICOES_SKILLS.md.
"""
from __future__ import annotations

import re
import unicodedata

HABILIDADES: dict[str, dict[str, str]] = {
    "ponytail": {
        "nome": "Ponytail",
        "rotulo": "PONYTAIL",
        "descricao": "Menor mudança completa: reutiliza o que existe, evita abstração desnecessária e preserva testes e segurança.",
        "autor": "DietrichGebert",
        "licenca": "MIT",
        "fonte": "https://github.com/DietrichGebert/ponytail",
        "prompt": (
            "Faça a menor mudança completa que resolve o pedido. Antes de editar, leia o trecho e o que ele afeta "
            "(chamadores, testes, exports, config) e reutilize helpers e padrões do projeto. Não crie abstrações, opções, "
            "dependências nem código para depois sem necessidade; prefira deletar ou integrar ao que já existe. Nunca corte "
            "validação em fronteiras de confiança, tratamento de erro que evita perda de dados, segurança, acessibilidade "
            "nem testes: lógica nova relevante merece um teste pequeno. Em bug, corrija a causa raiz no código compartilhado. "
            "Se pular algo ou houver risco, diga em uma linha no fim."
        ),
    },
    "revisao_senior": {
        "nome": "Revisão Sênior",
        "rotulo": "REVISAO SENIOR",
        "descricao": "Revisão de diff e código conectado com achados concretos, priorizados por correção, segurança e testes.",
        "autor": "DietrichGebert",
        "licenca": "MIT",
        "fonte": "https://github.com/DietrichGebert/ponytail",
        "prompt": (
            "Revise como quem será chamado se o código quebrar. Leia o diff e o código conectado (chamadores, funções "
            "chamadas, testes), não só as linhas alteradas. Ordene por correção, segurança, escala, testes, desempenho e "
            "simplicidade. Cada achado precisa de caso concreto (entrada ou situação que leva a resultado errado) e do menor "
            "conserto possível. Agrupe em 'Corrigir já' (bug, segurança, perda de dados, quebra no uso esperado), 'Deveria "
            "corrigir' (risco sem teste, lentidão real, duplicação) e 'Opcional'. Não reporte preferência de estilo nem "
            "suposição sem caso. Nesta revisão, não altere arquivos."
        ),
    },
    "unslop": {
        "nome": "Unslop",
        "rotulo": "UNSLOP",
        "descricao": "Polimento de interfaces para evitar aparência genérica de IA, respeitando a identidade visual do projeto.",
        "autor": "Damir Sokolovsky (@heydamir)",
        "licenca": "CC-BY-4.0",
        "fonte": "https://github.com/heydamir/unslop",
        "prompt": (
            "Ao criar ou polir uma interface, evite aparência genérica de IA e respeite a identidade visual já existente do "
            "projeto (no ALFRED, o tema NETRUNNER). Primeiro identifique a direção visual a partir do produto; depois ajuste "
            "nesta ordem: espaçamento, cor, ícones, texto, tipografia, layout, detalhes e movimento. Evite gradientes roxos, "
            "brilhos, texto em gradiente, emojis como ícones, selos de 'novo', cartões genéricos e animações em loop. Use "
            "hierarquia clara, contraste acessível, foco visível, alvos de toque confortáveis e movimento discreto com uma "
            "curva só. Preserve componentes e tokens existentes e entregue a tela completa, sem placeholder visual."
        ),
    },
}

_ALIASES = {
    "ponytail": "ponytail",
    "revisao_senior": "revisao_senior",
    "revisao senior": "revisao_senior",
    "revisao-senior": "revisao_senior",
    "review": "revisao_senior",
    "unslop": "unslop",
}

_RE_UI = re.compile(
    r"\b(?:unslop|interface|interfaces|frontend|front[- ]?end|ui|ux|design|visual|layout|css|scss|"
    r"tailwind|html|tela|telas|pagina|paginas|site|sites|website|landing|dashboard|hud|tema|temas|"
    r"estilo|estilos|botao|botoes|menu|modal|formulario)\b"
)
_RE_REVISAO = re.compile(
    r"\b(?:revisao|revisar|revise|revisa|review|code review|auditoria|auditar|audite|audit|"
    r"pontos fracos|o que pode quebrar|analise critica|revisao senior)\b"
)
_RE_EDICAO = re.compile(
    r"\b(?:corrija|corrigir|corrige|implemente|implementar|implementa|refatore|refatorar|refatora|"
    r"altere|alterar|altera|modifique|modificar|modifica|crie|criar|cria|adicione|adicionar|adiciona|"
    r"remova|remover|remove|renomeie|renomear|atualize|atualizar|conserte|consertar|escreva|escrever)\b"
)


def _norm(texto: str) -> str:
    base = unicodedata.normalize("NFKD", str(texto or ""))
    base = "".join(ch for ch in base if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", base.lower()).strip()


def _resolver_nome(nome: str) -> str:
    chave = _norm(nome).replace(" ", "_")
    if chave in HABILIDADES:
        return chave
    return _ALIASES.get(_norm(nome), _ALIASES.get(chave, ""))


def listar_habilidades() -> list[dict[str, str]]:
    """Lista metadados públicos das habilidades adaptadas (sem os prompts)."""
    return [
        {
            "id": chave,
            "nome": dados["nome"],
            "descricao": dados["descricao"],
            "autor": dados["autor"],
            "licenca": dados["licenca"],
            "fonte": dados["fonte"],
        }
        for chave, dados in HABILIDADES.items()
    ]


def obter_habilidade(nome: str) -> dict[str, str] | None:
    chave = _resolver_nome(nome)
    if not chave:
        return None
    return {"id": chave, **HABILIDADES[chave]}


def texto_habilidade(nome: str) -> str:
    chave = _resolver_nome(nome)
    return HABILIDADES[chave]["prompt"] if chave else ""


def selecionar_habilidades(prompt: str, modo: str = "auto", limite: int = 2) -> list[str]:
    """Escolhe habilidades por modo e intenção, sem custo de modelo ou rede."""
    base = _norm(prompt)
    modo_norm = _norm(modo).replace("-", "_").replace(" ", "_")
    if modo_norm in {"", "auto", "gerar", "chat"}:
        if _RE_REVISAO.search(base) and not _RE_EDICAO.search(base):
            modo_norm = "revisar_diff"
        else:
            modo_norm = "editar"
    if modo_norm in {"revisar", "revisao", "review", "revisar_diff", "auditar", "auditoria", "code_review"}:
        modo_norm = "revisar_diff"
    elif modo_norm in {"corrigir", "depurar", "refatorar", "editar", "gerar_testes", "testes"}:
        modo_norm = "editar"
    elif modo_norm in {"explicar", "testar", "rodar", "rodar_testes"}:
        return []

    if modo_norm not in {"revisar_diff", "editar"}:
        return []

    limite = max(1, min(3, int(limite or 2)))
    ui = "unslop" in base or bool(_RE_UI.search(base))
    if modo_norm == "revisar_diff":
        nomes = ["revisao_senior"]
        if ui:
            nomes.append("unslop")
        return nomes[:limite]

    nomes = ["ponytail"]
    if ui:
        nomes.append("unslop")
    return nomes[:limite]


def habilidades_para_prompt(nomes: list[str] | tuple[str, ...] | None) -> str:
    """Monta o bloco de diretrizes ativas para o prompt de sistema do Code Studio."""
    regras: list[str] = []
    vistos: set[str] = set()
    for nome in nomes or ():
        chave = _resolver_nome(nome)
        if not chave or chave in vistos:
            continue
        vistos.add(chave)
        dados = HABILIDADES[chave]
        regras.append(f"- [{dados['rotulo']}] {dados['prompt']}")
    if not regras:
        return ""
    return (
        "HABILIDADES ATIVAS (diretrizes adaptadas de skills abertas; mantenha o formato JSON e a política do Code Studio):\n"
        + "\n".join(regras)
    )
