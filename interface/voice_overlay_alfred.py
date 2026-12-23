"""Overlay transparente do Voice Link — estética Cyberpunk character card + NETWATCH.

Janela sem moldura (overrideredirect) com recorte real de transparência via
XShape (X11) e fallback para alfa caso a extensão não esteja disponível.
O cartão (avatar em moldura carmesim com entalhes, selo, nome aqua) e o bloco
de status/waveform são compostos em PIL na resolução final de 360x248; a
região opaca define a máscara do shape.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import math
import os
import threading
import time
import tkinter as tk
from collections import deque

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
)

LARGURA = 360
ALTURA = 248
MARGEM_DIREITA = 22
MARGEM_TOPO = 20

_PAINEL = (145, 6, 354, 242)
REG_ESTADO = (152, 14, 194, 54)
REG_INFO = (152, 76, 194, 20)
REG_BOTAO = (264, 216, 84, 20)
_BARRA_YC = 168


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
            # ShapeBounding=0, ShapeSet=0, Unsorted=0
            xext.XShapeCombineRectangles(dpy, cur, 0, 0, 0, arr, len(rects), 0, 0)
            x11.XSync(dpy, 0)
            return True
        finally:
            x11.XCloseDisplay(dpy)
    except Exception:
        return False


# --------------------------------------------------------------------------- #
# Helpers de desenho
# --------------------------------------------------------------------------- #


def _rgba(hex_cor: str, alfa: int = 255) -> tuple[int, int, int, int]:
    hex_cor = hex_cor.lstrip("#")
    return (int(hex_cor[0:2], 16), int(hex_cor[2:4], 16), int(hex_cor[4:6], 16), alfa)


def _rgb(hex_cor: str) -> tuple[int, int, int]:
    return _rgba(hex_cor)[:3]


def _fonte_pil(nome_arquivo: str, tamanho: int):
    try:
        return ImageFont.truetype(str(PASTA_FONTES / nome_arquivo), tamanho)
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


class VoiceOverlay:
    def __init__(self, master, status: dict, avatar_img: Image.Image, on_close):
        self.master = master
        self.on_close = on_close
        self._status = dict(status or {})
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
        self._sprites: dict[str, Image.Image] = {}
        self._sprite_visivel: str | None = None
        self._fala_lock = threading.Lock()
        self._fala_ativa = False
        self._fala_emocao = "talking"
        self._fala_energia = 0.35
        self._fala_progresso = 0.0
        self._fala_indice = 0
        self._fala_total = 1

        self._pil = {
            "cod": _fonte_pil("DepartureMono-Regular.otf", 6),
            "cod_p": _fonte_pil("DepartureMono-Regular.otf", 5),
            "top": _fonte_pil("FasterOne-Regular.ttf", 7),
            "nome": _fonte_pil("FasterOne-Regular.ttf", 22),
            "badge": _fonte_pil("FasterOne-Regular.ttf", 9),
            "strip": _fonte_pil("FasterOne-Regular.ttf", 6),
            "mini": _fonte_pil("DepartureMono-Regular.otf", 6),
            "grande": _fonte_pil("FasterOne-Regular.ttf", 26),
            "grande_menor": _fonte_pil("FasterOne-Regular.ttf", 20),
            "grande_mini": _fonte_pil("FasterOne-Regular.ttf", 16),
            "grande_micro": _fonte_pil("FasterOne-Regular.ttf", 13),
            "detalhe": _fonte_pil("DepartureMono-Regular.otf", 9),
            "timer": _fonte_pil("DepartureMono-Regular.otf", 8),
            "link": _fonte_pil("DepartureMono-Regular.otf", 6),
        }

        self.janela = tk.Toplevel(master)
        self.janela.withdraw()
        self.janela.overrideredirect(True)
        self.janela.title("ALFRED // NETRUNNER VOICE LINK")
        self.janela.configure(bg=CP_BLACK)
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
            bg=CP_BLACK,
            highlightthickness=0,
            bd=0,
        )
        self.canvas.pack(fill="both", expand=True)

        # --- camada estática PIL (cartão + painel de status) ---------------- #
        self._estatico = self._renderizar_estatico(avatar_img)
        try:
            from voz_sprites_alfred import carregar_sprites
            self._sprites = carregar_sprites(self._reg_avatar[2])
        except Exception:
            self._sprites = {}
        base_rgb = Image.alpha_composite(
            Image.new("RGBA", self._estatico.size, _rgba(CP_BLACK)), self._estatico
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

    def _renderizar_estatico(self, avatar_img: Image.Image) -> Image.Image:
        W, H = LARGURA, ALTURA
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        fp = self._pil

        # ---------------- bloco de códigos + CONNECTION SECURED ---------- #
        d.text((5, 9), "4848181", font=fp["cod"], fill=_rgba(CP_CRIMSON))
        d.text((39, 6), "CONNECTION SECURED", font=fp["top"], fill=_rgba(CP_CRIMSON))
        d.text((5, 17), "4150135", font=fp["cod_p"], fill=_rgba(CP_MUTED))
        d.text((5, 23), "0021334", font=fp["cod_p"], fill=_rgba(CP_MUTED))
        d.text((5, 29), "3381213", font=fp["cod_p"], fill=_rgba(CP_MUTED))

        # ---------------- selo circular ------------------------------------ #
        cx, cy, r = 17, 56, 10
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=_rgba(CP_CRIMSON), width=2)
        d.ellipse((cx - r + 3, cy - r + 3, cx + r - 3, cy + r - 3), outline=_rgba(CP_MAROON), width=1)
        d.text((cx, cy), "A", font=fp["badge"], fill=_rgba(CP_CRIMSON), anchor="mm")

        # ---------------- nome grande aqua --------------------------------- #
        d.text((35, 38), "ALFRED", font=fp["nome"], fill=_rgba(CP_AQUA))
        d.text((33, 63), "NP-001 // BUTLER-CLASS IA", font=fp["mini"], fill=_rgba(CP_MUTED))

        # ---------------- retrato em moldura carmesim com entalhes --------- #
        ox0, oy0, ox1, oy1 = 5, 79, 138, 212
        recuo = 11
        enc = 4
        externo = [
            (ox0 + recuo, oy0),
            (ox1, oy0),
            (ox1, oy1 - recuo),
            (ox1 - recuo, oy1 - recuo),
            (ox1 - recuo, oy1),
            (ox0, oy1),
            (ox0, oy0 + recuo),
            (ox0 + recuo, oy0 + recuo),
        ]
        ix0, iy0, ix1, iy1 = ox0 + enc, oy0 + enc, ox1 - enc, oy1 - enc
        interno = [
            (ix0 + recuo, iy0),
            (ix1, iy0),
            (ix1, iy1 - recuo),
            (ix1 - recuo, iy1 - recuo),
            (ix1 - recuo, iy1),
            (ix0, iy1),
            (ix0, iy0 + recuo),
            (ix0 + recuo, iy0 + recuo),
        ]
        mask_ext = Image.new("L", (W, H), 0)
        ImageDraw.Draw(mask_ext).polygon(externo, fill=255)
        mask_int = Image.new("L", (W, H), 0)
        ImageDraw.Draw(mask_int).polygon(interno, fill=255)

        camada = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        camada.paste(Image.new("RGBA", (W, H), _rgba(CP_CRIMSON)), (0, 0), mask_ext)

        conteudo = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dc = ImageDraw.Draw(conteudo)
        dc.rectangle((ix0, iy0, ix1, iy1), fill=(10, 1, 5, 255))
        passo = 7
        for off in range(-(iy1 - iy0), ix1 - ix0 + (iy1 - iy0), passo):
            p1 = (ix0 + off, iy0)
            p2 = (ix0 + off + (iy1 - iy0), iy1)
            dc.line((p1, p2), fill=(46, 4, 18, 255), width=2)
        dc.rectangle((ix0 + 3, iy0 + 3, ix1 - 3, iy1 - 3), outline=_rgba(CP_MAROON), width=1)

        alvo = ix1 - ix0
        av = avatar_img.convert("RGBA")
        if av.size != (alvo, alvo):
            av = av.resize((alvo, alvo), Image.LANCZOS)
        conteudo.paste(av, (ix0, iy0), av)

        scan = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ds = ImageDraw.Draw(scan)
        for yy in range(iy0, iy1, 2):
            ds.line([(ix0, yy), (ix1, yy)], fill=(0, 0, 0, 48))
        conteudo = Image.alpha_composite(conteudo, scan)

        camada.paste(conteudo, (0, 0), mask_int)

        mask_lin = Image.new("L", (W, H), 0)
        ImageDraw.Draw(mask_lin).line(interno + [interno[0]], fill=255, width=1)
        camada.paste(Image.new("RGBA", (W, H), _rgba(CP_MAROON)), (0, 0), mask_lin)

        img = Image.alpha_composite(img, camada)
        d = ImageDraw.Draw(img)

        # ---------------- faixa inferior aqua ------------------------------ #
        sy0 = 220
        d.rectangle((5, sy0, 110, sy0 + 13), fill=(5, 20, 17, 255), outline=_rgba(CP_AQUA), width=1)
        d.line([(9, sy0 + 3), (13, sy0 + 6), (9, sy0 + 10)], fill=_rgba(CP_AQUA), width=1)
        d.line([(15, sy0 + 3), (19, sy0 + 6), (15, sy0 + 10)], fill=_rgba(CP_AQUA), width=1)
        d.text((23, sy0 + 3), "CONNECTION SECURED", font=fp["strip"], fill=_rgba(CP_AQUA))
        d.text((5, sy0 + 17), "LINK ESTAVEL // BAIXA LATENCIA", font=fp["mini"], fill=_rgba(CP_MUTED))

        # ---------------- painel direito (status + waveform) --------------- #
        px0, py0, px1, py1 = _PAINEL
        d.rectangle((px0, py0, px1, py1), fill=_rgba(CP_SURFACE))
        d.rectangle((px0, py0, px1, py1), outline=_rgba(CP_CRIMSON), width=2)
        cl = 10
        cor_canto = _rgba(CP_YELLOW)
        for (bx, by, dx, dy) in (
            (px0, py0, 1, 1),
            (px1, py0, -1, 1),
            (px0, py1, 1, -1),
            (px1, py1, -1, -1),
        ):
            d.line([(bx, by + dy * cl), (bx, by), (bx + dx * cl, by)], fill=cor_canto, width=2)

        self._reg_avatar = (ix0, iy0, alvo, alvo)
        return img

    # ------------------------------------------------------------------ #
    def _montar_dinamicos(self):
        c = self.canvas
        # retrato dinâmico: fica oculto em repouso (usa o avatar estático da base)
        ax, ay, _aw, _ah = self._reg_avatar
        self._item_avatar = c.create_image(ax, ay, anchor="nw", state="hidden")
        # imagens dinâmicas (estado + linha de timer/subsistemas)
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

        # barras do waveform preenchendo o rodapé do painel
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
                c.create_rectangle(bx, self._bar_yc - 2, bx + self._bar_w, self._bar_yc + 2, fill=CP_MAROON, width=0)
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
        img = Image.new("RGB", (rw, rh), _rgb(CP_SURFACE))
        d = ImageDraw.Draw(img)
        fill = CP_CRIMSON_HOVER if self._hover_botao else CP_CRIMSON
        d.rectangle((1, 1, rw - 2, rh - 2), fill=_rgb(fill), outline=_rgb(CP_YELLOW), width=1)
        texto = "X  ENCERRAR"
        fonte = self._pil["link"]
        lt = d.textlength(texto, font=fonte)
        tb = d.textbbox((0, 0), texto, font=fonte)
        th = tb[3] - tb[1]
        d.text(((rw - lt) / 2, (rh - th) / 2 - tb[1]), texto, font=fonte, fill=_rgb(CP_YELLOW))
        self.canvas.itemconfigure(self._itens_img["botao"], tags=("btn_close",))
        self._definir_imagem("botao", img)

    def _definir_imagem(self, chave: str, img_rgb: Image.Image):
        photo = ImageTk.PhotoImage(img_rgb, master=self.janela)
        self._photos[chave] = photo
        self.canvas.itemconfigure(self._itens_img[chave], image=photo)

    # ------------------------------------------------------------------ #
    # Sprites contextuais do avatar durante a fala
    # ------------------------------------------------------------------ #
    def _mostrar_sprite(self, nome: str):
        if not self._sprites or not hasattr(self, "_item_avatar"):
            return
        if nome not in self._sprites:
            nome = next(iter(self._sprites))
        if self._sprite_visivel == nome:
            return
        chave = f"sprite_{nome}"
        foto = self._photos.get(chave)
        if foto is None:
            foto = ImageTk.PhotoImage(self._sprites[nome], master=self.janela)
            self._photos[chave] = foto
        self.canvas.itemconfigure(self._item_avatar, image=foto, state="normal")
        self._sprite_visivel = nome

    def _ocultar_sprite(self):
        if not hasattr(self, "_item_avatar") or self._sprite_visivel is None:
            return
        self.canvas.itemconfigure(self._item_avatar, state="hidden")
        self._sprite_visivel = None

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
            return emocao if emocao in self._sprites else "talking"

    def _atualizar_sprite_fala(self):
        nome = self.sprite_fala_atual()
        if nome is None:
            self._ocultar_sprite()
        else:
            self._mostrar_sprite(nome)

    # ------------------------------------------------------------------ #
    def _redesenhar_estado(self):
        _rx, _ry, rw, rh = REG_ESTADO
        img = Image.new("RGB", (rw, rh), _rgb(CP_SURFACE))
        d = ImageDraw.Draw(img)
        fp = self._pil
        cor = COR_ESTADO.get(self._estado, CP_MUTED)

        texto_estado, fonte_estado = _ajustar_texto_pil(
            d,
            self._texto_estado,
            rw - 4,
            [fp["grande"], fp["grande_menor"], fp["grande_mini"], fp["grande_micro"]],
        )
        tamanho_fonte = int(getattr(fonte_estado, "size", 26))
        y_estado = max(0, (26 - tamanho_fonte) // 2)
        d.text((2, y_estado), texto_estado, font=fonte_estado, fill=_rgba(cor))
        detalhe_txt, fonte_detalhe = _ajustar_texto_pil(
            d,
            self._detalhe_estado,
            rw - 4,
            [fp["detalhe"], fp["link"]],
        )
        d.text((2, 35), detalhe_txt, font=fonte_detalhe, fill=_rgba(CP_MUTED))
        self._definir_imagem("estado", img)

    def _redesenhar_info(self):
        _rx, _ry, rw, rh = REG_INFO
        img = Image.new("RGB", (rw, rh), _rgb(CP_SURFACE))
        d = ImageDraw.Draw(img)
        fp = self._pil
        decorrido = max(0, int(time.monotonic() - self._inicio))
        mm, ss = divmod(decorrido, 60)
        d.text((0, 4), f"[ {mm:02d}:{ss:02d} ]", font=fp["timer"], fill=_rgba(CP_AQUA))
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
            d.text((x, 6), texto, font=fp["link"], fill=_rgba(CP_AQUA if pronto else CP_CRIMSON))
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

            try:
                self._atualizar_sprite_fala()
            except Exception:
                pass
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
                cor = COR_ESTADO.get(estado, CP_MUTED)
                for item in self._barras:
                    self.canvas.itemconfigure(item, fill=cor if estado != "IDLE" else CP_MAROON)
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
