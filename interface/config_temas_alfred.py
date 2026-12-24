"""Seção de temas e cores do NETRUNNER nas Configurações."""
from __future__ import annotations

import customtkinter as ctk
from PIL import Image

from config_comum_alfred import SecaoConfigBase
from tema_netrunner import (
    CP_AQUA,
    CP_BLACK,
    CP_BORDER,
    CP_CARD_HOVER,
    CP_CRIMSON,
    CP_GREEN,
    CP_PANEL,
    CP_TEXT,
    CP_YELLOW,
    PASTA_PREVIEWS,
    TEMA_RAIO_BOTAO,
    TEMA_RAIO_CARD,
    cor_netrunner_ativa,
    definir_cor_netrunner,
    definir_tema,
    fonte_display,
    fonte_mono,
    listar_cores_netrunner,
    listar_temas,
    tema_ativo_id,
)


class SecaoTemasConfig(SecaoConfigBase):
    def __init__(self, master, app):
        self._previews: dict[str, ctk.CTkImage] = {}
        super().__init__(master, app, cor_borda=CP_YELLOW, cor_titulo=CP_YELLOW)
        self._montar()

    def _montar(self) -> None:
        card = self._cartao(self, "// TEMAS DA INTERFACE", cor_borda=CP_YELLOW, cor_titulo=CP_YELLOW)
        card.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self._label_wrap(
            card,
            "Escolha um tema completo com paleta e tipografia próprias. O tema fica salvo para o usuário ativo "
            "e também é aplicado ao HUD no celular. Ao trocar de tema ou de cor, o Terminal Neural é reiniciado "
            "automaticamente para aplicar a mudança.",
            font=fonte_mono(8),
        ).grid(row=1, column=0, padx=12, pady=(0, 4), sticky="w")
        self.lbl_tema_status = self._label_wrap(card, "", font=fonte_mono(9), text_color=CP_AQUA)
        self.lbl_tema_status.grid(row=2, column=0, padx=12, pady=(0, 8), sticky="w")

        cores_card = self._cartao(self, "// CORES DO TEMA NETRUNNER", cor_borda=CP_AQUA, cor_titulo=CP_AQUA)
        cores_card.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        self._label_wrap(
            cores_card,
            "Estas opções não são temas independentes: alteram apenas as cores do tema NETRUNNER, "
            "mantendo a estética cyberpunk original.",
            font=fonte_mono(8),
        ).grid(row=1, column=0, padx=12, pady=(0, 6), sticky="w")
        self.frame_cores = ctk.CTkFrame(cores_card, fg_color="transparent")
        self.frame_cores.grid(row=2, column=0, padx=8, pady=(0, 8), sticky="ew")
        for col in range(3):
            self.frame_cores.grid_columnconfigure(col, weight=1)

        self.frame_temas = ctk.CTkFrame(self, fg_color="transparent")
        self.frame_temas.grid(row=2, column=0, sticky="ew")
        self.frame_temas.grid_columnconfigure(0, weight=1)

    def atualizar(self) -> None:
        self.lbl_tema_status.configure(text="")
        self._render_cores()
        self._render_temas()

    def _preview_image(self, arquivo: str) -> ctk.CTkImage | None:
        caminho = PASTA_PREVIEWS / str(arquivo or "")
        if not caminho.exists():
            return None
        chave = str(caminho)
        if chave not in self._previews:
            try:
                img = Image.open(caminho).convert("RGB")
                self._previews[chave] = ctk.CTkImage(light_image=img, dark_image=img, size=(180, 112))
            except Exception:
                return None
        return self._previews[chave]

    def _render_cores(self) -> None:
        for filho in list(self.frame_cores.winfo_children()):
            try:
                filho.destroy()
            except Exception:
                pass
        tema_ativo = tema_ativo_id()
        cor_ativa = cor_netrunner_ativa() if tema_ativo == "netrunner" else ""
        for idx, cor in enumerate(listar_cores_netrunner()):
            esta_ativo = tema_ativo == "netrunner" and cor["id"] == cor_ativa
            paleta = cor.get("paleta") or {}
            card = ctk.CTkFrame(
                self.frame_cores,
                fg_color=CP_PANEL,
                corner_radius=TEMA_RAIO_CARD,
                border_width=1,
                border_color=CP_AQUA if esta_ativo else CP_BORDER,
            )
            card.grid(row=idx // 3, column=idx % 3, padx=4, pady=4, sticky="nsew")
            card.grid_columnconfigure(0, weight=1)
            swatches = ctk.CTkFrame(card, fg_color="transparent")
            swatches.grid(row=0, column=0, padx=8, pady=(8, 2), sticky="w")
            for i, chave in enumerate(("black", "crimson", "yellow", "aqua", "surface_alt")):
                ctk.CTkFrame(
                    swatches, width=16, height=16, fg_color=str(paleta.get(chave) or CP_BLACK),
                    border_width=1, border_color=CP_BORDER, corner_radius=min(4, TEMA_RAIO_CARD),
                ).grid(row=0, column=i, padx=(0, 3))
            ctk.CTkLabel(
                card, text=cor["nome"], font=fonte_display(9), text_color=CP_TEXT, anchor="w",
            ).grid(row=1, column=0, padx=8, sticky="w")
            self._label_wrap(card, str(cor.get("descricao") or ""), font=fonte_mono(7)).grid(
                row=2, column=0, padx=8, pady=(0, 4), sticky="nw",
            )
            if esta_ativo:
                ctk.CTkButton(
                    card, text="COR ATIVA", height=26, corner_radius=TEMA_RAIO_BOTAO,
                    state="disabled", fg_color=CP_PANEL, border_width=1, border_color=CP_BORDER,
                    text_color=CP_GREEN, font=fonte_display(8),
                ).grid(row=3, column=0, padx=8, pady=(0, 8), sticky="ew")
            else:
                ctk.CTkButton(
                    card, text="APLICAR COR", height=26, corner_radius=TEMA_RAIO_BOTAO,
                    fg_color=CP_PANEL, hover_color=CP_CARD_HOVER, border_width=1,
                    border_color=CP_AQUA, text_color=CP_AQUA, font=fonte_display(8),
                    command=lambda cid=cor["id"]: self._aplicar_cor(cid),
                ).grid(row=3, column=0, padx=8, pady=(0, 8), sticky="ew")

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
                corner_radius=TEMA_RAIO_CARD,
                border_width=1,
                border_color=CP_AQUA if esta_ativo else CP_BORDER,
            )
            card.grid(row=idx, column=0, padx=2, pady=4, sticky="ew")
            card.grid_columnconfigure(1, weight=1)
            preview = self._preview_image(str(tema.get("preview") or ""))
            if preview is not None:
                ctk.CTkLabel(card, text="", image=preview).grid(
                    row=0, column=0, rowspan=2, padx=(8, 10), pady=8, sticky="w",
                )
            else:
                paleta = tema.get("paleta") or {}
                swatches = ctk.CTkFrame(card, fg_color="transparent")
                swatches.grid(row=0, column=0, rowspan=2, padx=(8, 8), pady=8, sticky="w")
                for i, chave in enumerate(("black", "crimson", "yellow", "aqua", "surface_alt")):
                    ctk.CTkFrame(
                        swatches, width=18, height=18, fg_color=str(paleta.get(chave) or CP_BLACK),
                        border_width=1, border_color=CP_BORDER, corner_radius=0,
                    ).grid(row=0, column=i, padx=(0, 3))
            nome = tema["nome"] + ("  //  PADRÃO" if tema.get("padrao") else "")
            ctk.CTkLabel(
                card, text=nome, font=fonte_display(11), text_color=CP_TEXT, anchor="w",
            ).grid(row=0, column=1, pady=(8, 0), sticky="sw")
            self._label_wrap(card, str(tema.get("descricao") or ""), font=fonte_mono(8)).grid(
                row=1, column=1, pady=(0, 8), sticky="nw",
            )
            if esta_ativo:
                ctk.CTkButton(
                    card, text="ATIVO", width=94, height=30, corner_radius=TEMA_RAIO_BOTAO,
                    state="disabled", fg_color=CP_PANEL, border_width=1, border_color=CP_BORDER,
                    text_color=CP_GREEN, font=fonte_display(9),
                ).grid(row=0, column=2, rowspan=2, padx=(6, 8), pady=8)
            else:
                ctk.CTkButton(
                    card, text="APLICAR", width=94, height=30, corner_radius=TEMA_RAIO_BOTAO,
                    fg_color=CP_PANEL, hover_color=CP_CARD_HOVER, border_width=1,
                    border_color=CP_AQUA, text_color=CP_AQUA, font=fonte_display(9),
                    command=lambda tid=tema["id"]: self._aplicar(tid),
                ).grid(row=0, column=2, rowspan=2, padx=(6, 8), pady=8)

    def _pedir_reinicio(self, mensagem: str) -> None:
        self.lbl_tema_status.configure(text=mensagem, text_color=CP_AQUA)
        iniciar = getattr(self.app, "reiniciar_para_aplicar_tema", None)
        if callable(iniciar):
            try:
                iniciar()
            except Exception:
                pass

    def _aplicar_cor(self, cor_id: str) -> None:
        try:
            tema = definir_cor_netrunner(cor_id)
        except Exception as exc:
            self.lbl_tema_status.configure(text=f"Falha ao salvar cor: {exc}", text_color=CP_CRIMSON)
            return
        nome_cor = next((c["nome"] for c in listar_cores_netrunner() if c["id"] == cor_id), cor_id)
        self._render_cores()
        self._render_temas()
        self._pedir_reinicio(f"Cor {nome_cor} do tema {tema['nome']} salva. Reiniciando o Terminal Neural...")

    def _aplicar(self, tema_id: str) -> None:
        try:
            tema = definir_tema(tema_id)
        except Exception as exc:
            self.lbl_tema_status.configure(text=f"Falha ao salvar tema: {exc}", text_color=CP_CRIMSON)
            return
        self._render_cores()
        self._render_temas()
        self._pedir_reinicio(f"Tema {tema['nome']} salvo. Reiniciando o Terminal Neural...")
