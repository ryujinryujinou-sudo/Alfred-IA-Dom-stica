"""Roteamento determinístico de comandos cotidianos do ALFRED.

Cobre abertura de aplicativos e URLs, controle de volume, captura de tela e
execução de comandos de terminal mediada por confirmação explícita. Tudo o que
não for reconhecido aqui segue para o fluxo normal (capacidades/LLM).
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

_VERBOS_ABRIR = r"(?:abra|abrir|abre|inicie|iniciar|inicia|execute|executa|executar)"
_VERBOS_CMD = r"(?:executar|execute|executa|rodar|rode|roda)"
_COMANDOS_CONHECIDOS = {
    "ls", "pwd", "cat", "echo", "git", "python", "python3", "pip", "uname", "df",
    "du", "free", "ps", "top", "htop", "whoami", "date", "mkdir", "touch", "cp",
    "mv", "grep", "find", "wc", "head", "tail", "uptime", "neofetch", "fastfetch",
    "code", "nano", "vim", "less", "man", "which", "file", "stat", "tree", "curl",
    "ping", "ip", "lsblk", "journalctl", "systemctl", "ffmpeg", "convert",
    "pdftotext", "play", "mpv", "xdg-open",
}


def _sem_acento(texto: str) -> str:
    s = unicodedata.normalize("NFKD", texto or "")
    return "".join(ch for ch in s if not unicodedata.combining(ch))


def _norm(texto: str) -> str:
    s = _sem_acento(texto).lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-zA-Z0-9@._:/+%?=&#-]+", " ", s)).strip()


def _limpar_wake(texto: str) -> str:
    t = (texto or "").strip()
    t = re.sub(r"^(?:por favor[, ]+)?", "", t, flags=re.I)
    t = re.sub(
        r"^(?:(?:ol[aá]|oi|ei|al[oô])\s*[,:;!-]?\s*)?alfred\s*[,:;!.-]*\s*",
        "",
        t,
        flags=re.I,
    )
    return t.strip()


def _parece_url(valor: str) -> bool:
    v = (valor or "").strip().strip(".,;!?)>\"]'")
    if not v:
        return False
    if re.match(r"^https?://\S+$", v, re.I):
        return True
    if re.match(r"^www\.[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/\S*)?$", v, re.I):
        return True
    return bool(re.match(r"^[a-z0-9-]+(?:\.[a-z0-9-]+)+\.(?:com|org|net|edu|gov|io|dev|br|pt|info|app|ai|co)(?::\d+)?(?:/\S*)?$", v, re.I))


def _url_normalizada(valor: str) -> str:
    v = (valor or "").strip().strip(".,;!?)>\"]'")
    if not v.lower().startswith(("http://", "https://")):
        v = "https://" + v
    return v


def interpretar_comando_rapido(texto: str) -> dict[str, Any] | None:
    """Roteia comandos cotidianos sem chamar LLM."""
    original = _limpar_wake(texto or "")
    if not original:
        return None
    norm = _norm(original)
    if not norm:
        return None

    # Confirmação/cancelamento de comando pendente.
    if norm in {
        "cancelar comando", "cancela comando", "cancelar o comando", "cancela o comando",
        "desistir do comando", "esquece o comando", "abortar comando",
    }:
        return {"acao": "cancelar_comando"}
    if norm in {
        "confirmar comando", "confirma comando", "confirmar o comando", "confirma o comando",
        "confirmado", "autorizo", "autorizar", "pode executar", "pode executar o comando",
        "sim pode executar", "pode rodar", "pode rodar o comando", "executar comando",
    }:
        return {"acao": "confirmar_comando"}

    # URLs (antes de apps, para não confundir domínio com nome de aplicativo).
    m = re.match(
        rf"^{_VERBOS_ABRIR}\s+(?:o\s+|a\s+)?(?:site|p[aá]gina|pagina|url|link)\s+(\S+)$",
        original,
        flags=re.I,
    )
    if m and (m.group(1).lower().startswith(("http://", "https://", "www.")) or "." in m.group(1)):
        return {"acao": "abrir_url", "url": _url_normalizada(m.group(1))}
    m = re.match(rf"^{_VERBOS_ABRIR}\s+(?:o\s+|a\s+)?(\S+)$", original, flags=re.I)
    if m and _parece_url(m.group(1)):
        return {"acao": "abrir_url", "url": _url_normalizada(m.group(1))}

    # Execução de comando de terminal (com confirmação posterior).
    m = re.match(
        rf"^{_VERBOS_CMD}\s+(?:(?:o\s+)?comando\s+|(?:o\s+)?)(.+)$",
        original,
        flags=re.I,
    )
    if m:
        resto = m.group(1).strip()
        prefixo = original[: m.start(1)].lower()
        primeiro = re.split(r"\s+", resto, maxsplit=1)[0].lower()
        tem_meta = bool(re.search(r"[|;&$`<>\"'\\/]", resto))
        parece_comando = (
            "comando" in prefixo
            or primeiro in _COMANDOS_CONHECIDOS
            or tem_meta
            or len(resto.split()) > 1
        )
        if parece_comando:
            return {"acao": "executar_comando", "comando": resto}

    # Controle de volume.
    m = re.search(
        r"\b(aumenta|aumentar|sobe|subir|abaixa|abaixar|diminui|diminuir|reduz|reduzir)\s+"
        r"(?:o\s+)?volume(?:\s+(?:em|para|a|ate))?\s*(\d{1,3})?\s*%?",
        norm,
    )
    if m:
        verbo = m.group(1)
        passo = int(m.group(2)) if m.group(2) else 10
        acao = "aumentar" if verbo in {"aumenta", "aumentar", "sobe", "subir"} else "diminuir"
        return {"acao": "controlar_volume", "operacao": acao, "valor": passo}
    m = re.match(
        r"^(?:define|definir|coloca|colocar|ajusta|ajustar|deixa|deixar|poe|por)\s+"
        r"(?:o\s+)?volume\s+(?:em|para|a|no)?\s*(\d{1,3})\s*%?$",
        norm,
    )
    if not m:
        m = re.match(r"^(?:o\s+)?volume\s+(?:em|para|a|no)?\s*(\d{1,3})\s*%?$", norm)
    if m:
        return {"acao": "controlar_volume", "operacao": "definir", "valor": int(m.group(1))}
    if norm in {"mudo", "silenciar", "silencia", "ativar mudo", "coloca no mudo", "sem som", "desmutar", "tirar do mudo"}:
        return {"acao": "controlar_volume", "operacao": "mudo", "valor": 0}
    if re.match(r"^(?:mostra|mostrar|ver|qual)\s+(?:o\s+)?volume", norm) or norm == "volume":
        return {"acao": "controlar_volume", "operacao": "estado", "valor": 0}

    # Captura de tela.
    if any(p in norm for p in ("captura de tela", "capturar tela", "capture a tela", "tira print",
                               "tirar print", "tirar um print", "print da tela", "screenshot")):
        return {"acao": "capturar_tela"}

    # Listagem de aplicativos.
    if any(p in norm for p in ("liste os aplicativos", "listar aplicativos", "quais aplicativos",
                               "aplicativos instalados", "lista de aplicativos")):
        return {"acao": "listar_aplicativos"}

    # Terminal Neural do ALFRED (distinto do terminal do sistema).
    if norm in {"terminal do alfred", "terminal neural"} or re.match(
        r"^(?:abrir|abra|abre|inicie|iniciar|inicia)\s+(?:o\s+)?terminal\s+(?:do\s+)?(?:alfred|neural)$",
        norm,
    ):
        return {"acao": "abrir_terminal_alfred"}

    # Abertura de aplicativo (inclui "abrir o app X").
    m = re.match(
        rf"^{_VERBOS_ABRIR}\s+(?:o\s+|a\s+)?(?:aplicativo\s+|app\s+|programa\s+)?(.+)$",
        norm,
    )
    if m:
        nome = re.sub(r"^(?:o\s+|a\s+)?", "", m.group(1)).strip()
        nome = re.sub(r"\s+(?:por favor|agora|pra mim|para mim)$", "", nome).strip()
        if nome:
            return {"acao": "abrir_aplicativo", "nome": nome}

    # Percepção explícita da tela.
    if (
        re.search(
            r"(?:olha|olhar|olhe|analisa|analisar|analise|ve|ver|le|ler|leia)\s+"
            r"(?:a\s+|minha\s+|o que (?:esta|tem) na\s+)?tela",
            norm,
        )
        or re.search(
            r"\b(?:olha|olhe|olhar)\s+(?:isso|isto|aqui|pra isso|para isso)(?:\s+na\s+(?:minha\s+)?tela)?\b",
            norm,
        )
        or re.search(
            r"\b(?:verifica|verifique|verificar|confere|confira)\s+(?:esse|este|o)\s+texto(?:\s+na\s+(?:minha\s+)?tela)?\b",
            norm,
        )
        or norm in {
            "o que tem na minha tela", "o que esta na minha tela", "o que tem na tela",
            "o que esta na tela", "descreve a tela", "descrever a tela",
            "olhe isso", "olha isso", "verifique esse texto na minha tela",
            "verifica esse texto na minha tela",
        }
    ):
        return {"acao": "analisar_tela", "pergunta": original}

    if any(p in norm for p in (
        "leia meus emails", "leia meus e mails", "leia meus e-mails", "ler meus emails", "ler meus e-mails", "ver meus emails",
        "tem email novo", "tenho email novo", "novos emails", "meus emails",
    )):
        return {"acao": "ler_emails"}

    if norm in {"ativar modo jogo", "modo jogo", "modo gaming", "ativar modo gaming", "pause o alfred para jogar"}:
        return {"acao": "gaming", "enabled": True}
    if norm in {"desativar modo jogo", "desligar modo jogo", "sair do modo jogo", "modo normal"}:
        return {"acao": "gaming", "enabled": False}

    if any(p in norm for p in ("status do alfred", "status do sistema", "como esta o alfred", "como esta o sistema")):
        return {"acao": "status"}

    if norm in {"ativar wake word", "ativar palavra de ativacao"}:
        return {"acao": "wake", "enabled": True}
    if norm in {"desativar wake word", "desativar palavra de ativacao"}:
        return {"acao": "wake", "enabled": False}

    return None


def executar_acao_rapida(acao: dict[str, Any] | None, origem: str = "voice") -> str | None:
    """Executa uma ação roteada. Devolve texto de resposta ou None se não tratada aqui."""
    if not isinstance(acao, dict):
        return None
    tipo = str(acao.get("acao") or "")
    try:
        if tipo == "abrir_terminal_alfred":
            from app.alfred_launcher import open_terminal
            res = open_terminal()
            if res.get("ok"):
                return str(res.get("mensagem") or "Terminal do ALFRED aberto.")
            return f"ERRO: {res.get('erro') or 'não foi possível abrir o Terminal do ALFRED.'}"
        if tipo == "abrir_aplicativo":
            from acoes_desktop_alfred import abrir_aplicativo_sistema
            return str(abrir_aplicativo_sistema(str(acao.get("nome") or "")) or "")
        if tipo == "abrir_url":
            from acoes_desktop_alfred import abrir_url_sistema
            return str(abrir_url_sistema(str(acao.get("url") or "")) or "")
        if tipo == "controlar_volume":
            from acoes_desktop_alfred import controlar_volume
            return str(controlar_volume(str(acao.get("operacao") or "estado"), int(acao.get("valor") or 0)) or "")
        if tipo == "capturar_tela":
            from acoes_desktop_alfred import capturar_tela
            return str(capturar_tela() or "")
        if tipo == "listar_aplicativos":
            from acoes_desktop_alfred import listar_aplicativos_sistema
            return str(listar_aplicativos_sistema() or "")
        if tipo == "executar_comando":
            from comandos_voz_alfred import preparar_comando
            res = preparar_comando(str(acao.get("comando") or ""), origem=origem)
            return str(res.get("mensagem") if res.get("ok") else res.get("erro") or "")
        if tipo == "confirmar_comando":
            from comandos_voz_alfred import confirmar_comando
            res = confirmar_comando(origem=origem)
            if res.get("ok"):
                saida = str(res.get("resposta") or "").strip()
                return f"Comando executado: {res.get('comando')}\n{saida}".strip()
            return str(res.get("erro") or "Não foi possível confirmar o comando.")
        if tipo == "cancelar_comando":
            from comandos_voz_alfred import cancelar_comando
            return str(cancelar_comando().get("mensagem") or "Comando pendente cancelado.")
        if tipo == "analisar_tela":
            from tela_alfred import responder_sobre_tela
            return str(responder_sobre_tela(str(acao.get("pergunta") or ""), origem=origem) or "")
    except Exception as exc:
        return f"Não consegui concluir a ação '{tipo}': {exc}"
    return None


__all__ = ["interpretar_comando_rapido", "executar_acao_rapida"]
