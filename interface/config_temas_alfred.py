"""Seção de temas nas Configurações."""
from __future__ import annotations

import customtkinter as ctk

from config_comum_alfred import SecaoConfigBase
from tema_netrunner import (
    CP_AQUA,
    CP_AQUA_HOVER,
    CP_BLACK,
    CP_BORDER,
    CP_CARD_HOVER,
    CP_CRIMSON,
    CP_GREEN,
    CP_MUTED,
    CP_PANEL,
    CP_TEXT,
    CP_YELLOW,
    definir_tema,
    fonte_display,
    fonte_mono,
    listar_temas,
    tema_ativo_id,
)


class SecaoTemasConfig(SecaoConfigBase):
    def __init__(self, master, app):
        super().__init__(master, app, cor_borda=CP_YELLOW, cor_titulo=CP_YELLOW)
        self._montar()

    def _montar(self) -> None:
        card = self._cartao(self, "// TEMAS DA INTERFACE", cor_borda=CP_YELLOW, cor_titulo=CP_YELLOW)
        card.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self._label_wrap(
            card,
            "O NETRUNNER é o tema oficial e permanece como padrão. Novos temas podem ser registrados "
            "em tema_netrunner.registrar_tema. A paleta escolhida é aplicada ao reiniciar o ALFRED.",
            font=fonte_mono(8),
        ).grid(row=1, column=0, padx=12, pady=(0, 4), sticky="w")
        self.lbl_tema_status = self._label_wrap(card, "", font=fonte_mono(9), text_color=CP_AQUA)
        self.lbl_tema_status.grid(row=2, column=0, padx=12, pady=(0, 8), sticky="w")
        self.frame_temas = ctk.CTkFrame(card, fg_color="transparent")
        self.frame_temas.grid(row=3, column=0, padx=8, pady=(0, 6), sticky="ew")
        self.frame_temas.grid_columnconfigure(0, weight=1)

    def atualizar(self) -> None:
        self.lbl_tema_status.configure(text="")
        self._render_temas()

    def _render_temas(self) -> None:
        for filho in list(self.frame_temas.winfo_children()):
            try:
                filho.destroy()
            except Exception:
                pass
        ativo = tema_ativo_id()
        for idx, tema in enumerate(listar_temas()):
            esta_ativo = tema["id"] == ativo
            card = ctk.CTkFrame(
                self.frame_temas,
                fg_color=CP_PANEL,
                corner_radius=0,
                border_width=1,
                border_color=CP_AQUA if esta_ativo else CP_BORDER,
            )
            card.grid(row=idx, column=0, padx=2, pady=3, sticky="ew")
            card.grid_columnconfigure(1, weight=1)
            paleta = tema.get("paleta") or {}
            swatches = ctk.CTkFrame(card, fg_color="transparent")
            swatches.grid(row=0, column=0, rowspan=2, padx=(8, 8), pady=8, sticky="w")
            for i, chave in enumerate(("black", "crimson", "yellow", "aqua", "surface_alt")):
                cor = str(paleta.get(chave) or CP_BLACK)
                ctk.CTkFrame(
                    swatches,
                    width=18,
                    height=18,
                    fg_color=cor,
                    border_width=1,
                    border_color=CP_BORDER,
                    corner_radius=0,
                ).grid(row=0, column=i, padx=(0, 3))
            nome = tema["nome"] + ("  //  PADRÃO" if tema.get("padrao") else "")
            ctk.CTkLabel(
                card,
                text=nome,
                font=fonte_display(11),
                text_color=CP_TEXT,
                anchor="w",
            ).grid(row=0, column=1, pady=(6, 0), sticky="sw")
            self._label_wrap(card, str(tema.get("descricao") or ""), font=fonte_mono(8)).grid(
                row=1, column=1, pady=(0, 6), sticky="nw"
            )
            if esta_ativo:
                ctk.CTkButton(
                    card,
                    text="ATIVO",
                    width=86,
                    height=28,
                    corner_radius=0,
                    state="disabled",
                    fg_color=CP_PANEL,
                    border_width=1,
                    border_color=CP_BORDER,
                    text_color=CP_GREEN,
                    font=fonte_display(9),
                ).grid(row=0, column=2, rowspan=2, padx=(6, 8), pady=6)
            else:
                ctk.CTkButton(
                    card,
                    text="APLICAR",
                    width=86,
                    height=28,
                    corner_radius=0,
                    fg_color=CP_PANEL,
                    hover_color=CP_CARD_HOVER,
                    border_width=1,
                    border_color=CP_AQUA,
                    text_color=CP_AQUA,
                    font=fonte_display(9),
                    command=lambda tid=tema["id"]: self._aplicar(tid),
                ).grid(row=0, column=2, rowspan=2, padx=(6, 8), pady=6)

    def _aplicar(self, tema_id: str) -> None:
        try:
            tema = definir_tema(tema_id)
        except Exception as exc:
            self.lbl_tema_status.configure(text=f"Falha ao salvar tema: {exc}", text_color=CP_CRIMSON)
            return
        self._render_temas()
        self.lbl_tema_status.configure(
            text=f"Tema {tema['nome']} salvo. Reinicie o ALFRED para aplicar em toda a interface.",
            text_color=CP_AQUA,
        )
