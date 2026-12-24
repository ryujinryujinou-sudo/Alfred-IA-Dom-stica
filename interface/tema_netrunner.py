"""Identidade visual NETRUNNER OS e registro de temas.

O tema oficial continua sendo NETRUNNER (preto, carmesim, vinho, amarelo e aqua).
Outros temas são registrados em TEMAS e lidos da configuração persistida no
import do módulo; a troca completa é aplicada ao reiniciar a interface.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

_PADRAO = {
    "black": "#000000",
    "crimson": "#C5003C",
    "maroon": "#880425",
    "yellow": "#F3E600",
    "aqua": "#55EAD4",
    "crimson_hover": "#A30031",
    "crimson_dark": "#5A0318",
    "yellow_hover": "#CFC400",
    "aqua_hover": "#3FC9B5",
    "card_hover": "#1B030D",
    "surface": "#070104",
    "surface_alt": "#10020A",
    "text": "#9DF3E6",
    "muted": "#8A5A66",
}

_PALETAS: dict[str, dict[str, Any]] = {
    "netrunner": {
        "nome": "NETRUNNER",
        "descricao": "Tema oficial: preto profundo, carmesim, vinho, amarelo e aqua.",
        "paleta": dict(_PADRAO),
    },
    "abissal": {
        "nome": "ABISSAL",
        "descricao": "Azul profundo com ciano luminoso e acentos elétricos.",
        "paleta": {
            "black": "#00050D", "crimson": "#1E6BFF", "maroon": "#123568",
            "yellow": "#FFE066", "aqua": "#67E8F9", "crimson_hover": "#1558D6",
            "crimson_dark": "#0B2447", "yellow_hover": "#E0C34F",
            "aqua_hover": "#3FD1E8", "card_hover": "#06152B",
            "surface": "#010812", "surface_alt": "#04101F",
            "text": "#C7ECFF", "muted": "#5E7E9E",
        },
    },
    "matrix": {
        "nome": "MATRIX",
        "descricao": "Preto e verde fósforo para terminais de alto contraste.",
        "paleta": {
            "black": "#000000", "crimson": "#00B85C", "maroon": "#0A5C32",
            "yellow": "#C6FF00", "aqua": "#63FFB0", "crimson_hover": "#009A4D",
            "crimson_dark": "#053B20", "yellow_hover": "#A8DD00",
            "aqua_hover": "#3DE894", "card_hover": "#062014",
            "surface": "#010A05", "surface_alt": "#03140B",
            "text": "#B8FFD8", "muted": "#4F7D62",
        },
    },
    "ambar": {
        "nome": "ÂMBAR",
        "descricao": "Grafite quente com âmbar, terracota e dourado suave.",
        "paleta": {
            "black": "#080503", "crimson": "#D97706", "maroon": "#6B3410",
            "yellow": "#FFE08A", "aqua": "#FDBA74", "crimson_hover": "#B45F05",
            "crimson_dark": "#4A2209", "yellow_hover": "#E6C56A",
            "aqua_hover": "#F0A35A", "card_hover": "#2A1608",
            "surface": "#0D0804", "surface_alt": "#1A0F07",
            "text": "#FDE7C7", "muted": "#9A7254",
        },
    },
    "violeta": {
        "nome": "VIOLETA",
        "descricao": "Obsidiana com violeta, magenta e lavanda fria.",
        "paleta": {
            "black": "#04020A", "crimson": "#A855F7", "maroon": "#4C1D95",
            "yellow": "#F5D0FE", "aqua": "#E879F9", "crimson_hover": "#8B3EE0",
            "crimson_dark": "#2E1065", "yellow_hover": "#E2BCEB",
            "aqua_hover": "#D65AE8", "card_hover": "#1A0B2E",
            "surface": "#08030F", "surface_alt": "#11061D",
            "text": "#EAD7FF", "muted": "#8A6AA8",
        },
    },
}


def _id_tema(valor: Any) -> str:
    texto = "".join(ch for ch in str(valor or "").strip().lower() if ch.isalnum() or ch in "_-")[:32]
    return texto if texto in _PALETAS else "netrunner"


def listar_temas() -> list[dict[str, Any]]:
    """Lista os temas disponíveis com metadados e paleta para a interface."""
    return [
        {
            "id": chave,
            "nome": dados["nome"],
            "descricao": dados["descricao"],
            "padrao": chave == "netrunner",
            "paleta": dict(dados["paleta"]),
        }
        for chave, dados in _PALETAS.items()
    ]


def obter_tema(tema_id: str) -> dict[str, Any]:
    chave = _id_tema(tema_id)
    dados = _PALETAS[chave]
    return {"id": chave, "nome": dados["nome"], "descricao": dados["descricao"], "paleta": dict(dados["paleta"])}


def registrar_tema(tema_id: str, nome: str, descricao: str, paleta: dict[str, str]) -> dict[str, Any]:
    """Registra um novo tema validando a paleta sobre o padrão NETRUNNER."""
    chave = "".join(ch for ch in str(tema_id or "").strip().lower() if ch.isalnum() or ch in "_-")[:32]
    if not chave:
        raise ValueError("Identificador de tema inválido.")
    base = dict(_PADRAO)
    for nome_cor, valor in (paleta or {}).items():
        if nome_cor in base and isinstance(valor, str) and valor.strip().startswith("#") and len(valor.strip()) in {4, 7}:
            base[nome_cor] = valor.strip()
    _PALETAS[chave] = {
        "nome": str(nome or chave).strip()[:40] or chave,
        "descricao": str(descricao or "").strip()[:160],
        "paleta": base,
    }
    return obter_tema(chave)


def _tema_configurado() -> str:
    try:
        try:
            from configuracoes_alfred import tema_ativo
        except Exception:
            from nucleo.configuracoes_alfred import tema_ativo
        return _id_tema(tema_ativo())
    except Exception:
        return "netrunner"


def tema_ativo_id() -> str:
    return _tema_configurado()


def definir_tema(tema_id: str) -> dict[str, Any]:
    """Persiste o tema escolhido. A interface aplica a paleta no próximo início."""
    chave = str(tema_id or "").strip().lower()
    if chave not in _PALETAS:
        raise ValueError(f"Tema desconhecido: {tema_id}")
    try:
        try:
            from configuracoes_alfred import definir_tema as _definir
        except Exception:
            from nucleo.configuracoes_alfred import definir_tema as _definir
        _definir(chave)
    except Exception:
        pass
    return obter_tema(chave)


# --- Paleta ativa -----------------------------------------------------------
def _aplicar_paleta(tema_id: str) -> dict[str, str]:
    global CP_BLACK, CP_CRIMSON, CP_MAROON, CP_YELLOW, CP_AQUA
    global CP_CRIMSON_HOVER, CP_CRIMSON_DARK, CP_YELLOW_HOVER, CP_AQUA_HOVER
    global CP_CARD_HOVER, CP_SURFACE, CP_SURFACE_ALT
    global CP_BG_DARK, CP_PANEL, CP_CARD, CP_BORDER, CP_CYAN, CP_MAGENTA, CP_GREEN
    global CP_TEXT, CP_MUTED, TEMA_ATIVO, TEMA_NOME
    dados = _PALETAS[_id_tema(tema_id)]
    p = dados["paleta"]
    CP_BLACK = p["black"]
    CP_CRIMSON = p["crimson"]
    CP_MAROON = p["maroon"]
    CP_YELLOW = p["yellow"]
    CP_AQUA = p["aqua"]
    CP_CRIMSON_HOVER = p["crimson_hover"]
    CP_CRIMSON_DARK = p["crimson_dark"]
    CP_YELLOW_HOVER = p["yellow_hover"]
    CP_AQUA_HOVER = p["aqua_hover"]
    CP_CARD_HOVER = p["card_hover"]
    CP_SURFACE = p["surface"]
    CP_SURFACE_ALT = p["surface_alt"]
    CP_BG_DARK = CP_BLACK
    CP_PANEL = CP_SURFACE
    CP_CARD = CP_SURFACE_ALT
    CP_BORDER = CP_MAROON
    CP_CYAN = CP_AQUA
    CP_MAGENTA = CP_CRIMSON
    CP_GREEN = CP_AQUA
    CP_TEXT = p["text"]
    CP_MUTED = p["muted"]
    TEMA_ATIVO = _id_tema(tema_id)
    TEMA_NOME = dados["nome"]
    return p


TEMA_ATIVO = "netrunner"
TEMA_NOME = "NETRUNNER"
_aplicar_paleta(_tema_configurado())


def recarregar_tema() -> str:
    """Recarrega a paleta a partir da configuração (constantes já importadas exigem reinício)."""
    return _aplicar_paleta(_tema_configurado()) and TEMA_ATIVO


# --- Tipografia --------------------------------------------------------------
FONTE_MONO = "Departure Mono"
FONTE_DISPLAY = "Faster One"

PASTA_RECURSOS = Path(__file__).resolve().parents[1] / "recursos"
PASTA_FONTES = PASTA_RECURSOS / "fontes"
ARQUIVO_AVATAR = PASTA_RECURSOS / "avatar_alfred.png"
ARQUIVO_ICONE = PASTA_RECURSOS / "alfred.ico"


def _dir_fontes_usuario() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "Microsoft" / "Windows" / "Fonts"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Fonts"
    return Path.home() / ".local" / "share" / "fonts" / "netrunner-os"


_DIR_FONTES_USUARIO = _dir_fontes_usuario()


def fonte_display(tamanho: int) -> tuple[str, int]:
    return (FONTE_DISPLAY, int(tamanho))


def fonte_mono(tamanho: int) -> tuple[str, int]:
    return (FONTE_MONO, int(tamanho))


def garantir_fontes_instaladas() -> bool:
    """Copia as fontes do projeto para a pasta do usuário do sistema atual."""
    if not PASTA_FONTES.exists():
        return False
    try:
        destino_dir = _dir_fontes_usuario()
        destino_dir.mkdir(parents=True, exist_ok=True)
        alterou = False
        for arq in PASTA_FONTES.iterdir():
            if arq.suffix.lower() not in {".ttf", ".otf"}:
                continue
            destino = destino_dir / arq.name
            if not destino.exists() or destino.stat().st_size != arq.stat().st_size:
                shutil.copy2(arq, destino)
                alterou = True
        if alterou and sys.platform.startswith("linux"):
            fc_cache = shutil.which("fc-cache")
            if fc_cache:
                subprocess.run(
                    [fc_cache, "-f", str(destino_dir)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=20,
                    check=False,
                )
        return True
    except Exception:
        return False


def _recortar_moldura(img):
    w, h = img.size
    margem = int(w * 0.042)
    return img.crop((margem, margem, w - margem, h - margem))


@lru_cache(maxsize=16)
def avatar_pil(tamanho: int, recortar_moldura: bool = False):
    """Avatar oficial do Alfred em PIL.Image no tamanho pedido."""
    from PIL import Image

    img = Image.open(ARQUIVO_AVATAR).convert("RGB")
    if recortar_moldura:
        img = _recortar_moldura(img)
    return img.resize((int(tamanho), int(tamanho)), Image.LANCZOS)


def avatar_ctk(tamanho: int, recortar_moldura: bool = True):
    """Avatar oficial como customtkinter.CTkImage."""
    import customtkinter as ctk

    img = avatar_pil(int(tamanho), recortar_moldura)
    return ctk.CTkImage(light_image=img, dark_image=img, size=(int(tamanho), int(tamanho)))


def avatar_arquivo(tamanho: int) -> str:
    """Gera (uma vez) um PNG do avatar recortado em dados/runtime e retorna o caminho."""
    base = Path(__file__).resolve().parents[1] / "dados" / "runtime" / "avatar"
    base.mkdir(parents=True, exist_ok=True)
    destino = base / f"alfred_{int(tamanho)}.png"
    if not destino.exists():
        avatar_pil(int(tamanho), True).save(destino)
    return str(destino)


def aplicar_icone_janela(janela) -> bool:
    """Aplica o avatar oficial do agente como ícone da janela Tk/CTk."""
    try:
        from PIL import ImageTk

        foto = ImageTk.PhotoImage(avatar_pil(128, True), master=janela)
        janela.iconphoto(True, foto)
        janela._icone_netrunner = foto
        return True
    except Exception:
        pass
    try:
        if ARQUIVO_ICONE.exists():
            janela.iconbitmap(str(ARQUIVO_ICONE))
            return True
    except Exception:
        pass
    return False


garantir_fontes_instaladas()
