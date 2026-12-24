"""Tela de Configurações do ALFRED, dividida em seções desacopladas."""
from __future__ import annotations

import customtkinter as ctk

from config_contas_alfred import SecaoContasConfig
from config_perfil_alfred import SecaoPerfilConfig
from config_seguranca_alfred import SecaoSegurancaConfig
from config_sistema_alfred import SecaoSistemaConfig
from config_temas_alfred import SecaoTemasConfig
from tema_netrunner import (
    CP_AQUA,
    CP_AQUA_HOVER,
    CP_BG_DARK,
    CP_BLACK,
    CP_BORDER,
    CP_CARD,
    CP_CRIMSON,
    CP_MAROON,
    CP_PANEL,
    CP_YELLOW,
    CP_TEXTO_AQUA,
    TEMA_RAIO_CARD,
    TEMA_RAIO_BOTAO,
    fonte_display,
    fonte_mono,
)

_ABAS = (
    ("perfil", "PERFIL"),
    ("contas", "CONTAS"),
    ("temas", "TEMAS"),
    ("sistema", "SISTEMA"),
)


class TelaConfiguracoesUI(ctk.CTkFrame):
    """Aba de Configurações: perfil, segurança, contas, temas e sistema."""

    def __init__(self, master, app):
        super().__init__(master, fg_color=CP_PANEL, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER)
        self.app = app
        self._aba_ativa = "perfil"
        self._botoes_aba: dict[str, ctk.CTkButton] = {}

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        cab = ctk.CTkFrame(self, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_CRIMSON)
        cab.grid(row=0, column=0, padx=12, pady=(12, 6), sticky="ew")
        ctk.CTkLabel(
            cab,
            text="// CONFIGURAÇÕES :: OPERADOR DO NETRUNNER OS",
            font=fonte_display(13),
            text_color=CP_YELLOW,
        ).pack(side="left", padx=12, pady=8)
        self.lbl_operador_ativo = ctk.CTkLabel(
            cab,
            text="[ OPERADOR :: -- ]",
            font=fonte_mono(10),
            text_color=CP_AQUA,
        )
        self.lbl_operador_ativo.pack(side="right", padx=12)

        barra = ctk.CTkFrame(self, fg_color=CP_BG_DARK, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER)
        barra.grid(row=1, column=0, padx=12, pady=(0, 6), sticky="ew")
        for chave, rotulo in _ABAS:
            botao = ctk.CTkButton(
                barra,
                text=rotulo,
                width=110,
                height=32,
                corner_radius=TEMA_RAIO_BOTAO,
                fg_color=CP_PANEL,
                hover_color=CP_CARD,
                border_width=1,
                border_color=CP_BORDER,
                text_color=CP_AQUA,
                font=fonte_display(10),
                command=lambda k=chave: self.selecionar_aba(k),
            )
            botao.pack(side="left", padx=4, pady=4)
            self._botoes_aba[chave] = botao

        self.corpo = ctk.CTkScrollableFrame(
            self,
            fg_color=CP_PANEL,
            corner_radius=TEMA_RAIO_CARD,
            border_width=0,
            scrollbar_button_color=CP_MAROON,
            scrollbar_button_hover_color=CP_CRIMSON,
        )
        self.corpo.grid(row=2, column=0, padx=6, pady=(0, 6), sticky="nsew")
        self.corpo.grid_columnconfigure(0, weight=1)

        self.secao_perfil = SecaoPerfilConfig(self.corpo, app, ao_atualizar=self.atualizar)
        self.secao_seguranca = SecaoSegurancaConfig(self.corpo, app, ao_atualizar=self.atualizar)
        self.secao_contas = SecaoContasConfig(self.corpo, app)
        self.secao_temas = SecaoTemasConfig(self.corpo, app)
        self.secao_sistema = SecaoSistemaConfig(self.corpo, app)
        self._secoes = {
            "perfil": (self.secao_perfil, self.secao_seguranca),
            "contas": (self.secao_contas,),
            "temas": (self.secao_temas,),
            "sistema": (self.secao_sistema,),
        }
        for secoes in self._secoes.values():
            for secao in secoes:
                secao.grid(row=0, column=0, padx=6, pady=(4, 0), sticky="ew")
                secao.grid_remove()

        self.entry_nome = self.secao_perfil.entry_nome
        self.txt_bio = self.secao_perfil.txt_bio
        self.lbl_perfil_status = self.secao_perfil.lbl_perfil_status
        self.btn_salvar_perfil = self.secao_perfil.btn_salvar_perfil
        self.lbl_avatar = self.secao_perfil.lbl_avatar
        self.lbl_papel = self.secao_perfil.lbl_papel

        self.entry_username = self.secao_seguranca.entry_username
        self.entry_senha_atual = self.secao_seguranca.entry_senha_atual
        self.entry_nova_senha = self.secao_seguranca.entry_nova_senha
        self.entry_confirmar_senha = self.secao_seguranca.entry_confirmar_senha
        self.lbl_login_atual = self.secao_seguranca.lbl_login_atual
        self.lbl_dica_login = self.secao_seguranca.lbl_dica_login
        self.lbl_cred_status = self.secao_seguranca.lbl_cred_status
        self.btn_excluir_conta = self.secao_seguranca.btn_excluir_conta
        self.btn_salvar_credenciais = self.secao_seguranca.btn_salvar_credenciais

        self.frame_contas = self.secao_contas.frame_contas
        self.var_notificar_pc = self.secao_sistema.var_notificar_pc
        self.chk_notificar_pc = self.secao_sistema.chk_notificar_pc
        self.lbl_cfg_status = self.secao_sistema.lbl_cfg_status

        self.selecionar_aba("perfil")
        self.after(60, self._reflow_wraps)

    def selecionar_aba(self, chave: str) -> None:
        alvo = chave if chave in self._secoes else "perfil"
        self._aba_ativa = alvo
        for secao in (self.secao_perfil, self.secao_seguranca, self.secao_contas, self.secao_temas, self.secao_sistema):
            secao.grid_remove()
        for linha, secao in enumerate(self._secoes[alvo]):
            secao.grid(row=linha, column=0, padx=6, pady=(4, 0), sticky="ew")
        for nome, botao in self._botoes_aba.items():
            if nome == alvo:
                botao.configure(fg_color=CP_AQUA, hover_color=CP_AQUA_HOVER, text_color=CP_TEXTO_AQUA, border_color=CP_AQUA)
            else:
                botao.configure(fg_color=CP_PANEL, hover_color=CP_CARD, text_color=CP_AQUA, border_color=CP_BORDER)
        for secao in self._secoes[alvo]:
            self.after(30, secao._reflow_wraps)

    def _reflow_wraps(self, event=None) -> None:
        for secoes in self._secoes.values():
            for secao in secoes:
                try:
                    secao._reflow_wraps(event)
                except Exception:
                    pass

    def atualizar(self) -> None:
        usuario = self.app.usuario_atual or {}
        nome = str(usuario.get("display_name") or "Operador")
        self.lbl_operador_ativo.configure(text=f"[ OPERADOR :: {nome} ]")
        for secao in (self.secao_perfil, self.secao_seguranca, self.secao_contas, self.secao_temas, self.secao_sistema):
            try:
                secao.atualizar()
            except Exception:
                pass
        self.after(60, self._reflow_wraps)

    def salvar_perfil(self) -> None:
        self.secao_perfil.salvar_perfil()

    def salvar_credenciais(self) -> None:
        self.secao_seguranca.salvar_credenciais()

    def excluir_conta(self) -> None:
        self.secao_seguranca.excluir_conta()

    def _alternar_notificacao_pc(self) -> None:
        self.secao_sistema._alternar_notificacao_pc()
