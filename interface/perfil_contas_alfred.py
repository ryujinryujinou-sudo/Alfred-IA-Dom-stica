"""Overlay de login NETRUNNER do desktop ALFRED e reexportação das configurações."""
from __future__ import annotations

import base64
import io
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

import caminhos_alfred  # noqa: F401

from tema_netrunner import (
    CP_AQUA,
    CP_AQUA_HOVER,
    CP_BG_DARK,
    CP_BLACK,
    CP_BORDER,
    CP_CARD,
    CP_CARD_HOVER,
    CP_CRIMSON,
    CP_CRIMSON_HOVER,
    CP_GREEN,
    CP_MAROON,
    CP_MUTED,
    CP_PANEL,
    CP_TEXT,
    CP_YELLOW,
    CP_YELLOW_HOVER,
    FONTE_MONO,
    avatar_ctk,
    fonte_display,
    fonte_mono,
    CP_TEXTO_DESTAQUE, CP_TEXTO_AQUA, TEMA_RAIO_CARD,
)
from sessao_desktop_alfred import (
    atualizar_perfil_conta,
    autenticar_e_entrar,
    criar_conta_e_entrar,
    excluir_conta_atual,
    listar_contas_salvas,
    listar_perfis_publicos,
    obter_config,
    salvar_config,
    trocar_conta,
)
from termos_alfred import AVISO_LOCAL, VERSAO_TERMOS, documento


from avatar_alfred import _inicial, avatar_img_de_data_url, processar_avatar_arquivo  # noqa: F401


class OverlayLoginUI(ctk.CTkFrame):
    """Tela de login em sobreposição, exibida antes de liberar o Terminal Neural."""

    def __init__(
        self,
        master,
        app,
        *,
        modo_adicionar: bool = False,
        abrir_cadastro: bool = False,
        usuario_prefill: str = "",
        mensagem: str = "",
    ):
        super().__init__(master, fg_color=CP_BLACK, corner_radius=TEMA_RAIO_CARD)
        self.app = app
        self.modo_adicionar = bool(modo_adicionar)
        self._img_marca = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        caixa = ctk.CTkFrame(
            self,
            fg_color=CP_PANEL,
            corner_radius=TEMA_RAIO_CARD,
            border_width=1,
            border_color=CP_CRIMSON,
        )
        caixa.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.68, relheight=0.90)
        caixa.grid_columnconfigure(0, weight=1)
        caixa.grid_rowconfigure(0, weight=1)

        self.scroll = ctk.CTkScrollableFrame(
            caixa,
            fg_color=CP_PANEL,
            corner_radius=TEMA_RAIO_CARD,
            border_width=0,
            scrollbar_button_color=CP_MAROON,
            scrollbar_button_hover_color=CP_CRIMSON,
        )
        self.scroll.grid(row=0, column=0, padx=2, pady=2, sticky="nsew")
        self.scroll.grid_columnconfigure(0, weight=1)

        marca = ctk.CTkFrame(self.scroll, fg_color="transparent")
        marca.pack(fill="x", padx=18, pady=(16, 6))
        marca.grid_columnconfigure(1, weight=1)
        try:
            self._img_marca = avatar_ctk(64, recortar_moldura=True)
            ctk.CTkLabel(marca, image=self._img_marca, text="").grid(row=0, column=0, rowspan=2, padx=(0, 12))
        except Exception:
            pass
        ctk.CTkLabel(
            marca,
            text="// NETRUNNER OS :: ACESSO",
            font=fonte_display(22),
            text_color=CP_YELLOW,
            anchor="w",
        ).grid(row=0, column=1, sticky="sw")
        ctk.CTkLabel(
            marca,
            text="TERMINAL NEURAL // IDENTIFICAÇÃO DO OPERADOR",
            font=fonte_mono(9),
            text_color=CP_AQUA,
            anchor="w",
        ).grid(row=1, column=1, sticky="nw")

        self.lbl_status = ctk.CTkLabel(
            self.scroll,
            text="",
            font=fonte_mono(10),
            text_color=CP_AQUA,
            anchor="w",
            justify="left",
            wraplength=520,
        )
        self.lbl_status.pack(fill="x", padx=18, pady=(0, 4))

        self.frame_contas = ctk.CTkFrame(
            self.scroll,
            fg_color=CP_CARD,
            corner_radius=TEMA_RAIO_CARD,
            border_width=1,
            border_color=CP_BORDER,
        )
        self.frame_contas.pack(fill="x", padx=18, pady=(4, 6))

        self.frame_forms = ctk.CTkFrame(self.scroll, fg_color="transparent")
        self.frame_forms.pack(fill="x", padx=0, pady=0)

        self.frame_login = ctk.CTkFrame(
            self.frame_forms,
            fg_color=CP_CARD,
            corner_radius=TEMA_RAIO_CARD,
            border_width=1,
            border_color=CP_MAROON,
        )
        self.frame_login.grid_columnconfigure(0, weight=1)
        self.frame_login.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(
            self.frame_login,
            text="// ENTRAR COM CONTA",
            font=fonte_display(12),
            text_color=CP_YELLOW,
            anchor="w",
        ).grid(row=0, column=0, columnspan=2, padx=12, pady=(10, 6), sticky="w")

        ctk.CTkLabel(
            self.frame_login,
            text="USUÁRIO",
            font=fonte_mono(9),
            text_color=CP_MUTED,
            anchor="w",
        ).grid(row=1, column=0, padx=(12, 6), pady=(0, 2), sticky="w")
        ctk.CTkLabel(
            self.frame_login,
            text="SENHA",
            font=fonte_mono(9),
            text_color=CP_MUTED,
            anchor="w",
        ).grid(row=1, column=1, padx=(6, 12), pady=(0, 2), sticky="w")

        self.entry_usuario = ctk.CTkEntry(
            self.frame_login,
            placeholder_text="nome de usuário",
            height=36,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_BG_DARK,
            border_color=CP_BORDER,
            border_width=1,
            text_color=CP_TEXT,
            font=fonte_mono(12),
        )
        self.entry_usuario.grid(row=2, column=0, padx=(12, 6), pady=(0, 8), sticky="ew")
        self.entry_usuario.bind("<Return>", lambda _e: self._entrar())

        self.entry_senha = ctk.CTkEntry(
            self.frame_login,
            placeholder_text="senha",
            show="*",
            height=36,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_BG_DARK,
            border_color=CP_BORDER,
            border_width=1,
            text_color=CP_TEXT,
            font=fonte_mono(12),
        )
        self.entry_senha.grid(row=2, column=1, padx=(6, 12), pady=(0, 8), sticky="ew")
        self.entry_senha.bind("<Return>", lambda _e: self._entrar())

        self.lbl_login_status = ctk.CTkLabel(
            self.frame_login,
            text="",
            font=fonte_mono(9),
            text_color=CP_CRIMSON,
            anchor="w",
            justify="left",
            wraplength=520,
        )
        self.lbl_login_status.grid(row=3, column=0, columnspan=2, padx=12, pady=(0, 4), sticky="w")

        botoes_login = ctk.CTkFrame(self.frame_login, fg_color="transparent")
        botoes_login.grid(row=4, column=0, columnspan=2, padx=12, pady=(4, 12), sticky="ew")
        tem_voltar = bool(self.modo_adicionar and app.usuario_atual)
        for coluna in range(3 if tem_voltar else 2):
            botoes_login.grid_columnconfigure(coluna, weight=1, uniform="botoes_login")
        self.btn_entrar = ctk.CTkButton(
            botoes_login,
            text="ENTRAR >>",
            height=36,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_YELLOW,
            hover_color=CP_YELLOW_HOVER,
            text_color=CP_TEXTO_DESTAQUE,
            font=fonte_display(12),
            command=self._entrar,
        )
        self.btn_entrar.grid(row=0, column=0, padx=(0, 4), sticky="ew")
        ctk.CTkButton(
            botoes_login,
            text="CRIAR NOVA CONTA",
            height=36,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_PANEL,
            hover_color=CP_CARD_HOVER,
            border_width=1,
            border_color=CP_AQUA,
            text_color=CP_AQUA,
            font=fonte_display(11),
            command=lambda: self._toggle_cadastro(True),
        ).grid(row=0, column=1, padx=(4, 0) if not tem_voltar else 4, sticky="ew")
        if tem_voltar:
            ctk.CTkButton(
                botoes_login,
                text="VOLTAR",
                height=36,
                corner_radius=TEMA_RAIO_CARD,
                fg_color=CP_PANEL,
                hover_color=CP_CARD_HOVER,
                border_width=1,
                border_color=CP_BORDER,
                text_color=CP_TEXT,
                font=fonte_display(11),
                command=app._cancelar_login_adicionar,
            ).grid(row=0, column=2, padx=(4, 0), sticky="ew")

        self.frame_cadastro = ctk.CTkFrame(
            self.frame_forms,
            fg_color=CP_CARD,
            corner_radius=TEMA_RAIO_CARD,
            border_width=1,
            border_color=CP_AQUA,
        )
        self.frame_cadastro.grid_columnconfigure(0, weight=1)
        self.frame_cadastro.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(
            self.frame_cadastro,
            text="// CRIAR NOVA CONTA LOCAL",
            font=fonte_display(12),
            text_color=CP_AQUA,
            anchor="w",
        ).grid(row=0, column=0, columnspan=2, padx=12, pady=(10, 2), sticky="w")
        ctk.CTkLabel(
            self.frame_cadastro,
            text="O cadastro neste terminal cria uma conta local no armazenamento protegido do ALFRED.",
            font=fonte_mono(8),
            text_color=CP_MUTED,
            anchor="w",
            justify="left",
            wraplength=520,
        ).grid(row=1, column=0, columnspan=2, padx=12, pady=(0, 8), sticky="w")

        self.entry_cad_usuario = self._campo_cadastro(
            self.frame_cadastro, "USUÁRIO", 2, 0, placeholder="3 a 32 caracteres: letras, números, . _ -"
        )
        self.entry_cad_nome = self._campo_cadastro(
            self.frame_cadastro, "NOME DE EXIBIÇÃO", 2, 1, placeholder="Como o Alfred deve chamar você"
        )
        ctk.CTkLabel(
            self.frame_cadastro,
            text="SENHA",
            font=fonte_mono(9),
            text_color=CP_MUTED,
            anchor="w",
        ).grid(row=4, column=0, padx=(12, 6), pady=(4, 2), sticky="w")
        ctk.CTkLabel(
            self.frame_cadastro,
            text="CONFIRMAR SENHA",
            font=fonte_mono(9),
            text_color=CP_MUTED,
            anchor="w",
        ).grid(row=4, column=1, padx=(6, 12), pady=(4, 2), sticky="w")
        self.entry_cad_senha = ctk.CTkEntry(
            self.frame_cadastro,
            placeholder_text="mínimo 6 caracteres",
            show="*",
            height=36,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_BG_DARK,
            border_color=CP_BORDER,
            border_width=1,
            text_color=CP_TEXT,
            font=fonte_mono(12),
        )
        self.entry_cad_senha.grid(row=5, column=0, padx=(12, 6), pady=(0, 10), sticky="ew")
        self.entry_cad_senha.bind("<Return>", lambda _e: self._criar_conta())
        self.entry_cad_confirmar = ctk.CTkEntry(
            self.frame_cadastro,
            placeholder_text="repita a senha",
            show="*",
            height=36,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_BG_DARK,
            border_color=CP_BORDER,
            border_width=1,
            text_color=CP_TEXT,
            font=fonte_mono(12),
        )
        self.entry_cad_confirmar.grid(row=5, column=1, padx=(6, 12), pady=(0, 10), sticky="ew")
        self.entry_cad_confirmar.bind("<Return>", lambda _e: self._criar_conta())

        self.lbl_cadastro_status = ctk.CTkLabel(
            self.frame_cadastro,
            text="",
            font=fonte_mono(9),
            text_color=CP_CRIMSON,
            anchor="w",
            justify="left",
            wraplength=520,
        )
        self.lbl_cadastro_status.grid(row=6, column=0, columnspan=2, padx=12, pady=(0, 4), sticky="w")

        botoes_cad = ctk.CTkFrame(self.frame_cadastro, fg_color="transparent")
        botoes_cad.grid(row=7, column=0, columnspan=2, padx=12, pady=(0, 12), sticky="ew")
        botoes_cad.grid_columnconfigure((0, 1), weight=1)
        ctk.CTkButton(
            botoes_cad,
            text="CRIAR CONTA E ENTRAR >>",
            height=36,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_AQUA,
            hover_color=CP_AQUA_HOVER,
            text_color=CP_TEXTO_AQUA,
            font=fonte_display(12),
            command=self._criar_conta,
        ).grid(row=0, column=0, padx=(0, 4), sticky="ew")
        ctk.CTkButton(
            botoes_cad,
            text="VOLTAR AO LOGIN",
            height=36,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_PANEL,
            hover_color=CP_CARD_HOVER,
            border_width=1,
            border_color=CP_BORDER,
            text_color=CP_TEXT,
            font=fonte_display(11),
            command=lambda: self._toggle_cadastro(False),
        ).grid(row=0, column=1, padx=(4, 0), sticky="ew")

        self.frame_termos = ctk.CTkFrame(
            self.scroll,
            fg_color=CP_CARD,
            corner_radius=TEMA_RAIO_CARD,
            border_width=1,
            border_color=CP_BORDER,
        )
        self.frame_termos.pack(fill="x", padx=18, pady=(2, 6))
        self.var_termos = ctk.BooleanVar(master=self, value=False)
        self.chk_termos = ctk.CTkCheckBox(
            self.frame_termos,
            text="Li e aceito os Termos de Uso e a Política de Privacidade.",
            variable=self.var_termos,
            font=fonte_mono(10),
            text_color=CP_TEXT,
            fg_color=CP_CRIMSON,
            hover_color=CP_CRIMSON_HOVER,
            border_color=CP_AQUA,
            checkmark_color=CP_YELLOW,
            corner_radius=TEMA_RAIO_CARD,
            border_width=1,
        )
        self.chk_termos.pack(anchor="w", padx=10, pady=(8, 4))
        botoes_termos = ctk.CTkFrame(self.frame_termos, fg_color="transparent")
        botoes_termos.pack(fill="x", padx=10, pady=(0, 4))
        self.btn_termos = ctk.CTkButton(
            botoes_termos,
            text="TERMOS DE USO",
            height=26,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_PANEL,
            hover_color=CP_CARD_HOVER,
            border_width=1,
            border_color=CP_AQUA,
            text_color=CP_AQUA,
            font=fonte_display(9),
            command=lambda: self._abrir_documento("uso"),
        )
        self.btn_termos.pack(side="left", padx=(0, 4))
        self.btn_privacidade = ctk.CTkButton(
            botoes_termos,
            text="POLÍTICA DE PRIVACIDADE",
            height=26,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_PANEL,
            hover_color=CP_CARD_HOVER,
            border_width=1,
            border_color=CP_AQUA,
            text_color=CP_AQUA,
            font=fonte_display(9),
            command=lambda: self._abrir_documento("privacidade"),
        )
        self.btn_privacidade.pack(side="left")
        self.lbl_termos_aviso = ctk.CTkLabel(
            self.frame_termos,
            text=f"{AVISO_LOCAL} Versão dos termos: {VERSAO_TERMOS}.",
            font=fonte_mono(8),
            text_color=CP_MUTED,
            anchor="w",
            justify="left",
            wraplength=520,
        )
        self.lbl_termos_aviso.pack(fill="x", padx=10, pady=(0, 8))

        self.frame_outros = ctk.CTkFrame(self.scroll, fg_color="transparent")
        self.frame_outros.pack(fill="x", padx=18, pady=(6, 16))

        self._render_contas()
        self._render_outros()
        if usuario_prefill:
            self.entry_usuario.insert(0, str(usuario_prefill))
        if mensagem:
            self._definir_status(str(mensagem), erro=False)
        else:
            self._definir_status("Informe suas credenciais para liberar o Terminal Neural.", erro=False)
        if abrir_cadastro:
            self._toggle_cadastro(True)
        else:
            self._toggle_cadastro(False)
            self.after(120, self._focar_login)

    def _campo_cadastro(
        self, pai, rotulo: str, linha_rotulo: int, coluna: int, *, placeholder: str = ""
    ) -> ctk.CTkEntry:
        ctk.CTkLabel(
            pai,
            text=rotulo,
            font=fonte_mono(9),
            text_color=CP_MUTED,
            anchor="w",
        ).grid(row=linha_rotulo, column=coluna, padx=(12, 6) if coluna == 0 else (6, 12), pady=(0, 2), sticky="w")
        entry = ctk.CTkEntry(
            pai,
            placeholder_text=placeholder,
            height=36,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_BG_DARK,
            border_color=CP_BORDER,
            border_width=1,
            text_color=CP_TEXT,
            font=fonte_mono(12),
        )
        entry.grid(row=linha_rotulo + 1, column=coluna, padx=(12, 6) if coluna == 0 else (6, 12), pady=(0, 10), sticky="ew")
        return entry

    def _focar_login(self) -> None:
        try:
            if self.entry_usuario.get().strip():
                self.entry_senha.focus_set()
            else:
                self.entry_usuario.focus_set()
        except Exception:
            pass

    def _definir_status(self, texto: str, *, erro: bool = False) -> None:
        self.lbl_status.configure(
            text=str(texto or ""),
            text_color=CP_CRIMSON if erro else CP_YELLOW,
        )

    def _toggle_cadastro(self, abrir: bool) -> None:
        if abrir:
            self.frame_login.pack_forget()
            self.frame_cadastro.pack(fill="x", padx=18, pady=(4, 6))
            self.after(80, lambda: self.entry_cad_usuario.focus_set())
        else:
            self.frame_cadastro.pack_forget()
            self.frame_login.pack(fill="x", padx=18, pady=(4, 6))

    def _limpar(self, frame) -> None:
        for filho in list(frame.winfo_children()):
            try:
                filho.destroy()
            except Exception:
                pass

    def _render_contas(self) -> None:
        self._limpar(self.frame_contas)
        self.frame_contas.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(
            self.frame_contas,
            text="// CONTAS NESTE DISPOSITIVO",
            font=fonte_display(11),
            text_color=CP_YELLOW,
            anchor="w",
        ).grid(row=0, column=0, columnspan=3, padx=12, pady=(8, 4), sticky="w")
        contas = listar_contas_salvas()
        if not contas:
            ctk.CTkLabel(
                self.frame_contas,
                text="Nenhuma conta salva ainda neste dispositivo.",
                font=fonte_mono(9),
                text_color=CP_MUTED,
                anchor="w",
            ).grid(row=1, column=0, columnspan=3, padx=12, pady=(0, 10), sticky="w")
            return
        linha = 1
        for conta in contas:
            card = ctk.CTkFrame(
                self.frame_contas,
                fg_color=CP_PANEL,
                corner_radius=TEMA_RAIO_CARD,
                border_width=1,
                border_color=CP_AQUA if conta.get("ativa") else CP_BORDER,
            )
            card.grid(row=linha, column=0, columnspan=3, padx=10, pady=3, sticky="ew")
            card.grid_columnconfigure(1, weight=1)
            img = avatar_img_de_data_url(str(conta.get("avatar") or ""), 38)
            if img is not None:
                lbl = ctk.CTkLabel(card, image=img, text="", width=38, height=38)
                lbl._img_conta = img
            else:
                lbl = ctk.CTkLabel(
                    card,
                    text=_inicial(str(conta.get("display_name") or "")),
                    width=38,
                    height=38,
                    fg_color=CP_BG_DARK,
                    text_color=CP_YELLOW,
                    font=fonte_display(18),
                    corner_radius=TEMA_RAIO_CARD,
                )
            lbl.grid(row=0, column=0, rowspan=2, padx=(8, 8), pady=6)
            nome = str(conta.get("display_name") or "Perfil")
            login = "ADMIN // protegido" if conta.get("is_admin") else f"@{conta.get('username') or 'usuario'}"
            ctk.CTkLabel(
                card,
                text=nome[:30],
                font=fonte_display(12),
                text_color=CP_TEXT,
                anchor="w",
            ).grid(row=0, column=1, padx=4, pady=(6, 0), sticky="sw")
            ctk.CTkLabel(
                card,
                text=login + ("  //  ATIVA" if conta.get("ativa") else ""),
                font=fonte_mono(8),
                text_color=CP_AQUA if conta.get("tem_sessao") else CP_MUTED,
                anchor="w",
            ).grid(row=1, column=1, padx=4, pady=(0, 6), sticky="nw")
            if conta.get("tem_sessao"):
                ctk.CTkButton(
                    card,
                    text="TROCAR" if not conta.get("ativa") else "ATIVA",
                    width=88,
                    height=28,
                    corner_radius=TEMA_RAIO_CARD,
                    fg_color=CP_AQUA if not conta.get("ativa") else CP_PANEL,
                    hover_color=CP_AQUA_HOVER,
                    border_width=1 if conta.get("ativa") else 0,
                    border_color=CP_BORDER,
                    text_color=CP_TEXTO_AQUA if not conta.get("ativa") else CP_AQUA,
                    font=fonte_display(10),
                    command=lambda uid=conta["user_id"]: self._trocar_conta(uid),
                ).grid(row=0, column=2, rowspan=2, padx=(4, 8), pady=6)
            else:
                ctk.CTkButton(
                    card,
                    text="SENHA",
                    width=88,
                    height=28,
                    corner_radius=TEMA_RAIO_CARD,
                    fg_color=CP_PANEL,
                    hover_color=CP_CARD_HOVER,
                    border_width=1,
                    border_color=CP_AQUA,
                    text_color=CP_AQUA,
                    font=fonte_display(10),
                    command=lambda c=conta: self._pedir_senha_conta(c),
                ).grid(row=0, column=2, rowspan=2, padx=(4, 8), pady=6)
            linha += 1

    def _render_outros(self) -> None:
        self._limpar(self.frame_outros)
        perfis = listar_perfis_publicos()
        if not perfis:
            return
        ctk.CTkLabel(
            self.frame_outros,
            text="// OUTROS PERFIS CADASTRADOS",
            font=fonte_display(11),
            text_color=CP_AQUA,
            anchor="w",
        ).pack(anchor="w", pady=(4, 3))
        ctk.CTkLabel(
            self.frame_outros,
            text="Clique em um perfil para preencher o usuário e pedir a senha.",
            font=fonte_mono(8),
            text_color=CP_MUTED,
            anchor="w",
        ).pack(anchor="w", pady=(0, 4))
        for perfil in perfis:
            nome = str(perfil.get("display_name") or perfil.get("username") or "Perfil")
            login = str(perfil.get("username") or "usuario")
            ctk.CTkButton(
                self.frame_outros,
                text=f"> @{login}  //  {nome}",
                height=30,
                corner_radius=TEMA_RAIO_CARD,
                anchor="w",
                fg_color=CP_CARD,
                hover_color=CP_CARD_HOVER,
                border_width=1,
                border_color=CP_BORDER,
                text_color=CP_TEXT,
                font=fonte_mono(10),
                command=lambda u=login: self._preencher_usuario(u),
            ).pack(fill="x", pady=2)

    def _preencher_usuario(self, username: str) -> None:
        self._toggle_cadastro(False)
        self.entry_usuario.delete(0, "end")
        self.entry_usuario.insert(0, username)
        self.entry_senha.delete(0, "end")
        self._definir_status(f"Digite a senha de @{username} para entrar.", erro=False)
        self.entry_senha.focus_set()

    def _pedir_senha_conta(self, conta: dict) -> None:
        self._toggle_cadastro(False)
        self.entry_usuario.delete(0, "end")
        if not conta.get("is_admin") and conta.get("username"):
            self.entry_usuario.insert(0, str(conta["username"]))
        self.entry_senha.delete(0, "end")
        if conta.get("is_admin"):
            self._definir_status("Conta administrativa: digite o usuário e a senha para entrar.", erro=False)
            self.entry_usuario.focus_set()
        else:
            self._definir_status(f"Digite a senha de @{conta.get('username')} novamente.", erro=False)
            self.entry_senha.focus_set()

    def _trocar_conta(self, user_id: str) -> None:
        try:
            resultado = trocar_conta(user_id)
        except Exception as exc:
            self._definir_status(str(exc), erro=True)
            self._render_contas()
            return
        self.app._aplicar_sessao(resultado)

    def _termos_aceitos(self) -> bool:
        try:
            return bool(self.var_termos.get())
        except Exception:
            return False

    def _abrir_documento(self, tipo: str = "uso") -> None:
        doc = documento(tipo)
        titulo = doc["titulo"]
        texto = doc["texto"]
        try:
            janela = ctk.CTkToplevel(self)
            janela.title(f"ALFRED // {titulo}")
            janela.geometry("720x640")
            janela.configure(fg_color=CP_BLACK)
            janela.grid_columnconfigure(0, weight=1)
            janela.grid_rowconfigure(1, weight=1)
            ctk.CTkLabel(
                janela,
                text=f"// {titulo.upper()} :: VERSÃO {VERSAO_TERMOS}",
                font=fonte_display(14),
                text_color=CP_YELLOW,
                anchor="w",
            ).grid(row=0, column=0, padx=14, pady=(12, 6), sticky="ew")
            caixa = ctk.CTkTextbox(
                janela,
                wrap="word",
                font=fonte_mono(11),
                fg_color=CP_PANEL,
                text_color=CP_TEXT,
                border_width=1,
                border_color=CP_BORDER,
                corner_radius=TEMA_RAIO_CARD,
            )
            caixa.grid(row=1, column=0, padx=14, pady=(0, 8), sticky="nsew")
            caixa.insert("1.0", texto)
            caixa.configure(state="disabled")
            ctk.CTkButton(
                janela,
                text="FECHAR",
                height=32,
                corner_radius=TEMA_RAIO_CARD,
                fg_color=CP_CRIMSON,
                hover_color=CP_CRIMSON_HOVER,
                text_color=CP_YELLOW,
                font=fonte_display(11),
                command=janela.destroy,
            ).grid(row=2, column=0, padx=14, pady=(0, 12), sticky="e")
            try:
                janela.transient(self.winfo_toplevel())
                janela.lift()
                janela.focus_force()
            except Exception:
                pass
        except Exception:
            messagebox.showinfo(titulo, texto)

    def _entrar(self) -> None:
        usuario = self.entry_usuario.get().strip()
        senha = self.entry_senha.get()
        if not usuario or not senha:
            self.lbl_login_status.configure(text="Informe usuário e senha.", text_color=CP_CRIMSON)
            return
        if not self._termos_aceitos():
            self.lbl_login_status.configure(
                text="Marque o aceite dos Termos de Uso e da Política de Privacidade para continuar.",
                text_color=CP_CRIMSON,
            )
            return
        self.btn_entrar.configure(state="disabled", text="VALIDANDO...")
        self.update_idletasks()
        try:
            resultado = autenticar_e_entrar(
                usuario,
                senha,
                aceite_termos=True,
                versao_termos=VERSAO_TERMOS,
            )
        except Exception as exc:
            self.btn_entrar.configure(state="normal", text="ENTRAR >>")
            self.lbl_login_status.configure(text=str(exc), text_color=CP_CRIMSON)
            self.entry_senha.delete(0, "end")
            self.entry_senha.focus_set()
            return
        self.btn_entrar.configure(state="normal", text="ENTRAR >>")
        self.app._aplicar_sessao(resultado)

    def _criar_conta(self) -> None:
        usuario = self.entry_cad_usuario.get().strip()
        nome = self.entry_cad_nome.get().strip()
        senha = self.entry_cad_senha.get()
        confirmar = self.entry_cad_confirmar.get()
        if senha != confirmar:
            self.lbl_cadastro_status.configure(text="As senhas não coincidem.", text_color=CP_CRIMSON)
            return
        if not usuario or not nome or not senha:
            self.lbl_cadastro_status.configure(text="Preencha usuário, nome de exibição e senha.", text_color=CP_CRIMSON)
            return
        if not self._termos_aceitos():
            self.lbl_cadastro_status.configure(
                text="Marque o aceite dos Termos de Uso e da Política de Privacidade para criar a conta.",
                text_color=CP_CRIMSON,
            )
            return
        try:
            resultado = criar_conta_e_entrar(
                usuario,
                senha,
                nome,
                aceite_termos=True,
                versao_termos=VERSAO_TERMOS,
            )
        except Exception as exc:
            self.lbl_cadastro_status.configure(text=str(exc), text_color=CP_CRIMSON)
            return
        self.app._aplicar_sessao(resultado)


from tela_configuracoes_alfred import TelaConfiguracoesUI


# Compatibilidade: o nome antigo continua apontando para a tela de Configurações.
TelaPerfilContasUI = TelaConfiguracoesUI
