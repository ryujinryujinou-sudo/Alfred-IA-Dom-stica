import os
import threading
import tkinter as tk
import customtkinter as ctk
import ollama

import caminhos_alfred as _cam
from ferramentas_alfred import MODELO_TEXTO, KEEP_ALIVE_PADRAO, OPCOES_ULTRA_RAPIDAS
from banco_alfred import (
    inicializar_banco,
    db_sincronizar_aprendizados_legados,
    db_inserir_aprendizado_ia,
    db_listar_aprendizados_ia,
    db_contar_categorias_aprendizados,
    db_atualizar_categoria_aprendizado,
)

from tema_netrunner import (
    CP_BLACK, CP_CRIMSON, CP_MAROON, CP_YELLOW, CP_AQUA,
    CP_CRIMSON_HOVER, CP_CRIMSON_DARK, CP_YELLOW_HOVER, CP_AQUA_HOVER, CP_CARD_HOVER,
    CP_BG_DARK, CP_PANEL, CP_CARD, CP_BORDER, CP_CYAN, CP_MAGENTA, CP_GREEN, CP_TEXT, CP_MUTED,
    FONTE_MONO, FONTE_DISPLAY, fonte_display, fonte_mono,
    avatar_ctk, avatar_pil, avatar_arquivo, garantir_fontes_instaladas, ARQUIVO_AVATAR,
    CP_TEXTO_DESTAQUE, CP_TEXTO_AQUA, cor_texto_sobre, TEMA_RAIO_CARD,
)

CATEGORIAS_PADRAO = [
    "Código & Módulos",
    "Dados & Persistência",
    "Arquitetura IA",
    "Autoestudo",
    "Pesquisa Autonoma",
    "Raciocinio Inicial",
    "Sugestao de Upgrade",
    "Geral",
]


class DatabaseNeuralUI(ctk.CTkFrame):
    """
    Painel 'Database' organizado:
    - Filtro por categoria e busca instantânea.
    - Organização automática por IA dos registros sem categoria / genéricos.
    - Reclassificação manual por ID do registro.
    - Inserção manual de conhecimento no SQLite.
    """

    def __init__(self, master, pasta_base: str = "", **kwargs):
        super().__init__(master, fg_color=CP_PANEL, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER, **kwargs)
        self.pasta_base = pasta_base or str(_cam.PASTA_BASE)
        self.categoria_atual = "Todas"
        self._carregando = False

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # Header
        header = ctk.CTkFrame(self, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_CYAN)
        header.grid(row=0, column=0, padx=10, pady=(10, 6), sticky="ew")

        ctk.CTkLabel(
            header,
            text="// DATABASE NEURAL SQLITE v13.0 :: ÍNDICE, CATEGORIAS & AUTO-ORGANIZAÇÃO",
            font=fonte_display(10),
            text_color=CP_CYAN,
        ).pack(side="left", padx=10, pady=6)

        self.lbl_status_db = ctk.CTkLabel(
            header, text="[DB :: PRONTO]", font=(FONTE_MONO, 9, "bold"), text_color=CP_GREEN
        )
        self.lbl_status_db.pack(side="right", padx=10)

        # Barra de Filtros e Organização
        barra = ctk.CTkFrame(self, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER)
        barra.grid(row=1, column=0, padx=10, pady=(0, 6), sticky="ew")
        barra.grid_columnconfigure(1, weight=1)

        self.combo_cat = ctk.CTkComboBox(
            barra,
            values=["Todas"] + CATEGORIAS_PADRAO,
            width=165,
            font=(FONTE_MONO, 10),
            fg_color=CP_BG_DARK,
            border_color=CP_YELLOW,
            button_color=CP_YELLOW,
            text_color=CP_TEXT,
            command=self._ao_mudar_categoria,
        )
        self.combo_cat.set("Todas")
        self.combo_cat.grid(row=0, column=0, padx=(8, 6), pady=(8, 4), sticky="w")

        self.entry_busca = ctk.CTkEntry(
            barra,
            placeholder_text="Filtrar por título, tag ou conteúdo...",
            font=(FONTE_MONO, 10),
            fg_color=CP_BG_DARK,
            border_color=CP_BORDER,
            text_color=CP_TEXT,
        )
        self.entry_busca.grid(row=0, column=1, padx=(0, 6), pady=(8, 4), sticky="ew")
        self.entry_busca.bind("<Return>", lambda e: self.atualizar_lista_async())

        ctk.CTkButton(
            barra,
            text="BUSCAR",
            width=84,
            height=28,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_CYAN,
            text_color=CP_TEXTO_AQUA,
            font=(FONTE_MONO, 10, "bold"),
            command=self.atualizar_lista_async,
        ).grid(row=0, column=2, padx=(0, 8), pady=(8, 4))

        acoes_db = ctk.CTkFrame(barra, fg_color="transparent")
        acoes_db.grid(row=1, column=0, columnspan=3, padx=8, pady=(0, 8), sticky="ew")

        ctk.CTkButton(
            acoes_db,
            text="ORGANIZAR COM IA",
            width=150,
            height=28,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_GREEN,
            text_color=cor_texto_sobre(CP_GREEN),
            font=(FONTE_MONO, 10, "bold"),
            command=self._organizar_categorias_com_ia,
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            acoes_db,
            text="SINCRONIZAR",
            width=116,
            height=28,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_YELLOW,
            text_color=CP_TEXTO_DESTAQUE,
            font=(FONTE_MONO, 10, "bold"),
            command=self._sincronizar_e_recarregar,
        ).pack(side="left")

        # Área principal
        corpo = ctk.CTkFrame(self, fg_color="transparent")
        corpo.grid(row=2, column=0, padx=10, pady=(0, 8), sticky="nsew")
        corpo.grid_columnconfigure(0, weight=3)
        corpo.grid_columnconfigure(1, weight=2)
        corpo.grid_rowconfigure(0, weight=1)

        painel_esq = ctk.CTkFrame(corpo, fg_color=CP_BG_DARK, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER)
        painel_esq.grid(row=0, column=0, padx=(0, 6), sticky="nsew")
        painel_esq.grid_columnconfigure(0, weight=1)
        painel_esq.grid_rowconfigure(1, weight=1)

        self.lbl_contagem = ctk.CTkLabel(
            painel_esq, text="// REGISTROS INDEXADOS (0)", font=fonte_display(11), text_color=CP_YELLOW
        )
        self.lbl_contagem.grid(row=0, column=0, padx=10, pady=(8, 4), sticky="w")

        self.box_registros = ctk.CTkTextbox(
            painel_esq,
            wrap="word",
            font=(FONTE_MONO, 11),
            fg_color="#000000",
            text_color=CP_TEXT,
            border_width=0,
        )
        self.box_registros.grid(row=1, column=0, padx=8, pady=(0, 8), sticky="nsew")

        painel_dir = ctk.CTkFrame(corpo, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER)
        painel_dir.grid(row=0, column=1, padx=(6, 0), sticky="nsew")
        painel_dir.grid_columnconfigure(0, weight=1)
        painel_dir.grid_rowconfigure(8, weight=1)

        # Reclassificação manual por ID
        ctk.CTkLabel(
            painel_dir, text="// MOVER REGISTRO PARA CATEGORIA", font=fonte_display(11), text_color=CP_YELLOW
        ).grid(row=0, column=0, padx=10, pady=(10, 4), sticky="w")

        linha_mover = ctk.CTkFrame(painel_dir, fg_color="transparent")
        linha_mover.grid(row=1, column=0, padx=10, pady=(0, 8), sticky="ew")
        linha_mover.grid_columnconfigure(1, weight=1)

        self.entry_mover_id = ctk.CTkEntry(
            linha_mover, placeholder_text="ID", width=56, font=(FONTE_MONO, 10), fg_color=CP_BG_DARK, border_color=CP_BORDER
        )
        self.entry_mover_id.grid(row=0, column=0, padx=(0, 6))

        self.entry_mover_cat = ctk.CTkEntry(
            linha_mover, placeholder_text="Nova categoria...", font=(FONTE_MONO, 10), fg_color=CP_BG_DARK, border_color=CP_BORDER
        )
        self.entry_mover_cat.grid(row=0, column=1, padx=(0, 6), sticky="ew")

        ctk.CTkButton(
            linha_mover,
            text="MOVER",
            width=64,
            height=28,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_CYAN,
            text_color=CP_TEXTO_AQUA,
            font=(FONTE_MONO, 10, "bold"),
            command=self._mover_categoria_manual,
        ).grid(row=0, column=2)

        # Inserção manual
        ctk.CTkLabel(
            painel_dir, text="// INSERIR REGISTRO MANUAL NO SQLITE", font=fonte_display(11), text_color=CP_GREEN
        ).grid(row=2, column=0, padx=10, pady=(4, 4), sticky="w")

        self.entry_novo_titulo = ctk.CTkEntry(
            painel_dir, placeholder_text="Título do conhecimento...", font=(FONTE_MONO, 11), fg_color=CP_BG_DARK, border_color=CP_BORDER
        )
        self.entry_novo_titulo.grid(row=3, column=0, padx=10, pady=(0, 6), sticky="ew")

        self.entry_nova_cat = ctk.CTkEntry(
            painel_dir, placeholder_text="Categoria (ex: Python, Arquitetura, RPG)", font=(FONTE_MONO, 11), fg_color=CP_BG_DARK, border_color=CP_BORDER
        )
        self.entry_nova_cat.grid(row=4, column=0, padx=10, pady=(0, 6), sticky="ew")

        self.txt_novo_conteudo = ctk.CTkTextbox(
            painel_dir, height=110, wrap="word", font=(FONTE_MONO, 11), fg_color=CP_BG_DARK, text_color=CP_TEXT, border_width=1, border_color=CP_BORDER
        )
        self.txt_novo_conteudo.grid(row=5, column=0, padx=10, pady=(0, 6), sticky="ew")

        ctk.CTkButton(
            painel_dir,
            text="SALVAR NO BANCO DE DADOS",
            height=30,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_GREEN,
            text_color=cor_texto_sobre(CP_GREEN),
            font=(FONTE_MONO, 11, "bold"),
            command=self._salvar_novo_registro,
        ).grid(row=6, column=0, padx=10, pady=(0, 8), sticky="ew")

        ctk.CTkLabel(
            painel_dir, text="// CATEGORIAS ATIVAS", font=fonte_display(11), text_color=CP_CYAN
        ).grid(row=7, column=0, padx=10, pady=(0, 2), sticky="w")

        self.box_categorias_resumo = ctk.CTkTextbox(
            painel_dir, wrap="word", font=(FONTE_MONO, 11), fg_color=CP_BG_DARK, text_color=CP_CYAN, border_width=1, border_color=CP_BORDER
        )
        self.box_categorias_resumo.grid(row=8, column=0, padx=10, pady=(0, 10), sticky="nsew")

    def ativar_tela(self):
        self.atualizar_lista_async()

    def _ao_mudar_categoria(self, escolha: str):
        self.categoria_atual = escolha
        self.atualizar_lista_async()

    def _mover_categoria_manual(self):
        raw_id = self.entry_mover_id.get().strip()
        nova_cat = self.entry_mover_cat.get().strip()
        if not raw_id.isdigit() or not nova_cat:
            self.lbl_status_db.configure(text="[INFORME ID E CATEGORIA]", text_color=CP_MAGENTA)
            return

        reg_id = int(raw_id)
        self.entry_mover_id.delete(0, "end")
        self.entry_mover_cat.delete(0, "end")

        def _worker():
            ok = db_atualizar_categoria_aprendizado(reg_id, nova_cat)
            self.after(
                0,
                lambda: (
                    self.lbl_status_db.configure(
                        text=f"[#{reg_id} -> {nova_cat}]" if ok else f"[ID #{reg_id} NÃO ENCONTRADO]",
                        text_color=CP_GREEN if ok else CP_MAGENTA,
                    ),
                    self.atualizar_lista_async(),
                ),
            )

        threading.Thread(target=_worker, daemon=True).start()

    def _organizar_categorias_com_ia(self):
        if self._carregando:
            return
        self._carregando = True
        self.lbl_status_db.configure(text="[IA ORGANIZANDO CATEGORIAS...]", text_color=CP_CYAN)

        def _worker():
            atualizados = 0
            try:
                itens = db_listar_aprendizados_ia(categoria="Todas", busca="", limite=60)
                alvos = [
                    it for it in itens
                    if str(it.get("categoria_ia", "")).strip() in {"", "Geral", "Sem Categoria"}
                ][:15]

                for it in alvos:
                    titulo = it.get("titulo", "")
                    resumo = it.get("resumo_ia", "")
                    resp = ollama.chat(
                        model=MODELO_TEXTO,
                        messages=[
                            {
                                "role": "system",
                                "content": (
                                    "Classifique o item em uma categoria curta de 1 a 3 palavras em português "
                                    "(ex: Código & Módulos, Arquitetura IA, Dados & Persistência, Pesquisa Web, "
                                    "Segurança, Jogos & RPG, Estudos). Responda APENAS o nome da categoria."
                                ),
                            },
                            {"role": "user", "content": f"Título: {titulo}\nResumo: {resumo}"},
                        ],
                        options=OPCOES_ULTRA_RAPIDAS,
                        keep_alive=KEEP_ALIVE_PADRAO,
                    )
                    cat_ia = (resp.message.content or "").strip().splitlines()[0].strip("* -\"'")
                    if cat_ia and len(cat_ia) <= 36:
                        if db_atualizar_categoria_aprendizado(int(it["id"]), cat_ia):
                            atualizados += 1
            except Exception:
                pass
            finally:
                self._carregando = False

            self.after(
                0,
                lambda: (
                    self.lbl_status_db.configure(
                        text=f"[IA ORGANIZOU {atualizados} REGISTRO(S)]", text_color=CP_GREEN
                    ),
                    self.atualizar_lista_async(),
                ),
            )

        threading.Thread(target=_worker, daemon=True).start()

    def _sincronizar_e_recarregar(self):
        if self._carregando:
            return
        self._carregando = True
        self.lbl_status_db.configure(text="[DB :: SINCRONIZANDO...]", text_color=CP_YELLOW)

        def _worker():
            try:
                inicializar_banco()
                novos = db_sincronizar_aprendizados_legados(self.pasta_base)
            except Exception:
                novos = 0
            finally:
                self._carregando = False
            self.after(0, lambda: self._pos_sinc(novos))

        threading.Thread(target=_worker, daemon=True).start()

    def _pos_sinc(self, novos: int):
        self.lbl_status_db.configure(text=f"[DB :: +{novos} NOVOS]", text_color=CP_GREEN)
        self.atualizar_lista_async()

    def atualizar_lista_async(self):
        if self._carregando:
            return
        self._carregando = True
        cat = self.categoria_atual
        busca = self.entry_busca.get().strip()
        self.lbl_status_db.configure(text="[DB :: CONSULTANDO...]", text_color=CP_CYAN)

        def _worker():
            try:
                inicializar_banco()
                itens = db_listar_aprendizados_ia(categoria=cat, busca=busca, limite=120)
                if not itens and cat == "Todas" and not busca:
                    db_sincronizar_aprendizados_legados(self.pasta_base)
                    itens = db_listar_aprendizados_ia(categoria=cat, busca=busca, limite=120)
                cats = db_contar_categorias_aprendizados()
                erro = None
            except Exception as e:
                itens, cats, erro = [], {}, str(e)
            finally:
                self._carregando = False
            self.after(0, lambda: self._renderizar_dados(itens, cats, erro))

        threading.Thread(target=_worker, daemon=True).start()

    def _renderizar_dados(self, itens, cats, erro):
        if erro:
            self.lbl_status_db.configure(text="[DB :: ERRO]", text_color=CP_MAGENTA)
            self.box_registros.configure(state="normal")
            self.box_registros.delete("1.0", "end")
            self.box_registros.insert("end", f"Falha ao ler banco SQLite: {erro}\n")
            self.box_registros.configure(state="disabled")
            return

        self.lbl_status_db.configure(text="[DB :: ONLINE]", text_color=CP_GREEN)
        self.lbl_contagem.configure(text=f"// REGISTROS INDEXADOS ({len(itens)})")

        if cats:
            opcoes = ["Todas"] + list(cats.keys())
            self.combo_cat.configure(values=opcoes)

        linhas = []
        for it in itens:
            linhas.append(
                f"#{it['id']} [{it['categoria_ia']} | {it['origem']}] — {it['titulo']}\n"
                f"   > {it['resumo_ia']}\n"
                f"{'-' * 68}"
            )
        texto_final = "\n".join(linhas) if linhas else "Nenhum registro encontrado para este filtro."

        self.box_registros.configure(state="normal")
        self.box_registros.delete("1.0", "end")
        self.box_registros.insert("end", texto_final)
        self.box_registros.configure(state="disabled")

        resumo_cats = ["// DISTRIBUIÇÃO POR CATEGORIA:"]
        for k, v in cats.items():
            resumo_cats.append(f"• {k}: {v} registro(s)")
        self.box_categorias_resumo.configure(state="normal")
        self.box_categorias_resumo.delete("1.0", "end")
        self.box_categorias_resumo.insert("end", "\n".join(resumo_cats))
        self.box_categorias_resumo.configure(state="disabled")

    def _salvar_novo_registro(self):
        titulo = self.entry_novo_titulo.get().strip()
        cat = self.entry_nova_cat.get().strip() or "Geral"
        conteudo = self.txt_novo_conteudo.get("1.0", "end").strip()
        if not titulo or not conteudo:
            self.lbl_status_db.configure(text="[PREENCHA TÍTULO E CONTEÚDO]", text_color=CP_MAGENTA)
            return

        self.entry_novo_titulo.delete(0, "end")
        self.txt_novo_conteudo.delete("1.0", "end")

        def _worker():
            db_inserir_aprendizado_ia(
                titulo=titulo,
                resumo_ia=conteudo[:220],
                conteudo_completo=conteudo,
                origem="Manual HUD",
                categoria_ia=cat,
            )
            self.after(0, self.atualizar_lista_async)

        threading.Thread(target=_worker, daemon=True).start()