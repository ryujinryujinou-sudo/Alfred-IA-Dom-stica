"""Seção de perfil do operador nas Configurações."""
from __future__ import annotations

from tkinter import filedialog

import customtkinter as ctk

from avatar_alfred import avatar_img_de_data_url, inicial as _inicial, processar_avatar_arquivo
from config_comum_alfred import SecaoConfigBase
from sessao_desktop_alfred import atualizar_perfil_conta
from tema_netrunner import (
    CP_AQUA,
    CP_AQUA_HOVER,
    CP_BG_DARK,
    CP_BLACK,
    CP_BORDER,
    CP_CARD,
    CP_CARD_HOVER,
    CP_CRIMSON,
    CP_GREEN,
    CP_MAROON,
    CP_MUTED,
    CP_PANEL,
    CP_TEXT,
    CP_YELLOW,
    CP_YELLOW_HOVER,
    fonte_display,
    fonte_mono,
    CP_TEXTO_DESTAQUE, TEMA_RAIO_CARD,
)


class SecaoPerfilConfig(SecaoConfigBase):
    def __init__(self, master, app, *, ao_atualizar=None):
        super().__init__(master, app)
        self._ao_atualizar = ao_atualizar or (lambda: None)
        self._avatar_novo = ""
        self._avatar_mudou = False
        self._img_avatar = None
        self._montar()

    def _montar(self) -> None:
        card_perfil = self._cartao(self, "// PERFIL DO OPERADOR")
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
            corner_radius=TEMA_RAIO_CARD,
        )
        self.lbl_avatar.grid(row=0, column=0, rowspan=3, padx=(0, 12))
        ctk.CTkButton(
            topo,
            text="IMPORTAR FOTO",
            height=30,
            corner_radius=TEMA_RAIO_CARD,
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
            text="PNG, JPG, WEBP, GIF, AVIF ou HEIC (opcional). A imagem é ajustada e salva automaticamente.",
            font=fonte_mono(8),
            text_color=CP_MUTED,
            anchor="w",
        ).grid(row=2, column=1, sticky="w")

        self._rotulo(card_perfil, "NOME DE EXIBIÇÃO", 2)
        self.entry_nome = self._entry(card_perfil, 3, placeholder="Como o Alfred deve chamar você")
        self._rotulo(card_perfil, "DESCRIÇÃO / DIRETRIZ PARA O ALFRED", 4)
        self.txt_bio = ctk.CTkTextbox(
            card_perfil,
            height=86,
            wrap="word",
            font=fonte_mono(11),
            fg_color=CP_BG_DARK,
            text_color=CP_TEXT,
            border_width=1,
            border_color=CP_BORDER,
            corner_radius=TEMA_RAIO_CARD,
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
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_YELLOW,
            hover_color=CP_YELLOW_HOVER,
            text_color=CP_TEXTO_DESTAQUE,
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

    def atualizar(self) -> None:
        usuario = self.app.usuario_atual or {}
        nome = str(usuario.get("display_name") or "Operador")
        self._avatar_mudou = False
        self._avatar_novo = ""
        self._atualizar_preview_avatar()
        self.entry_nome.delete(0, "end")
        self.entry_nome.insert(0, nome)
        self.txt_bio.delete("1.0", "end")
        self.txt_bio.insert("1.0", str(usuario.get("bio") or ""))
        if usuario.get("is_admin"):
            self.lbl_papel.configure(text="[ ADMIN // CONTA PROTEGIDA ]", text_color=CP_YELLOW)
        else:
            self.lbl_papel.configure(text="[ OPERADOR ]", text_color=CP_AQUA)
        self.lbl_perfil_status.configure(text="")
        self.after(60, self._reflow_wraps)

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
            parent=self,
            title="Selecionar foto de perfil",
            filetypes=[
                ("Imagens", "*.png *.jpg *.jpeg *.webp *.gif *.avif *.heic *.heif"),
                ("Todos os arquivos", "*.*"),
            ],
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
        self._salvar_avatar_automatico()

    def _salvar_avatar_automatico(self) -> None:
        usuario = self.app.usuario_atual or {}
        uid = str(usuario.get("id") or "")
        if not uid:
            self.lbl_perfil_status.configure(
                text="Foto carregada. Entre na conta e clique em SALVAR PERFIL para aplicar.",
                text_color=CP_AQUA,
            )
            return
        self.lbl_perfil_status.configure(text="Salvando foto de perfil...", text_color=CP_AQUA)
        try:
            resultado = atualizar_perfil_conta(uid, avatar=self._avatar_novo)
        except Exception as exc:
            self.lbl_perfil_status.configure(
                text=f"Foto carregada, mas não foi salva: {exc} Clique em SALVAR PERFIL para tentar novamente.",
                text_color=CP_CRIMSON,
            )
            return
        self._avatar_mudou = False
        self._avatar_novo = ""
        atualizado = dict((resultado or {}).get("usuario") or usuario)
        self.app.usuario_atual = atualizado
        if (resultado or {}).get("session"):
            self.app.sessao_atual = str(resultado.get("session"))
        try:
            self.app._atualizar_card_usuario()
        except Exception:
            pass
        self._atualizar_preview_avatar()
        self.lbl_perfil_status.configure(text="Foto de perfil atualizada e salva.", text_color=CP_GREEN)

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
        self._ao_atualizar()
        self.lbl_perfil_status.configure(text="Perfil atualizado. O Alfred usará estas orientações.", text_color=CP_GREEN)
