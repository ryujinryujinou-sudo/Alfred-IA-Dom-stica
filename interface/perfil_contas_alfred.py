"""Interface NETRUNNER de login, perfil, contas e configurações do desktop ALFRED."""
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


def avatar_img_de_data_url(data_url: str, tamanho: int) -> ctk.CTkImage | None:
    texto = str(data_url or "").strip()
    if not texto:
        return None
    try:
        from PIL import Image

        bruto = texto.split(",", 1)[1] if "," in texto else texto
        img = Image.open(io.BytesIO(base64.b64decode(bruto))).convert("RGB")
        img = img.resize((int(tamanho), int(tamanho)), Image.LANCZOS)
        return ctk.CTkImage(light_image=img, dark_image=img, size=(int(tamanho), int(tamanho)))
    except Exception:
        return None


def processar_avatar_arquivo(caminho: str, lado: int = 256) -> str:
    from PIL import Image, ImageOps

    img = Image.open(caminho).convert("RGB")
    img = ImageOps.fit(img, (int(lado), int(lado)), Image.LANCZOS)
    buffer = io.BytesIO()
    img.save(buffer, format="JPEG", quality=84, optimize=True)
    codificado = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{codificado}"


def _inicial(nome: str) -> str:
    texto = str(nome or "").strip()
    return texto[:1].upper() if texto else "?"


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
        super().__init__(master, fg_color=CP_BLACK, corner_radius=0)
        self.app = app
        self.modo_adicionar = bool(modo_adicionar)
        self._img_marca = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        caixa = ctk.CTkFrame(
            self,
            fg_color=CP_PANEL,
            corner_radius=0,
            border_width=1,
            border_color=CP_CRIMSON,
        )
        caixa.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.68, relheight=0.90)
        caixa.grid_columnconfigure(0, weight=1)
        caixa.grid_rowconfigure(0, weight=1)

        self.scroll = ctk.CTkScrollableFrame(
            caixa,
            fg_color=CP_PANEL,
            corner_radius=0,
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
            corner_radius=0,
            border_width=1,
            border_color=CP_BORDER,
        )
        self.frame_contas.pack(fill="x", padx=18, pady=(4, 6))

        self.frame_forms = ctk.CTkFrame(self.scroll, fg_color="transparent")
        self.frame_forms.pack(fill="x", padx=0, pady=0)

        self.frame_login = ctk.CTkFrame(
            self.frame_forms,
            fg_color=CP_CARD,
            corner_radius=0,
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
            corner_radius=0,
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
            corner_radius=0,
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
        botoes_login.grid(row=4, column=0, columnspan=2, padx=12, pady=(0, 10), sticky="ew")
        botoes_login.grid_columnconfigure((0, 1, 2), weight=1)
        self.btn_entrar = ctk.CTkButton(
            botoes_login,
            text="ENTRAR >>",
            height=36,
            corner_radius=0,
            fg_color=CP_YELLOW,
            hover_color=CP_YELLOW_HOVER,
            text_color=CP_BLACK,
            font=fonte_display(12),
            command=self._entrar,
        )
        self.btn_entrar.grid(row=0, column=0, padx=(0, 4), sticky="ew")
        ctk.CTkButton(
            botoes_login,
            text="CRIAR NOVA CONTA",
            height=36,
            corner_radius=0,
            fg_color=CP_PANEL,
            hover_color=CP_CARD_HOVER,
            border_width=1,
            border_color=CP_AQUA,
            text_color=CP_AQUA,
            font=fonte_display(11),
            command=lambda: self._toggle_cadastro(True),
        ).grid(row=0, column=1, padx=4, sticky="ew")
        if self.modo_adicionar and app.usuario_atual:
            ctk.CTkButton(
                botoes_login,
                text="VOLTAR",
                height=36,
                corner_radius=0,
                fg_color=CP_PANEL,
                hover_color=CP_CARD_HOVER,
                border_width=1,
                border_color=CP_BORDER,
                text_color=CP_TEXT,
                font=fonte_display(11),
                command=app._cancelar_login_adicionar,
            ).grid(row=0, column=2, padx=(4, 0), sticky="ew")
        else:
            botoes_login.grid_columnconfigure(1, weight=0)

        self.frame_cadastro = ctk.CTkFrame(
            self.frame_forms,
            fg_color=CP_CARD,
            corner_radius=0,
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

        self.entry_cad_usuario = self._campo_cadastro(self.frame_cadastro, "USUÁRIO", 2, 0)
        self.entry_cad_nome = self._campo_cadastro(self.frame_cadastro, "NOME DE EXIBIÇÃO", 2, 1)
        self.entry_cad_senha = ctk.CTkEntry(
            self.frame_cadastro,
            placeholder_text="senha (mínimo 6)",
            show="*",
            height=36,
            corner_radius=0,
            fg_color=CP_BG_DARK,
            border_color=CP_BORDER,
            border_width=1,
            text_color=CP_TEXT,
            font=fonte_mono(12),
        )
        self.entry_cad_senha.grid(row=4, column=0, padx=(12, 6), pady=(0, 8), sticky="ew")
        self.entry_cad_senha.bind("<Return>", lambda _e: self._criar_conta())
        self.entry_cad_confirmar = ctk.CTkEntry(
            self.frame_cadastro,
            placeholder_text="confirmar senha",
            show="*",
            height=36,
            corner_radius=0,
            fg_color=CP_BG_DARK,
            border_color=CP_BORDER,
            border_width=1,
            text_color=CP_TEXT,
            font=fonte_mono(12),
        )
        self.entry_cad_confirmar.grid(row=4, column=1, padx=(6, 12), pady=(0, 8), sticky="ew")
        self.entry_cad_confirmar.bind("<Return>", lambda _e: self._criar_conta())
        ctk.CTkLabel(
            self.frame_cadastro,
            text="SENHA",
            font=fonte_mono(9),
            text_color=CP_MUTED,
            anchor="w",
        ).grid(row=3, column=0, padx=(12, 6), pady=(0, 2), sticky="w")
        ctk.CTkLabel(
            self.frame_cadastro,
            text="CONFIRMAR SENHA",
            font=fonte_mono(9),
            text_color=CP_MUTED,
            anchor="w",
        ).grid(row=3, column=1, padx=(6, 12), pady=(0, 2), sticky="w")

        self.lbl_cadastro_status = ctk.CTkLabel(
            self.frame_cadastro,
            text="",
            font=fonte_mono(9),
            text_color=CP_CRIMSON,
            anchor="w",
            justify="left",
            wraplength=520,
        )
        self.lbl_cadastro_status.grid(row=5, column=0, columnspan=2, padx=12, pady=(0, 4), sticky="w")

        botoes_cad = ctk.CTkFrame(self.frame_cadastro, fg_color="transparent")
        botoes_cad.grid(row=6, column=0, columnspan=2, padx=12, pady=(0, 10), sticky="ew")
        botoes_cad.grid_columnconfigure((0, 1), weight=1)
        ctk.CTkButton(
            botoes_cad,
            text="CRIAR CONTA E ENTRAR >>",
            height=36,
            corner_radius=0,
            fg_color=CP_AQUA,
            hover_color=CP_AQUA_HOVER,
            text_color=CP_BLACK,
            font=fonte_display(12),
            command=self._criar_conta,
        ).grid(row=0, column=0, padx=(0, 4), sticky="ew")
        ctk.CTkButton(
            botoes_cad,
            text="VOLTAR AO LOGIN",
            height=36,
            corner_radius=0,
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
            corner_radius=0,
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
            corner_radius=0,
            border_width=1,
        )
        self.chk_termos.pack(anchor="w", padx=10, pady=(8, 4))
        botoes_termos = ctk.CTkFrame(self.frame_termos, fg_color="transparent")
        botoes_termos.pack(fill="x", padx=10, pady=(0, 4))
        self.btn_termos = ctk.CTkButton(
            botoes_termos,
            text="TERMOS DE USO",
            height=26,
            corner_radius=0,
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
            corner_radius=0,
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

    def _campo_cadastro(self, pai, rotulo: str, linha_rotulo: int, coluna: int) -> ctk.CTkEntry:
        ctk.CTkLabel(
            pai,
            text=rotulo,
            font=fonte_mono(9),
            text_color=CP_MUTED,
            anchor="w",
        ).grid(row=linha_rotulo, column=coluna, padx=(12, 6) if coluna == 0 else (6, 12), pady=(0, 2), sticky="w")
        entry = ctk.CTkEntry(
            pai,
            height=36,
            corner_radius=0,
            fg_color=CP_BG_DARK,
            border_color=CP_BORDER,
            border_width=1,
            text_color=CP_TEXT,
            font=fonte_mono(12),
        )
        entry.grid(row=linha_rotulo + 1, column=coluna, padx=(12, 6) if coluna == 0 else (6, 12), pady=(0, 8), sticky="ew")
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
                corner_radius=0,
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
                    corner_radius=0,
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
                    corner_radius=0,
                    fg_color=CP_AQUA if not conta.get("ativa") else CP_PANEL,
                    hover_color=CP_AQUA_HOVER,
                    border_width=1 if conta.get("ativa") else 0,
                    border_color=CP_BORDER,
                    text_color=CP_BLACK if not conta.get("ativa") else CP_AQUA,
                    font=fonte_display(10),
                    command=lambda uid=conta["user_id"]: self._trocar_conta(uid),
                ).grid(row=0, column=2, rowspan=2, padx=(4, 8), pady=6)
            else:
                ctk.CTkButton(
                    card,
                    text="SENHA",
                    width=88,
                    height=28,
                    corner_radius=0,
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
                corner_radius=0,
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
                corner_radius=0,
            )
            caixa.grid(row=1, column=0, padx=14, pady=(0, 8), sticky="nsew")
            caixa.insert("1.0", texto)
            caixa.configure(state="disabled")
            ctk.CTkButton(
                janela,
                text="FECHAR",
                height=32,
                corner_radius=0,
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


class TelaPerfilContasUI(ctk.CTkFrame):
    """Aba de perfil do operador, segurança, troca de contas e configurações."""

    def __init__(self, master, app):
        super().__init__(master, fg_color=CP_PANEL, corner_radius=0, border_width=1, border_color=CP_BORDER)
        self.app = app
        self._avatar_novo = ""
        self._avatar_mudou = False
        self._img_avatar = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        cab = ctk.CTkFrame(self, fg_color=CP_CARD, corner_radius=0, border_width=1, border_color=CP_CRIMSON)
        cab.grid(row=0, column=0, padx=12, pady=(12, 8), sticky="ew")
        ctk.CTkLabel(
            cab,
            text="// PERFIL & CONTAS :: OPERADOR DO NETRUNNER OS",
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

        self.corpo = ctk.CTkScrollableFrame(
            self,
            fg_color=CP_PANEL,
            corner_radius=0,
            border_width=0,
            scrollbar_button_color=CP_MAROON,
            scrollbar_button_hover_color=CP_CRIMSON,
        )
        self.corpo.grid(row=1, column=0, padx=6, pady=(0, 6), sticky="nsew")
        self.corpo.grid_columnconfigure(0, weight=1)
        self._wrap_labels: list[ctk.CTkLabel] = []
        self.corpo.bind("<Configure>", self._reflow_wraps, add="+")

        self._montar_coluna_perfil()
        self._montar_coluna_contas()
        self.after(60, self._reflow_wraps)

    def _reflow_wraps(self, event=None) -> None:
        largura = int(getattr(event, "width", 0) or 0)
        if largura <= 0:
            try:
                largura = int(self.corpo.winfo_width())
            except Exception:
                largura = 0
        if largura <= 0:
            return
        wrap = max(220, largura - 64)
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
        lbl = ctk.CTkLabel(pai, text=texto, wraplength=480, **kwargs)
        self._wrap_labels.append(lbl)
        return lbl

    def _cartao(self, pai, titulo: str, *, cor_borda: str = CP_MAROON, cor_titulo: str = CP_YELLOW):
        card = ctk.CTkFrame(pai, fg_color=CP_CARD, corner_radius=0, border_width=1, border_color=cor_borda)
        card.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            card,
            text=titulo,
            font=fonte_display(12),
            text_color=cor_titulo,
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
            corner_radius=0,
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

    def _montar_coluna_perfil(self) -> None:
        col = ctk.CTkFrame(self.corpo, fg_color="transparent")
        col.grid(row=0, column=0, padx=6, pady=(4, 0), sticky="ew")
        col.grid_columnconfigure(0, weight=1)

        card_perfil = self._cartao(col, "// PERFIL DO OPERADOR")
        card_perfil.grid(row=0, column=0, sticky="ew", pady=(0, 8))

        topo = ctk.CTkFrame(card_perfil, fg_color="transparent")
        topo.grid(row=1, column=0, padx=12, pady=(0, 4), sticky="ew")
        topo.grid_columnconfigure(1, weight=1)
        self.lbl_avatar = ctk.CTkLabel(
            topo,
            text="?",
            width=84,
            height=84,
            fg_color=CP_BG_DARK,
            text_color=CP_YELLOW,
            font=fonte_display(32),
            corner_radius=0,
        )
        self.lbl_avatar.grid(row=0, column=0, rowspan=3, padx=(0, 12))
        ctk.CTkButton(
            topo,
            text="TROCAR FOTO",
            height=30,
            corner_radius=0,
            fg_color=CP_PANEL,
            hover_color=CP_CARD_HOVER,
            border_width=1,
            border_color=CP_AQUA,
            text_color=CP_AQUA,
            font=fonte_display(10),
            command=self._selecionar_foto,
        ).grid(row=0, column=1, sticky="w")
        self.lbl_papel = ctk.CTkLabel(
            topo,
            text="[ OPERADOR ]",
            font=fonte_mono(9),
            text_color=CP_AQUA,
            anchor="w",
        )
        self.lbl_papel.grid(row=1, column=1, pady=(6, 0), sticky="w")
        ctk.CTkLabel(
            topo,
            text="PNG, JPG, WEBP ou GIF até ~256 KB.",
            font=fonte_mono(8),
            text_color=CP_MUTED,
            anchor="w",
        ).grid(row=2, column=1, sticky="w")

        self._rotulo(card_perfil, "NOME DE EXIBIÇÃO", 2)
        self.entry_nome = self._entry(card_perfil, 3, placeholder="Como o Alfred deve chamar você")
        self._rotulo(card_perfil, "DESCRIÇÃO / DIRETRIZ PARA O ALFRED", 4)
        self.txt_bio = ctk.CTkTextbox(
            card_perfil,
            height=76,
            wrap="word",
            font=fonte_mono(11),
            fg_color=CP_BG_DARK,
            text_color=CP_TEXT,
            border_width=1,
            border_color=CP_BORDER,
            corner_radius=0,
        )
        self.txt_bio.grid(row=5, column=0, padx=12, pady=(0, 6), sticky="ew")
        self._label_wrap(
            card_perfil,
            "Ex.: como quer ser tratado, preferências, contexto pessoal e informações úteis.",
            font=fonte_mono(8),
        ).grid(row=6, column=0, padx=12, pady=(0, 6), sticky="w")
        self.btn_salvar_perfil = ctk.CTkButton(
            card_perfil,
            text="SALVAR PERFIL",
            height=34,
            corner_radius=0,
            fg_color=CP_YELLOW,
            hover_color=CP_YELLOW_HOVER,
            text_color=CP_BLACK,
            font=fonte_display(11),
            command=self.salvar_perfil,
        )
        self.btn_salvar_perfil.grid(row=7, column=0, padx=12, pady=(0, 4), sticky="ew")
        self.lbl_perfil_status = self._label_wrap(
            card_perfil,
            "",
            font=fonte_mono(9),
            text_color=CP_AQUA,
        )
        self.lbl_perfil_status.grid(row=8, column=0, padx=12, pady=(0, 10), sticky="w")

        card_seg = self._cartao(col, "// CONTA & SEGURANÇA", cor_borda=CP_CRIMSON, cor_titulo=CP_CRIMSON)
        card_seg.grid(row=1, column=0, sticky="ew", pady=(0, 8))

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

    def _montar_coluna_contas(self) -> None:
        col = ctk.CTkFrame(self.corpo, fg_color="transparent")
        col.grid(row=1, column=0, padx=6, pady=(0, 4), sticky="ew")
        col.grid_columnconfigure(0, weight=1)

        card_contas = self._cartao(col, "// CONTAS NESTE DISPOSITIVO", cor_borda=CP_AQUA, cor_titulo=CP_AQUA)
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
            corner_radius=0,
            fg_color=CP_AQUA,
            hover_color=CP_AQUA_HOVER,
            text_color=CP_BLACK,
            font=fonte_display(11),
            command=self.app._abrir_login_adicionar,
        ).grid(row=0, column=0, padx=(0, 4), sticky="ew")
        ctk.CTkButton(
            botoes,
            text="SAIR DA CONTA",
            height=34,
            corner_radius=0,
            fg_color=CP_PANEL,
            hover_color=CP_CRIMSON_HOVER,
            border_width=1,
            border_color=CP_CRIMSON,
            text_color=CP_CRIMSON,
            font=fonte_display(11),
            command=self.app._sair_conta_atual,
        ).grid(row=0, column=1, padx=(4, 0), sticky="ew")

        card_cfg = self._cartao(col, "// CONFIGURAÇÕES", cor_borda=CP_BORDER, cor_titulo=CP_YELLOW)
        card_cfg.grid(row=1, column=0, sticky="ew")
        self.var_notificar_pc = ctk.BooleanVar(value=True)
        self.chk_notificar_pc = ctk.CTkCheckBox(
            card_cfg,
            text="Notificar no PC ao concluir resposta",
            variable=self.var_notificar_pc,
            font=fonte_mono(10),
            text_color=CP_TEXT,
            fg_color=CP_AQUA,
            hover_color=CP_AQUA_HOVER,
            border_color=CP_BORDER,
            corner_radius=0,
            checkbox_width=20,
            checkbox_height=20,
            command=self._alternar_notificacao_pc,
        )
        self.chk_notificar_pc.grid(row=1, column=0, padx=12, pady=(0, 6), sticky="w")

        self._label_wrap(
            card_cfg,
            "Acesso remoto: use o token exibido somente no Manager do Servidor.",
            font=fonte_mono(8),
        ).grid(row=2, column=0, padx=12, pady=(4, 4), sticky="w")
        self.lbl_cfg_status = self._label_wrap(
            card_cfg,
            "",
            font=fonte_mono(9),
            text_color=CP_AQUA,
        )
        self.lbl_cfg_status.grid(row=3, column=0, padx=12, pady=(0, 10), sticky="w")

    def atualizar(self) -> None:
        usuario = self.app.usuario_atual or {}
        nome = str(usuario.get("display_name") or "Operador")
        self.lbl_operador_ativo.configure(text=f"[ OPERADOR :: {nome} ]")
        self._avatar_mudou = False
        self._avatar_novo = ""
        self._atualizar_preview_avatar()

        self.entry_nome.delete(0, "end")
        self.entry_nome.insert(0, nome)
        self.txt_bio.delete("1.0", "end")
        self.txt_bio.insert("1.0", str(usuario.get("bio") or ""))

        is_admin = bool(usuario.get("is_admin"))
        username = str(usuario.get("username") or "")
        if is_admin:
            self.entry_username.configure(state="normal")
            self.entry_username.delete(0, "end")
            self.entry_username.configure(placeholder_text="novo login administrativo (vazio = manter)")
            self.lbl_login_atual.configure(text="LOGIN ATUAL // ADMINISTRADOR LOCAL PROTEGIDO")
            self.lbl_dica_login.configure(
                text="O nome de usuário administrativo não é exibido. Digite abaixo um novo login (opcional) junto com a senha atual para alterá-lo."
            )
            self.lbl_papel.configure(text="[ ADMIN // CONTA PROTEGIDA ]", text_color=CP_YELLOW)
            self.btn_excluir_conta.configure(state="disabled", text="CONTA ADMIN PROTEGIDA")
        else:
            self.entry_username.configure(state="normal")
            self.entry_username.delete(0, "end")
            self.entry_username.configure(placeholder_text="usuario")
            self.entry_username.insert(0, username)
            self.lbl_login_atual.configure(text=f"LOGIN ATUAL // @{username}")
            self.lbl_dica_login.configure(text="Alterar usuário ou senha exige a senha atual e encerra outras sessões desta conta.")
            self.lbl_papel.configure(text="[ OPERADOR ]", text_color=CP_AQUA)
            self.btn_excluir_conta.configure(state="normal", text="EXCLUIR MINHA CONTA")
        self.entry_senha_atual.delete(0, "end")
        self.entry_nova_senha.delete(0, "end")
        self.entry_confirmar_senha.delete(0, "end")
        self.lbl_perfil_status.configure(text="")
        self.lbl_cred_status.configure(text="")

        try:
            self.var_notificar_pc.set(bool(obter_config().get("notificar_pc_ao_terminar", True)))
            self.app.notificar_pc_ao_terminar = bool(self.var_notificar_pc.get())
        except Exception:
            pass
        self.lbl_cfg_status.configure(text="")
        self._render_contas()

    def _atualizar_preview_avatar(self) -> None:
        usuario = self.app.usuario_atual or {}
        data_url = self._avatar_novo if self._avatar_mudou else str(usuario.get("avatar") or "")
        nome = str(usuario.get("display_name") or "Operador")
        img = avatar_img_de_data_url(data_url, 84)
        if img is not None:
            self._img_avatar = img
            try:
                self.lbl_avatar.configure(image=img, text="")
            except Exception:
                pass
        else:
            self._img_avatar = None
            try:
                self.lbl_avatar.configure(image=None, text=_inicial(nome))
            except Exception:
                pass

    def _selecionar_foto(self) -> None:
        caminho = filedialog.askopenfilename(
            title="Selecionar foto de perfil",
            filetypes=[("Imagens", "*.png *.jpg *.jpeg *.webp *.gif"), ("Todos", "*.*")],
        )
        if not caminho:
            return
        try:
            self._avatar_novo = processar_avatar_arquivo(caminho)
        except Exception as exc:
            self.lbl_perfil_status.configure(text=f"Falha ao carregar imagem: {exc}", text_color=CP_CRIMSON)
            return
        self._avatar_mudou = True
        self._atualizar_preview_avatar()
        self.lbl_perfil_status.configure(text="Foto carregada. Clique em SALVAR PERFIL para aplicar.", text_color=CP_AQUA)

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
                corner_radius=0,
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
                    corner_radius=0,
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
                    corner_radius=0,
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
                    corner_radius=0,
                    fg_color=CP_AQUA,
                    hover_color=CP_AQUA_HOVER,
                    text_color=CP_BLACK,
                    font=fonte_display(9),
                    command=lambda uid=conta["user_id"]: self.app._trocar_conta_rapida(uid),
                ).grid(row=0, column=2, rowspan=2, padx=(4, 8), pady=5)
            else:
                ctk.CTkButton(
                    card,
                    text="ENTRAR",
                    width=76,
                    height=28,
                    corner_radius=0,
                    fg_color=CP_PANEL,
                    hover_color=CP_CARD_HOVER,
                    border_width=1,
                    border_color=CP_AQUA,
                    text_color=CP_AQUA,
                    font=fonte_display(9),
                    command=lambda u=str(conta.get("username") or "") if not conta.get("is_admin") else "": self.app._abrir_login_conta_salva(u),
                ).grid(row=0, column=2, rowspan=2, padx=(4, 8), pady=5)

    def salvar_perfil(self) -> None:
        usuario = self.app.usuario_atual or {}
        uid = str(usuario.get("id") or "")
        if not uid:
            return
        nome = self.entry_nome.get().strip()
        bio = self.txt_bio.get("1.0", "end-1c")
        if not nome:
            self.lbl_perfil_status.configure(text="Informe um nome de exibição.", text_color=CP_CRIMSON)
            return
        kwargs = {"display_name": nome, "bio": bio}
        if self._avatar_mudou:
            kwargs["avatar"] = self._avatar_novo
        try:
            resultado = atualizar_perfil_conta(uid, **kwargs)
        except Exception as exc:
            self.lbl_perfil_status.configure(text=str(exc), text_color=CP_CRIMSON)
            return
        self._avatar_mudou = False
        self.app._aplicar_usuario_atualizado(resultado)
        self.atualizar()
        self.lbl_perfil_status.configure(text="Perfil atualizado. O Alfred usará estas orientações.", text_color=CP_GREEN)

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
        self.atualizar()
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

    def _alternar_notificacao_pc(self) -> None:
        valor = bool(self.var_notificar_pc.get())
        try:
            salvar_config({"notificar_pc_ao_terminar": valor})
            self.app.notificar_pc_ao_terminar = valor
            self.lbl_cfg_status.configure(
                text="Notificação no PC ativada." if valor else "Notificação no PC desativada.",
                text_color=CP_AQUA,
            )
        except Exception as exc:
            self.lbl_cfg_status.configure(text=f"Falha ao salvar configuração: {exc}", text_color=CP_CRIMSON)
