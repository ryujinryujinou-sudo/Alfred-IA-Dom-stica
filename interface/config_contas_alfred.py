"""Seção de contas locais neste dispositivo nas Configurações."""
from __future__ import annotations

import customtkinter as ctk

from avatar_alfred import avatar_img_de_data_url, inicial as _inicial
from config_comum_alfred import SecaoConfigBase
from sessao_desktop_alfred import listar_contas_salvas
from tema_netrunner import (
    CP_AQUA,
    CP_AQUA_HOVER,
    CP_BG_DARK,
    CP_BLACK,
    CP_BORDER,
    CP_CARD_HOVER,
    CP_CRIMSON,
    CP_CRIMSON_HOVER,
    CP_MUTED,
    CP_PANEL,
    CP_TEXT,
    CP_YELLOW,
    fonte_display,
    fonte_mono,
    CP_TEXTO_AQUA, TEMA_RAIO_CARD,
)


class SecaoContasConfig(SecaoConfigBase):
    def __init__(self, master, app):
        super().__init__(master, app, cor_borda=CP_AQUA, cor_titulo=CP_AQUA)
        self._montar()

    def _montar(self) -> None:
        card_contas = self._cartao(self, "// CONTAS NESTE DISPOSITIVO", cor_borda=CP_AQUA, cor_titulo=CP_AQUA)
        card_contas.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self._label_wrap(
            card_contas,
            "Troque entre contas já logadas sem senha. Ao sair, a conta fica salva e pede senha novamente.",
            font=fonte_mono(8),
        ).grid(row=1, column=0, padx=12, pady=(0, 6), sticky="w")
        self.frame_contas = ctk.CTkFrame(card_contas, fg_color="transparent")
        self.frame_contas.grid(row=2, column=0, padx=8, pady=(0, 4), sticky="ew")
        self.frame_contas.grid_columnconfigure(0, weight=1)
        botoes = ctk.CTkFrame(card_contas, fg_color="transparent")
        botoes.grid(row=3, column=0, padx=12, pady=(4, 10), sticky="ew")
        botoes.grid_columnconfigure((0, 1), weight=1)
        ctk.CTkButton(
            botoes,
            text="ADICIONAR CONTA",
            height=34,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_AQUA,
            hover_color=CP_AQUA_HOVER,
            text_color=CP_TEXTO_AQUA,
            font=fonte_display(11),
            command=self.app._abrir_login_adicionar,
        ).grid(row=0, column=0, padx=(0, 4), sticky="ew")
        ctk.CTkButton(
            botoes,
            text="SAIR DA CONTA",
            height=34,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_PANEL,
            hover_color=CP_CRIMSON_HOVER,
            border_width=1,
            border_color=CP_CRIMSON,
            text_color=CP_CRIMSON,
            font=fonte_display(11),
            command=self.app._sair_conta_atual,
        ).grid(row=0, column=1, padx=(4, 0), sticky="ew")

    def atualizar(self) -> None:
        self._render_contas()

    def _render_contas(self) -> None:
        for filho in list(self.frame_contas.winfo_children()):
            try:
                filho.destroy()
            except Exception:
                pass
        contas = listar_contas_salvas()
        if not contas:
            ctk.CTkLabel(
                self.frame_contas,
                text="Nenhuma conta salva.",
                font=fonte_mono(9),
                text_color=CP_MUTED,
                anchor="w",
            ).grid(row=0, column=0, padx=4, pady=4, sticky="w")
            return
        for idx, conta in enumerate(contas):
            ativa = bool(conta.get("ativa"))
            card = ctk.CTkFrame(
                self.frame_contas,
                fg_color=CP_PANEL,
                corner_radius=TEMA_RAIO_CARD,
                border_width=1,
                border_color=CP_AQUA if ativa else CP_BORDER,
            )
            card.grid(row=idx, column=0, padx=2, pady=3, sticky="ew")
            card.grid_columnconfigure(1, weight=1)
            img = avatar_img_de_data_url(str(conta.get("avatar") or ""), 34)
            if img is not None:
                lbl = ctk.CTkLabel(card, image=img, text="", width=34, height=34)
                lbl._img_conta = img
            else:
                lbl = ctk.CTkLabel(
                    card,
                    text=_inicial(str(conta.get("display_name") or "")),
                    width=34,
                    height=34,
                    fg_color=CP_BG_DARK,
                    text_color=CP_YELLOW,
                    font=fonte_display(16),
                    corner_radius=TEMA_RAIO_CARD,
                )
            lbl.grid(row=0, column=0, rowspan=2, padx=(8, 6), pady=5)
            nome = str(conta.get("display_name") or "Perfil")
            login = "ADMIN protegido" if conta.get("is_admin") else f"@{conta.get('username') or 'usuario'}"
            ctk.CTkLabel(
                card,
                text=nome[:28],
                font=fonte_display(11),
                text_color=CP_TEXT,
                anchor="w",
            ).grid(row=0, column=1, pady=(5, 0), sticky="sw")
            ctk.CTkLabel(
                card,
                text=login + ("  //  ATIVA" if ativa else ("  //  sessão ativa" if conta.get("tem_sessao") else "  //  pede senha")),
                font=fonte_mono(8),
                text_color=CP_AQUA if conta.get("tem_sessao") else CP_MUTED,
                anchor="w",
            ).grid(row=1, column=1, pady=(0, 5), sticky="nw")
            if ativa:
                ctk.CTkButton(
                    card,
                    text="ATIVA",
                    width=76,
                    height=28,
                    corner_radius=TEMA_RAIO_CARD,
                    state="disabled",
                    fg_color=CP_PANEL,
                    border_width=1,
                    border_color=CP_BORDER,
                    text_color=CP_AQUA,
                    font=fonte_display(9),
                ).grid(row=0, column=2, rowspan=2, padx=(4, 8), pady=5)
            elif conta.get("tem_sessao"):
                ctk.CTkButton(
                    card,
                    text="TROCAR",
                    width=76,
                    height=28,
                    corner_radius=TEMA_RAIO_CARD,
                    fg_color=CP_AQUA,
                    hover_color=CP_AQUA_HOVER,
                    text_color=CP_TEXTO_AQUA,
                    font=fonte_display(9),
                    command=lambda uid=conta["user_id"]: self.app._trocar_conta_rapida(uid),
                ).grid(row=0, column=2, rowspan=2, padx=(4, 8), pady=5)
            else:
                ctk.CTkButton(
                    card,
                    text="ENTRAR",
                    width=76,
                    height=28,
                    corner_radius=TEMA_RAIO_CARD,
                    fg_color=CP_PANEL,
                    hover_color=CP_CARD_HOVER,
                    border_width=1,
                    border_color=CP_AQUA,
                    text_color=CP_AQUA,
                    font=fonte_display(9),
                    command=lambda u=str(conta.get("username") or "") if not conta.get("is_admin") else "": self.app._abrir_login_conta_salva(u),
                ).grid(row=0, column=2, rowspan=2, padx=(4, 8), pady=5)
