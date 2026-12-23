"""Sprites contextuais do avatar do ALFRED no Voice Link.

Os oito estados veem do sprite sheet oficial:
neutral, talking, welcome, pondering, furious, laughing, adjusting, shocked.

A classificacao combina o conteudo textual da frase (intencao, pontuacao,
maiusculas) com a entrega da fala (energia RMS do audio e ritmo em palavras/s).
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from typing import Iterable

from PIL import Image

from tema_netrunner import PASTA_RECURSOS

SPRITES = (
    "neutral",
    "talking",
    "welcome",
    "pondering",
    "furious",
    "laughing",
    "adjusting",
    "shocked",
)

PASTA_SPRITES = PASTA_RECURSOS / "sprites_alfred"

SPRITE_POR_EMOCAO_INTERNA = {
    "calma": "neutral",
    "alegria": "laughing",
    "curiosidade": "pondering",
    "entusiasmo": "talking",
    "tristeza": "neutral",
    "raiva": "furious",
    "medo": "shocked",
    "surpresa": "shocked",
    "afeto": "welcome",
    "cuidado": "welcome",
}


def sprite_para_emocao_interna(emocao: str) -> str:
    return SPRITE_POR_EMOCAO_INTERNA.get(_normalizar(emocao), "neutral")

_PRIORIDADE_EMPATE = (
    "laughing",
    "furious",
    "shocked",
    "welcome",
    "pondering",
    "adjusting",
    "talking",
    "neutral",
)

_PALAVRAS = {
    "welcome": (
        "bem vindo", "seja bem vindo", "fique a vontade", "pode entrar",
        "pode ficar", "a disposicao", "com prazer", "convite", "convido",
        "apresento", "boas vindas",
    ),
    "neutral": (
        "ola", "oi", "tudo bem", "bom dia", "boa tarde", "boa noite",
        "como vai", "ate logo", "tchau", "obrigado", "obrigada", "valeu",
        "eu sou o alfred", "aqui e o alfred",
    ),
    "furious": (
        "inaceitavel", "absurdo", "ridiculo", "proibido", "perigo", "cuidado",
        "emergencia", "socorro", "raiva", "odio", "furioso", "nunca mais",
        "jamais", "chega", "idiota", "imbecil", "merda", "caralho", "porra",
        "droga", "pare imediatamente", "pare agora",
    ),
    "laughing": (
        "haha", "hehe", "rsrs", "kkk", "risada", "rindo", "piada",
        "engracado", "divertido", "hilario", "sorrindo", "gargalh",
    ),
    "shocked": (
        "uau", "nossa", "incrivel", "inacreditavel", "chocante", "surpresa",
        "que susto", "eita", "caramba", "wow", "meu deus", "nao acredito",
        "serio", "impressionante",
    ),
    "pondering": (
        "talvez", "provavelmente", "possivelmente", "pensando", "analisando",
        "parece que", "pode ser", "nao sei", "hmm", "vejamos", "deixa eu ver",
        "duvida", "imagino", "suponho", "se eu entendi", "aparentemente",
        "uma hipotese", "por enquanto", "nao tenho certeza",
    ),
    "adjusting": (
        "ajust", "configur", "corrig", "edit", "arquivo", "codigo", "terminal",
        "sistema", "ferramenta", "parametr", "instal", "reinic", "tarefa",
        "verific", "process", "execut", "comando", "script", "patch", "modulo",
        "status", "atualiz", "funcao", "teste", "debug", "log", "varredura",
        "analise", "certo", "entendido", "pronto", "feito", "anotado",
    ),
    "talking": (
        "porque", "ou seja", "primeiro", "segundo", "terceiro", "por exemplo",
        "significa", "consiste", "funciona assim", "portanto", "entao",
        "alem disso", "passo a passo", "explic", "detalh", "resumindo",
        "em resumo", "vamos la", "isto e", "ou melhor",
    ),
}


def _normalizar(texto: str) -> str:
    base = unicodedata.normalize("NFKD", texto or "")
    base = "".join(ch for ch in base if not unicodedata.combining(ch))
    base = base.lower()
    base = re.sub(r"[^a-z0-9\s]+", " ", base)
    return re.sub(r"\s+", " ", base).strip()


def _contem_algum(norm: str, termos: Iterable[str]) -> int:
    achados = 0
    for termo in termos:
        if " " in termo:
            if termo in norm:
                achados += 1
        else:
            if re.search(rf"\b{re.escape(termo)}", norm):
                achados += 1
    return achados


def classificar_emocao(
    texto: str,
    energia: float = 0.5,
    taxa: float = 2.5,
    emocao_interna: str = "",
    intensidade_interna: float = 0.0,
) -> str:
    """Escolhe o sprite mais adequado ao conteudo e a forma da fala.

    energia: RMS normalizado (0..1) do audio sintetizado.
    taxa: palavras por segundo na fala.
    emocao_interna: estado emocional interno opcional (ex.: curiosidade, raiva).
    intensidade_interna: intensidade (0..1) do estado interno.
    """
    bruto = (texto or "").strip()
    if not bruto:
        return "neutral"
    norm = _normalizar(bruto)
    palavras = norm.split()
    n_palavras = len(palavras)
    n_excl = bruto.count("!")
    n_quest = bruto.count("?")
    letras = [c for c in bruto if c.isalpha()]
    caps = sum(1 for c in letras if c.isupper()) / max(1, len(letras))
    energia = max(0.0, min(1.0, float(energia)))
    taxa = max(0.0, float(taxa))

    scores = {nome: 0.0 for nome in SPRITES}

    for nome, termos in _PALAVRAS.items():
        achados = _contem_algum(norm, termos)
        if achados:
            peso = 2.8 if nome in {"welcome", "furious", "laughing", "shocked"} else 2.4
            scores[nome] += peso * min(2, achados)
            if achados >= 2:
                scores[nome] += 1.0

    # Conteudo neutro/informativo longo tende a fala explicativa.
    pergunta_aberta = bool(n_quest and not n_excl)
    if not pergunta_aberta:
        if n_palavras >= 5:
            scores["talking"] += 1.2
        if n_palavras >= 12:
            scores["talking"] += 1.0
        if n_palavras >= 20:
            scores["talking"] += 0.8

    # Pontuacao e entonacao escrita.
    if n_quest:
        scores["pondering"] += min(3.0, 1.6 * n_quest)
    if n_excl >= 2:
        scores["shocked"] += 2.0
    if n_excl and caps > 0.72 and n_palavras >= 3:
        scores["shocked"] += 1.2
        scores["talking"] += 0.8
    if "?!" in bruto or "!?" in bruto:
        scores["shocked"] += 1.5

    # Entrega real da fala (energia RMS + ritmo).
    if energia >= 0.72:
        scores["talking"] += 1.1
        if n_excl:
            scores["shocked"] += 1.4
            if scores["furious"] > 0:
                scores["furious"] += 1.2
        if taxa >= 4.2:
            scores["talking"] += 0.6
    elif energia >= 0.5:
        if n_palavras <= 4 and scores["neutral"] > 0:
            scores["neutral"] += 0.4
    else:
        scores["pondering"] += 0.45
        scores["neutral"] += 0.35
    if taxa >= 4.6 and n_excl:
        scores["shocked"] += 0.8
    if 0.0 < taxa <= 1.8 and n_palavras >= 5:
        scores["pondering"] += 0.6

    sprite_interno = sprite_para_emocao_interna(emocao_interna)
    try:
        intensidade = max(0.0, min(1.0, float(intensidade_interna or 0.0)))
    except Exception:
        intensidade = 0.0
    if sprite_interno != "neutral" and intensidade >= 0.35:
        scores[sprite_interno] += 0.9 + 0.7 * intensidade

    melhor = max(
        _PRIORIDADE_EMPATE,
        key=lambda nome: (scores[nome], -_PRIORIDADE_EMPATE.index(nome)),
    )
    return melhor if scores[melhor] > 0.4 else "neutral"


def sprite_para_fala(emocao: str, energia: float = 0.5, progresso: float = 0.0) -> str:
    """Ajusta o sprite quadro a quadro conforme a energia/cadencia da fala."""
    emocao = emocao if emocao in SPRITES else "talking"
    energia = max(0.0, min(1.0, float(energia)))
    progresso = max(0.0, min(1.0, float(progresso)))

    # Pausas e quedas de energia relaxam a expressao.
    if energia < 0.11:
        if emocao in {"furious", "shocked", "laughing", "welcome", "talking"}:
            return "neutral"
        return emocao
    if emocao == "neutral" and energia >= 0.6:
        return "talking"
    if emocao == "talking" and energia >= 0.92 and progresso > 0.08:
        return "shocked"
    return emocao


@lru_cache(maxsize=16)
def carregar_sprites(tamanho: int = 280) -> dict[str, Image.Image]:
    """Carrega os sprites oficiais redimensionados e com scanlines da moldura."""
    sprites: dict[str, Image.Image] = {}
    for nome in SPRITES:
        caminho = PASTA_SPRITES / f"{nome}.png"
        if not caminho.exists():
            continue
        img = Image.open(caminho).convert("RGB").resize((int(tamanho), int(tamanho)), Image.LANCZOS)
        base = img.convert("RGBA")
        scan = Image.new("RGBA", base.size, (0, 0, 0, 0))
        from PIL import ImageDraw

        draw = ImageDraw.Draw(scan)
        for yy in range(0, base.size[1], 3):
            draw.line([(0, yy), (base.size[0], yy)], fill=(0, 0, 0, 48))
        sprites[nome] = Image.alpha_composite(base, scan)
    return sprites
