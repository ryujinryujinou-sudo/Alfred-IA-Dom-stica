"""Seção de conta e segurança nas Configurações."""
from __future__ import annotations

from tkinter import messagebox

import customtkinter as ctk

from config_comum_alfred import SecaoConfigBase
from sessao_desktop_alfred import atualizar_perfil_conta, excluir_conta_atual
from tema_netrunner import (
    CP_AQUA,
    CP_AQUA_HOVER,
    CP_CARD_HOVER,
    CP_CRIMSON,
    CP_CRIMSON_HOVER,
    CP_GREEN,
    CP_PANEL,
    fonte_display,
    fonte_mono,
)


class SecaoSegurancaConfig(SecaoConfigBase):
    def __init__(self, master, app, *, ao_atualizar=None):
        super().__init__(master, app, cor_borda=CP_CRIMSON, cor_titulo=CP_CRIMSON)
        self._ao_atualizar = ao_atualizar or (lambda: None)
        self._montar()

    def _montar(self) -> None:
        card_seg = self._cartao(self, "// CONTA & SEGURANÇA", cor_borda=CP_CRIMSON, cor_titulo=CP_CRIMSON)
        card_seg.grid(row=0, column=0, sticky="ew", pady=(0, 8))

        self.lbl_login_atual = ctk.CTkLabel(
            card_seg,
            text="LOGIN ATUAL // --",
            font=fonte_mono(9),
            text_color=CP_AQUA,
            anchor="w",
        )
        self.lbl_login_atual.grid(row=1, column=0, padx=12, pady=(0, 4), sticky="w")
        self.lbl_dica_login = self._label_wrap(card_seg, "", font=fonte_mono(8))
        self.lbl_dica_login.grid(row=2, column=0, padx=12, pady=(0, 4), sticky="w")

        self._rotulo(card_seg, "NOVO NOME DE USUÁRIO (LOGIN)", 3)
        self.entry_username = self._entry(card_seg, 4, placeholder="usuario")
        self._rotulo(card_seg, "SENHA ATUAL", 5)
        self.entry_senha_atual = self._entry(card_seg, 6, placeholder="obrigatória para mudar login ou senha", show="*")
        self._rotulo(card_seg, "NOVA SENHA", 7)
        self.entry_nova_senha = self._entry(card_seg, 8, placeholder="deixe vazio para manter", show="*")
        self._rotulo(card_seg, "CONFIRMAR NOVA SENHA", 9)
        self.entry_confirmar_senha = self._entry(card_seg, 10, placeholder="repita a nova senha", show="*")
        self.btn_salvar_credenciais = ctk.CTkButton(
            card_seg,
            text="SALVAR USUÁRIO / SENHA",
            height=34,
            corner_radius=0,
            fg_color=CP_PANEL,
            hover_color=CP_CARD_HOVER,
            border_width=1,
            border_color=CP_AQUA,
            text_color=CP_AQUA,
            font=fonte_display(11),
            command=self.salvar_credenciais,
        )
        self.btn_salvar_credenciais.grid(row=11, column=0, padx=12, pady=(4, 4), sticky="ew")
        self.lbl_cred_status = self._label_wrap(
            card_seg,
            "",
            font=fonte_mono(9),
            text_color=CP_AQUA,
        )
        self.lbl_cred_status.grid(row=12, column=0, padx=12, pady=(0, 4), sticky="w")
        self.btn_excluir_conta = ctk.CTkButton(
            card_seg,
            text="EXCLUIR MINHA CONTA",
            height=32,
            corner_radius=0,
            fg_color=CP_PANEL,
            hover_color=CP_CRIMSON_HOVER,
            border_width=1,
            border_color=CP_CRIMSON,
            text_color=CP_CRIMSON,
            font=fonte_display(10),
            command=self.excluir_conta,
        )
        self.btn_excluir_conta.grid(row=13, column=0, padx=12, pady=(4, 10), sticky="ew")

    def atualizar(self) -> None:
        usuario = self.app.usuario_atual or {}
        is_admin = bool(usuario.get("is_admin"))
        username = str(usuario.get("username") or "")
        self.entry_username.configure(state="normal")
        self.entry_username.delete(0, "end")
        if is_admin:
            self.entry_username.configure(placeholder_text="novo login administrativo (vazio = manter)")
            self.lbl_login_atual.configure(text="LOGIN ATUAL // ADMINISTRADOR LOCAL PROTEGIDO")
            self.lbl_dica_login.configure(
                text="O nome de usuário administrativo não é exibido. Digite abaixo um novo login (opcional) junto com a senha atual para alterá-lo."
            )
            self.btn_excluir_conta.configure(state="disabled", text="CONTA ADMIN PROTEGIDA")
        else:
            self.entry_username.configure(placeholder_text="usuario")
            self.entry_username.insert(0, username)
            self.lbl_login_atual.configure(text=f"LOGIN ATUAL // @{username}")
            self.lbl_dica_login.configure(text="Alterar usuário ou senha exige a senha atual e encerra outras sessões desta conta.")
            self.btn_excluir_conta.configure(state="normal", text="EXCLUIR MINHA CONTA")
        self.entry_senha_atual.delete(0, "end")
        self.entry_nova_senha.delete(0, "end")
        self.entry_confirmar_senha.delete(0, "end")
        self.lbl_cred_status.configure(text="")

    def salvar_credenciais(self) -> None:
        usuario = self.app.usuario_atual or {}
        uid = str(usuario.get("id") or "")
        if not uid:
            return
        is_admin = bool(usuario.get("is_admin"))
        login_atual = "" if is_admin else str(usuario.get("username") or "")
        novo_login = self.entry_username.get().strip()
        senha_atual = self.entry_senha_atual.get()
        nova_senha = self.entry_nova_senha.get().strip()
        confirmar = self.entry_confirmar_senha.get().strip()
        mudar_login = bool(novo_login) and (is_admin or novo_login != login_atual)
        if not mudar_login and not nova_senha:
            self.lbl_cred_status.configure(text="Nada para alterar: informe um novo usuário ou senha.", text_color=CP_CRIMSON)
            return
        if not senha_atual:
            self.lbl_cred_status.configure(text="Digite a senha atual para confirmar a alteração.", text_color=CP_CRIMSON)
            return
        if nova_senha and nova_senha != confirmar:
            self.lbl_cred_status.configure(text="As novas senhas não coincidem.", text_color=CP_CRIMSON)
            return
        if nova_senha and len(nova_senha) < 6:
            self.lbl_cred_status.configure(text="A nova senha deve ter pelo menos 6 caracteres.", text_color=CP_CRIMSON)
            return
        try:
            resultado = atualizar_perfil_conta(
                uid,
                username=novo_login if mudar_login else None,
                senha_atual=senha_atual,
                nova_senha=nova_senha or None,
            )
        except Exception as exc:
            self.lbl_cred_status.configure(text=str(exc), text_color=CP_CRIMSON)
            return
        self.app._aplicar_usuario_atualizado(resultado)
        self._ao_atualizar()
        self.lbl_cred_status.configure(text="Credenciais atualizadas com sucesso.", text_color=CP_GREEN)

    def excluir_conta(self) -> None:
        usuario = self.app.usuario_atual or {}
        if usuario.get("is_admin"):
            self.lbl_cred_status.configure(text="A conta administrativa não pode ser excluída.", text_color=CP_CRIMSON)
            return
        senha = self.entry_senha_atual.get()
        if not senha:
            self.lbl_cred_status.configure(text="Digite a senha atual no campo SENHA ATUAL para excluir a conta.", text_color=CP_CRIMSON)
            self.entry_senha_atual.focus_set()
            return
        confirmado = messagebox.askyesno(
            "Excluir conta",
            "Excluir permanentemente esta conta e seus dados locais? Será necessário criar uma nova conta.",
            parent=self,
        )
        if not confirmado:
            return
        try:
            excluir_conta_atual(senha)
        except Exception as exc:
            self.lbl_cred_status.configure(text=str(exc), text_color=CP_CRIMSON)
            return
        self.app._conta_excluida()
