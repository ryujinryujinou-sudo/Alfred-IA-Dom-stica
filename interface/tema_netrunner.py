"""Identidade visual NETRUNNER OS — estética NETWATCH.

Paleta oficial:
    #000000 preto | #C5003C carmesim | #880425 vinho | #F3E600 amarelo | #55EAD4 aqua

Tipografia:
    Departure Mono (pixel mono)  -> corpo, chat, dados, formulários
    Faster One (display itálico) -> títulos, cabeçalhos e chamadas
"""
from __future__ import annotations

import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

# --- Paleta oficial ---------------------------------------------------------
CP_BLACK = "#000000"
CP_CRIMSON = "#C5003C"
CP_MAROON = "#880425"
CP_YELLOW = "#F3E600"
CP_AQUA = "#55EAD4"

# --- Derivados da paleta (interação e superfícies) --------------------------
CP_CRIMSON_HOVER = "#A30031"
CP_CRIMSON_DARK = "#5A0318"
CP_YELLOW_HOVER = "#CFC400"
CP_AQUA_HOVER = "#3FC9B5"
CP_CARD_HOVER = "#1B030D"
CP_SURFACE = "#070104"
CP_SURFACE_ALT = "#10020A"

# Aliases herdados do tema anterior (mantêm o código dos painéis funcionando)
CP_BG_DARK = CP_BLACK
CP_PANEL = CP_SURFACE
CP_CARD = CP_SURFACE_ALT
CP_BORDER = CP_MAROON
CP_CYAN = CP_AQUA
CP_MAGENTA = CP_CRIMSON
CP_GREEN = CP_AQUA
CP_TEXT = "#9DF3E6"
CP_MUTED = "#8A5A66"

# --- Tipografia --------------------------------------------------------------
FONTE_MONO = "Departure Mono"
FONTE_DISPLAY = "Faster One"

PASTA_RECURSOS = Path(__file__).resolve().parents[1] / "recursos"
PASTA_FONTES = PASTA_RECURSOS / "fontes"
ARQUIVO_AVATAR = PASTA_RECURSOS / "avatar_alfred.png"
ARQUIVO_ICONE = PASTA_RECURSOS / "alfred.ico"

_DIR_FONTES_USUARIO = Path.home() / ".local" / "share" / "fonts" / "netrunner-os"


def fonte_display(tamanho: int) -> tuple[str, int]:
    return (FONTE_DISPLAY, int(tamanho))


def fonte_mono(tamanho: int) -> tuple[str, int]:
    return (FONTE_MONO, int(tamanho))


def garantir_fontes_instaladas() -> bool:
    """Copia as fontes do projeto para ~/.local/share/fonts e atualiza o cache do fontconfig."""
    if not PASTA_FONTES.exists():
        return False
    try:
        _DIR_FONTES_USUARIO.mkdir(parents=True, exist_ok=True)
        alterou = False
        for arq in PASTA_FONTES.iterdir():
            if arq.suffix.lower() not in {".ttf", ".otf"}:
                continue
            destino = _DIR_FONTES_USUARIO / arq.name
            if not destino.exists() or destino.stat().st_size != arq.stat().st_size:
                shutil.copy2(arq, destino)
                alterou = True
        if alterou:
            subprocess.run(
                ["fc-cache", "-f", str(_DIR_FONTES_USUARIO)],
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
