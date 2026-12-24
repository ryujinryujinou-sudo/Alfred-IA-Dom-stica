import os
import json
import shutil
import datetime
import threading
from typing import Dict, Any, List
import customtkinter as ctk

import caminhos_alfred as _cam
from caminhos_alfred import resolver_caminho_projeto
from ferramentas_alfred import MODELO_TEXTO, KEEP_ALIVE_PADRAO, OPCOES_CODIGO, chat_ollama_seguro
from auto_evolucao import GerenciadorAutoEvolucao, ResultadoAutoevolucao

from tema_netrunner import (
    CP_BLACK, CP_CRIMSON, CP_MAROON, CP_YELLOW, CP_AQUA,
    CP_CRIMSON_HOVER, CP_CRIMSON_DARK, CP_YELLOW_HOVER, CP_AQUA_HOVER, CP_CARD_HOVER,
    CP_BG_DARK, CP_PANEL, CP_CARD, CP_BORDER, CP_CYAN, CP_MAGENTA, CP_GREEN, CP_TEXT, CP_MUTED,
    FONTE_MONO, FONTE_DISPLAY, fonte_display, fonte_mono,
    avatar_ctk, avatar_pil, avatar_arquivo, garantir_fontes_instaladas, ARQUIVO_AVATAR,
    CP_TEXTO_DESTAQUE, CP_TEXTO_AQUA, cor_texto_sobre, TEMA_RAIO_CARD,
)


class PopupDependenciaAutoEvolucao(ctk.CTkToplevel):
    """
    Pop-up modal estilo NETRUNNER OS que aparece quando uma autoimplementação
    exige a instalação de bibliotecas externas:
    - Exibe a argumentação técnica do ALFRED justificando o motivo da instalação
    - Fornece o comando bash exato pronto para copiar ou executar
    - Permite revalidar e aplicar o patch assim que o pacote for instalado
    """

    def __init__(
        self,
        master,
        sugestao_id: str,
        titulo: str,
        arquivo_alvo: str,
        pacotes: List[str],
        comando_bash: str,
        argumento_alfred: str,
        on_confirmar_instalado,
        on_cancelar,
    ):
        super().__init__(master)
        self.title("ALFRED NETRUNNER OS // AUTORIZAÇÃO DE DEPENDÊNCIA EXTERNA")
        self.geometry("760x540")
        self.minsize(680, 480)
        self.configure(fg_color=CP_BG_DARK)
        self.comando_bash = comando_bash
        self._on_confirmar_instalado = on_confirmar_instalado
        self._on_cancelar = on_cancelar
        self._finalizado = False

        self.transient(master.winfo_toplevel())
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self._cancelar)

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        header = ctk.CTkFrame(self, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=2, border_color=CP_YELLOW)
        header.grid(row=0, column=0, padx=16, pady=(16, 10), sticky="ew")
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header,
            text="// PROTOCOLO DE AUTOIMPLEMENTAÇÃO :: DEPENDÊNCIA EXIGIDA",
            font=fonte_display(13),
            text_color=CP_YELLOW,
        ).grid(row=0, column=0, padx=14, pady=(10, 2), sticky="w")

        ctk.CTkLabel(
            header,
            text=f"Sugestão #{sugestao_id}: {titulo}  •  Alvo: {arquivo_alvo}",
            font=(FONTE_MONO, 11),
            text_color=CP_CYAN,
            wraplength=520,
            justify="left",
        ).grid(row=1, column=0, padx=14, pady=(0, 10), sticky="w")

        box_pkg = ctk.CTkFrame(self, fg_color=CP_PANEL, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_MAGENTA)
        box_pkg.grid(row=1, column=0, padx=16, pady=(0, 10), sticky="ew")
        ctk.CTkLabel(
            box_pkg,
            text=f"// PACOTE(S) REQUERIDO(S):  {', '.join(pacotes)}",
            font=fonte_display(12),
            text_color=CP_MAGENTA,
        ).pack(anchor="w", padx=14, pady=8)

        box_arg = ctk.CTkFrame(self, fg_color=CP_PANEL, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_CYAN)
        box_arg.grid(row=2, column=0, padx=16, pady=(0, 10), sticky="nsew")
        box_arg.grid_columnconfigure(0, weight=1)
        box_arg.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(
            box_arg,
            text="// ARGUMENTAÇÃO TÉCNICA DO ALFRED NETRUNNER OS:",
            font=fonte_display(11),
            text_color=CP_CYAN,
        ).grid(row=0, column=0, padx=12, pady=(8, 4), sticky="w")

        txt_arg = ctk.CTkTextbox(
            box_arg,
            wrap="word",
            font=(FONTE_MONO, 12),
            fg_color=CP_BG_DARK,
            text_color=CP_TEXT,
            border_width=1,
            border_color=CP_BORDER,
        )
        txt_arg.grid(row=1, column=0, padx=12, pady=(0, 10), sticky="nsew")
        txt_arg.insert("1.0", argumento_alfred)
        txt_arg.configure(state="disabled")

        box_cmd = ctk.CTkFrame(self, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_GREEN)
        box_cmd.grid(row=3, column=0, padx=16, pady=(0, 12), sticky="ew")
        box_cmd.grid_columnconfigure(0, weight=1)

        topo_cmd = ctk.CTkFrame(box_cmd, fg_color="transparent")
        topo_cmd.grid(row=0, column=0, padx=12, pady=(8, 4), sticky="ew")
        topo_cmd.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            topo_cmd,
            text="$ COMANDO BASH EXATO PARA INSTALAÇÃO:",
            font=(FONTE_MONO, 11, "bold"),
            text_color=CP_GREEN,
        ).grid(row=0, column=0, sticky="w")

        self.lbl_copiado = ctk.CTkLabel(
            topo_cmd,
            text="",
            font=(FONTE_MONO, 10, "bold"),
            text_color=CP_YELLOW,
        )
        self.lbl_copiado.grid(row=0, column=1, sticky="e")

        linha_cmd = ctk.CTkFrame(box_cmd, fg_color="transparent")
        linha_cmd.grid(row=1, column=0, padx=12, pady=(0, 10), sticky="ew")
        linha_cmd.grid_columnconfigure(0, weight=1)

        self.entry_cmd = ctk.CTkEntry(
            linha_cmd,
            font=(FONTE_MONO, 11, "bold"),
            fg_color=CP_BG_DARK,
            border_color=CP_GREEN,
            text_color=CP_YELLOW,
            height=34,
        )
        self.entry_cmd.insert(0, comando_bash)
        self.entry_cmd.configure(state="readonly")
        self.entry_cmd.grid(row=0, column=0, padx=(0, 8), sticky="ew")

        ctk.CTkButton(
            linha_cmd,
            text="COPIAR BASH",
            width=135,
            height=34,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_CYAN,
            text_color=CP_TEXTO_AQUA,
            font=(FONTE_MONO, 11, "bold"),
            command=self._copiar_comando,
        ).grid(row=0, column=1, sticky="e")

        rodape = ctk.CTkFrame(self, fg_color="transparent")
        rodape.grid(row=4, column=0, padx=16, pady=(0, 16), sticky="ew")

        ctk.CTkButton(
            rodape,
            text="VALIDAR & APLICAR PATCH",
            height=36,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_GREEN,
            hover_color=CP_AQUA_HOVER,
            text_color=cor_texto_sobre(CP_GREEN),
            font=(FONTE_MONO, 11, "bold"),
            command=self._confirmar,
        ).pack(side="left", padx=(0, 10))

        ctk.CTkButton(
            rodape,
            text="ADIAR / CANCELAR",
            width=165,
            height=36,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_MAGENTA,
            text_color=CP_YELLOW,
            font=(FONTE_MONO, 11, "bold"),
            command=self._cancelar,
        ).pack(side="right")

    def _copiar_comando(self):
        try:
            self.clipboard_clear()
            self.clipboard_append(self.comando_bash)
            self.update()
            self.lbl_copiado.configure(text="[COPIADO PARA ÁREA DE TRANSFERÊNCIA]")
        except Exception:
            self.lbl_copiado.configure(text="[SELECIONE E COPIE COM CTRL+C]")

    def _confirmar(self):
        if self._finalizado:
            return
        self._finalizado = True
        self.grab_release()
        self.destroy()
        if callable(self._on_confirmar_instalado):
            self._on_confirmar_instalado()

    def _cancelar(self):
        if self._finalizado:
            return
        self._finalizado = True
        self.grab_release()
        self.destroy()
        if callable(self._on_cancelar):
            self._on_cancelar()


class PainelPatchesUI(ctk.CTkFrame):
    def __init__(self, master, pasta_base: str = "", **kwargs):
        super().__init__(master, fg_color=CP_PANEL, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER, **kwargs)
        self.pasta_base = pasta_base or str(_cam.PASTA_BASE)
        self.arquivo_patches = str(_cam.ARQUIVO_PATCHES)
        self.arquivo_sugestoes = str(_cam.ARQUIVO_SUGESTOES)
        self.pasta_backups = str(_cam.PASTA_BACKUPS)
        self.arquivo_licoes = str(getattr(_cam, "ARQUIVO_LICOES", os.path.join(self.pasta_base, "dados", "licoes_alfred.json")))
        self.gerenciador_evolucao = GerenciadorAutoEvolucao(
            pasta_base=self.pasta_base,
            pasta_backups=self.pasta_backups,
            arquivo_licoes=self.arquivo_licoes,
        )
        self._ocupado = False
        self.subaba_atual = "patches"

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        header = ctk.CTkFrame(self, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_YELLOW)
        header.grid(row=0, column=0, padx=10, pady=(10, 6), sticky="ew")
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header,
            text="// AUTO-EVOLUÇÃO BLINDADA :: PATCHES & LIÇÕES",
            font=fonte_display(11),
            text_color=CP_YELLOW,
        ).grid(row=0, column=0, padx=10, pady=6, sticky="w")

        self.lbl_status_patches = ctk.CTkLabel(
            header,
            text="[ESCUDO AST + GUARDIÃO DE DEPENDÊNCIAS ATIVO]",
            font=(FONTE_MONO, 9, "bold"),
            text_color=CP_GREEN,
        )
        self.lbl_status_patches.grid(row=0, column=1, padx=(4, 10), pady=6, sticky="e")

        barra_abas = ctk.CTkFrame(self, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER)
        barra_abas.grid(row=1, column=0, padx=10, pady=(0, 6), sticky="ew")
        barra_abas.grid_columnconfigure(0, weight=3, uniform="subabas")
        barra_abas.grid_columnconfigure(1, weight=4, uniform="subabas")
        barra_abas.grid_columnconfigure(2, weight=3, uniform="subabas")
        barra_abas.grid_columnconfigure(3, weight=0)

        self.btn_aba_patches = ctk.CTkButton(
            barra_abas,
            text="PATCHES APLICADOS",
            width=10,
            height=30,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_YELLOW,
            text_color=CP_TEXTO_DESTAQUE,
            font=(FONTE_MONO, 10, "bold"),
            command=lambda: self._alternar_subaba("patches"),
        )
        self.btn_aba_patches.grid(row=0, column=0, padx=(8, 4), pady=6, sticky="ew")

        self.btn_aba_sugestoes = ctk.CTkButton(
            barra_abas,
            text="SUGESTÕES DE MELHORIA",
            width=10,
            height=30,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_PANEL,
            border_width=1,
            border_color=CP_CYAN,
            text_color=CP_CYAN,
            font=(FONTE_MONO, 10, "bold"),
            command=lambda: self._alternar_subaba("sugestoes"),
        )
        self.btn_aba_sugestoes.grid(row=0, column=1, padx=(0, 4), pady=6, sticky="ew")

        self.btn_aba_licoes = ctk.CTkButton(
            barra_abas,
            text="LIÇÕES DE ERROS",
            width=10,
            height=30,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_PANEL,
            border_width=1,
            border_color=CP_GREEN,
            text_color=CP_GREEN,
            font=(FONTE_MONO, 10, "bold"),
            command=lambda: self._alternar_subaba("licoes"),
        )
        self.btn_aba_licoes.grid(row=0, column=2, padx=(0, 4), pady=6, sticky="ew")

        ctk.CTkButton(
            barra_abas,
            text=">> ATUALIZAR",
            width=102,
            height=30,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_CYAN,
            text_color=CP_TEXTO_AQUA,
            font=(FONTE_MONO, 10, "bold"),
            command=self.atualizar_dados,
        ).grid(row=0, column=3, padx=(0, 8), pady=6)

        self.sub_container = ctk.CTkFrame(self, fg_color="transparent")
        self.sub_container.grid(row=2, column=0, padx=10, pady=(0, 8), sticky="nsew")
        self.sub_container.grid_columnconfigure(0, weight=1)
        self.sub_container.grid_rowconfigure(0, weight=1)

        self.frame_patches = self._montar_subaba_patches()
        self.frame_sugestoes = self._montar_subaba_sugestoes()
        self.frame_licoes = self._montar_subaba_licoes()

        self.frame_patches.grid(row=0, column=0, sticky="nsew")
        self.frame_sugestoes.grid(row=0, column=0, sticky="nsew")
        self.frame_licoes.grid(row=0, column=0, sticky="nsew")
        self._alternar_subaba("patches")

    def _alternar_subaba(self, sub: str):
        self.subaba_atual = sub
        self.btn_aba_patches.configure(
            fg_color=CP_YELLOW if sub == "patches" else CP_PANEL,
            text_color=CP_TEXTO_DESTAQUE if sub == "patches" else CP_YELLOW,
            border_width=0 if sub == "patches" else 1,
            border_color=CP_YELLOW,
        )
        self.btn_aba_sugestoes.configure(
            fg_color=CP_CYAN if sub == "sugestoes" else CP_PANEL,
            text_color=CP_TEXTO_AQUA if sub == "sugestoes" else CP_CYAN,
            border_width=0 if sub == "sugestoes" else 1,
            border_color=CP_CYAN,
        )
        self.btn_aba_licoes.configure(
            fg_color=CP_GREEN if sub == "licoes" else CP_PANEL,
            text_color=cor_texto_sobre(CP_GREEN) if sub == "licoes" else CP_GREEN,
            border_width=0 if sub == "licoes" else 1,
            border_color=CP_GREEN,
        )
        if sub == "patches":
            self.frame_patches.tkraise()
        elif sub == "sugestoes":
            self.frame_sugestoes.tkraise()
        else:
            self.frame_licoes.tkraise()
        self.atualizar_dados()

    def _montar_subaba_patches(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.sub_container, fg_color=CP_BG_DARK, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=1)

        barra = ctk.CTkFrame(frame, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER)
        barra.grid(row=0, column=0, padx=10, pady=(10, 8), sticky="ew")

        self.entry_filtro_patch = ctk.CTkEntry(
            barra,
            placeholder_text="Filtrar patch por ID, arquivo ou descrição...",
            width=140,
            font=(FONTE_MONO, 10),
            fg_color=CP_BG_DARK,
            border_color=CP_BORDER,
            text_color=CP_TEXT,
        )
        self.entry_filtro_patch.pack(side="left", fill="x", expand=True, padx=(8, 6), pady=8)
        self.entry_filtro_patch.bind("<Return>", lambda e: self.atualizar_dados())

        ctk.CTkButton(
            barra,
            text="FILTRAR",
            width=88,
            height=30,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_CYAN,
            text_color=CP_TEXTO_AQUA,
            font=(FONTE_MONO, 11, "bold"),
            command=self.atualizar_dados,
        ).pack(side="left", padx=(0, 6), pady=8)

        self.lbl_total_patches = ctk.CTkLabel(
            barra, text="PATCHES: 0", font=(FONTE_MONO, 10, "bold"), text_color=CP_YELLOW
        )
        self.lbl_total_patches.pack(side="right", padx=12)

        self.scroll_patches = ctk.CTkScrollableFrame(
            frame, fg_color="#000000", corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER
        )
        self.scroll_patches.grid(row=1, column=0, padx=10, pady=(0, 10), sticky="nsew")
        self.scroll_patches.grid_columnconfigure(0, weight=1)
        return frame

    def _montar_subaba_sugestoes(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.sub_container, fg_color=CP_BG_DARK, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=1)

        barra = ctk.CTkFrame(frame, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER)
        barra.grid(row=0, column=0, padx=10, pady=(10, 8), sticky="ew")

        self.combo_filtro_sug = ctk.CTkComboBox(
            barra,
            values=["Pendentes", "Todas", "Implementadas", "Descartadas"],
            width=155,
            font=(FONTE_MONO, 11),
            fg_color=CP_BG_DARK,
            border_color=CP_YELLOW,
            button_color=CP_YELLOW,
            text_color=CP_TEXT,
            command=lambda _: self.atualizar_dados(),
        )
        self.combo_filtro_sug.set("Pendentes")
        self.combo_filtro_sug.pack(side="left", padx=(8, 6), pady=8)

        self.entry_filtro_sug = ctk.CTkEntry(
            barra,
            placeholder_text="Buscar sugestão por ID, título ou detalhes...",
            font=(FONTE_MONO, 11),
            fg_color=CP_BG_DARK,
            border_color=CP_BORDER,
            text_color=CP_TEXT,
        )
        self.entry_filtro_sug.pack(side="left", fill="x", expand=True, padx=(0, 6), pady=8)
        self.entry_filtro_sug.bind("<Return>", lambda e: self.atualizar_dados())

        self.lbl_total_sugestoes = ctk.CTkLabel(
            barra, text="SUGESTÕES: 0", font=(FONTE_MONO, 11, "bold"), text_color=CP_CYAN
        )
        self.lbl_total_sugestoes.pack(side="right", padx=12)

        self.scroll_sugestoes = ctk.CTkScrollableFrame(
            frame, fg_color="#000000", corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER
        )
        self.scroll_sugestoes.grid(row=1, column=0, padx=10, pady=(0, 10), sticky="nsew")
        self.scroll_sugestoes.grid_columnconfigure(0, weight=1)
        return frame

    def _montar_subaba_licoes(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.sub_container, fg_color=CP_BG_DARK, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=1)

        barra = ctk.CTkFrame(frame, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER)
        barra.grid(row=0, column=0, padx=10, pady=(10, 8), sticky="ew")

        ctk.CTkLabel(
            barra,
            text="Causas raiz e regras deduplicadas injetadas automaticamente nos prompts de auto-evolução",
            font=(FONTE_MONO, 10),
            text_color=CP_TEXT,
            wraplength=480,
            justify="left",
        ).pack(side="left", padx=8, pady=6)

        self.lbl_total_licoes = ctk.CTkLabel(
            barra, text="LIÇÕES: 0", font=(FONTE_MONO, 11, "bold"), text_color=CP_GREEN
        )
        self.lbl_total_licoes.pack(side="right", padx=12)

        self.scroll_licoes = ctk.CTkScrollableFrame(
            frame, fg_color="#000000", corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER
        )
        self.scroll_licoes.grid(row=1, column=0, padx=10, pady=(0, 10), sticky="nsew")
        self.scroll_licoes.grid_columnconfigure(0, weight=1)
        return frame

    def _ler_lista(self, caminho: str) -> List[Dict[str, Any]]:
        if not os.path.exists(caminho):
            return []
        try:
            with open(caminho, "r", encoding="utf-8") as f:
                dados = json.load(f)
            return dados if isinstance(dados, list) else []
        except Exception:
            return []

    def _salvar_lista(self, caminho: str, dados: List[Dict[str, Any]]) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(caminho)), exist_ok=True)
        with open(caminho, "w", encoding="utf-8") as f:
            json.dump(dados, f, ensure_ascii=False, indent=2)

    def _limpar_container(self, widget: ctk.CTkScrollableFrame):
        for filho in widget.winfo_children():
            filho.destroy()

    def atualizar_dados(self):
        patches = self._ler_lista(self.arquivo_patches)
        sugestoes = self._ler_lista(self.arquivo_sugestoes)
        licoes = self._ler_lista(self.arquivo_licoes)
        pendentes = [s for s in sugestoes if str(s.get("status", "pendente")).lower() == "pendente"]

        self.lbl_total_patches.configure(text=f"PATCHES: {len(patches)}")
        self.lbl_total_sugestoes.configure(text=f"PENDENTES: {len(pendentes)} / TOTAL: {len(sugestoes)}")
        if hasattr(self, "lbl_total_licoes"):
            self.lbl_total_licoes.configure(text=f"LIÇÕES: {len(licoes)}")

        self._renderizar_cartoes_patches(patches)
        self._renderizar_cartoes_sugestoes(sugestoes)
        if hasattr(self, "scroll_licoes"):
            self._renderizar_cartoes_licoes(licoes)

    def _renderizar_cartoes_licoes(self, licoes: List[Dict[str, Any]]):
        self._limpar_container(self.scroll_licoes)
        itens = list(reversed(licoes))
        if not itens:
            ctk.CTkLabel(
                self.scroll_licoes,
                text="Nenhuma falha de autoimplementação registrada ainda.",
                font=(FONTE_MONO, 12),
                text_color=CP_MUTED,
            ).grid(row=0, column=0, padx=12, pady=16, sticky="w")
            return

        for idx, l in enumerate(itens):
            oc = int(l.get("ocorrencias", 1))
            tag_oc = f"  •  OCORRÊNCIAS: {oc}x" if oc > 1 else ""
            card = ctk.CTkFrame(
                self.scroll_licoes, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_GREEN
            )
            card.grid(row=idx, column=0, padx=6, pady=6, sticky="ew")
            card.grid_columnconfigure(0, weight=1)

            ctk.CTkLabel(
                card,
                text=f"LIÇÃO #{l.get('id', '?')}  •  [{l.get('categoria', 'GERAL')}]{tag_oc}  •  {l.get('arquivo', '')}  •  {l.get('data', '')}",
                font=(FONTE_MONO, 11, "bold"),
                text_color=CP_YELLOW,
            ).grid(row=0, column=0, padx=12, pady=(8, 2), sticky="w")

            ctk.CTkLabel(
                card,
                text=f"Erro bloqueado: {l.get('erro_detectado', '')}",
                font=(FONTE_MONO, 10),
                text_color=CP_MAGENTA,
                wraplength=520,
                justify="left",
            ).grid(row=1, column=0, padx=12, pady=(0, 2), sticky="w")

            if l.get("causa_raiz"):
                ctk.CTkLabel(
                    card,
                    text=f"Causa raiz: {l.get('causa_raiz', '')}",
                    font=(FONTE_MONO, 10),
                    text_color=CP_CYAN,
                    wraplength=520,
                    justify="left",
                ).grid(row=2, column=0, padx=12, pady=(0, 2), sticky="w")

            ctk.CTkLabel(
                card,
                text=f"Regra aprendida: {l.get('regra_aprendida', '')}",
                font=(FONTE_MONO, 11),
                text_color=CP_TEXT,
                wraplength=520,
                justify="left",
            ).grid(row=3, column=0, padx=12, pady=(0, 8), sticky="w")

    def _renderizar_cartoes_patches(self, patches: List[Dict[str, Any]]):
        self._limpar_container(self.scroll_patches)
        filtro = self.entry_filtro_patch.get().strip().lower() if hasattr(self, "entry_filtro_patch") else ""

        itens = list(reversed(patches))
        if filtro:
            itens = [
                p for p in itens
                if filtro in str(p.get("id", "")).lower()
                or filtro in str(p.get("arquivo", "")).lower()
                or filtro in str(p.get("descricao", "")).lower()
            ]

        if not itens:
            ctk.CTkLabel(
                self.scroll_patches,
                text="Nenhum patch encontrado para este filtro.",
                font=(FONTE_MONO, 12),
                text_color=CP_MUTED,
            ).grid(row=0, column=0, padx=12, pady=16, sticky="w")
            return

        for idx, p in enumerate(itens):
            pid = p.get("id", "?")
            arq = p.get("arquivo", "desconhecido")
            desc = p.get("descricao", "")
            data = p.get("data", "")
            status = str(p.get("status", "ativo")).lower()
            diff = p.get("diff", "")

            cor_borda = CP_GREEN if status == "ativo" else CP_MUTED
            cor_status = CP_GREEN if status == "ativo" else CP_YELLOW

            card = ctk.CTkFrame(
                self.scroll_patches, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=cor_borda
            )
            card.grid(row=idx, column=0, padx=6, pady=6, sticky="ew")
            card.grid_columnconfigure(0, weight=1)

            topo = ctk.CTkFrame(card, fg_color="transparent")
            topo.grid(row=0, column=0, padx=12, pady=(10, 4), sticky="ew")
            topo.grid_columnconfigure(0, weight=1)

            ctk.CTkLabel(
                topo,
                text=f"PATCH #{pid}  •  {arq}  •  {data}",
                font=(FONTE_MONO, 12, "bold"),
                text_color=CP_YELLOW,
            ).grid(row=0, column=0, sticky="w")

            ctk.CTkLabel(
                topo,
                text=f"[{status.upper()}]",
                font=(FONTE_MONO, 11, "bold"),
                text_color=cor_status,
            ).grid(row=0, column=1, padx=(8, 10), sticky="e")

            pode_reverter = status == "ativo"
            btn_rev = ctk.CTkButton(
                topo,
                text="REVERTER PATCH" if pode_reverter else "REVERTIDO",
                width=145,
                height=28,
                corner_radius=TEMA_RAIO_CARD,
                fg_color=CP_MAGENTA if pode_reverter else CP_PANEL,
                text_color=CP_YELLOW if pode_reverter else CP_MUTED,
                state="normal" if pode_reverter else "disabled",
                font=(FONTE_MONO, 10, "bold"),
                command=lambda target_id=pid: self._reverter_patch_por_id(target_id),
            )
            btn_rev.grid(row=0, column=2, sticky="e")

            ctk.CTkLabel(
                card,
                text=f"Descrição: {desc}",
                font=(FONTE_MONO, 11),
                text_color=CP_TEXT,
                wraplength=520,
                justify="left",
            ).grid(row=1, column=0, padx=12, pady=(0, 8), sticky="w")

            if diff:
                linhas_diff = diff.splitlines()[:18]
                box_diff = ctk.CTkTextbox(
                    card,
                    height=115,
                    wrap="none",
                    font=(FONTE_MONO, 10),
                    fg_color=CP_BG_DARK,
                    text_color=CP_CYAN,
                    border_width=1,
                    border_color=CP_BORDER,
                )
                box_diff.grid(row=2, column=0, padx=12, pady=(0, 10), sticky="ew")
                box_diff.insert("1.0", "\n".join(linhas_diff))
                box_diff.configure(state="disabled")

    def _renderizar_cartoes_sugestoes(self, sugestoes: List[Dict[str, Any]]):
        self._limpar_container(self.scroll_sugestoes)
        filtro_status = self.combo_filtro_sug.get().lower() if hasattr(self, "combo_filtro_sug") else "pendentes"
        filtro_txt = self.entry_filtro_sug.get().strip().lower() if hasattr(self, "entry_filtro_sug") else ""

        itens = list(reversed(sugestoes))
        if filtro_status != "todas":
            alvo_st = filtro_status.rstrip("s")
            if filtro_status == "implementadas":
                alvo_st = "implementada"
            elif filtro_status == "descartadas":
                alvo_st = "descartada"
            elif filtro_status == "pendentes":
                alvo_st = "pendente"
            itens = [s for s in itens if str(s.get("status", "pendente")).lower() == alvo_st]

        if filtro_txt:
            itens = [
                s for s in itens
                if filtro_txt in str(s.get("id", "")).lower()
                or filtro_txt in str(s.get("titulo") or s.get("descricao") or "").lower()
                or filtro_txt in str(s.get("detalhes") or s.get("motivo") or s.get("impacto") or "").lower()
            ]

        if not itens:
            ctk.CTkLabel(
                self.scroll_sugestoes,
                text="Nenhuma sugestão corresponde ao filtro selecionado.",
                font=(FONTE_MONO, 12),
                text_color=CP_MUTED,
            ).grid(row=0, column=0, padx=12, pady=16, sticky="w")
            return

        for idx, s in enumerate(itens):
            sid = s.get("id", "?")
            titulo = s.get("titulo") or s.get("descricao") or f"Sugestão #{sid}"
            detalhe = s.get("detalhes") or s.get("motivo") or s.get("impacto") or ""
            arq_padrao = s.get("arquivo") or s.get("alvo") or s.get("arquivo_alvo") or "nucleo/ferramentas_alfred.py"
            status = str(s.get("status", "pendente")).lower()

            cor_borda = CP_CYAN if status == "pendente" else (CP_GREEN if status == "implementada" else CP_MUTED)
            cor_status = CP_YELLOW if status == "pendente" else (CP_GREEN if status == "implementada" else CP_MAGENTA)

            card = ctk.CTkFrame(
                self.scroll_sugestoes, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=cor_borda
            )
            card.grid(row=idx, column=0, padx=6, pady=6, sticky="ew")
            card.grid_columnconfigure(0, weight=1)

            topo = ctk.CTkFrame(card, fg_color="transparent")
            topo.grid(row=0, column=0, padx=12, pady=(10, 4), sticky="ew")
            topo.grid_columnconfigure(0, weight=1)

            ctk.CTkLabel(
                topo,
                text=f"SUGESTÃO #{sid}  •  {titulo}",
                font=(FONTE_MONO, 12, "bold"),
                text_color=CP_CYAN,
                wraplength=460,
                justify="left",
            ).grid(row=0, column=0, sticky="w")

            ctk.CTkLabel(
                topo,
                text=f"[{status.upper()}]",
                font=(FONTE_MONO, 11, "bold"),
                text_color=cor_status,
            ).grid(row=0, column=1, padx=(8, 0), sticky="e")

            if detalhe:
                ctk.CTkLabel(
                    card,
                    text=f"Detalhes: {detalhe}",
                    font=(FONTE_MONO, 11),
                    text_color=CP_TEXT,
                    wraplength=520,
                    justify="left",
                ).grid(row=1, column=0, padx=12, pady=(0, 6), sticky="w")

            rodape = ctk.CTkFrame(card, fg_color="transparent")
            rodape.grid(row=2, column=0, padx=12, pady=(0, 10), sticky="ew")

            ctk.CTkLabel(
                rodape,
                text="Arquivo alvo:",
                font=(FONTE_MONO, 10, "bold"),
                text_color=CP_MUTED,
            ).pack(side="left", padx=(0, 6))

            entry_arq = ctk.CTkEntry(
                rodape,
                width=120,
                height=28,
                font=(FONTE_MONO, 10),
                fg_color=CP_BG_DARK,
                border_color=CP_BORDER,
                text_color=CP_TEXT,
            )
            entry_arq.insert(0, arq_padrao)
            entry_arq.pack(side="left", fill="x", expand=True, padx=(0, 8))

            is_pendente = status == "pendente" and not self._ocupado

            ctk.CTkButton(
                rodape,
                text="APROVAR & AUTOIMPLEMENTAR",
                width=196,
                height=28,
                corner_radius=TEMA_RAIO_CARD,
                fg_color=CP_GREEN if is_pendente else CP_PANEL,
                text_color=cor_texto_sobre(CP_GREEN) if is_pendente else CP_MUTED,
                state="normal" if is_pendente else "disabled",
                font=(FONTE_MONO, 10, "bold"),
                command=lambda target_id=sid, w_arq=entry_arq: self._aprovar_e_autoimplementar_por_id(
                    target_id, w_arq.get().strip()
                ),
            ).pack(side="left", padx=(0, 6))

            ctk.CTkButton(
                rodape,
                text="DESCARTAR",
                width=100,
                height=28,
                corner_radius=TEMA_RAIO_CARD,
                fg_color=CP_MAGENTA if is_pendente else CP_PANEL,
                text_color=CP_YELLOW if is_pendente else CP_MUTED,
                state="normal" if is_pendente else "disabled",
                font=(FONTE_MONO, 10, "bold"),
                command=lambda target_id=sid: self._descartar_sugestao_por_id(target_id),
            ).pack(side="left")

    def _descartar_sugestao_por_id(self, target_id: Any):
        raw_id = str(target_id)
        sugestoes = self._ler_lista(self.arquivo_sugestoes)
        for s in sugestoes:
            if str(s.get("id")) == raw_id:
                s["status"] = "descartada"
                s["atualizado_em"] = datetime.datetime.now().strftime("%d/%m/%Y %H:%M:%S")
                break
        self._salvar_lista(self.arquivo_sugestoes, sugestoes)
        self.lbl_status_patches.configure(text=f"[SUGESTÃO #{raw_id} DESCARTADA]", text_color=CP_YELLOW)
        self.atualizar_dados()

    def _registrar_patch_concluido(
        self,
        raw_id: str,
        titulo: str,
        arquivo_alvo: str,
        resultado: ResultadoAutoevolucao,
        sugestoes: List[Dict[str, Any]],
    ) -> int:
        patches = self._ler_lista(self.arquivo_patches)
        novo_id = (max([int(p.get("id", 0)) for p in patches if str(p.get("id", "")).isdigit()] + [0]) + 1)
        data_atual = datetime.datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        novo_patch = {
            "id": novo_id,
            "data": data_atual,
            "arquivo": arquivo_alvo,
            "descricao": f"Sugestão #{raw_id}: {titulo}",
            "diff": resultado.diff,
            "backup_path": resultado.backup_path,
            "status": "ativo",
            "sugestao_id": raw_id,
        }
        patches.append(novo_patch)
        self._salvar_lista(self.arquivo_patches, patches)

        for item in sugestoes:
            if str(item.get("id")) == raw_id:
                item["status"] = "implementada"
                item["patch_id"] = novo_id
                item["implementada_em"] = data_atual
                break
        self._salvar_lista(self.arquivo_sugestoes, sugestoes)
        return novo_id

    def _aprovar_e_autoimplementar_por_id(
        self,
        target_id: Any,
        arquivo_informado: str,
        codigo_pre_gerado: str = "",
    ):
        if self._ocupado:
            return
        raw_id = str(target_id)
        sugestoes = self._ler_lista(self.arquivo_sugestoes)
        sug = next((s for s in sugestoes if str(s.get("id")) == raw_id), None)
        if not sug:
            self.lbl_status_patches.configure(text=f"[SUGESTÃO #{raw_id} NÃO ENCONTRADA]", text_color=CP_MAGENTA)
            return

        arquivo_alvo = arquivo_informado or sug.get("arquivo") or sug.get("alvo") or sug.get("arquivo_alvo") or "nucleo/ferramentas_alfred.py"
        caminho_alvo = resolver_caminho_projeto(arquivo_alvo)
        if not os.path.exists(caminho_alvo):
            self.lbl_status_patches.configure(text=f"[ARQUIVO '{arquivo_alvo}' INEXISTENTE]", text_color=CP_MAGENTA)
            return

        self._ocupado = True
        self.lbl_status_patches.configure(text=f"[VALIDANDO #{raw_id} EM {arquivo_alvo}...]", text_color=CP_CYAN)
        self.atualizar_dados()

        def _worker():
            ok_resultado = False
            msg_resultado = ""
            pendente_instalacao: ResultadoAutoevolucao | None = None
            titulo = sug.get("titulo") or sug.get("descricao") or f"Sugestão #{raw_id}"
            detalhe = sug.get("detalhes") or sug.get("motivo") or sug.get("impacto") or ""
            snippet_sugestao = (sug.get("codigo") or sug.get("codigo_sugerido") or "").strip()

            try:
                def _invocar_llm(system_msg: str, user_prompt: str) -> str:
                    resp = chat_ollama_seguro(
                        modelo=MODELO_TEXTO,
                        messages=[
                            {"role": "system", "content": system_msg},
                            {"role": "user", "content": user_prompt},
                        ],
                        options=OPCOES_CODIGO,
                        keep_alive=KEEP_ALIVE_PADRAO,
                    )
                    return (resp.message.content if hasattr(resp, "message") else resp["message"]["content"]) or ""

                if codigo_pre_gerado:
                    faltantes = self.gerenciador_evolucao.detectar_dependencias_ausentes(codigo_pre_gerado)
                    if faltantes:
                        pacotes = [f["pacote"] for f in faltantes]
                        pendente_instalacao = ResultadoAutoevolucao(
                            sucesso=False,
                            motivo=f"Ainda faltam: {', '.join(pacotes)}",
                            requer_instalacao=True,
                            pacotes_faltantes=pacotes,
                            comando_bash=self.gerenciador_evolucao.montar_comando_bash_instalacao(pacotes),
                            argumento_alfred=self.gerenciador_evolucao.gerar_argumentacao_instalacao(
                                arquivo=arquivo_alvo,
                                titulo=titulo,
                                detalhe=detalhe,
                                faltantes=faltantes,
                            ),
                            codigo_pendente=codigo_pre_gerado,
                        )
                    else:
                        with open(caminho_alvo, "r", encoding="utf-8", errors="replace") as f:
                            codigo_original = f.read()
                        resultado = self.gerenciador_evolucao.gravar_codigo_validado(
                            caminho_alvo=caminho_alvo,
                            relativo_alvo=arquivo_alvo,
                            sugestao_id=raw_id,
                            titulo=titulo,
                            codigo_original=codigo_original,
                            codigo_candidato=codigo_pre_gerado,
                        )
                        if not resultado.sucesso:
                            raise RuntimeError(resultado.motivo)
                        novo_id = self._registrar_patch_concluido(raw_id, titulo, arquivo_alvo, resultado, sugestoes)
                        ok_resultado = True
                        msg_resultado = f"PATCH #{novo_id} APLICADO"
                elif snippet_sugestao:
                    resultado = self.gerenciador_evolucao.aplicar_snippet_sugestao(
                        caminho_alvo=caminho_alvo,
                        relativo_alvo=arquivo_alvo,
                        sugestao_id=raw_id,
                        titulo=titulo,
                        detalhe=detalhe,
                        snippet=snippet_sugestao,
                        invocar_llm=_invocar_llm,
                    )
                    if resultado.requer_instalacao:
                        pendente_instalacao = resultado
                    elif not resultado.sucesso:
                        raise RuntimeError(resultado.motivo)
                    else:
                        novo_id = self._registrar_patch_concluido(raw_id, titulo, arquivo_alvo, resultado, sugestoes)
                        ok_resultado = True
                        msg_resultado = f"PATCH #{novo_id} APLICADO"
                else:
                    resultado = self.gerenciador_evolucao.aplicar_sugestao(
                        caminho_alvo=caminho_alvo,
                        relativo_alvo=arquivo_alvo,
                        sugestao_id=raw_id,
                        titulo=titulo,
                        detalhe=detalhe,
                        invocar_llm=_invocar_llm,
                    )

                    if resultado.requer_instalacao:
                        pendente_instalacao = resultado
                    elif not resultado.sucesso:
                        raise RuntimeError(resultado.motivo)
                    else:
                        novo_id = self._registrar_patch_concluido(raw_id, titulo, arquivo_alvo, resultado, sugestoes)
                        ok_resultado = True
                        msg_resultado = f"PATCH #{novo_id} APLICADO"
            except Exception as e:
                ok_resultado = False
                msg_resultado = f"BLOQUEADO (LIÇÃO SALVA): {str(e)[:45]}"
            finally:
                def _finalizar_ui():
                    if pendente_instalacao is not None:
                        self._ocupado = False
                        self.lbl_status_patches.configure(
                            text=f"[AGUARDANDO INSTALAÇÃO: {', '.join(pendente_instalacao.pacotes_faltantes)}]",
                            text_color=CP_YELLOW,
                        )
                        self.atualizar_dados()
                        PopupDependenciaAutoEvolucao(
                            master=self,
                            sugestao_id=raw_id,
                            titulo=titulo,
                            arquivo_alvo=arquivo_alvo,
                            pacotes=pendente_instalacao.pacotes_faltantes,
                            comando_bash=pendente_instalacao.comando_bash,
                            argumento_alfred=pendente_instalacao.argumento_alfred,
                            on_confirmar_instalado=lambda: self._aprovar_e_autoimplementar_por_id(
                                raw_id,
                                arquivo_alvo,
                                codigo_pre_gerado=pendente_instalacao.codigo_pendente,
                            ),
                            on_cancelar=lambda: self.lbl_status_patches.configure(
                                text=f"[AUTOIMPLEMENTAÇÃO #{raw_id} ADIADA]",
                                text_color=CP_YELLOW,
                            ),
                        )
                    else:
                        self._pos_autoimplementacao(ok_resultado, msg_resultado)

                try:
                    self.after(0, _finalizar_ui)
                except Exception:
                    self._ocupado = False

        threading.Thread(target=_worker, daemon=True).start()

    def _pos_autoimplementacao(self, ok: bool, msg: str):
        self._ocupado = False
        self.lbl_status_patches.configure(text=f"[{msg}]", text_color=CP_GREEN if ok else CP_MAGENTA)
        if ok:
            self._alternar_subaba("patches")
        else:
            self.atualizar_dados()

    def _reverter_patch_por_id(self, target_id: Any):
        raw_id = str(target_id)
        patches = self._ler_lista(self.arquivo_patches)
        patch = next((item for item in patches if str(item.get("id")) == raw_id), None)
        if not patch:
            self.lbl_status_patches.configure(text=f"[PATCH #{raw_id} NÃO ENCONTRADO]", text_color=CP_MAGENTA)
            return

        backup = patch.get("backup_path", "")
        arquivo = patch.get("arquivo", "")
        destino = resolver_caminho_projeto(arquivo) if arquivo else ""

        if backup and not os.path.exists(backup):
            alt = os.path.join(self.pasta_backups, os.path.basename(backup.replace("\\", "/")))
            if os.path.exists(alt):
                backup = alt

        if not backup or not os.path.exists(backup) or not destino:
            self.lbl_status_patches.configure(text="[BACKUP DO PATCH INDISPONÍVEL]", text_color=CP_MAGENTA)
            return

        try:
            shutil.copy2(backup, destino)
            patch["status"] = "revertido"
            patch["revertido_em"] = datetime.datetime.now().strftime("%d/%m/%Y %H:%M:%S")
            self._salvar_lista(self.arquivo_patches, patches)
            self.lbl_status_patches.configure(text=f"[PATCH #{raw_id} REVERTIDO COM SUCESSO]", text_color=CP_GREEN)
            self.atualizar_dados()
        except Exception as e:
            self.lbl_status_patches.configure(text=f"[ERRO AO REVERTER: {str(e)[:35]}]", text_color=CP_MAGENTA)
