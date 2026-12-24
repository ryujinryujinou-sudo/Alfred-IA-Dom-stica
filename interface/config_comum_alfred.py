"""Primitivas visuais compartilhadas pelas seções da tela de Configurações."""
from __future__ import annotations

import customtkinter as ctk

from tema_netrunner import (
    CP_AQUA,
    CP_AQUA_HOVER,
    CP_BG_DARK,
    CP_BORDER,
    CP_CARD,
    CP_CRIMSON,
    CP_MAROON,
    CP_MUTED,
    CP_TEXT,
    CP_YELLOW,
    CP_TEXTO_AQUA,
    TEMA_RAIO_CARD,
    TEMA_RAIO_BOTAO,
    TEMA_RAIO_INPUT,
    fonte_display,
    fonte_mono,
)


class SecaoConfigBase(ctk.CTkFrame):
    def __init__(self, master, app, *, cor_borda: str = CP_MAROON, cor_titulo: str = CP_YELLOW):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._cor_borda = cor_borda
        self._cor_titulo = cor_titulo
        self._wrap_labels: list[ctk.CTkLabel] = []
        self.grid_columnconfigure(0, weight=1)
        self.bind("<Configure>", self._reflow_wraps, add="+")

    def _reflow_wraps(self, event=None) -> None:
        largura = int(getattr(event, "width", 0) or 0)
        if largura <= 0:
            try:
                largura = int(self.winfo_width())
            except Exception:
                largura = 0
        if largura <= 0:
            return
        wrap = max(240, largura - 72)
        for lbl in getattr(self, "_wrap_labels", []):
            try:
                if int(lbl.cget("wraplength") or 0) != wrap:
                    lbl.configure(wraplength=wrap)
            except Exception:
                pass

    def _label_wrap(self, pai, texto: str, **kwargs) -> ctk.CTkLabel:
        kwargs.setdefault("font", fonte_mono(8))
        kwargs.setdefault("text_color", CP_MUTED)
        kwargs.setdefault("anchor", "w")
        kwargs.setdefault("justify", "left")
        lbl = ctk.CTkLabel(pai, text=texto, wraplength=520, **kwargs)
        self._wrap_labels.append(lbl)
        return lbl

    def _cartao(self, pai, titulo: str, *, cor_borda: str | None = None, cor_titulo: str | None = None):
        card = ctk.CTkFrame(
            pai,
            fg_color=CP_CARD,
            corner_radius=TEMA_RAIO_CARD,
            border_width=1,
            border_color=cor_borda or self._cor_borda,
        )
        card.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            card,
            text=titulo,
            font=fonte_display(12),
            text_color=cor_titulo or self._cor_titulo,
            anchor="w",
        ).grid(row=0, column=0, padx=12, pady=(10, 6), sticky="w")
        return card

    def _rotulo(self, pai, texto: str, linha: int, *, pady=(6, 2)) -> None:
        ctk.CTkLabel(
            pai,
            text=texto,
            font=fonte_mono(9),
            text_color=CP_MUTED,
            anchor="w",
        ).grid(row=linha, column=0, padx=12, pady=pady, sticky="w")

    def _entry(self, pai, linha: int, *, placeholder: str = "", show: str | None = None, estado: str = "normal"):
        entry = ctk.CTkEntry(
            pai,
            placeholder_text=placeholder,
            height=34,
            corner_radius=TEMA_RAIO_INPUT,
            fg_color=CP_BG_DARK,
            border_color=CP_BORDER,
            border_width=1,
            text_color=CP_TEXT,
            font=fonte_mono(11),
            show=show,
        )
        entry.grid(row=linha, column=0, padx=12, pady=(0, 4), sticky="ew")
        if estado != "normal":
            entry.configure(state=estado)
        return entry

    def _botao(self, pai, texto: str, comando, *, destaque: bool = False, perigo: bool = False, height: int = 34):
        if destaque:
            kwargs = {
                "fg_color": CP_AQUA,
                "hover_color": CP_AQUA_HOVER,
                "text_color": CP_TEXTO_AQUA,
            }
        elif perigo:
            kwargs = {
                "fg_color": CP_CARD,
                "hover_color": CP_CRIMSON,
                "border_width": 1,
                "border_color": CP_CRIMSON,
                "text_color": CP_CRIMSON,
            }
        else:
            kwargs = {
                "fg_color": CP_CARD,
                "hover_color": CP_BG_DARK,
                "border_width": 1,
                "border_color": CP_AQUA,
                "text_color": CP_AQUA,
            }
        return ctk.CTkButton(
            pai,
            text=texto,
            height=height,
            corner_radius=TEMA_RAIO_BOTAO,
            font=fonte_display(11),
            command=comando,
            **kwargs,
        )

    def atualizar(self) -> None:
        return None
