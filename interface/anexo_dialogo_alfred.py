"""Diálogo de anexos do Terminal Neural: qualquer arquivo ou pasta."""
from __future__ import annotations

import os
from pathlib import Path
from tkinter import filedialog
from typing import Callable

import customtkinter as ctk

from tema_netrunner import (
    CP_AQUA,
    CP_AQUA_HOVER,
    CP_BG_DARK,
    CP_BORDER,
    CP_CARD,
    CP_CARD_HOVER,
    CP_CRIMSON,
    CP_MUTED,
    CP_PANEL,
    CP_TEXT,
    CP_YELLOW,
    CP_YELLOW_HOVER,
    fonte_display,
    fonte_mono,
    CP_TEXTO_DESTAQUE, TEMA_RAIO_CARD,
)


class DialogoAnexos(ctk.CTkToplevel):
    """Permite escolher vários arquivos de qualquer tipo ou uma pasta inteira."""

    def __init__(
        self,
        pai,
        *,
        caminhos_iniciais: list[str] | None = None,
        ao_confirmar: Callable[[list[str]], None] | None = None,
    ):
        super().__init__(pai)
        self.title("ANEXAR AO ALFRED")
        self.geometry("620x430")
        self.minsize(520, 380)
        self.configure(fg_color=CP_BG_DARK)
        self.transient(pai)
        self.selecionados: list[str] = []
        self._ao_confirmar = ao_confirmar
        for caminho in caminhos_iniciais or []:
            self._adicionar(caminho, atualizar=False)

        cabecalho = ctk.CTkFrame(self, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_CRIMSON)
        cabecalho.pack(fill="x", padx=12, pady=(12, 8))
        ctk.CTkLabel(
            cabecalho,
            text="// ANEXOS :: ARQUIVOS, PASTAS, IMAGENS, VÍDEOS E DOCUMENTOS",
            font=fonte_display(11),
            text_color=CP_YELLOW,
        ).pack(side="left", padx=10, pady=8)

        ctk.CTkLabel(
            self,
            text=(
                "Escolha um ou mais arquivos de qualquer tipo, ou uma pasta inteira. "
                "Arquivos sensíveis (.env, chaves, credenciais) são bloqueados pela política de segurança."
            ),
            font=fonte_mono(10),
            text_color=CP_MUTED,
            justify="left",
            anchor="w",
            wraplength=580,
        ).pack(fill="x", padx=16, pady=(0, 6))

        self.caixa_lista = ctk.CTkTextbox(
            self,
            wrap="word",
            font=fonte_mono(11),
            fg_color=CP_CARD,
            text_color=CP_TEXT,
            border_width=1,
            border_color=CP_BORDER,
            corner_radius=TEMA_RAIO_CARD,
        )
        self.caixa_lista.pack(fill="both", expand=True, padx=12, pady=(0, 8))

        botoes = ctk.CTkFrame(self, fg_color="transparent")
        botoes.pack(fill="x", padx=12, pady=(0, 12))
        ctk.CTkButton(
            botoes, text="ADICIONAR ARQUIVOS", height=34, corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_PANEL, hover_color=CP_CARD_HOVER, border_width=1,
            border_color=CP_AQUA, text_color=CP_AQUA, font=fonte_display(10),
            command=self._escolher_arquivos,
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            botoes, text="ADICIONAR PASTA", height=34, corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_PANEL, hover_color=CP_CARD_HOVER, border_width=1,
            border_color=CP_AQUA, text_color=CP_AQUA, font=fonte_display(10),
            command=self._escolher_pasta,
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            botoes, text="LIMPAR", height=34, width=84, corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_PANEL, hover_color=CP_CARD_HOVER, border_width=1,
            border_color=CP_MUTED, text_color=CP_MUTED, font=fonte_display(10),
            command=self._limpar,
        ).pack(side="left")
        ctk.CTkButton(
            botoes, text="CANCELAR", height=34, width=96, corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_PANEL, hover_color=CP_CARD_HOVER, border_width=1,
            border_color=CP_MUTED, text_color=CP_MUTED, font=fonte_display(10),
            command=self.destroy,
        ).pack(side="right", padx=(6, 0))
        ctk.CTkButton(
            botoes, text="ANEXAR >>", height=34, width=110, corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_YELLOW, hover_color=CP_YELLOW_HOVER, text_color=CP_TEXTO_DESTAQUE,
            font=fonte_display(10), command=self._confirmar,
        ).pack(side="right")

        self._render()
        try:
            self.after(80, self.focus_force)
        except Exception:
            pass

    def _adicionar(self, caminho: str, *, atualizar: bool = True) -> None:
        texto = str(caminho or "").strip()
        if not texto:
            return
        try:
            resolvido = str(Path(texto).expanduser().resolve())
        except Exception:
            resolvido = texto
        if resolvido in self.selecionados:
            return
        self.selecionados.append(resolvido)
        if atualizar:
            self._render()

    def _render(self) -> None:
        if not hasattr(self, "caixa_lista"):
            return
        self.caixa_lista.configure(state="normal")
        self.caixa_lista.delete("1.0", "end")
        if not self.selecionados:
            self.caixa_lista.insert("end", "Nenhum anexo selecionado ainda.\n")
        else:
            for i, caminho in enumerate(self.selecionados, start=1):
                p = Path(caminho)
                tipo = "PASTA" if p.is_dir() else "ARQUIVO"
                self.caixa_lista.insert("end", f"{i:02d}. [{tipo}] {caminho}\n")
        self.caixa_lista.configure(state="disabled")

    def _escolher_arquivos(self) -> None:
        caminhos = filedialog.askopenfilenames(parent=self, title="Selecione arquivos para anexar")
        for caminho in caminhos or []:
            self._adicionar(caminho, atualizar=False)
        self._render()

    def _escolher_pasta(self) -> None:
        pasta = filedialog.askdirectory(parent=self, title="Selecione uma pasta para anexar")
        if pasta:
            self._adicionar(pasta)
            self._render()

    def _limpar(self) -> None:
        self.selecionados.clear()
        self._render()

    def _confirmar(self) -> None:
        if not self.selecionados:
            self._render()
            return
        callback = self._ao_confirmar
        caminhos = list(self.selecionados)
        self.destroy()
        if callable(callback):
            callback(caminhos)
