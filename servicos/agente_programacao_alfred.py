"""Agente de programação do Code Studio: chat, contexto, patch e loop editar-testar-corrigir."""
from __future__ import annotations

import difflib
import inspect
import json
import os
import re
import shlex
import shutil
import time
import unicodedata
import uuid
from pathlib import Path, PurePosixPath
from typing import Any, Callable

import caminhos_alfred  # noqa: F401
import ferramentas_alfred as fa
from habilidades_alfred import habilidades_para_prompt, selecionar_habilidades
from codigo_studio_alfred import (
    detectar_comando_testes,
    diagnosticar_projeto,
    executar_comando_terminal_detalhado,
    executar_testes,
    git_diff,
)
from diagnostico_pc_alfred import (
    coletar_diagnostico_pc,
    formatar_diagnostico_pc,
    parece_pedido_diagnostico_pc,
)
from indice_projeto_alfred import buscar_hits_no_indice, indexar_projeto

_DIRS_PROIBIDOS = {
    ".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__",
    "backups", ".backups_alfred", ".ssh", ".gnupg", ".aws", ".config", ".local",
}
_DIRS_IGNORADOS_CONTEXTO = _DIRS_PROIBIDOS | {
    ".mypy_cache", ".pytest_cache", "dist", "build", "dados", "logs", "payload", "anexos",
}
_SUFIXOS_SENSIVEIS = (".pem", ".key", ".p12", ".pfx", ".crt")
_NOMES_SENSIVEIS = {
    "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "credentials.json", "token.json",
    "secrets.json", ".netrc", ".npmrc", ".pypirc",
}
_EXTENSOES_CONTEXTO = {
    ".py", ".pyw", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".json",
    ".md", ".txt", ".sh", ".bash", ".css", ".scss", ".sass", ".less", ".html", ".htm",
    ".vue", ".svelte", ".yml", ".yaml", ".toml", ".ini", ".cfg", ".sql",
    ".rs", ".go", ".c", ".h", ".cpp", ".cc", ".cxx", ".hpp", ".java", ".kt", ".kts",
    ".cs", ".php", ".rb", ".swift", ".lua", ".dart", ".scala", ".ex", ".exs",
    ".r", ".pl", ".pm", ".hs", ".clj", ".fs", ".fsx", ".zig", ".nim", ".proto",
    ".graphql", ".gql",
}
_EXTENSOES_TEXTO_ANEXO = _EXTENSOES_CONTEXTO | {".csv", ".xml", ".log", ".conf", ".properties", ".gitignore"}
_EXTENSOES_IMAGEM_ANEXO = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".tiff", ".tif", ".ico"}
_EXTENSOES_VIDEO_ANEXO = {".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v", ".gifv"}
_ANEXO_MAX_MB_PADRAO = 80
_ANEXO_TEXTO_CHARS_PADRAO = 6000
_PADROES_SEGREDO = (
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{20,}\b"),
    re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{24,}\b"),
)
_STOPWORDS = {
    "para", "com", "sem", "uma", "umas", "uns", "dos", "das", "que", "como", "onde",
    "quando", "porque", "por", "este", "esta", "isso", "esse", "essa", "arquivo",
    "arquivos", "codigo", "código", "projeto", "funcao", "função", "favor", "preciso",
    "quero", "deve", "deveria", "pode", "poderia", "faca", "faça", "crie", "criar",
    "corrija", "corrigir", "explique", "explicar", "revise", "revisar", "teste", "testes",
    "refatore", "refatorar", "altere", "alterar", "adicione", "adicionar", "implemente",
    "implementar", "rode", "rodar", "execute", "executar", "this", "that", "with", "from",
    "return", "true", "false", "none", "self", "def", "class", "import", "para",
}
_FORMATO_JSON = (
    'Retorne SOMENTE um único objeto JSON válido, sem texto fora do JSON, no formato:\n'
    '{"resposta":"resumo curto em português do Brasil",'
    '"plano":["passo curto"],'
    '"acoes":[{"tipo":"editar","caminho":"relativo/ao/projeto.py",'
    '"trecho_antigo":"trecho exato existente","trecho_novo":"trecho substituto"}]}\n'
    'Tipos de ação permitidos:\n'
    '- "editar": substitui um trecho_antigo exato e único por trecho_novo (preferido para mudanças cirúrgicas).\n'
    '- "criar": cria um arquivo novo com "conteudo" completo (inclusive em subpastas; os diretórios são criados automaticamente).\n'
    '- "substituir": reescreve um arquivo existente com "conteudo" completo.\n'
    '- "patch": aplica um diff unificado em "diff" (opcional).\n'
    '- "comando": executa um comando não destrutivo no terminal integrado com {"tipo":"comando","comando":"...","descricao":"..."} '
    '(sem operadores de shell, sudo ou caminhos sensíveis; use quando o usuário pedir para executar/testar algo ou para verificar o resultado).\n'
    '- "diagnostico": coleta o diagnóstico real do PC (RAM, swap, CPU, discos físicos, partições e espaço livre) '
    'com {"tipo":"diagnostico"}. Use para pedidos sobre RAM, memória, discos ou espaço livre.\n'
    'Se não houver alteração a fazer, use "acoes": []. '
    'Para pedidos de criar/programar projeto, app, calculadora, script, site ou arquivo, retorne ações "criar"/"substituir" '
    'com o conteúdo completo; nunca responda apenas com comando mkdir, plano vazio ou texto dizendo que programou.\n'
    'Nunca altere .env, chaves, credenciais ou arquivos fora da raiz do projeto. '
    'Comandos destrutivos, operadores de shell e leitura de segredos são bloqueados pela política do Code Studio.'
)
_PROMPT_SISTEMA = (
    "Você é o ALFRED no Code Studio, um engenheiro de software sênior trabalhando no projeto local. "
    "Responda em português do Brasil, de forma objetiva e técnica. "
    "Você domina e programa em várias linguagens: Python, JavaScript, TypeScript, HTML/CSS, Shell, SQL, "
    "Rust, Go, C/C++, Java, C#, Kotlin, Swift, PHP, Ruby, Lua, Dart e outras; use a linguagem pedida com código "
    "idiomático, completo, imports explícitos e tratamento de erros previsível. "
    "Use o contexto fornecido para localizar símbolos e trechos reais; não invente arquivos ou APIs. "
    "Preserve o comportamento existente e faça mudanças mínimas e seguras. "
    "A pasta do projeto informada no contexto já é a raiz ativa: use sempre caminhos relativos a ela, nunca caminhos absolutos. "
    "A raiz ativa já existe: não crie uma subpasta com o mesmo nome da raiz e não use 'mkdir' para recriar a pasta do projeto; "
    "ações de arquivo já criam subpastas automaticamente. "
    "Quando o projeto estiver vazio e o pedido for criar um app completo, crie os arquivos completos e executáveis de uma vez, "
    "sem placeholders (até 8 ações por rodada; divida em mais rodadas apenas se necessário). "
    "Seja conciso para máquinas modestas: em apps/scripts simples prefira um único arquivo principal (ou poucos arquivos) "
    "com código limpo, sem comentários longos nem estrutura desnecessária. "
    "Nunca afirme que criou ou programou arquivos sem incluir as ações de arquivo correspondentes. "
    "Quando o pedido envolver execução no terminal ou diagnóstico do PC, use as ações de ferramenta do formato JSON. "
    + _FORMATO_JSON
)
_TIPOS_ARQUIVO = {"editar", "criar", "substituir", "patch"}
_TIPOS_FERRAMENTA = {"comando", "diagnostico"}
_MODOS_LEITURA = {"explicar", "revisar_diff", "testar"}
_MAPA_MODOS = {
    "auto": "auto", "": "auto", "gerar": "auto", "chat": "auto",
    "editar": "editar", "corrigir": "editar", "depurar": "editar", "refatorar": "editar",
    "gerar_testes": "gerar_testes", "testes": "gerar_testes", "gerar testes": "gerar_testes",
    "explicar": "explicar", "revisar": "revisar_diff", "revisar_diff": "revisar_diff",
    "revisar diff": "revisar_diff", "testar": "testar", "rodar": "testar",
    "rodar_testes": "testar", "rodar testes": "testar",
}
_INSTRUCOES_MODO = {
    "explicar": "Explique o código, o fluxo e os pontos importantes sem alterar arquivos.",
    "revisar_diff": "Revise o diff atual e os arquivos relevantes, apontando bugs, riscos e melhorias sem alterar arquivos.",
    "corrigir": "Corrija erros de sintaxe, lógica ou execução no código indicado.",
    "refatorar": "Refatore mantendo o comportamento observável e melhorando clareza e organização.",
    "gerar_testes": "Crie ou atualize testes automatizados relevantes para o código indicado.",
    "editar": "Implemente exatamente o pedido do usuário com a menor alteração segura possível, usando código completo e idiomático na linguagem pedida.",
}


class PedidoCancelado(RuntimeError):
    """Cancelamento cooperativo solicitado pelo usuário."""


def _norm(texto: str) -> str:
    base = unicodedata.normalize("NFKD", str(texto or ""))
    base = "".join(ch for ch in base if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", base.lower()).strip()


def _emitir(on_evento: Callable[[dict[str, Any]], Any] | None, tipo_evento: str, **dados: Any) -> None:
    if not on_evento:
        return
    try:
        on_evento({"tipo": tipo_evento, **dados})
    except Exception:
        pass


def _cancelado(cancelar: Callable[[], bool] | None) -> bool:
    if not callable(cancelar):
        return False
    try:
        return bool(cancelar())
    except Exception:
        return False


def _chunk_texto(parte: Any) -> str:
    if isinstance(parte, str):
        return parte
    if isinstance(parte, dict):
        msg = parte.get("message")
        if isinstance(msg, dict):
            return str(msg.get("content") or "")
        return str(parte.get("content") or parte.get("response") or "")
    msg = getattr(parte, "message", None)
    if msg is not None:
        return str(getattr(msg, "content", "") or "")
    return str(getattr(parte, "content", "") or "")


def _resolver_projeto(caminho: str | Path | None) -> tuple[bool, Path | str]:
    bruto = str(caminho or "").strip()
    if not bruto:
        return False, "pasta do projeto não informada"
    p = Path(bruto).expanduser()
    try:
        raiz = p.resolve()
    except Exception as exc:
        return False, f"pasta inválida: {exc}"
    if not raiz.exists() or not raiz.is_dir():
        return False, f"pasta do projeto não encontrada: {raiz}"
    return True, raiz


_RE_CRIACAO_INTENCAO = re.compile(
    r"\b(?:cri(?:e|ar|a|asse|arem|ando)|ger(?:e|ar|a|asse|ando)|mont(?:e|ar|a|asse|ando)|"
    r"faz(?:er|a|endo)?|faca|desenvolv(?:a|er|esse|endo)|constru(?:a|ir|isse|indo)|"
    r"inici(?:e|ar|a|asse|ando)|comec(?:e|ar|a|asse|ando))\b"
)
_RE_PASTA_PROJETO = re.compile(r"\b(?:pasta|diretorio|folder|projeto)\b")
_RE_CAMINHO_ASPAS = re.compile(r"""["'“”‘’]([^"'“”‘’\n]+)["'“”‘’]""")
_RE_CAMINHO_ABSOLUTO = re.compile(r"""(?<![\w/])((?:~|/)[^\s"'“”‘’,;:!?()<>]+)""")
_RE_CAMINHO_COMUM = re.compile(
    r"""(?<![\w/])((?:Documentos|Downloads|Desktop|Área de Trabalho|Area de Trabalho|Projetos|Projects)(?:/[^\s"'“”‘’,;:!?()<>]*)?)""",
    re.I,
)
_RE_PREPOSICAO_DESTINO = re.compile(
    r"\b(?:em|dentro\s+de|no|na|para|pra|como|ate|chamad[ao]|nome)\s*(?:o\s+|a\s+|um\s+|uma\s+)?[\"'“”‘’]?$"
)
_RE_NOME_PASTA = (
    re.compile(r"""\bchamad[ao]\s+["'“”‘’]?([^"'“”‘’\s,;:!?()]+)"""),
    re.compile(r"""\bcom\s+(?:o\s+)?nome\s+["'“”‘’]?([^"'“”‘’\s,;:!?()]+)"""),
    re.compile(r"""\bnomead[ao]\s+["'“”‘’]?([^"'“”‘’\s,;:!?()]+)"""),
    re.compile(r"""\bpasta\s+["'“”‘’]?([^"'“”‘’\s,;:!?()]+)"""),
)
_NOMES_NAO_PASTA = {
    "em", "no", "na", "para", "pra", "pro", "de", "do", "da", "com", "sem", "chamada",
    "chamado", "dentro", "que", "e", "ou", "a", "o", "um", "uma", "desta", "desse",
}
_LINGUAGEM_POR_EXT = {
    ".py": "python", ".pyw": "python", ".js": "javascript", ".mjs": "javascript",
    ".cjs": "javascript", ".ts": "typescript", ".tsx": "tsx", ".jsx": "jsx",
    ".json": "json", ".md": "markdown", ".txt": "text", ".sh": "bash", ".bash": "bash",
    ".css": "css", ".scss": "scss", ".sass": "sass", ".less": "less",
    ".html": "html", ".htm": "html", ".vue": "vue", ".svelte": "svelte",
    ".yml": "yaml", ".yaml": "yaml", ".toml": "toml", ".ini": "ini", ".cfg": "ini",
    ".sql": "sql", ".rs": "rust", ".go": "go", ".c": "c", ".h": "c", ".cpp": "cpp",
    ".cc": "cpp", ".cxx": "cpp", ".hpp": "cpp", ".java": "java", ".kt": "kotlin",
    ".kts": "kotlin", ".cs": "csharp", ".php": "php", ".rb": "ruby", ".swift": "swift",
    ".lua": "lua", ".dart": "dart", ".scala": "scala", ".ex": "elixir", ".exs": "elixir",
    ".r": "r", ".pl": "perl", ".pm": "perl", ".hs": "haskell", ".clj": "clojure",
    ".fs": "fsharp", ".fsx": "fsharp", ".zig": "zig", ".nim": "nim", ".proto": "protobuf",
    ".graphql": "graphql", ".gql": "graphql", ".csv": "csv", ".xml": "xml",
}
_LINGUAGENS_PEDIDO = (
    ("python", r"\b(?:python|py|django|flask|fastapi|tkinter|pygame)\b"),
    ("typescript", r"\b(?:typescript|ts)\b"),
    ("javascript", r"\b(?:javascript|js|node(?:\.js)?|react|vue|angular|express)\b"),
    ("html/css", r"\b(?:html|css|frontend|p[aá]gina web|site)\b"),
    ("shell", r"\b(?:bash|shell|zsh|script de terminal)\b"),
    ("sql", r"\b(?:sql|sqlite|postgres|postgresql|mysql|mariadb|banco de dados)\b"),
    ("rust", r"\brust\b"),
    ("go", r"\bgolang\b"),
    ("c/c++", r"\b(?:c\+\+|cpp|linguagem c)\b"),
    ("java", r"\bjava\b"),
    ("c#", r"\b(?:c#|csharp|\.net)\b"),
    ("php", r"\bphp\b"),
    ("ruby", r"\bruby\b"),
    ("kotlin", r"\bkotlin\b"),
    ("swift", r"\bswift\b"),
    ("lua", r"\blua\b"),
    ("dart", r"\bdart\b"),
    ("scala", r"\bscala\b"),
)
_RE_PEDIDO_CODIGO = re.compile(
    r"\b(?:calculadora|app|aplicativo|programa|programar|programe|programado|script|site|p[aá]gina|"
    r"frontend|backend|jogo|api|bot|sistema|ferramenta|fun[cç][aã]o|classe|componente|servidor|cli|"
    r"projeto|arquivo|arquivos|c[oó]digo|python|javascript|typescript|html|css|java|rust|golang|"
    r"c\+\+|cpp|c#|csharp|php|ruby|kotlin|swift|lua|dart|sql|shell|bash)\b",
    re.I,
)


def _detectar_linguagem_pedido(prompt: str) -> str:
    norm = _norm(prompt)
    for nome, padrao in _LINGUAGENS_PEDIDO:
        if re.search(padrao, norm):
            return nome
    return ""


def _pedido_exige_arquivos(prompt: str, modo: str, permitir_edicao: bool = True) -> bool:
    if not permitir_edicao or modo in _MODOS_LEITURA or modo == "testar":
        return False
    norm = _norm(prompt)
    if not _RE_PEDIDO_CODIGO.search(norm):
        return False
    if "pasta vazia" in norm and not re.search(r"\b(?:calculadora|script|site|app|programa|c[oó]digo|arquivo)\b", norm):
        return False
    return bool(
        _RE_CRIACAO_INTENCAO.search(norm)
        or re.search(
            r"\b(?:programe|programar|codifique|codificar|implemente|implementar|escreva|escrever|"
            r"crie|criar|desenvolva|desenvolver|fa[cç]a|gerar|gere)\b",
            norm,
        )
    )


def _candidatos_caminho_pedido(prompt: str) -> list[str]:
    texto = str(prompt or "")
    achados: list[tuple[int, str]] = []

    def _adicionar(inicio: int, bruto: str) -> None:
        token = str(bruto or "").strip().rstrip(".,;:!?)]}")
        if not token or token in {"~", "/"} or token.startswith("//") or "://" in token:
            return
        if not (token.startswith("~") or token.startswith("/") or re.match(
            r"^(?:Documentos|Downloads|Desktop|Área de Trabalho|Area de Trabalho|Projetos|Projects)(?:/|$)",
            token,
            flags=re.I,
        )):
            return
        # Só considera caminho usado como destino explícito de criação.
        antes = _norm(texto[max(0, inicio - 70):inicio])
        if not _RE_PREPOSICAO_DESTINO.search(antes):
            return
        for pos, existente in achados:
            if existente.rstrip("/") == token.rstrip("/") and abs(pos - inicio) <= 4:
                return
        achados.append((inicio, token))

    for m in _RE_CAMINHO_ASPAS.finditer(texto):
        _adicionar(m.start(1), m.group(1))
    for m in _RE_CAMINHO_ABSOLUTO.finditer(texto):
        _adicionar(m.start(1), m.group(1))
    for m in _RE_CAMINHO_COMUM.finditer(texto):
        _adicionar(m.start(1), m.group(1))
    achados.sort(key=lambda item: item[0])
    return [token for _pos, token in achados]


def _extrair_nome_pasta_pedido(prompt: str) -> str:
    texto = str(prompt or "")
    for padrao in _RE_NOME_PASTA:
        for m in padrao.finditer(texto):
            bruto = str(m.group(1) or "").strip().rstrip(".,;:!?")
            if not bruto:
                continue
            norm = _norm(bruto)
            if norm in _NOMES_NAO_PASTA:
                continue
            if re.search(r"[\\/]", bruto) or bruto in {".", ".."}:
                continue
            if len(bruto) > 80:
                continue
            if re.fullmatch(r"[\w .\-]+", bruto, flags=re.UNICODE):
                return bruto.strip()
    return ""


def _nome_pasta_seguro(nome: str) -> bool:
    texto = str(nome or "").strip()
    if not texto or texto in {".", ".."} or texto.startswith("."):
        return False
    if re.search(r"[\\/]", texto):
        return False
    return bool(re.fullmatch(r"[\w .\-]+", texto, flags=re.UNICODE))


_RE_CRIAR_PASTA_CLAUSULA = re.compile(
    r"(?is)\b(?:(?:eu\s+)?gostaria\s+que\s+voc[eê]\s+|quero\s+que\s+voc[eê]\s+|voc[eê]\s+)?"
    r"(?:criasse|crie|criar|cria)\s+(?:uma\s+)?(?:pasta|diret[oó]rio)\b"
    r"(?:(?![.!?\n;]).)*?"
    r"(?:\b(?:chamada|chamado|nomeada|nomeado)\s+['\"“”]?[^'\"“”\s,;.!?]+['\"“”]?)?"
    r"(?:\s*[,.!?;]\s*|\s+e\s+|\s+(?=(?:dentro|que|para|onde)\s+)|$)"
)


def neutralizar_pedido_pasta_ativa(prompt: str, nome_raiz: str = "") -> str:
    """Remove a etapa de criar a pasta quando ela já virou a raiz ativa do projeto."""
    texto = str(prompt or "").strip()
    if not texto:
        return texto
    novo = _RE_CRIAR_PASTA_CLAUSULA.sub("", texto, count=1).strip(" ,;:\n\t")
    if not novo or len(novo) < 8:
        return texto
    novo = re.sub(r"(?i)\bdentro\s+(?:desta|dessa|da)\s+pasta\b", "na pasta ativa", novo)
    novo = re.sub(
        r"(?i)^(?:alfred[,\s]+)(?=(?:na\s+pasta|programe|crie|fa[cç]a|desenvolva|escreva|implemente))",
        "",
        novo,
    ).strip()
    return novo or texto


def preparar_projeto_para_pedido(prompt: str, projeto_atual: str | Path | None) -> dict[str, Any]:
    """Prepara uma pasta/projeto permitido solicitado explicitamente fora da raiz atual.

    Retorna ok=False somente quando há um destino explícito bloqueado/inválido; pedidos
    normais dentro do projeto atual retornam ok=True com mudou=False.
    """
    texto = str(prompt or "")
    norm = _norm(texto)
    resultado_base = {
        "ok": True, "mudou": False, "criado": False, "atual": False,
        "projeto": str(Path(projeto_atual).expanduser()) if projeto_atual else "",
        "alvo": "", "erro": "",
    }
    if not texto.strip():
        return resultado_base
    if not _RE_CRIACAO_INTENCAO.search(norm) or not _RE_PASTA_PROJETO.search(norm):
        return resultado_base
    caminhos = _candidatos_caminho_pedido(texto)
    if not caminhos:
        return resultado_base
    nome_extra = _extrair_nome_pasta_pedido(texto)
    if nome_extra and not _nome_pasta_seguro(nome_extra):
        return {
            **resultado_base,
            "ok": False,
            "erro": f"nome de pasta inválido ou sensível bloqueado pela política de segurança: {nome_extra}",
        }

    bruto = caminhos[0]
    try:
        p = Path(bruto).expanduser()
        if not p.is_absolute():
            p = Path("~").expanduser() / p
        alvo = p.resolve(strict=False)
    except Exception as exc:
        return {**resultado_base, "ok": False, "erro": f"pasta inválida no pedido: {exc}"}

    raizes = []
    try:
        raizes = [Path(r).resolve() for r in fa._raizes_escrita_permitidas()]
    except Exception:
        raizes = []
    if not raizes:
        return {**resultado_base, "ok": False, "erro": "nenhuma raiz de escrita permitida configurada"}

    # Quando o caminho aponta uma raiz ampla (ex.: ~/Documentos), usa o nome informado.
    raiz_ampla = any(alvo == r for r in raizes) or alvo == getattr(fa, "_RAIZ_USUARIO", Path.home())
    if raiz_ampla:
        if not nome_extra:
            return {
                **resultado_base,
                "ok": False,
                "erro": f"informe o nome da nova pasta dentro de {alvo}",
            }
        alvo = (alvo / nome_extra).resolve(strict=False)
    elif nome_extra and alvo.exists() and alvo.is_dir() and nome_extra.lower() != alvo.name.lower():
        # "crie uma pasta em ~/Documentos existente chamada teste" -> cria subpasta.
        alvo = (alvo / nome_extra).resolve(strict=False)
    elif nome_extra and not alvo.exists() and nome_extra.lower() != alvo.name.lower():
        # Caminho direto sem o nome final: mantém o caminho explícito do usuário.
        pass

    try:
        atual = Path(str(projeto_atual or "")).expanduser().resolve(strict=False) if projeto_atual else None
    except Exception:
        atual = None
    if atual is not None:
        try:
            alvo.relative_to(atual)
            if alvo == atual:
                return {**resultado_base, "ok": True, "atual": True, "alvo": str(alvo), "projeto": str(atual)}
            return {**resultado_base, "ok": True, "mudou": False, "alvo": str(alvo)}
        except ValueError:
            pass

    raiz_mae = None
    for r in raizes:
        try:
            alvo.relative_to(r)
            raiz_mae = r
            break
        except ValueError:
            continue
    if raiz_mae is None:
        return {
            **resultado_base,
            "ok": False,
            "alvo": str(alvo),
            "erro": f"pasta fora das áreas de escrita permitidas pela política de segurança: {alvo}",
        }
    rel_parts = alvo.relative_to(raiz_mae).parts
    if not rel_parts:
        return {**resultado_base, "ok": False, "alvo": str(alvo), "erro": f"selecione uma pasta específica, não {alvo}"}
    if any(parte.startswith(".") for parte in rel_parts):
        return {
            **resultado_base,
            "ok": False,
            "alvo": str(alvo),
            "erro": f"pasta oculta ou sensível bloqueada pela política de segurança: {alvo}",
        }
    try:
        if fa._parte_bloqueada(alvo) or _nome_sensivel(PurePosixPath(*rel_parts)):
            return {
                **resultado_base,
                "ok": False,
                "alvo": str(alvo),
                "erro": f"pasta sensível bloqueada pela política de segurança: {alvo}",
            }
    except Exception:
        pass
    if alvo.exists() and not alvo.is_dir():
        return {**resultado_base, "ok": False, "alvo": str(alvo), "erro": f"o caminho informado é um arquivo, não uma pasta: {alvo}"}

    criado = False
    try:
        if not alvo.exists():
            alvo.mkdir(parents=True, exist_ok=True)
            criado = True
        alvo_real = alvo.resolve()
        alvo_real.relative_to(raiz_mae.resolve())
    except Exception as exc:
        return {**resultado_base, "ok": False, "alvo": str(alvo), "erro": f"não foi possível preparar a pasta {alvo}: {exc}"}
    return {
        "ok": True,
        "mudou": True,
        "criado": criado,
        "atual": False,
        "projeto": str(alvo_real),
        "alvo": str(alvo_real),
        "erro": "",
    }


def _tamanho_legivel(tamanho: int) -> str:
    valor = float(max(0, int(tamanho or 0)))
    for unidade in ("B", "KB", "MB", "GB"):
        if valor < 1024 or unidade == "GB":
            return f"{int(valor)} B" if unidade == "B" else f"{valor:.1f} {unidade}"
        valor /= 1024.0
    return f"{valor:.1f} GB"


def _categoria_anexo(caminho: Path) -> str:
    ext = caminho.suffix.lower()
    if ext in _EXTENSOES_IMAGEM_ANEXO:
        return "imagem/gif"
    if ext in _EXTENSOES_VIDEO_ANEXO:
        return "vídeo"
    if ext in _EXTENSOES_TEXTO_ANEXO:
        if ext in {
            ".py", ".pyw", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".sh", ".bash",
            ".css", ".html", ".htm", ".sql", ".rs", ".go", ".c", ".h", ".cpp", ".java",
            ".json", ".yml", ".yaml", ".toml", ".ini", ".cfg",
        }:
            return "código"
        return "texto"
    return "arquivo"


def preparar_anexos_chat(
    projeto: str | Path,
    caminhos: list[str] | tuple[str, ...],
    max_chars: int | None = None,
) -> dict[str, Any]:
    """Valida anexos do Code Chat: textos entram no prompt; mídias viram assets em anexos/."""
    ok, raiz = _resolver_projeto(projeto)
    if not ok:
        return {"ok": False, "erro": str(raiz), "prompt": "", "anexos": [], "erros": [str(raiz)]}
    raiz = Path(raiz)
    try:
        max_mb = int(os.environ.get("ALFRED_CODE_ANEXO_MAX_MB", str(_ANEXO_MAX_MB_PADRAO)) or _ANEXO_MAX_MB_PADRAO)
    except Exception:
        max_mb = _ANEXO_MAX_MB_PADRAO
    max_bytes = max(1, max_mb) * 1024 * 1024
    try:
        limite_chars = int(max_chars if max_chars is not None else (
            os.environ.get("ALFRED_CODE_ANEXO_TEXTO_CHARS", str(_ANEXO_TEXTO_CHARS_PADRAO))
            or _ANEXO_TEXTO_CHARS_PADRAO
        ))
    except Exception:
        limite_chars = _ANEXO_TEXTO_CHARS_PADRAO
    restante_chars = max(500, limite_chars)

    anexos: list[dict[str, Any]] = []
    erros: list[str] = []
    blocos: list[str] = []
    tem_midia = False
    vistos: set[str] = set()

    for bruto in caminhos or []:
        texto_bruto = str(bruto or "").strip()
        if not texto_bruto:
            continue
        try:
            origem = Path(texto_bruto).expanduser().resolve()
        except Exception as exc:
            erros.append(f"{texto_bruto}: caminho inválido ({exc})")
            continue
        chave = str(origem)
        if chave in vistos:
            continue
        vistos.add(chave)
        if not origem.exists() or not origem.is_file():
            erros.append(f"{origem.name or origem}: arquivo não encontrado")
            continue
        try:
            if _nome_sensivel(PurePosixPath(origem.name)) or fa._parte_bloqueada(origem):
                erros.append(f"{origem.name}: arquivo sensível bloqueado pela política de segurança")
                continue
        except Exception:
            pass
        try:
            tamanho = origem.stat().st_size
        except Exception as exc:
            erros.append(f"{origem.name}: não foi possível ler o tamanho ({exc})")
            continue
        if tamanho > max_bytes:
            erros.append(f"{origem.name}: excede o limite de {max_mb} MB")
            continue
        categoria = _categoria_anexo(origem)
        ext = origem.suffix.lower()
        eh_texto = ext in _EXTENSOES_TEXTO_ANEXO or ext == ".gitignore"
        conteudo_texto = ""
        if eh_texto:
            try:
                with origem.open("rb") as fh:
                    amostra = fh.read(min(tamanho, 160_000))
                if b"\x00" in amostra[:4096]:
                    eh_texto = False
                else:
                    conteudo_texto = amostra.decode("utf-8", errors="replace")
            except Exception as exc:
                erros.append(f"{origem.name}: falha ao ler texto ({exc})")
                continue
        if eh_texto:
            truncado = False
            if len(conteudo_texto) > restante_chars:
                conteudo_texto = conteudo_texto[:restante_chars]
                truncado = True
                restante_chars = 0
            else:
                restante_chars = max(0, restante_chars - len(conteudo_texto))
            anexos.append({
                "nome": origem.name,
                "origem": str(origem),
                "categoria": categoria,
                "tamanho": tamanho,
                "caminho": "",
                "texto_incluido": True,
            })
            lang = _LINGUAGEM_POR_EXT.get(ext, "")
            nota = " [trecho truncado por limite de contexto]" if truncado else ""
            blocos.append(
                f"- {origem.name} [{categoria}, {_tamanho_legivel(tamanho)}] -> conteúdo{nota}:\n"
                f"```{lang}\n{conteudo_texto.rstrip()}\n```"
            )
            continue

        # Mídia/binário: copia para <projeto>/anexos sem sobrescrever arquivos existentes.
        try:
            try:
                rel_ja = origem.relative_to(raiz).as_posix()
                caminho_rel = rel_ja
                copiado = False
            except ValueError:
                destino_dir = raiz / "anexos"
                if _nome_sensivel(PurePosixPath("anexos")):
                    raise RuntimeError("pasta de anexos bloqueada")
                destino_dir.mkdir(parents=True, exist_ok=True)
                nome_seguro = re.sub(r"[^\w.\- ]+", "_", origem.name, flags=re.UNICODE).strip() or "anexo"
                nome_seguro = nome_seguro.lstrip(".") or "anexo"
                destino = destino_dir / nome_seguro
                stem, sufixo = destino.stem, destino.suffix
                contador = 1
                while destino.exists():
                    destino = destino_dir / f"{stem}_{contador}{sufixo}"
                    contador += 1
                shutil.copy2(origem, destino)
                caminho_rel = destino.relative_to(raiz).as_posix()
                copiado = True
            tem_midia = True
            anexos.append({
                "nome": origem.name,
                "origem": str(origem),
                "categoria": categoria,
                "tamanho": tamanho,
                "caminho": caminho_rel,
                "texto_incluido": False,
                "copiado": copiado,
            })
            blocos.append(
                f"- {origem.name} [{categoria}, {_tamanho_legivel(tamanho)}] -> salvo no projeto em `{caminho_rel}`"
            )
        except Exception as exc:
            erros.append(f"{origem.name}: falha ao preparar anexo ({exc})")

    prompt_bloco = ""
    if blocos:
        cabecalho = ["--- ARQUIVOS ANEXADOS PELO USUÁRIO ---", *blocos]
        if tem_midia:
            cabecalho.append(
                "Observação: mídias foram salvas como assets do projeto, mas o modelo de código local "
                "não analisa o conteúdo visual/áudio; não invente descrições."
            )
        prompt_bloco = "\n".join(cabecalho)
    return {
        "ok": bool(anexos) or not erros,
        "erro": "; ".join(erros) if erros and not anexos else "",
        "prompt": prompt_bloco,
        "anexos": anexos,
        "erros": erros,
    }


def _nome_sensivel(rel: PurePosixPath) -> bool:
    partes = [p.lower() for p in rel.parts]
    if not partes:
        return True
    if any(parte in _DIRS_PROIBIDOS for parte in partes[:-1]):
        return True
    nome = partes[-1]
    if nome in _NOMES_SENSIVEIS or nome == ".env" or nome.startswith(".env."):
        return True
    return nome.endswith(_SUFIXOS_SENSIVEIS)


def _validar_caminho_acao(raiz: Path, bruto: Any) -> tuple[str | None, str]:
    raw = str(bruto or "").strip().replace("\\", "/")
    if not raw:
        return None, "caminho não informado na ação"
    p = Path(raw).expanduser()
    if p.is_absolute():
        try:
            rel_path = p.resolve().relative_to(raiz)
        except Exception:
            return None, f"caminho fora do projeto bloqueado: {raw}"
        rel = PurePosixPath(*rel_path.parts)
    else:
        while raw.startswith("./"):
            raw = raw[2:]
        rel = PurePosixPath(raw)
        if rel.is_absolute() or any(parte in {"", ".."} for parte in rel.parts):
            return None, f"caminho relativo inseguro bloqueado: {raw}"
    if not rel.parts or _nome_sensivel(rel):
        return None, f"arquivo sensível bloqueado pela política de segurança: {rel.as_posix()}"
    alvo = raiz.joinpath(*rel.parts)
    try:
        real = alvo.resolve()
        real.relative_to(raiz)
    except Exception:
        return None, f"caminho fora do projeto bloqueado: {raw}"
    return rel.as_posix(), ""


def _contem_segredo(texto: str) -> bool:
    conteudo = str(texto or "")
    return any(padrao.search(conteudo) for padrao in _PADROES_SEGREDO)


def _detectar_modo(prompt: str, modo_base: str = "auto") -> str:
    if modo_base and modo_base != "auto":
        return modo_base
    norm = _norm(prompt)
    if re.search(r"\b(?:rode|rodar|execute|executa|run)\s+(?:os\s+|a\s+)?testes?\b", norm) or norm in {
        "testes", "rodar testes", "rodar os testes", "execute os testes",
    }:
        if not re.search(r"\b(?:crie|gere|escreva|adicione|corrija)\b", norm):
            return "testar"
    if re.search(r"\b(?:revise|revisar|analise|analisar|verifique)\s+(?:o\s+)?diff\b", norm) or norm in {
        "o que mudou", "review diff", "revisar mudancas",
    }:
        return "revisar_diff"
    if re.search(
        r"\b(?:revise|revisar|revisa|revisao|review|audite|auditar|auditoria|code review)\b", norm
    ) and not re.search(
        r"\b(?:corrija|corrigir|corrige|implemente|implementar|implementa|refatore|refatorar|refatora|"
        r"altere|alterar|altera|modifique|modificar|modifica|crie|criar|cria|adicione|adicionar|adiciona|"
        r"remova|remover|remove|renomeie|renomear|atualize|atualizar|conserte|consertar)\b",
        norm,
    ):
        return "revisar_diff"
    if re.search(r"\b(?:explique|explicar|explica|descreva|descrever|o que faz|como funciona|resuma|resumir)\b", norm) and not re.search(
        r"\b(?:corrija|corrigir|crie|criar|adicione|adicionar|implemente|implementar|refatore|refatorar|altere|alterar|modifique|modificar|remova|remover|gere|gerar)\b",
        norm,
    ):
        return "explicar"
    if re.search(
        r"\b(?:crie|criar|cria|adicione|adicionar|adiciona|implemente|implementar|implementa|corrija|corrigir|corrige|"
        r"refatore|refatorar|refatora|altere|alterar|altera|modifique|modificar|modifica|edite|editar|edita|"
        r"remova|remover|remove|renomeie|renomear|atualize|atualizar|escreva|escrever|gere|gerar|conserte|consertar)\b",
        norm,
    ):
        if re.search(r"\b(?:gere|gerar|crie|criar|escreva|escrever|adicione|adicionar)\s+(?:um\s+|uns\s+|os\s+)?testes?\b", norm):
            return "gerar_testes"
        return "editar"
    if "?" in str(prompt or "") or re.match(r"^(?:como|o que|por que|porque|qual|quais|quando|onde|quem)\b", norm):
        return "explicar"
    return "editar"


def _tokens_relevantes(texto: str) -> list[str]:
    norm = _norm(texto)
    vistos: list[str] = []
    for token in re.findall(r"[a-z_][a-z0-9_]{2,}", norm):
        if token in _STOPWORDS or token in vistos:
            continue
        vistos.append(token)
        if len(vistos) >= 12:
            break
    return vistos


def _extrair_json(texto: str) -> Any:
    bruto = str(texto or "").strip()
    if not bruto:
        return None
    try:
        return json.loads(bruto, strict=False)
    except Exception:
        pass
    if "```" in bruto:
        partes = bruto.split("```")
        for i in range(1, len(partes), 2):
            bloco = partes[i]
            linhas = bloco.splitlines()
            if linhas and linhas[0].strip().lower() in {"json", "jsonc"}:
                bloco = "\n".join(linhas[1:])
            try:
                return json.loads(bloco.strip(), strict=False)
            except Exception:
                continue
    decodificador = json.JSONDecoder(strict=False)
    for pos, ch in enumerate(bruto):
        if ch not in "{[":
            continue
        try:
            objeto, _fim = decodificador.raw_decode(bruto[pos:])
            if isinstance(objeto, (dict, list)):
                return objeto
        except Exception:
            continue
    return None


def _normalizar_tipo(bruto: Any) -> str:
    tipo = _norm(str(bruto or "")).replace("-", "_").replace(" ", "_")
    mapa = {
        "editar": "editar", "edit": "editar", "editar_arquivo": "editar", "update": "editar",
        "criar": "criar", "create": "criar", "criar_arquivo": "criar", "new": "criar", "novo": "criar",
        "substituir": "substituir", "replace": "substituir", "sobrescrever": "substituir",
        "reescrever": "substituir", "write": "substituir",
        "patch": "patch", "diff": "patch", "aplicar_patch": "patch",
        "comando": "comando", "command": "comando", "cmd": "comando", "terminal": "comando",
        "executar_comando": "comando", "executar_terminal": "comando", "executar": "comando",
        "shell": "comando", "bash": "comando", "run": "comando", "rodar": "comando",
        "diagnostico": "diagnostico", "diagnosticar": "diagnostico", "diagnostico_pc": "diagnostico",
        "diagnosticar_pc": "diagnostico", "pc": "diagnostico", "hardware": "diagnostico",
        "diagnosticar_computador": "diagnostico", "diagnosticar_sistema": "diagnostico",
    }
    return mapa.get(tipo, tipo)


def _primeiro_campo(acao: dict[str, Any], nomes: tuple[str, ...], padrao: Any = "") -> Any:
    for nome in nomes:
        if nome in acao and acao[nome] is not None:
            return acao[nome]
    return padrao


def _interpretar_resposta(texto: str, permitir_edicao: bool) -> dict[str, Any] | None:
    dados = _extrair_json(texto)
    if isinstance(dados, list):
        dados = {"resposta": "", "plano": [], "acoes": dados}
    if not isinstance(dados, dict):
        return None
    resposta = str(_primeiro_campo(dados, ("resposta", "response", "mensagem", "texto"), "") or "").strip()
    plano_bruto = _primeiro_campo(dados, ("plano", "plan", "passos"), [])
    if isinstance(plano_bruto, str):
        plano = [p.strip() for p in plano_bruto.splitlines() if p.strip()]
    elif isinstance(plano_bruto, list):
        plano = [str(p).strip() for p in plano_bruto if str(p).strip()]
    else:
        plano = []
    acoes_bruto = _primeiro_campo(dados, ("acoes", "actions", "operacoes"), [])
    if isinstance(acoes_bruto, dict):
        acoes_bruto = [acoes_bruto]
    if not isinstance(acoes_bruto, list):
        acoes_bruto = []
    acoes: list[dict[str, Any]] = []
    for item in acoes_bruto:
        if not isinstance(item, dict):
            acoes.append({"_invalida": True})
            continue
        tipo = _normalizar_tipo(_primeiro_campo(item, ("tipo", "type", "acao", "action"), ""))
        acao: dict[str, Any] = {
            "tipo": tipo,
            "caminho": _primeiro_campo(item, ("caminho", "path", "arquivo", "file"), ""),
        }
        if tipo == "editar":
            acao["trecho_antigo"] = _primeiro_campo(item, ("trecho_antigo", "old", "old_string", "antes", "buscar"), "")
            acao["trecho_novo"] = _primeiro_campo(item, ("trecho_novo", "new", "new_string", "depois", "substituir"), "")
        elif tipo in {"criar", "substituir"}:
            acao["conteudo"] = _primeiro_campo(item, ("conteudo", "content", "novo_conteudo", "codigo"), "")
        elif tipo == "patch":
            acao["diff"] = _primeiro_campo(item, ("diff", "patch", "patch_unified", "unified_diff"), "")
        elif tipo == "comando":
            acao["comando"] = _primeiro_campo(item, ("comando", "command", "cmd", "script", "codigo", "exec"), "")
            acao["descricao"] = _primeiro_campo(item, ("descricao", "description", "titulo", "motivo"), "")
            acao["timeout"] = _primeiro_campo(item, ("timeout", "timeout_s", "limite_s"), 60)
        elif tipo == "diagnostico":
            acao["detalhe"] = _primeiro_campo(item, ("detalhe", "descricao", "description", "alvo"), "")
        acoes.append(acao)
    return {"resposta": resposta, "plano": plano, "acoes": acoes if permitir_edicao else []}


def _gerar_diff(rel: str, anterior: str, novo: str) -> str:
    linhas = difflib.unified_diff(
        anterior.splitlines(),
        novo.splitlines(),
        fromfile=f"a/{rel}",
        tofile=f"b/{rel}",
        lineterm="",
    )
    return "\n".join(linhas)


class SessaoProgramacao:
    """Sessão de chat de programação vinculada a um projeto local."""

    def __init__(
        self,
        projeto: str | Path,
        arquivo_atual: str | Path | None = None,
        gerar_fn: Callable[..., str] | None = None,
        executar_testes_fn: Callable[..., dict[str, Any]] | None = None,
        max_rodadas: int = 2,
        max_contexto_chars: int = 6500,
        timeout_testes: int = 120,
    ) -> None:
        ok, raiz = _resolver_projeto(projeto)
        if not ok:
            raise ValueError(str(raiz))
        self.raiz = Path(raiz)
        self.arquivo_atual: str | None = None
        if arquivo_atual:
            rel, _erro = _validar_caminho_acao(self.raiz, arquivo_atual)
            self.arquivo_atual = rel
        self.gerar_fn = gerar_fn or self._gerar_padrao
        self.timeout_testes = max(5, int(timeout_testes))
        self.executar_testes_fn = executar_testes_fn or (
            lambda raiz, comando=None: executar_testes(raiz, comando=comando, timeout=self.timeout_testes)
        )
        self.max_rodadas = max(0, min(4, int(max_rodadas)))
        self.max_contexto_chars = max(2500, int(max_contexto_chars))
        self.historico: list[dict[str, str]] = []
        self.checkpoints: list[dict[str, Any]] = []
        self._indice_pronto = False
        self._on_stream_parcial: Callable[[int], Any] | None = None

    @property
    def tem_checkpoint(self) -> bool:
        return bool(self.checkpoints)

    def limpar_historico(self) -> None:
        self.historico.clear()

    def _gerar_padrao(self, mensagens: list[dict[str, str]], cancelar: Callable[[], bool] | None = None) -> str:
        opcoes = dict(getattr(fa, "OPCOES_CODIGO", {}) or {})
        opcoes["num_predict"] = max(3072, int(opcoes.get("num_predict") or 0))
        opcoes["temperature"] = min(float(opcoes.get("temperature", 0.12)), 0.15)
        stream = fa.chat_ollama_seguro(
            messages=mensagens,
            options=opcoes,
            keep_alive=getattr(fa, "KEEP_ALIVE_PADRAO", "30m"),
            stream=True,
        )
        if isinstance(stream, str) or (isinstance(stream, dict) and "message" in stream):
            return _chunk_texto(stream)
        partes: list[str] = []
        total_chars = 0
        try:
            for parte in stream:
                if _cancelado(cancelar):
                    raise PedidoCancelado("Pedido cancelado.")
                pedaco = _chunk_texto(parte)
                if pedaco:
                    partes.append(pedaco)
                    total_chars += len(pedaco)
                    if self._on_stream_parcial is not None:
                        try:
                            self._on_stream_parcial(total_chars)
                        except Exception:
                            pass
        finally:
            fechar = getattr(stream, "close", None)
            if callable(fechar):
                try:
                    fechar()
                except Exception:
                    pass
        return "".join(partes)

    def _chamar_modelo(self, mensagens: list[dict[str, str]], cancelar: Callable[[], bool] | None = None) -> str:
        if _cancelado(cancelar):
            raise PedidoCancelado("Pedido cancelado.")
        aceita_cancelar = False
        try:
            assinatura = inspect.signature(self.gerar_fn)
            aceita_cancelar = "cancelar" in assinatura.parameters or any(
                p.kind == inspect.Parameter.VAR_KEYWORD for p in assinatura.parameters.values()
            )
        except Exception:
            aceita_cancelar = False
        try:
            if aceita_cancelar:
                resposta = self.gerar_fn(mensagens, cancelar=cancelar)
            else:
                resposta = self.gerar_fn(mensagens)
        except TypeError as exc:
            if aceita_cancelar and "cancelar" in str(exc):
                resposta = self.gerar_fn(mensagens)
            else:
                raise
        if _cancelado(cancelar):
            raise PedidoCancelado("Pedido cancelado.")
        if isinstance(resposta, dict) and "message" in resposta:
            return _chunk_texto(resposta)
        if isinstance(resposta, (dict, list)):
            return json.dumps(resposta, ensure_ascii=False)
        return str(resposta or "")

    def _garantir_indice(self) -> None:
        if self._indice_pronto:
            return
        self._indice_pronto = True
        try:
            indexar_projeto(str(self.raiz))
        except Exception:
            pass

    def _ler_texto_seguro(self, caminho: Path, max_chars: int) -> str:
        try:
            if not caminho.is_file() or caminho.stat().st_size > 600_000:
                return ""
            dados = caminho.read_bytes()
            if b"\x00" in dados[:2048]:
                return ""
            texto = dados.decode("utf-8", errors="replace")
            if len(texto) > max_chars:
                texto = texto[:max_chars] + "\n... [trecho truncado]"
            return texto
        except Exception:
            return ""

    def _candidatos_por_nome(self, tokens: list[str], limite: int = 4) -> list[tuple[str, int]]:
        if not tokens:
            return []
        achados: list[tuple[int, str]] = []
        visitados = 0
        for base, dirs, arquivos in os.walk(self.raiz, followlinks=False):
            dirs[:] = sorted(d for d in dirs if d not in _DIRS_IGNORADOS_CONTEXTO and not d.startswith("."))
            for nome in sorted(arquivos):
                visitados += 1
                if visitados > 900:
                    break
                p = Path(base) / nome
                if p.suffix.lower() not in _EXTENSOES_CONTEXTO:
                    continue
                try:
                    rel = p.relative_to(self.raiz).as_posix()
                except Exception:
                    continue
                baixo = rel.lower()
                score = sum(1 for t in tokens if t in baixo)
                if score:
                    achados.append((score, rel))
            if visitados > 900:
                break
        achados.sort(key=lambda item: (-item[0], len(item[1])))
        return [(rel, 3) for _score, rel in achados[:limite]]

    def _tem_arquivos_no_projeto(self) -> bool:
        try:
            for _base, dirs, arquivos in os.walk(self.raiz, followlinks=False):
                dirs[:] = sorted(d for d in dirs if d not in _DIRS_IGNORADOS_CONTEXTO and not d.startswith("."))
                if any(not nome.startswith(".") for nome in arquivos):
                    return True
        except Exception:
            return True
        return False

    def construir_contexto(
        self,
        prompt: str,
        arquivo_atual: str | None = None,
        conteudo_atual: str | None = None,
        incluir_diff_git: bool = False,
        incluir_diff: bool | None = None,
    ) -> str:
        if incluir_diff is not None:
            incluir_diff_git = bool(incluir_diff)
        if not self._tem_arquivos_no_projeto():
            linguagem = _detectar_linguagem_pedido(prompt)
            linha_linguagem = f"Linguagem pedida: {linguagem}.\n" if linguagem else ""
            return (
                f"Projeto: {self.raiz.name} ({self.raiz})\n"
                "Estado: projeto novo/vazio (nenhum arquivo de código existente).\n"
                f"A raiz ativa '{self.raiz.name}' já existe e NÃO deve ser criada novamente como subpasta "
                "(não execute mkdir com o nome da raiz).\n"
                + linha_linguagem
                + "Crie os arquivos completos diretamente na raiz do projeto usando caminhos relativos. "
                "Ações 'criar' já criam subpastas automaticamente. "
                "Se o pedido mencionar uma subpasta, use esse caminho relativo no campo 'caminho'. "
                "Prefira poucos arquivos e código conciso, sem placeholders ou comentários desnecessários. "
                "Não peça permissão e não recuse criar arquivos: esta pasta é a raiz ativa do projeto."
            )
        self._garantir_indice()
        tokens = _tokens_relevantes(prompt)
        prioridades: dict[str, int] = {}
        pistas: list[str] = []

        def _adicionar(rel: str, prioridade: int) -> None:
            rel_valido, _erro = _validar_caminho_acao(self.raiz, rel)
            if rel_valido and prioridade < prioridades.get(rel_valido, 99):
                prioridades[rel_valido] = prioridade

        diag: dict[str, Any] = {}
        try:
            diag = diagnosticar_projeto(self.raiz)
        except Exception:
            diag = {}
        for mencao in re.findall(
            r"(?:[\w./-]+/)?[\w.-]+\.(?:py|pyw|js|mjs|cjs|ts|tsx|jsx|json|md|txt|sh|bash|css|scss|sass|less|"
            r"html|htm|vue|svelte|yml|yaml|toml|ini|cfg|sql|rs|go|c|h|cpp|cc|cxx|hpp|java|kt|kts|cs|php|"
            r"rb|swift|lua|dart|scala|ex|exs|r|pl|pm|hs|clj|fs|fsx|zig|nim|proto|graphql|gql|xml)\b",
            str(prompt or ""),
            flags=re.I,
        ):
            _adicionar(mencao.strip("./"), 0)
        alvo_atual = arquivo_atual or self.arquivo_atual
        rel_atual = None
        if alvo_atual:
            rel_valido, _erro = _validar_caminho_acao(self.raiz, alvo_atual)
            if rel_valido:
                rel_atual = rel_valido
                if (self.raiz.joinpath(*PurePosixPath(rel_valido).parts)).exists():
                    _adicionar(rel_valido, 0)
        for consulta in (" ".join(tokens[:4]), " ".join(tokens[:2]), tokens[0] if tokens else ""):
            if not consulta.strip():
                continue
            hits = buscar_hits_no_indice(consulta, limite=12, raiz=str(self.raiz))
            if hits:
                for hit in hits:
                    _adicionar(hit["caminho"], 1)
                    if len(pistas) < 6:
                        pistas.append(f"{hit['caminho']}:{hit['linha']} [{hit['tipo']}] {hit['trecho']}")
                break
        git_info = diag.get("git") if isinstance(diag, dict) else {}
        if isinstance(git_info, dict) and git_info.get("ok"):
            for item in (git_info.get("arquivos") or [])[:4]:
                if isinstance(item, dict):
                    _adicionar(item.get("caminho", ""), 2)
        for rel, prioridade in self._candidatos_por_nome(tokens):
            if prioridade < prioridades.get(rel, 99):
                prioridades[rel] = prioridade

        partes: list[str] = [f"Projeto: {self.raiz.name} ({self.raiz})"]
        linguagem_pedida = _detectar_linguagem_pedido(prompt)
        if linguagem_pedida:
            partes.append(f"Linguagem pedida no prompt: {linguagem_pedida}")
        if isinstance(diag, dict) and diag.get("ok"):
            linguagens = ", ".join(f"{k}:{v}" for k, v in (diag.get("linguagens") or {}).items())
            partes.append(f"Linguagens: {linguagens or 'não detectadas'}")
            partes.append(f"Arquivos de teste detectados: {diag.get('total_testes', 0)}")
            gerenciadores = ", ".join(diag.get("gerenciadores") or []) or "nenhum"
            partes.append(f"Gerenciadores: {gerenciadores}")
            git_info = diag.get("git") or {}
            if git_info.get("ok"):
                partes.append(
                    f"Git: branch {git_info.get('branch') or 'HEAD'} // "
                    f"{git_info.get('total_alteracoes', 0)} alteração(ões)"
                )
        if rel_atual:
            partes.append(f"Arquivo aberto no editor: {rel_atual}")
        if pistas:
            partes.append("Pistas do índice:\n" + "\n".join(f"- {p}" for p in pistas[:5]))
        if incluir_diff_git:
            try:
                diff = git_diff(self.raiz, max_chars=3200)
                if diff.get("ok") and diff.get("diff"):
                    partes.append("Diff git atual:\n```diff\n" + str(diff["diff"])[:3200] + "\n```")
            except Exception:
                pass

        if conteudo_atual and rel_atual:
            texto = str(conteudo_atual)
            if len(texto) > 2200:
                texto = texto[:2200] + "\n... [trecho truncado]"
            partes.append(f"### Buffer aberto: {rel_atual}\n```\n{texto}\n```")

        cabecalho = "\n".join(partes)
        restante = max(800, self.max_contexto_chars - len(cabecalho))
        ordenados = sorted(prioridades.items(), key=lambda item: (item[1], len(item[0]), item[0]))
        lidos = 0
        for rel, _prioridade in ordenados:
            if lidos >= 4 or restante <= 250:
                break
            if rel == rel_atual and conteudo_atual:
                continue
            caminho = self.raiz.joinpath(*PurePosixPath(rel).parts)
            limite_leitura = 1800 if rel == rel_atual else 1200
            texto = self._ler_texto_seguro(caminho, limite_leitura)
            if not texto:
                continue
            bloco = f"\n### Arquivo: {rel}\n```\n{texto}\n```"
            if len(bloco) > restante:
                bloco = bloco[:restante] + "\n... [contexto truncado]"
            cabecalho += bloco
            restante -= len(bloco)
            lidos += 1
        return cabecalho[: self.max_contexto_chars]

    def _validar_acoes(self, acoes: list[Any]) -> tuple[bool, list[dict[str, Any]], str]:
        if not acoes:
            return True, [], ""
        if len(acoes) > 8:
            return False, [], "mais de 8 ações em uma única rodada; divida a alteração"
        overlay: dict[str, str] = {}
        originais: dict[str, str] = {}
        existia: dict[str, bool] = {}
        ordem: list[str] = []
        for indice, acao in enumerate(acoes, 1):
            if not isinstance(acao, dict) or acao.get("_invalida"):
                return False, [], f"ação {indice} inválida (esperado objeto JSON)"
            tipo = _normalizar_tipo(acao.get("tipo"))
            if tipo not in {"editar", "criar", "substituir", "patch"}:
                return False, [], f"ação {indice}: tipo não permitido '{acao.get('tipo')}'"
            rel, erro = _validar_caminho_acao(self.raiz, acao.get("caminho"))
            if erro or rel is None:
                return False, [], f"ação {indice}: {erro}"
            partes_rel = list(PurePosixPath(rel).parts)
            while len(partes_rel) > 1 and partes_rel[0].casefold() == self.raiz.name.casefold():
                partes_rel.pop(0)
            if partes_rel:
                candidato_rel = PurePosixPath(*partes_rel).as_posix()
                if candidato_rel != rel:
                    rel_norm, erro_norm = _validar_caminho_acao(self.raiz, candidato_rel)
                    if not erro_norm and rel_norm:
                        rel = rel_norm
            caminho = self.raiz.joinpath(*PurePosixPath(rel).parts)
            if rel not in originais:
                existe = caminho.is_file()
                try:
                    texto_original = caminho.read_text(encoding="utf-8", errors="replace") if existe else ""
                except Exception as exc:
                    return False, [], f"ação {indice}: falha ao ler {rel}: {exc}"
                originais[rel] = texto_original
                existia[rel] = existe
                overlay[rel] = texto_original
                ordem.append(rel)
            atual = overlay[rel]
            trecho_para_segredo = ""
            if tipo == "editar":
                antigo = str(acao.get("trecho_antigo") or "")
                novo = str(acao.get("trecho_novo") or "")
                if not antigo:
                    return False, [], f"ação {indice}: trecho_antigo vazio para {rel}"
                if not existia[rel] and atual == "":
                    return False, [], f"ação {indice}: arquivo não existe ({rel}); use criar"
                quantidade = atual.count(antigo)
                if quantidade == 0:
                    return False, [], f"ação {indice}: trecho_antigo não encontrado em {rel}"
                if quantidade > 1:
                    return False, [], f"ação {indice}: trecho_antigo aparece {quantidade} vezes em {rel}; use um trecho mais específico"
                resultado = atual.replace(antigo, novo, 1)
                trecho_para_segredo = novo
            elif tipo == "criar":
                if existia[rel]:
                    return False, [], f"ação {indice}: arquivo já existe ({rel}); use editar ou substituir"
                conteudo = acao.get("conteudo")
                if not isinstance(conteudo, str):
                    return False, [], f"ação {indice}: conteudo ausente para criar {rel}"
                resultado = conteudo
                trecho_para_segredo = conteudo
            elif tipo == "substituir":
                if not existia[rel] and atual == "":
                    return False, [], f"ação {indice}: arquivo não existe ({rel}); use criar"
                conteudo = acao.get("conteudo")
                if not isinstance(conteudo, str):
                    return False, [], f"ação {indice}: conteudo ausente para substituir {rel}"
                resultado = conteudo
                trecho_para_segredo = conteudo
            else:
                diff = str(acao.get("diff") or "")
                if not diff.strip():
                    return False, [], f"ação {indice}: diff vazio para {rel}"
                hunks = fa._parse_unified_diff(diff)
                if not hunks:
                    return False, [], f"ação {indice}: nenhum hunk @@ válido no diff de {rel}"
                resultado_hunks, msg_hunk = fa._aplicar_hunks(atual, hunks)
                if resultado_hunks is None:
                    return False, [], f"ação {indice}: diff não aplicável em {rel}: {msg_hunk}"
                resultado = resultado_hunks
                trecho_para_segredo = "\n".join(
                    linha[1:] for linha in diff.splitlines() if linha.startswith("+") and not linha.startswith("+++")
                )
            if resultado == atual:
                return False, [], f"ação {indice}: nenhuma alteração efetiva em {rel}"
            if _contem_segredo(trecho_para_segredo):
                return False, [], f"ação {indice}: conteúdo sensível/segredo detectado em {rel}; ação bloqueada"
            if len(resultado.encode("utf-8")) > 400_000:
                return False, [], f"ação {indice}: arquivo muito grande para edição automática ({rel})"
            ok_sintaxe, msg_sintaxe = fa.validar_sintaxe_arquivo(resultado, str(caminho))
            if not ok_sintaxe:
                return False, [], f"ação {indice}: erro de sintaxe em {rel}: {msg_sintaxe}"
            overlay[rel] = resultado

        alteracoes: list[dict[str, Any]] = []
        for rel in ordem:
            anterior = originais[rel]
            novo = overlay[rel]
            if existia[rel] and anterior == novo:
                continue
            diff = _gerar_diff(rel, anterior, novo)
            adicionadas = sum(1 for l in diff.splitlines() if l.startswith("+") and not l.startswith("+++"))
            removidas = sum(1 for l in diff.splitlines() if l.startswith("-") and not l.startswith("---"))
            alteracoes.append({
                "caminho": rel,
                "tipo": "criado" if not existia[rel] else "alterado",
                "diff": diff,
                "linhas_adicionadas": adicionadas,
                "linhas_removidas": removidas,
                "conteudo_anterior": anterior,
                "conteudo_novo": novo,
            })
        if not alteracoes:
            return False, [], "nenhuma alteração efetiva foi produzida"
        return True, alteracoes, ""

    def _aplicar_alteracoes(
        self,
        alteracoes: list[dict[str, Any]],
        descricao: str,
        cancelar: Callable[[], bool] | None,
        on_evento: Callable[[dict[str, Any]], Any] | None,
    ) -> dict[str, Any]:
        for alteracao in alteracoes:
            _emitir(
                on_evento,
                "patch",
                caminho=alteracao["caminho"],
                tipo_alteracao=alteracao["tipo"],
                diff=alteracao["diff"],
                linhas_adicionadas=alteracao["linhas_adicionadas"],
                linhas_removidas=alteracao["linhas_removidas"],
            )
        if _cancelado(cancelar):
            raise PedidoCancelado("Pedido cancelado.")
        patch_ids: list[str] = []
        criados: list[str] = []
        try:
            for alteracao in alteracoes:
                rel = alteracao["caminho"]
                caminho = self.raiz.joinpath(*PurePosixPath(rel).parts)
                if alteracao["tipo"] == "criado":
                    resultado = str(fa.criar_arquivo(str(caminho), alteracao["conteudo_novo"], validar=True) or "")
                    if not resultado.startswith("Arquivo salvo"):
                        raise RuntimeError(resultado or f"falha ao criar {rel}")
                    criados.append(rel)
                else:
                    resultado = str(fa.aplicar_patch(str(caminho), alteracao["diff"], descricao=descricao[:200]) or "")
                    if not resultado.startswith("Patch aplicado"):
                        raise RuntimeError(resultado or f"falha ao aplicar patch em {rel}")
                    achado = re.search(r"id=([^)\s]+)", resultado)
                    if achado:
                        patch_ids.append(achado.group(1))
        except Exception as exc:
            erros_rollback: list[str] = []
            for patch_id in reversed(patch_ids):
                res = str(fa.reverter_patch(patch_id=patch_id) or "")
                if "revertido" not in res.lower():
                    erros_rollback.append(res)
            for rel in reversed(criados):
                try:
                    self.raiz.joinpath(*PurePosixPath(rel).parts).unlink(missing_ok=True)
                except Exception as erro_del:
                    erros_rollback.append(str(erro_del))
            mensagem = str(exc)
            if erros_rollback:
                mensagem += " | falha ao reverter: " + "; ".join(erros_rollback[:2])
            return {"ok": False, "erro": mensagem, "checkpoint": None, "alteracoes": []}
        checkpoint = {
            "id": "ck" + uuid.uuid4().hex[:8],
            "criado_em": time.time(),
            "patch_ids": patch_ids,
            "criados": criados,
            "arquivos": [a["caminho"] for a in alteracoes],
            "alteracoes": alteracoes,
            "descricao": descricao[:200],
        }
        self.checkpoints.append(checkpoint)
        _emitir(
            on_evento,
            "checkpoint",
            id=checkpoint["id"],
            arquivos=checkpoint["arquivos"],
            patch_ids=patch_ids,
            criados=criados,
        )
        return {"ok": True, "erro": "", "checkpoint": checkpoint, "alteracoes": alteracoes}

    def reverter_ultimo(self) -> dict[str, Any]:
        return self.reverter_ate([])

    def reverter_ate(self, ids: list[str] | None = None) -> dict[str, Any]:
        """Reverte o último checkpoint ou todos os checkpoints consecutivos listados em ids."""
        if not self.checkpoints:
            return {"ok": False, "erro": "Nenhuma alteração para reverter.", "arquivos": [], "revertidos": []}
        alvo_ids = {str(i) for i in (ids or []) if str(i)}
        arquivos: list[str] = []
        revertidos: list[str] = []
        erros: list[str] = []
        while self.checkpoints:
            checkpoint = self.checkpoints[-1]
            if alvo_ids and str(checkpoint.get("id")) not in alvo_ids:
                break
            arquivos.extend(checkpoint.get("arquivos") or [])
            for patch_id in reversed(checkpoint.get("patch_ids") or []):
                res = str(fa.reverter_patch(patch_id=patch_id) or "")
                if "revertido" in res.lower():
                    revertidos.append(res)
                else:
                    erros.append(res)
            for rel in reversed(checkpoint.get("criados") or []):
                rel_valido, erro = _validar_caminho_acao(self.raiz, rel)
                if erro or rel_valido is None:
                    erros.append(erro)
                    continue
                caminho = self.raiz.joinpath(*PurePosixPath(rel_valido).parts)
                try:
                    if caminho.exists():
                        caminho.unlink()
                    revertidos.append(f"arquivo removido: {rel_valido}")
                except Exception as exc:
                    erros.append(f"{rel_valido}: {exc}")
            if erros:
                return {
                    "ok": False,
                    "erro": "; ".join(erros),
                    "arquivos": list(dict.fromkeys(arquivos)),
                    "revertidos": revertidos,
                }
            checkpoint["revertido_em"] = time.time()
            self.checkpoints.pop()
            if not alvo_ids:
                break
        try:
            indexar_projeto(str(self.raiz))
        except Exception:
            pass
        return {
            "ok": bool(revertidos) or bool(arquivos),
            "erro": "" if (revertidos or arquivos) else "Nenhum checkpoint correspondente para reverter.",
            "arquivos": list(dict.fromkeys(arquivos)),
            "revertidos": revertidos,
        }

    def _executar_acao_ferramenta(
        self,
        acao: dict[str, Any],
        cancelar: Callable[[], bool] | None,
        on_evento: Callable[[dict[str, Any]], Any] | None,
    ) -> dict[str, Any]:
        if _cancelado(cancelar):
            raise PedidoCancelado("Pedido cancelado.")
        tipo = _normalizar_tipo(acao.get("tipo"))
        tool_id = "tool" + uuid.uuid4().hex[:8]
        t0 = time.perf_counter()
        descricao = str(acao.get("descricao") or acao.get("detalhe") or "").strip()
        if tipo == "diagnostico":
            _emitir(on_evento, "status", texto="Alfred está diagnosticando o PC...")
            _emitir(
                on_evento,
                "ferramenta",
                id=tool_id,
                nome="diagnostico_pc",
                estado="executando",
                texto="Alfred está diagnosticando o PC...",
                descricao=descricao or "Diagnóstico de RAM, discos, partições e espaço livre",
                comando="diagnóstico local do PC",
            )
            try:
                dados = coletar_diagnostico_pc()
                saida = formatar_diagnostico_pc(dados)
                sucesso = bool(dados.get("ok", True))
                erro = "" if sucesso else str(dados.get("erro") or "falha no diagnóstico do PC")
            except Exception as exc:
                dados = {"ok": False, "erro": str(exc)}
                saida = formatar_diagnostico_pc(dados)
                sucesso = False
                erro = str(exc)
            duracao = round(time.perf_counter() - t0, 3)
            estado = "concluido" if sucesso else "erro"
            texto_evento = "Diagnóstico do PC concluído." if sucesso else "Falha no diagnóstico do PC."
            if sucesso:
                _emitir(on_evento, "status", texto="Alfred está preparando a resposta...")
            _emitir(
                on_evento,
                "ferramenta",
                id=tool_id,
                nome="diagnostico_pc",
                estado=estado,
                texto=texto_evento,
                descricao=descricao,
                comando="diagnóstico local do PC",
                saida=saida,
                dados=dados,
                ok=sucesso,
                erro=erro,
                duracao_s=duracao,
            )
            return {
                "tipo": "diagnostico",
                "nome": "diagnostico_pc",
                "descricao": descricao,
                "comando": "diagnóstico local do PC",
                "ok": sucesso,
                "bloqueado": False,
                "saida": saida,
                "erro": erro,
                "dados": dados,
                "duracao_s": duracao,
            }

        comando = str(acao.get("comando") or "").strip()
        if not comando:
            erro = "ERRO: comando vazio."
            _emitir(on_evento, "ferramenta", id=tool_id, nome="terminal", estado="erro", texto="Comando vazio.", comando="", saida=erro, erro=erro, ok=False, bloqueado=False)
            return {"tipo": "comando", "nome": "terminal", "descricao": descricao, "comando": "", "ok": False, "bloqueado": False, "returncode": None, "saida": erro, "erro": erro, "duracao_s": 0.0}
        try:
            timeout = max(1, min(300, int(float(acao.get("timeout") or 60))))
        except Exception:
            timeout = 60
        _emitir(on_evento, "status", texto="Alfred está executando comando no terminal...")
        _emitir(
            on_evento,
            "ferramenta",
            id=tool_id,
            nome="terminal",
            estado="executando",
            texto="Alfred está executando comando no terminal...",
            descricao=descricao,
            comando=comando,
        )
        try:
            res = executar_comando_terminal_detalhado(self.raiz, comando, timeout=timeout, aprovado=True)
        except Exception as exc:
            res = {
                "ok": False, "bloqueado": False, "returncode": None, "stdout": "", "stderr": "",
                "saida": str(exc), "duracao_s": round(time.perf_counter() - t0, 3),
                "comando": comando, "erro": str(exc),
            }
        sucesso = bool(res.get("ok"))
        bloqueado = bool(res.get("bloqueado"))
        saida = str(res.get("saida") or "")
        erro = str(res.get("erro") or "")
        if not sucesso and not saida:
            saida = erro or "Falha ao executar o comando."
        duracao = float(res.get("duracao_s") or 0.0)
        if duracao <= 0:
            duracao = round(time.perf_counter() - t0, 3)
        estado = "bloqueado" if bloqueado else ("concluido" if sucesso else "erro")
        if bloqueado:
            texto_evento = "Comando bloqueado pela política de segurança."
        elif sucesso:
            texto_evento = "Comando concluído no terminal."
        else:
            texto_evento = "O comando terminou com erro."
        _emitir(
            on_evento,
            "ferramenta",
            id=tool_id,
            nome="terminal",
            estado=estado,
            texto=texto_evento,
            descricao=descricao,
            comando=comando,
            comando_executado=str(res.get("comando") or comando),
            saida=saida,
            stdout=str(res.get("stdout") or ""),
            stderr=str(res.get("stderr") or ""),
            returncode=res.get("returncode"),
            ok=sucesso,
            bloqueado=bloqueado,
            erro=erro,
            duracao_s=round(duracao, 3),
        )
        return {
            "tipo": "comando",
            "nome": "terminal",
            "descricao": descricao,
            "comando": comando,
            "comando_executado": str(res.get("comando") or comando),
            "ok": sucesso,
            "bloqueado": bloqueado,
            "returncode": res.get("returncode"),
            "saida": saida,
            "erro": erro,
            "duracao_s": round(duracao, 3),
        }

    def _comando_mkdir_redundante(self, comando: str) -> bool:
        try:
            partes = shlex.split(str(comando or "").strip())
        except Exception:
            partes = str(comando or "").strip().split()
        if not partes or Path(partes[0]).name.lower() != "mkdir":
            return False
        alvos = [p for p in partes[1:] if p and not p.startswith("-")]
        nome_raiz = self.raiz.name.casefold()
        for alvo in alvos:
            caminho = Path(alvo).expanduser()
            if caminho.is_absolute():
                try:
                    rel = caminho.resolve(strict=False).relative_to(self.raiz)
                except Exception:
                    continue
                if rel.parts and rel.parts[0].casefold() == nome_raiz:
                    return True
                continue
            partes_alvo = [p for p in PurePosixPath(str(alvo).replace("\\", "/")).parts if p not in {".", ""}]
            if partes_alvo and partes_alvo[0].casefold() == nome_raiz:
                return True
        return False

    def _mensagem_correcao_arquivos(
        self,
        resultados: list[dict[str, Any]] | None = None,
        avisos: list[str] | None = None,
    ) -> str:
        linhas = [
            "O pedido exige criar ou alterar arquivos de código, mas nenhum arquivo foi criado ou alterado nesta rodada.",
            f"A raiz ativa já existe e é '{self.raiz}' (nome '{self.raiz.name}'). "
            "Não crie uma subpasta com o mesmo nome da raiz e não execute mkdir para recriar a pasta do projeto.",
            "Retorne SOMENTE JSON válido com ações de arquivo ('criar', 'substituir' ou 'editar') contendo o conteúdo completo "
            "do projeto na linguagem pedida, usando caminhos relativos à raiz (ex.: main.py, index.html, calculadora.js, README.md). "
            "Para projeto vazio, use 'criar' com todos os arquivos completos e executáveis, sem placeholders; "
            "não responda apenas com plano, texto ou comando de terminal.",
        ]
        if avisos:
            linhas.append("Comandos mkdir redundantes bloqueados: " + "; ".join(avisos[:4]))
        for r in resultados or []:
            if not isinstance(r, dict):
                continue
            alvo = r.get("comando") or r.get("nome") or r.get("tipo") or "ferramenta"
            saida = str(r.get("saida") or r.get("erro") or "").strip()
            if saida:
                linhas.append(f"- Resultado de {alvo}: {saida[-700:]}")
        return "\n".join(linhas)

    def _mensagem_correcao_ferramenta(self, resultados: list[dict[str, Any]]) -> str:
        linhas = ["As ações de ferramenta anteriores falharam; corrija o comando ou a abordagem e retorne SOMENTE JSON válido."]
        for r in resultados:
            if r.get("ok"):
                continue
            estado = "bloqueado" if r.get("bloqueado") else f"rc={r.get('returncode')}"
            alvo = r.get("comando") or r.get("nome") or r.get("tipo") or "ferramenta"
            saida = str(r.get("saida") or r.get("erro") or "").strip()
            linhas.append(f"- {r.get('tipo')} [{estado}] {alvo}: {saida[-1800:]}")
        return "\n".join(linhas)

    def _rodar_testes(
        self,
        cancelar: Callable[[], bool] | None,
        on_evento: Callable[[dict[str, Any]], Any] | None,
    ) -> dict[str, Any]:
        if _cancelado(cancelar):
            raise PedidoCancelado("Pedido cancelado.")
        deteccao = detectar_comando_testes(self.raiz)
        if not deteccao.get("tem_testes"):
            resultado = {
                "executado": False,
                "ok": True,
                "resumo": "Nenhuma suíte de testes detectada; validação de sintaxe concluída.",
                "saida": "",
                "comando": "",
                "runner": "",
            }
            _emitir(on_evento, "testes", **resultado)
            return resultado
        comando = deteccao.get("comando")
        _emitir(on_evento, "status", texto="Alfred está executando os testes do projeto...")
        try:
            bruto = self.executar_testes_fn(str(self.raiz), comando)
        except TypeError:
            bruto = self.executar_testes_fn(str(self.raiz))
        if not isinstance(bruto, dict):
            bruto = {"ok": False, "resumo": str(bruto), "saida": str(bruto)}
        if _cancelado(cancelar):
            raise PedidoCancelado("Pedido cancelado.")
        resumo = str(bruto.get("resumo") or ("Testes passaram." if bruto.get("ok") else bruto.get("erro") or "Testes falharam."))
        saida = str(bruto.get("saida") or bruto.get("erro") or "")
        resultado = {
            "executado": True,
            "ok": bool(bruto.get("ok")),
            "resumo": resumo,
            "saida": saida[-5000:],
            "comando": str(bruto.get("comando") or comando or f"{deteccao.get('runner') or 'auto'}"),
            "runner": str(deteccao.get("runner") or ""),
        }
        _emitir(on_evento, "testes", **resultado)
        return resultado

    def _resumo_arquivos_atuais(self, arquivos: list[str], limite_por_arquivo: int = 1800) -> str:
        blocos: list[str] = []
        for rel in dict.fromkeys(arquivos):
            texto = self._ler_texto_seguro(self.raiz.joinpath(*PurePosixPath(rel).parts), limite_por_arquivo)
            if texto:
                blocos.append(f"### {rel}\n```\n{texto}\n```")
        return "\n".join(blocos) if blocos else "(sem conteúdo legível)"

    def _mensagem_usuario(
        self,
        prompt: str,
        modo: str,
        contexto: str,
        instrucao_extra: str = "",
    ) -> str:
        instrucoes = {
            "explicar": _INSTRUCOES_MODO["explicar"],
            "revisar_diff": _INSTRUCOES_MODO["revisar_diff"],
            "gerar_testes": _INSTRUCOES_MODO["gerar_testes"],
            "editar": _INSTRUCOES_MODO["editar"],
        }.get(modo, _INSTRUCOES_MODO["editar"])
        if instrucao_extra:
            instrucoes = f"{instrucoes}\nFoco adicional: {instrucao_extra}"
        partes = [
            f"Modo: {modo}",
            f"Instrução: {instrucoes}",
            "--- CONTEXTO DO PROJETO ---",
            contexto,
            "--- PEDIDO DO USUÁRIO ---",
            prompt,
            "Responda SOMENTE com o objeto JSON definido no prompt de sistema.",
        ]
        return "\n".join(partes)

    def _montar_mensagens(
        self,
        conteudo_usuario: str,
        habilidades_ativas: list[str] | None = None,
    ) -> list[dict[str, str]]:
        system = _PROMPT_SISTEMA
        bloco = habilidades_para_prompt(habilidades_ativas)
        if bloco:
            system = f"{system}\n\n{bloco}"
        mensagens = [{"role": "system", "content": system}]
        for item in self.historico[-8:]:
            if item.get("role") in {"user", "assistant"} and item.get("content"):
                mensagens.append({"role": item["role"], "content": str(item["content"])[:2500]})
        mensagens.append({"role": "user", "content": conteudo_usuario})
        return mensagens

    def _resposta_final(
        self,
        resposta_modelo: str,
        ok: bool,
        erro: str,
        arquivos: list[str],
        checkpoint: dict[str, Any] | None,
        testes: dict[str, Any] | None,
        ferramentas: list[dict[str, Any]] | None = None,
    ) -> str:
        linhas: list[str] = []
        base = str(resposta_modelo or "").strip()
        if base:
            linhas.append(base)
        elif ok and not ferramentas:
            linhas.append("Pedido concluído.")
        if arquivos:
            ck = f" (checkpoint #{checkpoint['id']})" if checkpoint else ""
            linhas.append(f"Alterações aplicadas: {', '.join(arquivos)}{ck}.")
        for ferramenta in ferramentas or []:
            if not isinstance(ferramenta, dict):
                continue
            tipo = str(ferramenta.get("tipo") or "")
            saida = str(ferramenta.get("saida") or "").strip()
            if tipo == "diagnostico":
                if saida and saida not in "\n".join(linhas):
                    linhas.append(saida)
                elif not ferramenta.get("ok"):
                    linhas.append(str(ferramenta.get("erro") or "Falha no diagnóstico do PC."))
            elif tipo == "comando":
                comando = str(ferramenta.get("comando") or "").strip()
                if ferramenta.get("bloqueado"):
                    estado = "BLOQUEADO"
                elif ferramenta.get("ok"):
                    estado = "OK"
                else:
                    estado = f"ERRO rc={ferramenta.get('returncode')}"
                resumo = f"Terminal [$ {comando}] {estado}"
                linhas.append(resumo)
                if saida and saida not in "\n".join(linhas):
                    linhas.append(saida[:5000])
        if testes is not None:
            if testes.get("executado"):
                estado = "OK" if testes.get("ok") else "FALHOU"
                linhas.append(f"Testes [{estado}]: {testes.get('resumo', '')}")
            else:
                linhas.append(str(testes.get("resumo") or "Testes não executados."))
        if not ok and erro and erro.lower() not in "\n".join(linhas).lower():
            linhas.append(f"Motivo: {erro}")
        return "\n".join(linhas).strip() or ("Pedido concluído." if ok else "Não consegui concluir o pedido.")

    def processar(
        self,
        prompt: str,
        modo: str = "auto",
        cancelar: Callable[[], bool] | None = None,
        on_evento: Callable[[dict[str, Any]], Any] | None = None,
        arquivo_atual: str | Path | None = None,
        conteudo_arquivo_atual: str | None = None,
        permitir_edicao: bool | None = None,
        executar_testes_agora: bool | None = None,
        max_rodadas: int | None = None,
    ) -> dict[str, Any]:
        texto_prompt = str(prompt or "").strip()
        if not texto_prompt:
            return {"ok": False, "erro": "Prompt vazio.", "resposta": "Digite um pedido de programação.", "arquivos_alterados": []}
        if arquivo_atual:
            rel, _erro = _validar_caminho_acao(self.raiz, arquivo_atual)
            self.arquivo_atual = rel
        modo_bruto = _norm(modo)
        modo_base = _MAPA_MODOS.get(modo_bruto, "auto")
        modo_efetivo = _detectar_modo(texto_prompt, modo_base)
        if permitir_edicao is None:
            permitir_edicao = modo_efetivo not in _MODOS_LEITURA
        if modo_base == "explicar":
            permitir_edicao = False
        habilidades_ativas = selecionar_habilidades(texto_prompt, modo_efetivo)
        exige_arquivos = _pedido_exige_arquivos(texto_prompt, modo_efetivo, bool(permitir_edicao))
        instrucao_extra = ""
        if modo_bruto in {"corrigir", "depurar"}:
            instrucao_extra = _INSTRUCOES_MODO["corrigir"]
        elif modo_bruto == "refatorar":
            instrucao_extra = _INSTRUCOES_MODO["refatorar"]
        elif modo_bruto in {"testes", "gerar_testes", "gerar testes"}:
            instrucao_extra = _INSTRUCOES_MODO["gerar_testes"]

        t0 = time.perf_counter()
        arquivos_alterados: list[str] = []
        diffs: list[dict[str, Any]] = []
        checkpoints_usados: list[dict[str, Any]] = []
        ferramentas_usadas: list[dict[str, Any]] = []
        plano_final: list[str] = []
        resposta_modelo = ""
        ultimo_evento_testes: dict[str, Any] | None = None
        erro = ""
        ok = False
        cancelado = False
        rodadas_executadas = 0

        def _resultado(final: str, **extra: Any) -> dict[str, Any]:
            base = {
                "ok": bool(extra.pop("ok", ok)),
                "cancelado": cancelado,
                "modo": modo_efetivo,
                "resposta": final,
                "plano": plano_final,
                "arquivos_alterados": list(dict.fromkeys(arquivos_alterados)),
                "diffs": diffs,
                "checkpoint": checkpoints_usados[-1] if checkpoints_usados else None,
                "checkpoints": [c["id"] for c in checkpoints_usados],
                "testes": ultimo_evento_testes,
                "habilidades": list(habilidades_ativas),
                "rodadas": rodadas_executadas,
                "erro": erro,
                "duracao_s": round(time.perf_counter() - t0, 3),
                "tem_checkpoint": self.tem_checkpoint,
                "ferramentas": list(ferramentas_usadas),
            }
            base.update(extra)
            return base

        try:
            if _cancelado(cancelar):
                raise PedidoCancelado("Pedido cancelado.")

            if parece_pedido_diagnostico_pc(texto_prompt):
                plano_final = ["Coletar diagnóstico do PC (RAM, discos e espaço livre)"]
                _emitir(on_evento, "plano", passos=plano_final)
                resultado_diag = self._executar_acao_ferramenta({"tipo": "diagnostico"}, cancelar, on_evento)
                ferramentas_usadas.append(resultado_diag)
                ok = bool(resultado_diag.get("ok"))
                erro = "" if ok else str(resultado_diag.get("erro") or "falha no diagnóstico do PC")
                final = self._resposta_final("", ok, erro, [], None, None, ferramentas=ferramentas_usadas)
                self.historico.extend([
                    {"role": "user", "content": texto_prompt},
                    {"role": "assistant", "content": final[:3000]},
                ])
                self.historico = self.historico[-12:]
                resultado = _resultado(final)
                _emitir(on_evento, "fim", ok=resultado["ok"], cancelado=False, arquivos_alterados=resultado["arquivos_alterados"], ferramentas=ferramentas_usadas)
                return resultado

            if modo_efetivo == "testar":
                _emitir(on_evento, "status", texto="Alfred está executando os testes do projeto...")
                testes = self._rodar_testes(cancelar, on_evento)
                ultimo_evento_testes = testes
                ok = True
                resposta = self._resposta_final("", True, "", [], None, testes)
                self.historico.extend([
                    {"role": "user", "content": texto_prompt},
                    {"role": "assistant", "content": resposta},
                ])
                self.historico = self.historico[-12:]
                _emitir(on_evento, "fim", ok=True, cancelado=False, arquivos_alterados=[])
                return _resultado(resposta)

            _emitir(on_evento, "status", texto="Alfred está analisando o contexto do projeto...")
            contexto = self.construir_contexto(
                texto_prompt,
                arquivo_atual=arquivo_atual,
                conteudo_atual=conteudo_arquivo_atual,
                incluir_diff_git=(modo_efetivo == "revisar_diff"),
            )
            mensagens = self._montar_mensagens(
                self._mensagem_usuario(texto_prompt, modo_efetivo, contexto, instrucao_extra),
                habilidades_ativas=habilidades_ativas,
            )
            rodadas_correcao = self.max_rodadas if max_rodadas is None else max(0, min(4, int(max_rodadas)))
            max_tentativas = 1 + rodadas_correcao
            rodar_testes = bool(executar_testes_agora) if executar_testes_agora is not None else permitir_edicao
            ultimo_bruto = ""

            for tentativa in range(max_tentativas):
                if _cancelado(cancelar):
                    raise PedidoCancelado("Pedido cancelado.")
                erro = ""
                if tentativa == 0:
                    _emitir(on_evento, "status", texto="Alfred está pensando...")
                else:
                    _emitir(
                        on_evento,
                        "status",
                        texto=f"Alfred está corrigindo o código (rodada {tentativa}/{max_tentativas - 1})...",
                    )
                avisou_stream = {"feito": False}

                def _on_stream(_total: int) -> None:
                    if avisou_stream["feito"]:
                        return
                    avisou_stream["feito"] = True
                    _emitir(on_evento, "status", texto="Alfred está digitando código...")

                self._on_stream_parcial = _on_stream
                try:
                    bruto = self._chamar_modelo(mensagens, cancelar)
                finally:
                    self._on_stream_parcial = None
                ultimo_bruto = bruto
                rodadas_executadas += 1
                interpretado = _interpretar_resposta(bruto, permitir_edicao)
                if interpretado is None:
                    if not permitir_edicao:
                        resposta_modelo = bruto.strip()
                        ok = bool(resposta_modelo)
                        if not ok:
                            erro = "O modelo não retornou resposta."
                        break
                    erro = "O modelo não retornou JSON válido com ações."
                    resposta_modelo = bruto.strip()[:1200]
                    if tentativa + 1 < max_tentativas:
                        mensagens.append({"role": "assistant", "content": bruto[:2500]})
                        mensagens.append({
                            "role": "user",
                            "content": (
                                "Sua resposta anterior não era um objeto JSON válido ou veio com texto fora do JSON. "
                                "Não explique fora do JSON: retorne SOMENTE um único objeto JSON válido seguindo o formato do sistema."
                            ),
                        })
                        _emitir(on_evento, "status", texto="Alfred está ajustando o formato da resposta...")
                        continue
                    ok = False
                    break
                resposta_modelo = interpretado["resposta"] or resposta_modelo
                if interpretado["plano"]:
                    plano_final = interpretado["plano"]
                    _emitir(on_evento, "plano", passos=plano_final)
                if not permitir_edicao:
                    ok = True
                    break
                acoes = interpretado["acoes"]
                acoes_ferramenta = [a for a in acoes if a.get("tipo") in _TIPOS_FERRAMENTA]
                acoes_arquivo = [a for a in acoes if a.get("tipo") not in _TIPOS_FERRAMENTA]
                avisos_redundantes: list[str] = []
                if acoes_ferramenta:
                    filtradas: list[dict[str, Any]] = []
                    for acao_f in acoes_ferramenta:
                        if acao_f.get("tipo") == "comando" and self._comando_mkdir_redundante(str(acao_f.get("comando") or "")):
                            avisos_redundantes.append(str(acao_f.get("comando") or ""))
                            continue
                        filtradas.append(acao_f)
                    acoes_ferramenta = filtradas
                if not acoes or (not acoes_arquivo and not acoes_ferramenta and avisos_redundantes):
                    if exige_arquivos:
                        erro = "nenhum arquivo foi criado ou alterado para cumprir o pedido de programação"
                        if avisos_redundantes:
                            erro = f"comando mkdir redundante bloqueado para a raiz ativa '{self.raiz.name}'; nenhum arquivo foi criado"
                        if tentativa + 1 < max_tentativas:
                            resposta_modelo = ""
                            mensagens.append({"role": "assistant", "content": bruto[:2500]})
                            mensagens.append({"role": "user", "content": self._mensagem_correcao_arquivos(avisos=avisos_redundantes)})
                            _emitir(on_evento, "status", texto="Alfred está criando os arquivos do projeto...")
                            continue
                        ok = False
                        resposta_modelo = ""
                        break
                    if avisos_redundantes:
                        erro = f"comando mkdir redundante bloqueado: a pasta '{self.raiz.name}' já é a raiz ativa"
                        ok = False
                        resposta_modelo = ""
                        break
                    ok = not bool(erro)
                    break

                if acoes_arquivo:
                    _emitir(on_evento, "status", texto="Alfred está revisando o código...")
                    valido, alteracoes, erro_validacao = self._validar_acoes(acoes_arquivo)
                    if not valido:
                        erro = erro_validacao or "alterações rejeitadas na validação"
                        if tentativa + 1 < max_tentativas:
                            mensagens.append({"role": "assistant", "content": bruto[:2500]})
                            mensagens.append({
                                "role": "user",
                                "content": (
                                    f"As alterações anteriores não foram aplicadas: {erro}.\n"
                                    f"Revise os trechos e caminhos usando o contexto real e retorne SOMENTE JSON válido."
                                ),
                            })
                            _emitir(on_evento, "status", texto="Alfred está revisando o código...")
                            continue
                        ok = False
                        break
                    _emitir(on_evento, "status", texto=f"Alfred está digitando código ({len(alteracoes)} alteração(ões))...")
                    aplicado = self._aplicar_alteracoes(alteracoes, texto_prompt, cancelar, on_evento)
                    if not aplicado.get("ok"):
                        erro = str(aplicado.get("erro") or "falha ao aplicar alterações")
                        if tentativa + 1 < max_tentativas:
                            mensagens.append({"role": "assistant", "content": bruto[:2500]})
                            mensagens.append({
                                "role": "user",
                                "content": (
                                    f"As alterações falharam ao serem gravadas: {erro}.\n"
                                    "Retorne SOMENTE JSON válido com ações corrigidas."
                                ),
                            })
                            _emitir(on_evento, "status", texto="Alfred está revisando o código...")
                            continue
                        ok = False
                        break
                    checkpoint = aplicado["checkpoint"]
                    checkpoints_usados.append(checkpoint)
                    for alteracao in aplicado["alteracoes"]:
                        arquivos_alterados.append(alteracao["caminho"])
                        diffs.append({
                            "caminho": alteracao["caminho"],
                            "tipo": alteracao["tipo"],
                            "diff": alteracao["diff"],
                            "linhas_adicionadas": alteracao["linhas_adicionadas"],
                            "linhas_removidas": alteracao["linhas_removidas"],
                        })
                    ok = True
                    erro = ""
                    if rodar_testes:
                        testes = self._rodar_testes(cancelar, on_evento)
                        ultimo_evento_testes = testes
                        if not testes.get("executado"):
                            ok = True
                        elif testes.get("ok"):
                            ok = True
                        else:
                            ok = False
                            erro = f"testes falharam: {testes.get('resumo', '')}"
                            if tentativa + 1 < max_tentativas:
                                estado_atual = self._resumo_arquivos_atuais(arquivos_alterados)
                                mensagens.append({"role": "assistant", "content": bruto[:2500]})
                                mensagens.append({
                                    "role": "user",
                                    "content": (
                                        "Os testes falharam após a alteração.\n"
                                        f"Resumo: {testes.get('resumo', '')}\n"
                                        f"Saída dos testes:\n{str(testes.get('saida') or '')[-3500:]}\n\n"
                                        f"Arquivos alterados no estado atual:\n{estado_atual}\n\n"
                                        "Corrija os arquivos necessários para fazer os testes passarem e retorne SOMENTE JSON válido "
                                        "com as novas ações (use trechos exatos do estado atual)."
                                    ),
                                })
                                _emitir(
                                    on_evento,
                                    "status",
                                    texto=f"Alfred está corrigindo o código (rodada {tentativa + 1}/{max_tentativas - 1})...",
                                )
                                continue
                            break

                if acoes_ferramenta:
                    resultados_rodada: list[dict[str, Any]] = []
                    for acao_ferramenta in acoes_ferramenta:
                        resultado_tool = self._executar_acao_ferramenta(acao_ferramenta, cancelar, on_evento)
                        ferramentas_usadas.append(resultado_tool)
                        resultados_rodada.append(resultado_tool)
                    falhas = [r for r in resultados_rodada if not r.get("ok")]
                    if falhas:
                        primeira = falhas[0]
                        detalhe = primeira.get("erro") or primeira.get("saida") or "falha na ferramenta"
                        erro = f"{primeira.get('tipo') or 'ferramenta'} falhou: {detalhe}"
                        if tentativa + 1 < max_tentativas:
                            mensagens.append({"role": "assistant", "content": bruto[:2500]})
                            mensagens.append({"role": "user", "content": self._mensagem_correcao_ferramenta(resultados_rodada)})
                            _emitir(on_evento, "status", texto="Alfred está revisando o resultado do terminal...")
                            continue
                        ok = False
                        break
                    ok = True
                    erro = ""
                    if exige_arquivos and not arquivos_alterados:
                        erro = "nenhum arquivo foi criado ou alterado para cumprir o pedido de programação"
                        if tentativa + 1 < max_tentativas:
                            resposta_modelo = ""
                            mensagens.append({"role": "assistant", "content": bruto[:2500]})
                            mensagens.append({
                                "role": "user",
                                "content": self._mensagem_correcao_arquivos(resultados_rodada, avisos=avisos_redundantes),
                            })
                            _emitir(on_evento, "status", texto="Alfred está criando os arquivos do projeto...")
                            continue
                        ok = False
                        resposta_modelo = ""
                        break
                    break

                if acoes_arquivo:
                    break
                ok = True
                break
            else:
                if not erro:
                    erro = "limite de rodadas atingido sem concluir"

            final = self._resposta_final(
                resposta_modelo,
                ok,
                erro,
                list(dict.fromkeys(arquivos_alterados)),
                checkpoints_usados[-1] if checkpoints_usados else None,
                ultimo_evento_testes,
                ferramentas=ferramentas_usadas,
            )
            if not ok and not resposta_modelo and ultimo_bruto:
                final = self._resposta_final(
                    "",
                    ok,
                    erro,
                    list(dict.fromkeys(arquivos_alterados)),
                    None,
                    ultimo_evento_testes,
                    ferramentas=ferramentas_usadas,
                )
            self.historico.extend([
                {"role": "user", "content": texto_prompt},
                {"role": "assistant", "content": final[:3000]},
            ])
            self.historico = self.historico[-12:]
            resultado = _resultado(final)
            _emitir(
                on_evento,
                "fim",
                ok=resultado["ok"],
                cancelado=False,
                arquivos_alterados=resultado["arquivos_alterados"],
                ferramentas=ferramentas_usadas,
            )
            return resultado
        except PedidoCancelado:
            cancelado = True
            ok = False
            erro = "Pedido cancelado pelo usuário."
            final = self._resposta_final(
                "",
                False,
                erro,
                list(dict.fromkeys(arquivos_alterados)),
                checkpoints_usados[-1] if checkpoints_usados else None,
                ultimo_evento_testes,
                ferramentas=ferramentas_usadas,
            )
            resultado = _resultado(final)
            _emitir(on_evento, "fim", ok=False, cancelado=True, arquivos_alterados=resultado["arquivos_alterados"], ferramentas=ferramentas_usadas)
            return resultado
        except Exception as exc:
            erro = str(exc)
            ok = False
            final = self._resposta_final(
                "",
                False,
                erro,
                list(dict.fromkeys(arquivos_alterados)),
                None,
                ultimo_evento_testes,
                ferramentas=ferramentas_usadas,
            )
            resultado = _resultado(final)
            _emitir(on_evento, "fim", ok=False, cancelado=False, arquivos_alterados=resultado["arquivos_alterados"], ferramentas=ferramentas_usadas)
            return resultado

def executar_pedido_programacao(
    projeto: str | Path,
    prompt: str,
    modo: str = "auto",
    **kwargs: Any,
) -> dict[str, Any]:
    """Atalho sem estado persistente para um único pedido de programação."""
    sessao = SessaoProgramacao(projeto)
    return sessao.processar(prompt, modo=modo, **kwargs)
