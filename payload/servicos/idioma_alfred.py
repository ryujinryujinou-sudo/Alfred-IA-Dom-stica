"""Localização e normalização de linguagem para o A.L.F.R.E.D. em português brasileiro."""
from __future__ import annotations

import re
import unicodedata
from typing import Iterable

LOCALE = "pt_BR"
STT_LANGUAGE = "pt"
TTS_LOCALE = "pt_BR"
TTS_MODEL_DEFAULT = "pt_BR-faber-medium.onnx"

PT_BR_SYSTEM_RULES = """IDIOMA E LOCALIZAÇÃO:
- Responda sempre em português brasileiro (pt-BR), salvo se o usuário pedir explicitamente outro idioma.
- Não use português europeu (pt-PT) quando existir uma forma brasileira natural.
- Preserve nomes próprios, comandos, nomes de arquivos, modelos, APIs, bibliotecas e termos técnicos exatamente quando necessário.
- Use datas no padrão brasileiro e horários no fuso/localidade do usuário quando houver contexto suficiente.
- Use vírgula decimal quando estiver apresentando valores em linguagem natural; mantenha formatos de código e números técnicos intactos.
- Não traduza nomes de ferramentas, APIs, comandos de terminal, variáveis de ambiente ou identificadores de código.
- Em respostas de voz, prefira frases naturais, curtas e fáceis de ouvir; evite listas excessivamente longas sem necessidade.
- Quando houver ambiguidade em um comando de voz, peça confirmação em vez de inventar a intenção."""

_WAKE_PATTERNS = (
    r"^olá[,\s]+alfred[,:.!\s]*",
    r"^ola[,\s]+alfred[,:.!\s]*",
    r"^alô[,\s]+alfred[,:.!\s]*",
    r"^alo[,\s]+alfred[,:.!\s]*",
    r"^alfred[,:.!\s]*",
    r"^a\s*l\s*f\s*r\s*e\s*d[,:.!\s]*",
    r"^alfredo[,:.!\s]+",
)

_PREFIXES = (
    "por favor, ", "por favor ", "pode, ", "pode ", "você pode, ", "voce pode, ",
    "você poderia, ", "voce poderia, ", "será que pode, ", "será que você pode, ",
    "seria possível, ", "seria possivel, ",
)

# Correções conservadoras para erros comuns de STT em português brasileiro.
_ASR_REPLACEMENTS = {
    "alfredo": "Alfred",
    "alfred": "Alfred",
    "a l f r e d": "Alfred",
    "o l a": "Olá",
    "ola": "Olá",
    "alô": "Alô",
    "alo": "Alô",
    "e-mails": "e-mails",
    "emails": "e-mails",
    "email": "e-mail",
    "vscode": "VS Code",
    "vs code": "VS Code",
    "olha o alfred": "Olá, Alfred",
    "ola alfred": "Olá, Alfred",
    "alo alfred": "Alô, Alfred",
}

_ACTION_ALIASES = {
    "abra ": "abrir ",
    "abre ": "abrir ",
    "abri ": "abrir ",
    "inicie ": "abrir ",
    "inicia ": "abrir ",
    "execute ": "executar ",
    "executa ": "executar ",
    "rode ": "rodar ",
    "roda ": "rodar ",
    "procure ": "pesquisar ",
    "procura ": "pesquisar ",
    "pesquisa sobre ": "pesquisar sobre ",
    "pesquise sobre ": "pesquisar sobre ",
    "leia meus emails": "ler meus e-mails",
    "leia meus e-mails": "ler meus e-mails",
    "ler meus emails": "ler meus e-mails",
    "consulte meus emails": "ler meus e-mails",
    "consulte meus e-mails": "ler meus e-mails",
    "mostre meus emails": "ler meus e-mails",
    "mostra meus emails": "ler meus e-mails",
    "modo de jogo": "modo jogo",
    "modo gamer": "modo jogo",
    "ative o modo jogo": "modo jogo ativar",
    "ativa o modo jogo": "modo jogo ativar",
    "desative o modo jogo": "modo jogo desativar",
    "desativa o modo jogo": "modo jogo desativar",
}


def sem_acentos(texto: str) -> str:
    base = unicodedata.normalize("NFKD", texto or "")
    return "".join(ch for ch in base if not unicodedata.combining(ch))


def limpar_espacos(texto: str) -> str:
    return re.sub(r"\s+", " ", str(texto or "")).strip()


def remover_wake_word(texto: str) -> str:
    t = limpar_espacos(texto)
    for pattern in _WAKE_PATTERNS:
        novo = re.sub(pattern, "", t, flags=re.IGNORECASE)
        if novo != t:
            return limpar_espacos(novo).strip(" ,;:.-")
    return t


def normalizar_comando_ptbr(texto: str, remover_wake: bool = True) -> str:
    """Normaliza somente construções seguras e recorrentes de fala pt-BR."""
    t = limpar_espacos(texto)
    if not t:
        return ""
    if remover_wake:
        t = remover_wake_word(t)
    for prefix in _PREFIXES:
        if t.casefold().startswith(prefix.casefold()):
            t = t[len(prefix):]
            break
    # Preserva capitalização do restante, mas corrige frases inteiras bem conhecidas.
    low = limpar_espacos(t.casefold())
    for src, dst in sorted(_ACTION_ALIASES.items(), key=lambda kv: len(kv[0]), reverse=True):
        if low.startswith(src):
            suffix = t[len(src):]
            return limpar_espacos(dst + suffix)
    for src, dst in sorted(_ASR_REPLACEMENTS.items(), key=lambda kv: len(kv[0]), reverse=True):
        if low == src:
            return dst
    # Correção leve de wake phrase distorcida.
    low_noacc = sem_acentos(low)
    if re.match(r"^(ola|alo|olha)\s+alfred\b", low_noacc):
        prefix_len = len(re.match(r"^(ola|alo|olha)\s+alfred", low_noacc).group(0))
        return "Olá, Alfred" + t[prefix_len:].lstrip()
    return t


def parece_comando_operacional_ptbr(texto: str) -> bool:
    t = sem_acentos((texto or "").casefold())
    gatilhos = (
        "abra ", "abrir ", "abre ", "execute ", "executar ", "rode ", "rodar ",
        "pesquise", "pesquisar", "procure", "procurar", "estude", "investigue",
        "leia meus e-mails", "ler meus e-mails", "meus emails", "modo jogo",
        "arquivo", "pasta", "diretorio", "diretorios", "codigo", "git", "backup",
        "sistema", "processo", "aplicativo", "programa", "notificacao", "notificacoes",
        "crie", "criar", "edite", "editar", "apague", "apagar", "delete", "deletar",
    )
    return any(g in t for g in gatilhos)


def prompt_ptbr() -> str:
    return PT_BR_SYSTEM_RULES


def status_ptbr() -> dict[str, str]:
    return {"locale": LOCALE, "stt_language": STT_LANGUAGE, "tts_locale": TTS_LOCALE, "tts_model_default": TTS_MODEL_DEFAULT}
