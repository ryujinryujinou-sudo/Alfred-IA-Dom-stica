"""Overlay transparente do Voice Link, com cores, fontes e formas do tema ativo.

Janela sem moldura (overrideredirect) com recorte real de transparência via
XShape (X11) e fallback para alfa. O antigo retrato/avatar foi removido: a área
esquerda exibe um emblema tipográfico com anéis de áudio e a marca ALFRED. O
painel direito mantém estado, status, waveform e botão de encerramento, tudo
renderizado com a paleta, tipografia e raios do tema selecionado pelo usuário.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import math
import os
import sys
import threading
import time
import tkinter as tk
from collections import deque
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageTk

try:
    import caminhos_alfred  # noqa: F401
except Exception:
    pass

from tema_netrunner import (
    CP_AQUA,
    CP_BLACK,
    CP_CRIMSON,
    CP_CRIMSON_HOVER,
    CP_MAROON,
    CP_MUTED,
    CP_SURFACE,
    CP_YELLOW,
    PASTA_FONTES,
    obter_tema_visual,
)

LARGURA = 360
ALTURA = 248
MARGEM_DIREITA = 22
MARGEM_TOPO = 20

_PAINEL = (145, 8, 350, 240)
REG_ESTADO = (152, 14, 194, 54)
REG_INFO = (152, 78, 194, 20)
REG_BOTAO = (264, 216, 84, 20)
_BARRA_YC = 171


def _posicao_inicial(tela_w: int, tela_h: int, largura: int = LARGURA, altura: int = ALTURA) -> tuple[int, int]:
    x0 = max(0, int(tela_w) - int(largura) - MARGEM_DIREITA)
    y0 = max(0, min(MARGEM_TOPO, max(0, int(tela_h) - int(altura))))
    return x0, y0


ESTADOS = ("IDLE", "LISTENING", "PROCESSING", "THINKING", "SPEAKING")

COR_ESTADO = {
    "IDLE": CP_MUTED,
    "LISTENING": CP_AQUA,
    "PROCESSING": CP_YELLOW,
    "THINKING": CP_YELLOW,
    "SPEAKING": CP_CRIMSON,
}

TEXTO_ESTADO = {
    "IDLE": "Aguardando fala...",
    "LISTENING": "Ouvindo...",
    "PROCESSING": "Transcrevendo...",
    "THINKING": "Alfred está pensando...",
    "SPEAKING": "Respondendo...",
}

DETALHE_ESTADO = {
    "IDLE": "Canal aberto // fale normalmente",
    "LISTENING": "VAD ativo // corte por silêncio",
    "PROCESSING": "faster-whisper // pt-BR",
    "THINKING": "roteador de capacidades // núcleo",
    "SPEAKING": "Piper TTS // pt-BR",
}


# --------------------------------------------------------------------------- #
# Recorte por retângulos (XShape)
# --------------------------------------------------------------------------- #


class _XRectangle(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_short),
        ("y", ctypes.c_short),
        ("width", ctypes.c_ushort),
        ("height", ctypes.c_ushort),
    ]


def _retangulos_da_mascara(img: Image.Image, limiar: int = 96) -> list:
    alfa = img.getchannel("A").tobytes()
    w, h = img.size
    ativos: dict[tuple[int, int], list[int]] = {}
    saida: list = []
    for y in range(h):
        base = y * w
        spans = []
        x = 0
        while x < w:
            if alfa[base + x] >= limiar:
                x0 = x
                while x < w and alfa[base + x] >= limiar:
                    x += 1
                spans.append((x0, x - x0))
            else:
                x += 1
        conjunto = set(spans)
        for chave in list(ativos.keys()):
            if chave not in conjunto:
                y0, ah = ativos.pop(chave)
                saida.append(_XRectangle(chave[0], y0, chave[1], ah))
        for chave in conjunto:
            if chave in ativos:
                ativos[chave][1] += 1
            else:
                ativos[chave] = [y, 1]
    for chave, (y0, ah) in ativos.items():
        saida.append(_XRectangle(chave[0], y0, chave[1], ah))
    return saida


def _aplicar_shape_x11(janela: tk.Misc, mascara: Image.Image) -> bool:
    if os.name != "posix":
        return False
    try:
        lib_x11 = ctypes.util.find_library("X11")
        lib_xext = ctypes.util.find_library("Xext")
        if not lib_x11 or not lib_xext:
            return False
        x11 = ctypes.CDLL(lib_x11)
        xext = ctypes.CDLL(lib_xext)

        x11.XOpenDisplay.restype = ctypes.c_void_p
        x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        x11.XDefaultRootWindow.restype = ctypes.c_ulong
        x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        x11.XQueryTree.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.POINTER(ctypes.c_ulong)),
            ctypes.POINTER(ctypes.c_uint),
        ]
        x11.XFree.argtypes = [ctypes.c_void_p]
        x11.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
        x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
        xext.XShapeCombineRectangles.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.POINTER(_XRectangle),
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
        ]

        dpy = x11.XOpenDisplay(None)
        if not dpy:
            return False
        try:
            root = x11.XDefaultRootWindow(dpy)
            cur = int(janela.winfo_id())
            for _ in range(8):
                raiz = ctypes.c_ulong()
                pai = ctypes.c_ulong()
                filhos = ctypes.POINTER(ctypes.c_ulong)()
                n = ctypes.c_uint()
                ok = x11.XQueryTree(
                    dpy, cur, ctypes.byref(raiz), ctypes.byref(pai), ctypes.byref(filhos), ctypes.byref(n)
                )
                if filhos:
                    x11.XFree(filhos)
                if not ok or pai.value == 0 or pai.value == root:
                    break
                cur = pai.value
            rects = _retangulos_da_mascara(mascara)
            if not rects:
                return False
            arr = (_XRectangle * len(rects))(*rects)
            xext.XShapeCombineRectangles(dpy, cur, 0, 0, 0, arr, len(rects), 0, 0)
            x11.XSync(dpy, 0)
            return True
        finally:
            x11.XCloseDisplay(dpy)
    except Exception:
        return False


# --------------------------------------------------------------------------- #
# Helpers de desenho e fontes
# --------------------------------------------------------------------------- #


def _rgba(hex_cor: str, alfa: int = 255) -> tuple[int, int, int, int]:
    hex_cor = str(hex_cor or "#000000").lstrip("#")
    if len(hex_cor) == 3:
        hex_cor = "".join(ch * 2 for ch in hex_cor)
    if len(hex_cor) < 6:
        hex_cor = hex_cor.ljust(6, "0")
    return (int(hex_cor[0:2], 16), int(hex_cor[2:4], 16), int(hex_cor[4:6], 16), alfa)


def _rgb(hex_cor: str) -> tuple[int, int, int]:
    return _rgba(hex_cor)[:3]


def _luminancia(hex_cor: str) -> float:
    r, g, b = _rgb(hex_cor)
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255.0


def _fonte_pil(nome_arquivo: str, tamanho: int):
    try:
        return ImageFont.truetype(str(PASTA_FONTES / nome_arquivo), tamanho)
    except Exception:
        return ImageFont.load_default()


def _candidatos_fonte(familia: str, negrito: bool = False) -> list[Path]:
    fam = str(familia or "").strip().lower()
    if fam == "faster one":
        return [PASTA_FONTES / "FasterOne-Regular.ttf"]
    if fam == "departure mono":
        return [PASTA_FONTES / "DepartureMono-Regular.otf"]
    candidatos: list[Path] = []
    if os.name == "nt":
        base = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        if "mono" in fam:
            nomes = ["consolab.ttf", "consola.ttf"]
        elif "serif" in fam:
            nomes = ["georgiab.ttf", "georgia.ttf"] if negrito else ["georgia.ttf"]
        else:
            nomes = ["segoeuib.ttf", "segoeui.ttf"] if negrito else ["segoeui.ttf", "arial.ttf"]
        candidatos.extend(base / n for n in nomes)
    elif sys.platform == "darwin":
        base = Path("/System/Library/Fonts/Supplemental")
        if "mono" in fam:
            nomes = ["Menlo Bold.ttf", "Menlo.ttf"]
        elif "serif" in fam:
            nomes = ["Georgia Bold.ttf", "Georgia.ttf"]
        else:
            nomes = ["Arial Bold.ttf", "Helvetica.ttc", "Arial.ttf"]
        candidatos.extend(base / n for n in nomes)
        candidatos.extend(Path("/System/Library/Fonts") / n for n in ("Menlo.ttc", "Geneva.ttf"))
    else:
        for base in (
            Path("/usr/share/fonts/truetype/dejavu"),
            Path("/usr/share/fonts/TTF"),
            Path("/usr/share/fonts/dejavu"),
        ):
            if "mono" in fam:
                nomes = ["DejaVuSansMono-Bold.ttf", "DejaVuSansMono.ttf"]
            elif "serif" in fam:
                nomes = ["DejaVuSerif-Bold.ttf", "DejaVuSerif.ttf"] if negrito else ["DejaVuSerif.ttf", "DejaVuSerif-Bold.ttf"]
            else:
                nomes = ["DejaVuSans-Bold.ttf", "DejaVuSans.ttf"] if negrito else ["DejaVuSans.ttf", "DejaVuSans-Bold.ttf"]
            candidatos.extend(base / n for n in nomes)
        candidatos.extend(Path("/usr/share/fonts/truetype/liberation") / n for n in ("LiberationSans-Regular.ttf",))
    return candidatos


def _fonte_tema(familia: str, tamanho: int, negrito: bool = False):
    for caminho in _candidatos_fonte(familia, negrito):
        try:
            if caminho.exists():
                return ImageFont.truetype(str(caminho), int(tamanho))
        except Exception:
            continue
    try:
        return ImageFont.truetype(str(familia), int(tamanho))
    except Exception:
        return ImageFont.load_default()


def _ajustar_texto_pil(draw: ImageDraw.ImageDraw, texto: str, largura: float, fontes: list):
    texto = str(texto or "")
    for fonte in fontes:
        if draw.textlength(texto, font=fonte) <= largura:
            return texto, fonte
    fonte = fontes[-1]
    corte = texto
    while len(corte) > 3 and draw.textlength(corte.rstrip() + "…", font=fonte) > largura:
        corte = corte[:-1]
    return ((corte.rstrip() + "…") if corte else texto[:1]), fonte


def _caixa(draw: ImageDraw.ImageDraw, box, radius: int, **kwargs):
    if radius and radius > 0:
        draw.rounded_rectangle(box, radius=int(radius), **kwargs)
    else:
        draw.rectangle(box, **kwargs)


class VoiceOverlay:
    def _carregar_visual(self) -> None:
        self._visual = obter_tema_visual()
        self._estilo = dict(self._visual.get("estilo") or {})
        self._pal = dict(self._visual.get("paleta") or {})
        self._fontes = dict(self._visual.get("fontes") or {})
        self._claro = bool(self._estilo.get("claro"))
        self._raio = int(self._estilo.get("radius_card") or 0)
        self._raio_btn = int(self._estilo.get("radius_btn") or 0)
        self._bevel = bool(self._estilo.get("bevel"))
        self._cor_fundo = self._pal.get("black", CP_BLACK)
        self._cor_painel = self._pal.get("surface", CP_SURFACE)
        self._cor_card = self._pal.get("surface_alt", CP_SURFACE)
        self._cor_borda = self._pal.get("maroon", CP_MAROON)
        self._cor_primaria = self._pal.get("crimson", CP_CRIMSON)
        self._cor_primaria_hover = self._pal.get("crimson_hover", CP_CRIMSON_HOVER)
        self._cor_secundaria = self._pal.get("aqua", CP_AQUA)
        self._cor_destaque = self._pal.get("yellow", CP_YELLOW)
        self._cor_texto = self._pal.get("text", CP_BLACK)
        self._cor_muted = self._pal.get("muted", CP_MUTED)
        self._cor_sobre_primaria = "#0B0B0F" if _luminancia(self._cor_primaria) >= 0.42 else "#FAF7F0"
        self._cores_estado = {
            "IDLE": self._cor_muted,
            "LISTENING": self._cor_secundaria,
            "PROCESSING": self._cor_destaque,
            "THINKING": self._cor_destaque,
            "SPEAKING": self._cor_primaria,
        }

    def __init__(self, master, status: dict, avatar_img: Image.Image | None = None, on_close=None):
        self.master = master
        self.on_close = on_close or (lambda: None)
        self._status = dict(status or {})
        self._avatar_legado_ignorado = avatar_img
        self._fechado = False
        self._t = 0
        self._estado = "IDLE"
        self._texto_estado = TEXTO_ESTADO["IDLE"]
        self._detalhe_estado = DETALHE_ESTADO["IDLE"]
        self._transcricoes: deque[tuple[str, str]] = deque(maxlen=30)
        self._inicio = time.monotonic()
        self._segundo_timer = -1
        self._drag_off: tuple[int, int] | None = None
        self._hover_botao = False
        self._photos: dict[str, ImageTk.PhotoImage] = {}
        self._largura, self._altura = LARGURA, ALTURA
        self._reg_avatar: tuple[int, int, int, int] = (0, 0, 0, 0)
        self._fala_lock = threading.Lock()
        self._fala_ativa = False
        self._fala_emocao = "talking"
        self._fala_energia = 0.35
        self._fala_progresso = 0.0
        self._fala_indice = 0
        self._fala_total = 1

        self._carregar_visual()

        familia_titulo = str(self._fontes.get("titulo") or "Faster One")
        familia_corpo = str(self._fontes.get("corpo") or "Departure Mono")
        familia_mono = str(self._fontes.get("mono") or familia_corpo)
        self._familia_titulo = familia_titulo
        self._familia_corpo = familia_corpo
        self._familia_mono = familia_mono
        self._pil = {
            "cod": _fonte_tema(familia_corpo, 6),
            "cod_p": _fonte_tema(familia_corpo, 5),
            "top": _fonte_tema(familia_corpo, 7, True),
            "nome": _fonte_tema(familia_titulo, 20, True),
            "badge": _fonte_tema(familia_titulo, 30, True),
            "strip": _fonte_tema(familia_corpo, 6, True),
            "mini": _fonte_tema(familia_corpo, 6),
            "grande": _fonte_tema(familia_titulo, 24, True),
            "grande_menor": _fonte_tema(familia_titulo, 19, True),
            "grande_mini": _fonte_tema(familia_titulo, 15, True),
            "grande_micro": _fonte_tema(familia_titulo, 12, True),
            "detalhe": _fonte_tema(familia_corpo, 8),
            "timer": _fonte_tema(familia_corpo, 8),
            "link": _fonte_tema(familia_corpo, 6, True),
            "left_title": _fonte_tema(familia_titulo, 18, True),
            "left_sub": _fonte_tema(familia_corpo, 6),
        }

        self.janela = tk.Toplevel(master)
        self.janela.withdraw()
        self.janela.overrideredirect(True)
        self.janela.title("ALFRED // NETRUNNER VOICE LINK")
        self.janela.configure(bg=self._cor_fundo)
        try:
            self.janela.attributes("-topmost", True)
        except Exception:
            pass
        x0, y0 = _posicao_inicial(
            self.janela.winfo_screenwidth(),
            self.janela.winfo_screenheight(),
            self._largura,
            self._altura,
        )
        self.janela.geometry(f"{self._largura}x{self._altura}+{x0}+{y0}")

        self.canvas = tk.Canvas(
            self.janela,
            width=self._largura,
            height=self._altura,
            bg=self._cor_fundo,
            highlightthickness=0,
            bd=0,
        )
        self.canvas.pack(fill="both", expand=True)

        self._estatico = self._renderizar_estatico()
        base_rgb = Image.alpha_composite(
            Image.new("RGBA", self._estatico.size, _rgba(self._cor_fundo)), self._estatico
        ).convert("RGB")
        self._photos["base"] = ImageTk.PhotoImage(base_rgb, master=self.janela)
        self.canvas.create_image(0, 0, anchor="nw", image=self._photos["base"])

        self._montar_dinamicos()
        self._redesenhar_estado()
        self._redesenhar_info()
        self._redesenhar_botao()

        self.janela.bind("<Escape>", lambda _e: self.on_close())
        self.janela.protocol("WM_DELETE_WINDOW", self.on_close)
        self.canvas.bind("<ButtonPress-1>", self._drag_inicio)
        self.canvas.bind("<B1-Motion>", self._drag_mover)
        self.canvas.bind("<ButtonRelease-1>", self._drag_fim)

        self.janela.deiconify()
        self.janela.update_idletasks()
        self.janela.update()
        self._shape_ok = _aplicar_shape_x11(self.janela, self._estatico)
        if not self._shape_ok:
            try:
                self.janela.attributes("-alpha", 0.96)
            except Exception:
                pass
        self.janela.bind("<Map>", lambda _e: self._reaplicar_shape())
        try:
            self.janela.focus_force()
        except Exception:
            pass
        self._animar()

    # ------------------------------------------------------------------ #
    def _reaplicar_shape(self):
        if self._fechado:
            return
        try:
            if self.janela.winfo_exists():
                _aplicar_shape_x11(self.janela, self._estatico)
        except Exception:
            pass

    def _cores_sobre_fundo(self, fundo: str) -> tuple[str, str]:
        if _luminancia(fundo) < 0.46:
            titulo = self._cor_destaque if _luminancia(self._cor_destaque) > 0.55 else self._cor_secundaria
            if _luminancia(titulo) < 0.5:
                titulo = "#F7F3EA"
            sub = self._cor_secundaria if _luminancia(self._cor_secundaria) > 0.55 else "#D6D0C2"
            return titulo, sub
        titulo = self._cor_primaria if _luminancia(self._cor_primaria) < 0.58 else self._cor_texto
        if _luminancia(titulo) > 0.55:
            titulo = "#1C1D21"
        sub = self._cor_muted if _luminancia(self._cor_muted) < 0.62 else "#5F646A"
        return titulo, sub

    def _renderizar_estatico(self, avatar_img: Image.Image | None = None) -> Image.Image:
        """Compõe o cartão estático usando apenas tema/emblema tipográfico (sem avatar)."""
        if not hasattr(self, "_cor_fundo"):
            self._carregar_visual()
        if not hasattr(self, "_reg_avatar"):
            self._reg_avatar = (0, 0, 0, 0)
        W, H = LARGURA, ALTURA
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        fp = dict(self._pil)
        for chave, alternativas in (
            ("left_title", ("grande_menor", "nome", "top")),
            ("grande_menor", ("nome", "top")),
            ("grande_mini", ("grande_menor", "nome", "top")),
            ("grande", ("nome", "top")),
            ("left_sub", ("mini", "cod")),
            ("detalhe", ("mini", "cod")),
            ("timer", ("mini", "cod")),
            ("link", ("mini", "cod")),
        ):
            if chave in fp:
                continue
            for alt in alternativas:
                if alt in fp:
                    fp[chave] = fp[alt]
                    break
        raio = self._raio

        # ---------------- cartão externo arredondado/chanfrado -------------- #
        externo = (4, 4, W - 6, H - 5)
        _caixa(
            d, externo, raio,
            fill=_rgba(self._cor_fundo),
            outline=_rgba(self._cor_primaria),
            width=2,
        )
        if self._bevel:
            d.line([(6, 6), (W - 8, 6)], fill=_rgba("#FFFFFF"), width=1)
            d.line([(6, 6), (6, H - 7)], fill=_rgba("#FFFFFF"), width=1)
            d.line([(6, H - 7), (W - 8, H - 7)], fill=_rgba("#404040"), width=1)
            d.line([(W - 8, 6), (W - 8, H - 7)], fill=_rgba("#404040"), width=1)

        # ---------------- coluna esquerda (emblema de áudio, sem avatar) ---- #
        left_box = (11, 11, 138, H - 12)
        left_bg = str(self._estilo.get("sidebar") or self._cor_painel)
        if left_bg == self._cor_fundo:
            left_bg = self._cor_painel
        _caixa(
            d, left_box, max(0, raio - 2) if raio else 0,
            fill=_rgba(left_bg),
            outline=_rgba(self._cor_borda),
            width=1,
        )
        esquerda_titulo, esquerda_sub = self._cores_sobre_fundo(left_bg)

        d.text((17, 16), "CONNECTION", font=fp["strip"], fill=_rgba(esquerda_titulo))
        d.text((17, 24), "SECURED // 001", font=fp["mini"], fill=_rgba(esquerda_sub))

        cx, cy = 74, 94
        for r, cor, larg in (
            (38, self._cor_borda, 1),
            (31, self._cor_primaria, 2),
            (23, self._cor_secundaria, 1),
            (15, self._cor_destaque, 2),
        ):
            d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=_rgba(cor), width=larg)
        centro_bg = self._cor_card if _luminancia(left_bg) < 0.46 else self._cor_fundo
        d.ellipse((cx - 14, cy - 14, cx + 14, cy + 14), fill=_rgba(centro_bg))
        letra = "A"
        lb = d.textbbox((0, 0), letra, font=fp["badge"])
        d.text(
            (cx - (lb[0] + lb[2]) / 2, cy - (lb[1] + lb[3]) / 2),
            letra,
            font=fp["badge"],
            fill=_rgba(esquerda_titulo if _luminancia(esquerda_titulo) > 0.45 or _luminancia(left_bg) > 0.46 else self._cor_secundaria),
        )
        # pequenas barras de áudio ladeando o emblema
        for xb, alturas in (
            (27, (6, 14, 22)),
            (118, (16, 8, 18)),
        ):
            for k, alt in enumerate(alturas):
                yy = cy - alt / 2
                d.line(
                    [(xb + k * 4, yy), (xb + k * 4, yy + alt)],
                    fill=_rgba(self._cor_secundaria if k != 1 else self._cor_primaria),
                    width=2,
                )

        nome, fonte_nome = _ajustar_texto_pil(d, "ALFRED", 118, [fp["left_title"], fp["grande_menor"], fp["grande_mini"]])
        ln = d.textlength(nome, font=fonte_nome)
        d.text(((11 + 138) / 2 - ln / 2, 151), nome, font=fonte_nome, fill=_rgba(esquerda_titulo))
        for txt, yy, cor in (
            ("VOICE LINK", 178, esquerda_sub),
            ("NP-001 // BUTLER-CLASS IA", 190, esquerda_sub),
            ("LINK ESTÁVEL // BAIXA LATÊNCIA", 202, esquerda_sub),
        ):
            ajustado, fonte = _ajustar_texto_pil(d, txt, 114, [fp["mini"], fp["cod_p"]])
            lt = d.textlength(ajustado, font=fonte)
            d.text(((11 + 138) / 2 - lt / 2, yy), ajustado, font=fonte, fill=_rgba(cor))

        badge_box = (18, 216, 131, 232)
        _caixa(
            d, badge_box, max(0, min(self._raio_btn, 10)),
            fill=_rgba(self._cor_card if _luminancia(left_bg) < 0.46 else self._cor_fundo),
            outline=_rgba(self._cor_secundaria),
            width=1,
        )
        for i in range(3):
            xb = 24 + i * 5
            d.line([(xb, 228), (xb, 221 + i * 2)], fill=_rgba(self._cor_secundaria), width=2)
        texto_badge, fonte_badge = _ajustar_texto_pil(d, "CONNECTION SECURED", 86, [fp["cod"], fp["cod_p"]])
        d.text((44, 222), texto_badge, font=fonte_badge, fill=_rgba(esquerda_titulo))

        # ---------------- painel direito (status + waveform + botão) -------- #
        px0, py0, px1, py1 = _PAINEL
        _caixa(
            d, (px0, py0, px1, py1), max(0, raio - 2) if raio else 0,
            fill=_rgba(self._cor_painel),
            outline=_rgba(self._cor_borda if self._claro else self._cor_primaria),
            width=2,
        )
        if self._bevel:
            d.line([(px0 + 2, py0 + 2), (px1 - 2, py0 + 2)], fill=_rgba("#FFFFFF"), width=1)
            d.line([(px0 + 2, py0 + 2), (px0 + 2, py1 - 2)], fill=_rgba("#FFFFFF"), width=1)
            d.line([(px0 + 2, py1 - 2), (px1 - 2, py1 - 2)], fill=_rgba("#404040"), width=1)
            d.line([(px1 - 2, py0 + 2), (px1 - 2, py1 - 2)], fill=_rgba("#404040"), width=1)
        else:
            cl = 10
            cor_canto = _rgba(self._cor_destaque)
            for (bx, by, dx, dy) in (
                (px0, py0, 1, 1),
                (px1, py0, -1, 1),
                (px0, py1, 1, -1),
                (px1, py1, -1, -1),
            ):
                d.line([(bx, by + dy * cl), (bx, by), (bx + dx * cl, by)], fill=cor_canto, width=2)

        self._reg_avatar = (cx - 34, cy - 34, 68, 68)
        return img

    # ------------------------------------------------------------------ #
    def _montar_dinamicos(self):
        c = self.canvas
        self._itens_img: dict[str, int] = {}
        for chave, (rx, ry, _rw, _rh) in (
            ("estado", REG_ESTADO),
            ("info", REG_INFO),
            ("botao", REG_BOTAO),
        ):
            item = c.create_image(rx, ry, anchor="nw")
            self._itens_img[chave] = item
        c.tag_bind("btn_close", "<Button-1>", lambda _e: self.on_close())
        c.tag_bind("btn_close", "<Enter>", self._hover_entrar)
        c.tag_bind("btn_close", "<Leave>", self._hover_sair)

        self._n_barras = 36
        self._bar_w = 3
        self._bar_gap = 2
        largura_barras = self._n_barras * self._bar_w + (self._n_barras - 1) * self._bar_gap
        self._bar_x0 = REG_INFO[0] + max(0, (REG_INFO[2] - largura_barras) // 2)
        self._bar_yc = _BARRA_YC
        self._onda_escala = 1.4
        self._barras: list[int] = []
        for i in range(self._n_barras):
            bx = self._bar_x0 + i * (self._bar_w + self._bar_gap)
            self._barras.append(
                c.create_rectangle(
                    bx, self._bar_yc - 2, bx + self._bar_w, self._bar_yc + 2,
                    fill=self._cor_borda, width=0,
                )
            )

    def _hover_entrar(self, _e=None):
        self._hover_botao = True
        self._redesenhar_botao()

    def _hover_sair(self, _e=None):
        self._hover_botao = False
        self._redesenhar_botao()

    def _no_botao(self, x: int, y: int) -> bool:
        bx, by, bw, bh = REG_BOTAO
        return bx <= x < bx + bw and by <= y < by + bh

    def _redesenhar_botao(self):
        rw, rh = REG_BOTAO[2], REG_BOTAO[3]
        img = Image.new("RGB", (rw, rh), _rgb(self._cor_painel))
        d = ImageDraw.Draw(img)
        fill = self._cor_primaria_hover if self._hover_botao else self._cor_primaria
        _caixa(
            d, (1, 1, rw - 2, rh - 2),
            min(self._raio_btn, rh // 2),
            fill=_rgb(fill),
            outline=_rgb(self._cor_destaque if not self._claro else self._cor_borda),
            width=1,
        )
        if self._bevel:
            d.line([(3, 3), (rw - 4, 3)], fill=_rgb("#FFFFFF"), width=1)
            d.line([(3, 3), (3, rh - 4)], fill=_rgb("#FFFFFF"), width=1)
        texto = "X  ENCERRAR"
        fonte = self._pil["link"]
        lt = d.textlength(texto, font=fonte)
        tb = d.textbbox((0, 0), texto, font=fonte)
        th = tb[3] - tb[1]
        cor_txt = self._cor_sobre_primaria
        if _luminancia(fill) < 0.45 and _luminancia(cor_txt) < 0.5:
            cor_txt = "#FFFFFF"
        if _luminancia(fill) > 0.6 and _luminancia(cor_txt) > 0.7:
            cor_txt = "#111111"
        d.text(((rw - lt) / 2, (rh - th) / 2 - tb[1]), texto, font=fonte, fill=_rgb(cor_txt))
        self.canvas.itemconfigure(self._itens_img["botao"], tags=("btn_close",))
        self._definir_imagem("botao", img)

    def _definir_imagem(self, chave: str, img_rgb: Image.Image):
        photo = ImageTk.PhotoImage(img_rgb, master=self.janela)
        self._photos[chave] = photo
        self.canvas.itemconfigure(self._itens_img[chave], image=photo)

    # ------------------------------------------------------------------ #
    # Compatibilidade: emoções continuam disponíveis, sem avatar na UI
    # ------------------------------------------------------------------ #
    def iniciar_fala(self, total_frases: int = 1):
        with self._fala_lock:
            self._fala_ativa = True
            self._fala_emocao = "talking"
            self._fala_energia = 0.35
            self._fala_progresso = 0.0
            self._fala_indice = 0
            self._fala_total = max(1, int(total_frases))

    def atualizar_fala(
        self,
        emocao: str | None = None,
        energia: float | None = None,
        progresso: float | None = None,
        indice: int | None = None,
        total: int | None = None,
    ):
        with self._fala_lock:
            if emocao:
                self._fala_emocao = str(emocao)
            if energia is not None:
                self._fala_energia = max(0.0, min(1.0, float(energia)))
            if progresso is not None:
                self._fala_progresso = max(0.0, min(1.0, float(progresso)))
            if indice is not None:
                self._fala_indice = int(indice)
            if total is not None:
                self._fala_total = max(1, int(total))

    def encerrar_fala(self):
        with self._fala_lock:
            self._fala_ativa = False
            self._fala_progresso = 0.0

    def sprite_fala_atual(self) -> str | None:
        with self._fala_lock:
            if not self._fala_ativa:
                return None
            emocao = self._fala_emocao
            energia = self._fala_energia
            progresso = self._fala_progresso
        try:
            from voz_sprites_alfred import sprite_para_fala
            return sprite_para_fala(emocao, energia, progresso)
        except Exception:
            return emocao if emocao else "talking"

    # ------------------------------------------------------------------ #
    def _redesenhar_estado(self):
        _rx, _ry, rw, rh = REG_ESTADO
        img = Image.new("RGB", (rw, rh), _rgb(self._cor_painel))
        d = ImageDraw.Draw(img)
        fp = self._pil
        cor = self._cores_estado.get(self._estado, self._cor_muted)

        texto_estado, fonte_estado = _ajustar_texto_pil(
            d,
            self._texto_estado,
            rw - 4,
            [fp["grande"], fp["grande_menor"], fp["grande_mini"], fp["grande_micro"]],
        )
        tamanho_fonte = int(getattr(fonte_estado, "size", 24))
        y_estado = max(0, (26 - tamanho_fonte) // 2)
        d.text((2, y_estado), texto_estado, font=fonte_estado, fill=_rgba(cor))
        detalhe_txt, fonte_detalhe = _ajustar_texto_pil(
            d,
            self._detalhe_estado,
            rw - 4,
            [fp["detalhe"], fp["link"]],
        )
        d.text((2, 36), detalhe_txt, font=fonte_detalhe, fill=_rgba(self._cor_muted))
        self._definir_imagem("estado", img)

    def _redesenhar_info(self):
        _rx, _ry, rw, rh = REG_INFO
        img = Image.new("RGB", (rw, rh), _rgb(self._cor_painel))
        d = ImageDraw.Draw(img)
        fp = self._pil
        decorrido = max(0, int(time.monotonic() - self._inicio))
        mm, ss = divmod(decorrido, 60)
        d.text((0, 4), f"[ {mm:02d}:{ss:02d} ]", font=fp["timer"], fill=_rgba(self._cor_secundaria))
        chips = [
            ("MIC", bool(self._status.get("microfone"))),
            ("VAD", bool(self._status.get("vad"))),
            ("STT", bool(self._status.get("stt"))),
            ("TTS", bool(self._status.get("tts"))),
        ]
        x = rw - 2
        for rotulo, pronto in reversed(chips):
            texto = f"[{rotulo}::{'ON' if pronto else 'OFF'}]"
            lt = d.textlength(texto, font=fp["link"])
            x -= lt
            d.text(
                (x, 6), texto, font=fp["link"],
                fill=_rgba(self._cor_secundaria if pronto else self._cor_primaria),
            )
            x -= 2
        self._definir_imagem("info", img)

    # ------------------------------------------------------------------ #
    def _animar(self):
        if self._fechado:
            return
        try:
            if not self.janela.winfo_exists():
                return
            t = self._t
            self._t += 1
            estado = self._estado
            c = self.canvas
            n = self._n_barras
            for i, item in enumerate(self._barras):
                u = i / max(1, n - 1)
                env = 0.35 + 0.65 * ((1.0 - abs(2 * u - 1.0)) ** 0.7)
                if estado == "IDLE":
                    h = 2 + (1.35 + 1.35 * math.sin(t * 0.07 + i * 0.45)) * env
                elif estado == "LISTENING":
                    osc = abs(math.sin(t * 0.24 + i * 0.58)) * 0.7 + abs(math.sin(t * 0.11 - i * 0.31)) * 0.3
                    h = 4 + 27 * osc * env
                elif estado == "PROCESSING":
                    varre = (0.5 + 0.5 * math.sin(i * 0.55 - t * 0.55)) ** 3
                    h = 4.5 + 23.4 * varre * env
                elif estado == "THINKING":
                    resp = (0.5 + 0.5 * math.sin(t * 0.09 + i * 0.22)) ** 2
                    alt = (0.5 + 0.5 * math.sin(t * 0.31 - i * 0.8)) ** 2
                    h = 3.6 + (16.2 * resp + 7.2 * alt) * env
                else:
                    osc = abs(math.sin(t * 0.5 + i * 0.9)) * 0.75 + abs(math.sin(t * 0.23 - i * 0.4)) * 0.25
                    h = 5.4 + 30.6 * osc * env
                h = max(1.0, float(h) * self._onda_escala)
                bx = self._bar_x0 + i * (self._bar_w + self._bar_gap)
                c.coords(item, bx, self._bar_yc - h, bx + self._bar_w, self._bar_yc + h)

            decorrido = max(0, int(time.monotonic() - self._inicio))
            if decorrido != self._segundo_timer:
                self._segundo_timer = decorrido
                self._redesenhar_info()

            self.janela.after(70, self._animar)
        except Exception:
            pass

    # ------------------------------------------------------------------ #
    def set_state(self, estado: str, texto: str | None = None, detalhe: str | None = None):
        estado = str(estado or "IDLE").upper()
        if estado not in ESTADOS:
            estado = "IDLE"

        def _ui():
            try:
                if self._fechado:
                    return
                self._estado = estado
                self._texto_estado = texto if texto is not None else TEXTO_ESTADO[estado]
                self._detalhe_estado = detalhe if detalhe is not None else DETALHE_ESTADO[estado]
                cor = self._cores_estado.get(estado, self._cor_muted)
                for item in self._barras:
                    self.canvas.itemconfigure(item, fill=cor if estado != "IDLE" else self._cor_borda)
                if estado == "SPEAKING":
                    with self._fala_lock:
                        if not self._fala_ativa:
                            self._fala_ativa = True
                            self._fala_emocao = "talking"
                            self._fala_energia = 0.35
                else:
                    self.encerrar_fala()
                self._redesenhar_estado()
            except Exception:
                pass

        try:
            self.master.after(0, _ui)
        except Exception:
            pass

    def append(self, origem: str, texto: str):
        self._transcricoes.append((str(origem), str(texto)))

    # ------------------------------------------------------------------ #
    def _drag_inicio(self, evento):
        if self._no_botao(evento.x, evento.y):
            return
        try:
            self.janela.focus_force()
        except Exception:
            pass
        self._drag_off = (
            evento.x_root - self.janela.winfo_x(),
            evento.y_root - self.janela.winfo_y(),
        )

    def _drag_mover(self, evento):
        if self._drag_off is None:
            return
        try:
            nx = evento.x_root - self._drag_off[0]
            ny = evento.y_root - self._drag_off[1]
            self.janela.geometry(f"+{nx}+{ny}")
        except Exception:
            pass

    def _drag_fim(self, _evento):
        self._drag_off = None

    def destroy(self):
        self._fechado = True
        self.encerrar_fala()
        try:
            self.janela.destroy()
        except Exception:
            pass
