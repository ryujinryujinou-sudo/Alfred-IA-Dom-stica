from __future__ import annotations

import random
from typing import Optional
import threading
import tkinter as tk
import customtkinter as ctk
import ollama
from ferramentas_alfred import MODELO_TEXTO, KEEP_ALIVE_PADRAO, OPCOES_ULTRA_RAPIDAS

try:
    from ferramentas_alfred import OPCOES_DICAS_RAPIDAS
except ImportError:
    OPCOES_DICAS_RAPIDAS = {
        "temperature": 0.2,
        "num_ctx": int(__import__("os").environ.get("ALFRED_NUM_CTX", "4096")),
        "num_predict": 140,
    }

try:
    import chess
    HAS_CHESS = True
except ImportError:
    chess = None
    HAS_CHESS = False

UNICODE_PECAS = {
    "P": "♙", "N": "♘", "B": "♗", "R": "♖", "Q": "♕", "K": "♔",
    "p": "♟", "n": "♞", "b": "♝", "r": "♜", "q": "♛", "k": "♚",
}

VALORES_PECA = {
    "p": 100, "n": 320, "b": 330, "r": 500, "q": 900, "k": 20000
}

import caminhos_alfred  # noqa: F401 (registra sys.path)
from tema_netrunner import (
    CP_BLACK, CP_CRIMSON, CP_MAROON, CP_YELLOW, CP_AQUA,
    CP_CRIMSON_HOVER, CP_CRIMSON_DARK, CP_YELLOW_HOVER, CP_AQUA_HOVER, CP_CARD_HOVER,
    CP_BG_DARK, CP_PANEL, CP_CARD, CP_BORDER, CP_CYAN, CP_MAGENTA, CP_GREEN, CP_TEXT, CP_MUTED,
    FONTE_MONO, FONTE_DISPLAY, fonte_display, fonte_mono,
    avatar_ctk, avatar_pil, avatar_arquivo, garantir_fontes_instaladas, ARQUIVO_AVATAR,
    CP_TEXTO_DESTAQUE, CP_TEXTO_AQUA, TEMA_RAIO_CARD,
)


class TabuleiroXadrezUI(ctk.CTkFrame):
    def __init__(self, master, on_coach_message=None, **kwargs):
        super().__init__(master, fg_color=CP_PANEL, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER, **kwargs)
        self.on_coach_message = on_coach_message

        if not HAS_CHESS:
            ctk.CTkLabel(
                self,
                text="Biblioteca 'chess' nao instalada.\nRode: pip install chess",
                font=(FONTE_MONO, 15, "bold"),
                text_color=CP_MAGENTA
            ).pack(expand=True, pady=40)
            return

        self.board = chess.Board()
        self.cor_jogador = chess.WHITE
        self.casa_selecionada = None
        self.lances_legais_selecionados = set()
        self.ia_pensando = False
        self.dica_em_andamento = False
        self.margem_coord = 20
        self.tamanho_casa = 48
        self._cache_dicas = {}
        self.elo_alfred = 1200
        self.streak_vitorias = 0
        self.streak_derrotas = 0

        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # Painel esquerdo: estilo tático/cyberpunk com borda amarela e ciano
        self.painel_esq = ctk.CTkFrame(
            self,
            fg_color=CP_CARD,
            corner_radius=TEMA_RAIO_CARD,
            border_width=1,
            border_color=CP_YELLOW
        )
        self.painel_esq.grid(row=0, column=0, padx=(12, 8), pady=12, sticky="ns")

        topo_bar = ctk.CTkFrame(self.painel_esq, fg_color=CP_PANEL, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_CYAN)
        topo_bar.pack(fill="x", padx=12, pady=(12, 6))

        self.lbl_topo = ctk.CTkLabel(
            topo_bar,
            text=f"ALFRED // ELO {self.elo_alfred} (ADAPTATIVO)",
            font=(FONTE_MONO, 12, "bold"),
            text_color=CP_CYAN
        )
        self.lbl_topo.pack(padx=10, pady=(6, 2))

        self.lbl_status = ctk.CTkLabel(
            topo_bar,
            text="Sua vez (Brancas).",
            font=(FONTE_MONO, 11, "bold"),
            text_color=CP_YELLOW
        )
        self.lbl_status.pack(padx=10, pady=(0, 6))

        # Seletor de cor (Brancas ou Pretas)
        barra_lado = ctk.CTkFrame(self.painel_esq, fg_color="transparent")
        barra_lado.pack(fill="x", padx=12, pady=(0, 6))

        ctk.CTkLabel(
            barra_lado,
            text="LADO:",
            font=(FONTE_MONO, 11, "bold"),
            text_color=CP_MUTED
        ).pack(side="left", padx=(0, 6))

        self.btn_jogar_brancas = ctk.CTkButton(
            barra_lado,
            text="BRANCAS",
            height=28,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_YELLOW,
            hover_color=CP_YELLOW_HOVER,
            text_color=CP_TEXTO_DESTAQUE,
            font=fonte_display(10),
            command=lambda: self.escolher_cor_jogador(chess.WHITE)
        )
        self.btn_jogar_brancas.pack(side="left", expand=True, fill="x", padx=(0, 4))

        self.btn_jogar_pretas = ctk.CTkButton(
            barra_lado,
            text="PRETAS",
            height=28,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_PANEL,
            hover_color=CP_CARD_HOVER,
            border_width=1,
            border_color=CP_CYAN,
            text_color=CP_CYAN,
            font=fonte_display(10),
            command=lambda: self.escolher_cor_jogador(chess.BLACK)
        )
        self.btn_jogar_pretas.pack(side="left", expand=True, fill="x", padx=(4, 0))

        lado_total = self.margem_coord + (self.tamanho_casa * 8)
        self.canvas = tk.Canvas(
            self.painel_esq,
            width=lado_total,
            height=lado_total,
            highlightthickness=2,
            highlightbackground=CP_CYAN,
            bg=CP_BG_DARK
        )
        self.canvas.pack(padx=12, pady=2)
        self.canvas.bind("<Button-1>", self._ao_clicar_canvas)

        barra_acoes = ctk.CTkFrame(self.painel_esq, fg_color="transparent")
        barra_acoes.pack(fill="x", padx=12, pady=(4, 8))

        ctk.CTkButton(
            barra_acoes,
            text="NOVO",
            width=84,
            height=32,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_PANEL,
            hover_color=CP_CARD_HOVER,
            border_width=1,
            border_color=CP_BORDER,
            text_color=CP_TEXT,
            font=fonte_display(10),
            command=self.novo_jogo
        ).pack(side="left", padx=(0, 5))

        ctk.CTkButton(
            barra_acoes,
            text="DESFAZER",
            width=92,
            height=32,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_PANEL,
            hover_color=CP_CARD_HOVER,
            border_width=1,
            border_color=CP_BORDER,
            text_color=CP_TEXT,
            font=fonte_display(10),
            command=self.desfazer_lance
        ).pack(side="left", padx=(0, 5))

        self.btn_dica = ctk.CTkButton(
            barra_acoes,
            text="DICA IA",
            width=96,
            height=32,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_CYAN,
            hover_color=CP_AQUA_HOVER,
            text_color=CP_TEXTO_AQUA,
            font=fonte_display(10),
            command=self.pedir_dica_ia
        ).pack(side="right")

        # Painel direito: estilo console/mentor e histórico PGN
        self.painel_dir = ctk.CTkFrame(
            self,
            fg_color=CP_CARD,
            corner_radius=TEMA_RAIO_CARD,
            border_width=1,
            border_color=CP_BORDER
        )
        self.painel_dir.grid(row=0, column=1, padx=(0, 12), pady=12, sticky="nsew")
        self.painel_dir.grid_columnconfigure(0, weight=1)
        self.painel_dir.grid_rowconfigure(1, weight=1)
        self.painel_dir.grid_rowconfigure(3, weight=1)

        ctk.CTkLabel(
            self.painel_dir,
            text="// MENTOR TÁTICO",
            font=fonte_display(11),
            text_color=CP_YELLOW
        ).grid(row=0, column=0, padx=12, pady=(12, 4), sticky="w")

        self.box_mentor = ctk.CTkTextbox(
            self.painel_dir,
            wrap="word",
            font=(FONTE_MONO, 12),
            fg_color=CP_BG_DARK,
            text_color=CP_TEXT,
            border_width=1,
            border_color=CP_BORDER,
            corner_radius=TEMA_RAIO_CARD
        )
        self.box_mentor.grid(row=1, column=0, padx=12, pady=(0, 10), sticky="nsew")
        self._escrever_mentor(
            "Escolha jogar com BRANCAS ou PRETAS acima, clique em uma peça para mover "
            "ou use 'DICA IA' para leitura tática rápida."
        )

        ctk.CTkLabel(
            self.painel_dir,
            text="// HISTÓRICO DE LANCES",
            font=fonte_display(11),
            text_color=CP_CYAN
        ).grid(row=2, column=0, padx=12, pady=(0, 4), sticky="w")

        self.box_historico = ctk.CTkTextbox(
            self.painel_dir,
            wrap="word",
            font=(FONTE_MONO, 12),
            fg_color=CP_BG_DARK,
            text_color=CP_GREEN,
            border_width=1,
            border_color=CP_BORDER,
            corner_radius=TEMA_RAIO_CARD
        )
        self.box_historico.grid(row=3, column=0, padx=12, pady=(0, 12), sticky="nsew")

        self._atualizar_botoes_cor()
        self._desenhar_tabuleiro()
        self._atualizar_historico()

    def _atualizar_botoes_cor(self):
        if self.cor_jogador == chess.WHITE:
            self.btn_jogar_brancas.configure(
                fg_color=CP_YELLOW,
                text_color=CP_TEXTO_DESTAQUE,
                border_width=0
            )
            self.btn_jogar_pretas.configure(
                fg_color=CP_PANEL,
                text_color=CP_CYAN,
                border_width=1,
                border_color=CP_CYAN
            )
        else:
            self.btn_jogar_pretas.configure(
                fg_color=CP_YELLOW,
                text_color=CP_TEXTO_DESTAQUE,
                border_width=0
            )
            self.btn_jogar_brancas.configure(
                fg_color=CP_PANEL,
                text_color=CP_CYAN,
                border_width=1,
                border_color=CP_CYAN
            )

    def escolher_cor_jogador(self, cor):
        if self.ia_pensando:
            return
        self.cor_jogador = cor
        self._atualizar_botoes_cor()
        self.novo_jogo(iniciar_ia_se_pretas=True)

    def _escrever_mentor(self, texto: str):
        self.box_mentor.configure(state="normal")
        self.box_mentor.delete("1.0", "end")
        self.box_mentor.insert("1.0", texto)
        self.box_mentor.configure(state="disabled")

    def _atualizar_historico(self):
        self.box_historico.configure(state="normal")
        self.box_historico.delete("1.0", "end")
        movs = list(self.board.move_stack)
        if not movs:
            self.box_historico.insert("1.0", "Nenhum lance registrado ainda.")
        else:
            linhas = []
            temp = chess.Board()
            for i in range(0, len(movs), 2):
                num = (i // 2) + 1
                m1 = movs[i]
                san1 = temp.san(m1)
                temp.push(m1)
                if i + 1 < len(movs):
                    m2 = movs[i + 1]
                    san2 = temp.san(m2)
                    temp.push(m2)
                    linhas.append(f"{num}. {san1:<8} {san2}")
                else:
                    linhas.append(f"{num}. {san1}")
            self.box_historico.insert("1.0", "\n".join(linhas))
        self.box_historico.configure(state="disabled")

    def _casa_para_grid(self, casa: int):
        """Converte uma casa (0..63) para (col_visual, linha_visual) respeitando a orientação do jogador."""
        col_f = chess.square_file(casa)
        fila_r = chess.square_rank(casa)
        if self.cor_jogador == chess.WHITE:
            col_vis = col_f
            linha_vis = 7 - fila_r
        else:
            col_vis = 7 - col_f
            linha_vis = fila_r
        return col_vis, linha_vis

    def _grid_para_casa(self, col_vis: int, linha_vis: int):
        """Converte (col_visual, linha_visual) para casa chess (0..63)."""
        if self.cor_jogador == chess.WHITE:
            col_f = col_vis
            fila_r = 7 - linha_vis
        else:
            col_f = 7 - col_vis
            fila_r = linha_vis
        return chess.square(col_f, fila_r)

    def _desenhar_tabuleiro(self):
        if not HAS_CHESS:
            return
        self.canvas.delete("all")

        # Fundo tático de alto contraste compatível com peças brancas e pretas
        # Tabuleiro vinho/carmesim: peças claras em amarelo, escuras em carmesim
        cor_clara = "#3A0515"
        cor_escura = "#1A0209"
        cor_selecionada = "#5A4A00"
        cor_destino = CP_AQUA

        ox = self.margem_coord
        oy = 0
        lado_tab = self.tamanho_casa * 8

        # Faixa superior (letras a-h) e faixa esquerda (números 1-8)
        self.canvas.create_rectangle(0, 0, ox + lado_tab, oy + lado_tab, fill=CP_BG_DARK, outline="")

        ultimo_lance = self.board.move_stack[-1] if self.board.move_stack else None

        for linha_vis in range(8):
            for col_vis in range(8):
                casa = self._grid_para_casa(col_vis, linha_vis)
                x0 = ox + col_vis * self.tamanho_casa
                y0 = oy + linha_vis * self.tamanho_casa
                x1 = x0 + self.tamanho_casa
                y1 = y0 + self.tamanho_casa

                eh_clara = (linha_vis + col_vis) % 2 == 0
                fill = cor_clara if eh_clara else cor_escura

                if ultimo_lance and (casa == ultimo_lance.from_square or casa == ultimo_lance.to_square):
                    fill = "#5A071D" if eh_clara else "#3A0414"

                if casa == self.casa_selecionada:
                    fill = cor_selecionada

                borda_casa = CP_YELLOW if casa == self.casa_selecionada else (
                    "#5A0A20" if eh_clara else "#2A0410"
                )
                self.canvas.create_rectangle(x0, y0, x1, y1, fill=fill, outline=borda_casa, width=1)

                # Indicador de lance legal
                if casa in self.lances_legais_selecionados:
                    cx = (x0 + x1) / 2
                    cy = (y0 + y1) / 2
                    if self.board.piece_at(casa):
                        r = 22
                        self.canvas.create_oval(cx - r, cy - r, cx + r, cy + r, outline=CP_CRIMSON, width=2)
                    else:
                        r = 7
                        self.canvas.create_oval(cx - r, cy - r, cx + r, cy + r, fill=cor_destino, outline="")

                # Desenha peça com alto contraste
                peca = self.board.piece_at(casa)
                if peca:
                    simbolo = UNICODE_PECAS.get(peca.symbol(), peca.symbol())
                    cx = (x0 + x1) / 2
                    cy = (y0 + y1) / 2 + 1
                    if peca.color == chess.WHITE:
                        # Peças claras: sombra escura + glifo amarelo NETRUNNER
                        self.canvas.create_text(
                            cx + 1.5, cy + 1.5,
                            text=simbolo,
                            font=("DejaVu Sans", 31),
                            fill="#05060A"
                        )
                        self.canvas.create_text(
                            cx, cy,
                            text=simbolo,
                            font=("DejaVu Sans", 31),
                            fill=CP_YELLOW
                        )
                    else:
                        # Peças escuras: halo aqua sutil + glifo carmesim
                        self.canvas.create_text(
                            cx - 1, cy - 1,
                            text=simbolo,
                            font=("DejaVu Sans", 31),
                            fill=CP_AQUA
                        )
                        self.canvas.create_text(
                            cx + 1, cy + 1,
                            text=simbolo,
                            font=("DejaVu Sans", 31),
                            fill=CP_AQUA
                        )
                        self.canvas.create_text(
                            cx, cy,
                            text=simbolo,
                            font=("DejaVu Sans", 31),
                            fill=CP_CRIMSON
                        )

        # Coordenadas nas bordas: números (1-8) à esquerda e letras (a-h) embaixo
        for linha_vis in range(8):
            casa_esq = self._grid_para_casa(0, linha_vis)
            num_label = str(chess.square_rank(casa_esq) + 1)
            cy = oy + linha_vis * self.tamanho_casa + self.tamanho_casa / 2
            self.canvas.create_text(
                ox // 2, cy,
                text=num_label,
                font=(FONTE_MONO, 10, "bold"),
                fill=CP_CYAN
            )

        y_letras = oy + lado_tab + (self.margem_coord // 2)
        for col_vis in range(8):
            casa_inf = self._grid_para_casa(col_vis, 7)
            letra_label = chess.FILE_NAMES[chess.square_file(casa_inf)]
            cx = ox + col_vis * self.tamanho_casa + self.tamanho_casa / 2
            self.canvas.create_text(
                cx, y_letras,
                text=letra_label,
                font=(FONTE_MONO, 10, "bold"),
                fill=CP_YELLOW
            )

    def _ao_clicar_canvas(self, evento):
        if self.ia_pensando or self.board.is_game_over() or self.board.turn != self.cor_jogador:
            return
        col_vis = int((evento.x - self.margem_coord) // self.tamanho_casa)
        linha_vis = int(evento.y // self.tamanho_casa)
        if not (0 <= col_vis < 8 and 0 <= linha_vis < 8):
            return
        casa = self._grid_para_casa(col_vis, linha_vis)

        if self.casa_selecionada is not None and casa in self.lances_legais_selecionados:
            lance = chess.Move(self.casa_selecionada, casa)
            if chess.Move(self.casa_selecionada, casa, promotion=chess.QUEEN) in self.board.legal_moves:
                lance = chess.Move(self.casa_selecionada, casa, promotion=chess.QUEEN)
            self._aplicar_lance_jogador(lance)
            return

        peca = self.board.piece_at(casa)
        if peca and peca.color == self.cor_jogador:
            self.casa_selecionada = casa
            self.lances_legais_selecionados = {
                m.to_square for m in self.board.legal_moves if m.from_square == casa
            }
        else:
            self.casa_selecionada = None
            self.lances_legais_selecionados = set()

        self._desenhar_tabuleiro()

    def _aplicar_lance_jogador(self, lance: chess.Move):
        self.board.push(lance)
        self.casa_selecionada = None
        self.lances_legais_selecionados = set()
        self._desenhar_tabuleiro()
        self._atualizar_historico()

        if self._verificar_fim_de_jogo():
            return

        self._disparar_turno_ia()

    def _disparar_turno_ia(self):
        self.ia_pensando = True
        cor_ia_txt = "Pretas" if self.cor_jogador == chess.WHITE else "Brancas"
        self.lbl_status.configure(text=f"ALFRED ({cor_ia_txt}) calculando...")
        threading.Thread(target=self._executar_lance_ia, daemon=True).start()

    def _executar_lance_ia(self):
        lance_escolhido = self._escolher_melhor_lance_ia(profundidade=2)
        if lance_escolhido and lance_escolhido in self.board.legal_moves:
            self.board.push(lance_escolhido)
        self.ia_pensando = False
        self.after(0, self._pos_lance_ia)

    def _pos_lance_ia(self):
        self._desenhar_tabuleiro()
        self._atualizar_historico()
        if not self._verificar_fim_de_jogo():
            lado_txt = "Brancas" if self.cor_jogador == chess.WHITE else "Pretas"
            self.lbl_status.configure(text=f"Sua vez ({lado_txt}).")

    def _ajustar_elo_adaptativo(self, resultado_jogador: str):
        """Ajusta o ELO do ALFRED dinamicamente com base no desempenho da partida."""
        if resultado_jogador == "vitoria_jogador":
            self.streak_vitorias += 1
            self.streak_derrotas = 0
            delta = min(140, 60 + (self.streak_vitorias - 1) * 25)
            self.elo_alfred = min(2200, self.elo_alfred + delta)
        elif resultado_jogador == "derrota_jogador":
            self.streak_derrotas += 1
            self.streak_vitorias = 0
            delta = min(120, 45 + (self.streak_derrotas - 1) * 20)
            self.elo_alfred = max(700, self.elo_alfred - delta)
        else:
            self.streak_vitorias = 0
            self.streak_derrotas = 0
            self.elo_alfred += 10 if self.elo_alfred < 1200 else -10

        if hasattr(self, "lbl_topo"):
            self.lbl_topo.configure(
                text=f"ALFRED // ELO {self.elo_alfred} (ADAPTATIVO)"
            )

    def _avaliar_posicao(self, board_ref) -> int:
        """Avalia a posição do ponto de vista da IA (cor oposta à do jogador)."""
        cor_ia = chess.BLACK if self.cor_jogador == chess.WHITE else chess.WHITE
        if board_ref.is_checkmate():
            return -99999 if board_ref.turn == cor_ia else 99999
        if board_ref.is_stalemate() or board_ref.is_insufficient_material():
            return 0

        score = 0
        for casa, peca in board_ref.piece_map().items():
            val = VALORES_PECA.get(peca.symbol().lower(), 0)
            fila = chess.square_rank(casa)
            col = chess.square_file(casa)
            bonus_centro = (3.5 - abs(3.5 - fila)) + (3.5 - abs(3.5 - col))
            total_peca = val + int(bonus_centro * 6)
            if peca.color == cor_ia:
                score += total_peca
            else:
                score -= total_peca
        return score

    def _minimax(self, board_ref, profundidade: int, alpha: int, beta: int, maximizando: bool) -> int:
        if profundidade == 0 or board_ref.is_game_over():
            return self._avaliar_posicao(board_ref)

        lances = list(board_ref.legal_moves)
        lances.sort(key=lambda m: 1 if board_ref.is_capture(m) else 0, reverse=True)

        if maximizando:
            melhor = -10**9
            for m in lances:
                board_ref.push(m)
                val = self._minimax(board_ref, profundidade - 1, alpha, beta, False)
                board_ref.pop()
                if val > melhor:
                    melhor = val
                alpha = max(alpha, melhor)
                if beta <= alpha:
                    break
            return melhor
        else:
            pior = 10**9
            for m in lances:
                board_ref.push(m)
                val = self._minimax(board_ref, profundidade - 1, alpha, beta, True)
                board_ref.pop()
                if val < pior:
                    pior = val
                beta = min(beta, pior)
                if beta <= alpha:
                    break
            return pior

    def _escolher_melhor_lance_ia(self, profundidade: int = 2) -> "chess.Move | None":
        lances = list(self.board.legal_moves)
        if not lances:
            return None

        if len(self.board.move_stack) < 2:
            if self.cor_jogador == chess.WHITE:
                preferidos = [uci for uci in ("e7e5", "c7c5", "e7e6", "g8f6") if chess.Move.from_uci(uci) in lances]
            else:
                preferidos = [uci for uci in ("e2e4", "d2d4", "g1f3", "c2c4") if chess.Move.from_uci(uci) in lances]
            if preferidos:
                return chess.Move.from_uci(random.choice(preferidos))

        copia = self.board.copy()
        melhor_lance = lances[0]
        melhor_valor = -10**9
        for m in lances:
            copia.push(m)
            val = self._minimax(copia, profundidade - 1, -10**9, 10**9, False)
            copia.pop()
            ruido_elo = max(0, int((1850 - self.elo_alfred) / 45))
            val_candidato = val + (random.randint(-ruido_elo, ruido_elo) if ruido_elo > 0 else 0)
            if val_candidato > melhor_valor:
                melhor_valor = val_candidato
                melhor_lance = m
        return melhor_lance

    def _verificar_fim_de_jogo(self) -> bool:
        if not self.board.is_game_over():
            if self.board.is_check():
                turno = "Brancas" if self.board.turn == chess.WHITE else "Pretas"
                self.lbl_status.configure(text=f"XEQUE! Vez das {turno}.")
            return False

        lado_jogador_txt = "Brancas" if self.cor_jogador == chess.WHITE else "Pretas"
        lado_ia_txt = "Pretas" if self.cor_jogador == chess.WHITE else "Brancas"

        if self.board.is_checkmate():
            jogador_venceu = (self.board.turn != self.cor_jogador)
            vencedor = f"Você ({lado_jogador_txt})" if jogador_venceu else f"ALFRED ({lado_ia_txt})"
            self._ajustar_elo_adaptativo("vitoria_jogador" if jogador_venceu else "derrota_jogador")
            msg = f"Xeque-mate! Vencedor: {vencedor}."
        elif self.board.is_stalemate():
            self._ajustar_elo_adaptativo("empate")
            msg = "Empate por afogamento (stalemate)."
        elif self.board.is_insufficient_material():
            self._ajustar_elo_adaptativo("empate")
            msg = "Empate por material insuficiente."
        else:
            self._ajustar_elo_adaptativo("empate")
            msg = "Partida encerrada."

        self.lbl_status.configure(text=msg)
        self._escrever_mentor(msg + "\nClique em 'NOVO' para jogar outra partida.")
        return True

    def novo_jogo(self, iniciar_ia_se_pretas: bool = True):
        if self.ia_pensando:
            return
        self.board.reset()
        self.casa_selecionada = None
        self.lances_legais_selecionados = set()
        self._desenhar_tabuleiro()
        self._atualizar_historico()

        lado_txt = "Brancas" if self.cor_jogador == chess.WHITE else "Pretas"
        self.lbl_status.configure(text=f"Nova partida ({lado_txt}).")
        self._escrever_mentor(
            f"Tabuleiro reiniciado jogando com {lado_txt}. "
            "Controle o centro, desenvolva peças leves e proteja o rei."
        )

        if iniciar_ia_se_pretas and self.cor_jogador == chess.BLACK:
            self._disparar_turno_ia()
        else:
            self.lbl_status.configure(text=f"Sua vez ({lado_txt}).")

    def desfazer_lance(self):
        if self.ia_pensando or not self.board.move_stack:
            return
        self.board.pop()
        if self.board.move_stack and self.board.turn != self.cor_jogador:
            self.board.pop()
        self.casa_selecionada = None
        self.lances_legais_selecionados = set()
        self._desenhar_tabuleiro()
        self._atualizar_historico()
        lado_txt = "Brancas" if self.cor_jogador == chess.WHITE else "Pretas"
        self.lbl_status.configure(text=f"Lance desfeito. Sua vez ({lado_txt}).")

    def pedir_dica_ia(self):
        if self.dica_em_andamento or self.board.is_game_over():
            return
        fen = self.board.fen()
        if fen in self._cache_dicas:
            self._escrever_mentor(self._cache_dicas[fen])
            return

        self.dica_em_andamento = True
        self.btn_dica.configure(state="disabled", text="PENSANDO...")
        self._escrever_mentor("Analisando posição rapidamente...")

        lances_legais_san = [self.board.san(m) for m in list(self.board.legal_moves)[:18]]
        cor_alvo_txt = "Brancas" if self.cor_jogador == chess.WHITE else "Pretas"

        def _worker():
            try:
                prompt = (
                    f"Posicao FEN: {fen}\n"
                    f"Lances legais disponiveis: {', '.join(lances_legais_san)}\n"
                    f"Escolha 1 lance legal forte para as {cor_alvo_txt} e explique em no maximo 2 frases curtas em portugues."
                )
                resposta = ollama.chat(
                    model=MODELO_TEXTO,
                    messages=[
                        {"role": "system", "content": "Voce e um tecnico de xadrez objetivo e rapido."},
                        {"role": "user", "content": prompt},
                    ],
                    options=OPCOES_DICAS_RAPIDAS,
                    keep_alive=KEEP_ALIVE_PADRAO,
                )
                texto = (resposta.message.content or "").strip()
                if not texto:
                    texto = f"Sugestao: {lances_legais_san[0]} para desenvolver pecas e manter seguranca do rei."
            except Exception:
                texto = (
                    f"Sugestao rapida: {lances_legais_san[0] if lances_legais_san else 'desenvolver'} "
                    "- priorize centro, desenvolvimento e seguranca do rei."
                )

            self._cache_dicas[fen] = texto
            self.after(0, lambda: self._finalizar_dica(texto))

        threading.Thread(target=_worker, daemon=True).start()

    def _finalizar_dica(self, texto: str):
        self.dica_em_andamento = False
        self.btn_dica.configure(state="normal", text="DICA IA")
        self._escrever_mentor(texto)
