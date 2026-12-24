import caminhos_alfred  # noqa: F401 (registra sys.path do projeto)

import os
import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk

from ferramentas_alfred import PASTA_BASE
from tema_netrunner import (
    CP_YELLOW, CP_AQUA, CP_CRIMSON, CP_CRIMSON_DARK,
    CP_YELLOW_HOVER, CP_CARD_HOVER,
    CP_BG_DARK, CP_PANEL, CP_CARD, CP_BORDER, CP_GREEN, CP_TEXT, CP_MUTED,
    FONTE_MONO, fonte_display,
    CP_TEXTO_DESTAQUE, TEMA_RAIO_CARD,
)
from agente_programacao_alfred import (
    SessaoProgramacao,
    neutralizar_pedido_pasta_ativa,
    preparar_anexos_chat,
    preparar_projeto_para_pedido,
)

_PROMPTS_CHAT_PADRAO = {
    "explicar": "Explique a estrutura, o fluxo e os pontos importantes do projeto.",
    "corrigir": "Corrija os erros de sintaxe, lógica ou execução relevantes do projeto.",
    "depurar": "Corrija os erros de sintaxe, lógica ou execução relevantes do projeto.",
    "refatorar": "Refatore o código mantendo o comportamento e melhorando clareza e organização.",
    "gerar_testes": "Crie ou atualize testes automatizados para o projeto.",
    "testes": "Crie ou atualize testes automatizados para o projeto.",
    "revisar_diff": "Revise o diff atual do projeto e aponte bugs, riscos e melhorias.",
    "revisar": "Revise o diff atual do projeto e aponte bugs, riscos e melhorias.",
    "testar": "Rode os testes do projeto.",
    "rodar": "Rode os testes do projeto.",
}


class EstudioProgramacaoUI(ctk.CTkFrame):
    """Code Studio em modo chat: somente o Alfred Chat, na estética NETRUNNER."""

    def __init__(self, master, **kwargs):
        super().__init__(master, fg_color=CP_BG_DARK, corner_radius=TEMA_RAIO_CARD, **kwargs)
        self.projeto_atual = PASTA_BASE
        self.arquivo_atual = None
        self.gerando = False
        self._dirty = False
        self._buffers = {}
        self._cache_arquivos = {}
        self._log_linhas = []
        self._lock_ia = threading.Lock()
        self.sessao_programacao = None
        self._sessao_projeto = None
        self._cancelar_chat = threading.Event()
        self._checkpoints_pedido = []
        self._chat_fila = queue.Queue()
        self._chat_poll_agendado = False
        self._chat_status_token = 0
        self._chat_status_after = None
        self._chat_status_frases = []
        self._chat_status_inicio = 0.0
        self._chat_ultimo_status_log = ""
        self._anexos_chat = []

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._montar_agente()

    # ------------------------------------------------------------------ #
    # Layout
    # ------------------------------------------------------------------ #
    def _montar_agente(self):
        self.agente = ctk.CTkFrame(
            self, fg_color=CP_PANEL, corner_radius=TEMA_RAIO_CARD,
            border_width=1, border_color=CP_YELLOW,
        )
        self.agente.grid(row=0, column=0, padx=6, pady=6, sticky="nsew")
        self.agente.grid_columnconfigure(0, weight=1)
        self.agente.grid_rowconfigure(3, weight=1)

        cab = ctk.CTkFrame(self.agente, fg_color="transparent")
        cab.grid(row=0, column=0, padx=8, pady=(8, 4), sticky="ew")
        cab.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            cab, text="// ALFRED CHAT", font=fonte_display(11), text_color=CP_YELLOW, anchor="w",
        ).grid(row=0, column=0, sticky="w")
        self.lbl_subtitulo_chat = ctk.CTkLabel(
            cab, text="PEDIDOS DE PROGRAMAÇÃO // CONTEXTO DO PROJETO", font=(FONTE_MONO, 8),
            text_color=CP_AQUA, anchor="w",
        )
        self.lbl_subtitulo_chat.grid(row=1, column=0, sticky="w")
        self.btn_limpar_chat = ctk.CTkButton(
            cab, text="[C]", width=28, height=22, corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_CARD, hover_color=CP_CARD_HOVER, border_width=1, border_color=CP_BORDER,
            text_color=CP_MUTED, font=(FONTE_MONO, 8), command=self.limpar_conversa_chat,
        )
        self.btn_limpar_chat.grid(row=0, column=1, rowspan=2, sticky="e")

        chips = ctk.CTkFrame(self.agente, fg_color="transparent")
        chips.grid(row=1, column=0, padx=8, pady=(0, 4), sticky="ew")
        chips.grid_columnconfigure((0, 1, 2), weight=1)
        acoes = [
            ("EXPLICAR", "explicar"),
            ("CORRIGIR", "corrigir"),
            ("TESTES", "gerar_testes"),
            ("REFATORAR", "refatorar"),
            ("REVISAR", "revisar_diff"),
            ("RODAR", "testar"),
        ]
        self._chips_chat = []
        for idx, (rotulo, modo_chip) in enumerate(acoes):
            r, c = divmod(idx, 3)
            btn = ctk.CTkButton(
                chips, text=rotulo, height=24, corner_radius=TEMA_RAIO_CARD,
                fg_color=CP_CARD, hover_color=CP_CARD_HOVER, border_width=1, border_color=CP_BORDER,
                text_color=CP_YELLOW if idx == 0 else CP_AQUA, font=fonte_display(7),
                command=lambda m=modo_chip: self.enviar_prompt_chat(m),
            )
            btn.grid(row=r, column=c, padx=2, pady=2, sticky="ew")
            self._chips_chat.append(btn)
            if idx == 1:
                self.btn_debug_code = btn
            if idx == 4:
                self.btn_auditar_code = btn

        self.lbl_chat_status = ctk.CTkLabel(
            self.agente, text="STATUS // PRONTO", font=(FONTE_MONO, 8),
            text_color=CP_AQUA, anchor="w",
        )
        self.lbl_chat_status.grid(row=2, column=0, padx=8, pady=(0, 3), sticky="w")

        self.chat_wrap = ctk.CTkFrame(
            self.agente, fg_color=CP_BG_DARK, corner_radius=TEMA_RAIO_CARD,
            border_width=1, border_color=CP_BORDER,
        )
        self.chat_wrap.grid(row=3, column=0, padx=8, pady=(0, 4), sticky="nsew")
        self.chat_wrap.grid_columnconfigure(0, weight=1)
        self.chat_wrap.grid_rowconfigure(0, weight=1)
        self.chat_code = tk.Text(
            self.chat_wrap, wrap="word", font=(FONTE_MONO, 9),
            bg=CP_BG_DARK, fg=CP_TEXT, insertbackground=CP_YELLOW,
            selectbackground=CP_CRIMSON_DARK, selectforeground=CP_TEXT,
            relief="flat", bd=0, highlightthickness=0, padx=6, pady=6,
            width=1, height=1, state="disabled", cursor="arrow",
        )
        self.chat_code.grid(row=0, column=0, sticky="nsew")
        self.chat_scroll = tk.Scrollbar(
            self.chat_wrap, command=self.chat_code.yview, width=8,
            bg=CP_CARD, troughcolor=CP_BG_DARK, activebackground=CP_YELLOW,
            highlightthickness=0, bd=0, relief="flat",
        )
        self.chat_scroll.grid(row=0, column=1, sticky="ns")
        self.chat_code.configure(yscrollcommand=self.chat_scroll.set)
        self._configurar_tags_chat()

        self.lbl_prompt_hint = ctk.CTkLabel(
            self.agente, text="// PROMPT :: Enter envia // Shift+Enter linha",
            font=(FONTE_MONO, 8), text_color=CP_MUTED, anchor="w",
        )
        self.lbl_prompt_hint.grid(row=4, column=0, padx=8, pady=(0, 2), sticky="w")

        self.entry_prompt_code = ctk.CTkTextbox(
            self.agente, height=88, wrap="word", font=(FONTE_MONO, 10),
            fg_color=CP_BG_DARK, text_color=CP_TEXT,
            border_width=1, border_color=CP_BORDER, corner_radius=TEMA_RAIO_CARD,
        )
        self.entry_prompt_code.grid(row=5, column=0, padx=8, pady=(0, 4), sticky="ew")
        self._vincular_atalhos_composer()

        rodape = ctk.CTkFrame(self.agente, fg_color="transparent")
        rodape.grid(row=6, column=0, padx=8, pady=(0, 8), sticky="ew")
        rodape.grid_columnconfigure(1, weight=1)

        self.btn_anexar_chat = ctk.CTkButton(
            rodape, text="ANEXAR", width=64, height=30, corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_CARD, hover_color=CP_CARD_HOVER, border_width=1, border_color=CP_BORDER,
            text_color=CP_YELLOW, font=fonte_display(8), command=self._selecionar_anexos_chat,
        )
        self.btn_anexar_chat.grid(row=0, column=0, sticky="ew")
        self.btn_gerar_code = ctk.CTkButton(
            rodape, text="ENVIAR >>", height=30, corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_YELLOW, hover_color=CP_YELLOW_HOVER, text_color=CP_TEXTO_DESTAQUE,
            font=fonte_display(9), command=lambda: self.enviar_prompt_chat("auto"),
        )
        self.btn_gerar_code.grid(row=0, column=1, padx=(4, 0), sticky="ew")
        self.btn_parar_chat = ctk.CTkButton(
            rodape, text="PARAR", width=54, height=30, corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_CARD, hover_color=CP_CARD_HOVER, border_width=1, border_color=CP_CRIMSON,
            text_color=CP_CRIMSON, font=fonte_display(8),
            state="disabled", command=self.cancelar_geracao_chat,
        )
        self.btn_parar_chat.grid(row=0, column=2, padx=(4, 0), sticky="ew")
        self.btn_reverter_chat = ctk.CTkButton(
            rodape, text="REVERTER", width=74, height=30, corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_CARD, hover_color=CP_CARD_HOVER, border_width=1, border_color=CP_BORDER,
            text_color=CP_AQUA, font=fonte_display(8),
            state="disabled", command=self.reverter_ultima_alteracao_chat,
        )
        self.btn_reverter_chat.grid(row=0, column=3, padx=(4, 0), sticky="ew")
        self._atualizar_rotulo_projeto_chat()
        self._atualizar_hint_anexos_chat()
        self._log_chat_intro()

    # ------------------------------------------------------------------ #
    # Projeto e anexos
    # ------------------------------------------------------------------ #
    def _atualizar_rotulo_projeto_chat(self):
        try:
            nome = Path(str(self.projeto_atual or "")).name or str(self.projeto_atual or "")
            self.lbl_subtitulo_chat.configure(text=f"PEDIDOS DE PROGRAMAÇÃO // PROJETO: {nome}")
        except Exception:
            pass

    def _atualizar_hint_anexos_chat(self):
        try:
            anexos = list(getattr(self, "_anexos_chat", []) or [])
            if anexos:
                nomes = [Path(p).name for p in anexos[:3]]
                extra = f" (+{len(anexos) - 3})" if len(anexos) > 3 else ""
                texto = (
                    "// PROMPT :: Enter envia // Shift+Enter linha // "
                    f"ANEXOS ({len(anexos)}): {', '.join(nomes)}{extra}"
                )
            else:
                texto = "// PROMPT :: Enter envia // Shift+Enter linha"
            self.lbl_prompt_hint.configure(text=texto)
            if hasattr(self, "btn_anexar_chat"):
                self.btn_anexar_chat.configure(text=f"ANEXAR [{len(anexos)}]" if anexos else "ANEXAR")
        except Exception:
            pass

    def _selecionar_anexos_chat(self):
        if self.gerando:
            return
        try:
            caminhos = filedialog.askopenfilenames(
                title="Anexar arquivos ao Alfred Code",
                filetypes=[
                    ("Todos os arquivos", "*"),
                    ("Imagens e GIFs", "*.png *.jpg *.jpeg *.webp *.gif *.bmp *.svg *.ico"),
                    ("Vídeos", "*.mp4 *.mkv *.webm *.mov *.avi *.m4v"),
                    ("Código e texto", "*.py *.pyw *.js *.mjs *.ts *.tsx *.jsx *.json *.html *.css *.md *.txt *.sh *.bash *.yml *.yaml *.toml *.ini *.cfg *.sql *.rs *.go *.c *.h *.cpp *.java *.csv *.xml"),
                ],
            )
        except Exception as exc:
            self._log_chat("ANEXOS // ERRO", f"Não foi possível abrir o seletor de arquivos: {exc}", "erro")
            return
        if not caminhos:
            return
        if isinstance(caminhos, str):
            caminhos = (caminhos,)
        adicionados = 0
        for caminho in caminhos:
            bruto = str(caminho or "").strip()
            if not bruto:
                continue
            try:
                absoluto = os.path.abspath(os.path.expanduser(bruto))
            except Exception:
                continue
            if not os.path.isfile(absoluto):
                continue
            if absoluto in self._anexos_chat:
                continue
            self._anexos_chat.append(absoluto)
            adicionados += 1
        if adicionados:
            self._atualizar_hint_anexos_chat()
            self._definir_status_chat(f"{len(self._anexos_chat)} ANEXO(S) PRONTO(S)", CP_AQUA)
            nomes = ", ".join(Path(p).name for p in self._anexos_chat[-adicionados:])
            self._log_console(f"[CHAT] Anexos adicionados: {nomes}")

    # ------------------------------------------------------------------ #
    # Composer
    # ------------------------------------------------------------------ #
    def _atalho_gerar(self, _event=None):
        self.enviar_prompt_chat("auto")
        return "break"

    def _ao_enter_prompt(self, _event=None):
        self.enviar_prompt_chat("auto")
        return "break"

    def _nova_linha_prompt(self, _event=None):
        self.entry_prompt_code.insert("insert", "\n")
        return "break"

    def _vincular_atalhos_composer(self):
        for widget in (self.entry_prompt_code, getattr(self.entry_prompt_code, "_textbox", None)):
            if widget is None:
                continue
            try:
                widget.bind("<Return>", self._ao_enter_prompt)
                widget.bind("<Shift-Return>", self._nova_linha_prompt)
                widget.bind("<Control-Return>", self._atalho_gerar)
            except Exception:
                pass

    # ------------------------------------------------------------------ #
    # Chat
    # ------------------------------------------------------------------ #
    def _log_console(self, texto: str):
        self._log_linhas.append(str(texto))
        self._log_linhas = self._log_linhas[-80:]

    def _configurar_tags_chat(self):
        mono = (FONTE_MONO, 9)
        mono_bold = (FONTE_MONO, 9, "bold")
        for tag, cfg in {
            "user": {"foreground": CP_YELLOW, "font": mono_bold},
            "alfred": {"foreground": CP_AQUA, "font": mono},
            "status": {"foreground": CP_MUTED, "font": mono},
            "erro": {"foreground": CP_CRIMSON, "font": mono},
            "ok": {"foreground": CP_GREEN, "font": mono_bold},
            "titulo": {"foreground": CP_YELLOW, "font": (FONTE_MONO, 8, "bold")},
            "plano": {"foreground": CP_AQUA, "font": mono},
            "diff_head": {"foreground": CP_YELLOW, "font": (FONTE_MONO, 8, "bold")},
            "diff_add": {"foreground": CP_AQUA, "font": mono},
            "diff_del": {"foreground": CP_CRIMSON, "font": mono},
            "diff_ctx": {"foreground": CP_TEXT, "font": mono},
            "timeline": {"foreground": CP_MUTED, "font": (FONTE_MONO, 8)},
            "ferramenta": {"foreground": CP_YELLOW, "font": (FONTE_MONO, 8, "bold")},
            "terminal": {"foreground": CP_AQUA, "font": mono},
            "terminal_saida": {"foreground": CP_TEXT, "font": mono},
            "diagnostico": {"foreground": CP_AQUA, "font": mono},
        }.items():
            self.chat_code.tag_configure(tag, **cfg)

    def _chat_separador(self):
        conteudo = self.chat_code.get("1.0", "end-1c")
        if conteudo.strip() and not conteudo.endswith("\n\n"):
            self.chat_code.insert("end", "\n" if conteudo.endswith("\n") else "\n\n")

    def _log_chat(self, origem: str, texto: str, tag: str = "alfred"):
        try:
            self.chat_code.configure(state="normal")
            self._chat_separador()
            if origem:
                self.chat_code.insert("end", f"{origem} > ", (tag,))
            self.chat_code.insert("end", f"{texto}\n", (tag,))
            self.chat_code.see("end")
            self.chat_code.configure(state="disabled")
        except Exception:
            pass

    def _log_chat_bloco(self, titulo: str, texto: str, tag: str = "status"):
        try:
            self.chat_code.configure(state="normal")
            self._chat_separador()
            if titulo:
                self.chat_code.insert("end", f"{titulo}\n", ("titulo",))
            self.chat_code.insert("end", f"{texto.rstrip()}\n", (tag,))
            self.chat_code.see("end")
            self.chat_code.configure(state="disabled")
        except Exception:
            pass

    def _log_chat_intro(self):
        self._log_chat(
            "ALFRED",
            "Pronto. Envie um pedido de programação; eu leio o contexto do projeto, "
            "aplico patches reversíveis e rodo os testes quando existirem. "
            "Use ANEXAR para enviar imagens, vídeos, GIFs, arquivos de código e textos.",
            "alfred",
        )

    def _log_chat_diff(self, caminho: str, tipo: str, diff: str):
        try:
            texto = str(diff or "")
            limite = 4200
            if len(texto) > limite:
                texto = texto[:limite] + "\n... [diff truncado]"
            self.chat_code.configure(state="normal")
            self._chat_separador()
            self.chat_code.insert("end", f"// PATCH {str(tipo or 'alterado').upper()} :: {caminho}\n", ("diff_head",))
            for linha in texto.splitlines():
                if linha.startswith("+++") or linha.startswith("---") or linha.startswith("@@"):
                    tag_linha = "diff_head"
                elif linha.startswith("+"):
                    tag_linha = "diff_add"
                elif linha.startswith("-"):
                    tag_linha = "diff_del"
                else:
                    tag_linha = "diff_ctx"
                self.chat_code.insert("end", linha + "\n", (tag_linha,))
            self.chat_code.insert("end", "\n")
            self.chat_code.see("end")
            self.chat_code.configure(state="disabled")
        except Exception:
            pass

    def _append_agent_stream(self, pedaco: str):
        try:
            self.chat_code.configure(state="normal")
            self.chat_code.insert("end", str(pedaco), ("alfred",))
            self.chat_code.see("end")
            self.chat_code.configure(state="disabled")
        except Exception:
            pass

    def _definir_status_chat(self, texto: str, cor: str | None = None):
        try:
            self.lbl_chat_status.configure(text=f"STATUS // {texto}", text_color=cor or CP_YELLOW)
        except Exception:
            pass

    def _parar_animacao_status_chat(self):
        token = int(getattr(self, "_chat_status_token", 0)) + 1
        self._chat_status_token = token
        anterior = getattr(self, "_chat_status_after", None)
        if anterior is not None:
            try:
                self.after_cancel(anterior)
            except Exception:
                pass
        self._chat_status_after = None
        return token

    def _iniciar_status_chat(self, mensagem: str):
        try:
            from nucleo.status_alfred import frase_com_animacao, sequencia_atividade
            frases = sequencia_atividade(mensagem) or ["Alfred está pensando"]
        except Exception:
            def frase_com_animacao(frase, passo=0):
                return f"{frase}{'.' * (1 + int(passo) % 3)}"
            frases = ["Alfred está pensando", "Alfred está organizando as ideias", "Alfred está preparando a resposta"]
        token = self._parar_animacao_status_chat()
        self._chat_status_frases = frases
        self._chat_status_inicio = time.monotonic()
        self._definir_status_chat(frase_com_animacao(frases[0], 0), CP_AQUA)
        self._passo_status_chat(token)

    def _ativar_status_chat_frase(self, texto: str):
        frase = str(texto or "").strip().rstrip(".… ").strip() or "Alfred está pensando"
        try:
            from nucleo.status_alfred import frase_com_animacao
        except Exception:
            def frase_com_animacao(f, passo=0):
                return f"{f}{'.' * (1 + int(passo) % 3)}"
        token = self._parar_animacao_status_chat()
        self._chat_status_frases = [frase]
        self._chat_status_inicio = time.monotonic()
        self._definir_status_chat(frase_com_animacao(frase, 0), CP_AQUA)
        self._passo_status_chat(token)

    def _passo_status_chat(self, token: int):
        if token != getattr(self, "_chat_status_token", 0):
            return
        try:
            from nucleo.status_alfred import frase_com_animacao
            frases = getattr(self, "_chat_status_frases", None) or ["Alfred está pensando"]
            decorrido = max(0.0, time.monotonic() - getattr(self, "_chat_status_inicio", time.monotonic()))
            indice = min(len(frases) - 1, int(decorrido / 2.2))
            passo = int(decorrido / 0.38)
            self._definir_status_chat(frase_com_animacao(frases[indice], passo), CP_AQUA)
            self._chat_status_after = self.after(380, lambda t=token: self._passo_status_chat(t))
        except Exception:
            pass

    def _botoes_chat_ocupado(self, ocupado: bool, rotulo: str | None = None, permitir_parar: bool = True):
        try:
            self.btn_gerar_code.configure(
                state="disabled" if ocupado else "normal",
                text=rotulo or ("GERANDO..." if ocupado else "ENVIAR >>"),
            )
        except Exception:
            pass
        try:
            self.btn_parar_chat.configure(state="normal" if (ocupado and permitir_parar) else "disabled")
        except Exception:
            pass
        tem_checkpoint = bool(self.sessao_programacao and self.sessao_programacao.tem_checkpoint)
        try:
            self.btn_reverter_chat.configure(state="normal" if (not ocupado and tem_checkpoint) else "disabled")
        except Exception:
            pass
        for chip in getattr(self, "_chips_chat", []):
            try:
                chip.configure(state="disabled" if ocupado else "normal")
            except Exception:
                pass
        try:
            self.btn_limpar_chat.configure(state="disabled" if ocupado else "normal")
        except Exception:
            pass
        try:
            self.btn_anexar_chat.configure(state="disabled" if ocupado else "normal")
        except Exception:
            pass

    # ------------------------------------------------------------------ #
    # Sessão do agente
    # ------------------------------------------------------------------ #
    def _obter_sessao_programacao(self):
        projeto = os.path.abspath(str(self.projeto_atual or ""))
        if not projeto or not os.path.isdir(projeto):
            self._log_chat("ERRO", f"Pasta do projeto inválida: {projeto}", "erro")
            return None
        if self.sessao_programacao is not None and self._sessao_projeto == projeto:
            return self.sessao_programacao
        try:
            self.sessao_programacao = SessaoProgramacao(projeto)
            self._sessao_projeto = projeto
            self._checkpoints_pedido = []
        except Exception as exc:
            self._log_chat("ERRO", f"Não foi possível iniciar a sessão de programação: {exc}", "erro")
            return None
        return self.sessao_programacao

    def _ao_evento_chat(self, evento):
        if not isinstance(evento, dict):
            return
        tipo = evento.get("tipo")
        try:
            if tipo == "status":
                texto_status = str(evento.get("texto") or "PROCESSANDO...").strip()
                self._ativar_status_chat_frase(texto_status)
                if texto_status != getattr(self, "_chat_ultimo_status_log", ""):
                    self._chat_ultimo_status_log = texto_status
                    self._log_chat_bloco("// ATIVIDADE", texto_status, "timeline")
            elif tipo == "ferramenta":
                self._ao_evento_ferramenta_chat(evento)
            elif tipo == "anexos":
                linhas = []
                for item in evento.get("anexos") or []:
                    if not isinstance(item, dict):
                        continue
                    nome = str(item.get("nome") or "anexo")
                    categoria = str(item.get("categoria") or "arquivo")
                    caminho = str(item.get("caminho") or "").strip()
                    if caminho:
                        linhas.append(f"- {nome} [{categoria}] -> salvo em {caminho}")
                    elif item.get("texto_incluido"):
                        linhas.append(f"- {nome} [{categoria}] -> conteúdo enviado ao modelo")
                    else:
                        linhas.append(f"- {nome} [{categoria}]")
                if linhas:
                    self._log_chat_bloco("// ANEXOS", "\n".join(linhas), "status")
                for erro in evento.get("erros") or []:
                    self._log_chat("ANEXOS // ERRO", str(erro), "erro")
            elif tipo == "plano":
                passos = [str(p).strip() for p in (evento.get("passos") or []) if str(p).strip()]
                if passos:
                    self._log_chat_bloco(
                        "// PLANO",
                        "\n".join(f"{i + 1}. {p}" for i, p in enumerate(passos[:8])),
                        "plano",
                    )
            elif tipo == "patch":
                self._log_chat_diff(
                    str(evento.get("caminho") or ""),
                    str(evento.get("tipo_alteracao") or "alterado"),
                    str(evento.get("diff") or ""),
                )
            elif tipo == "testes":
                executado = bool(evento.get("executado"))
                ok = bool(evento.get("ok"))
                resumo = str(evento.get("resumo") or "")
                if executado:
                    self._log_chat(
                        "TESTES // OK" if ok else "TESTES // ERRO",
                        resumo,
                        "ok" if ok else "erro",
                    )
                    saida = str(evento.get("saida") or "").strip()
                    if saida and not ok:
                        self._log_chat_bloco("// SAÍDA DOS TESTES", saida[-1500:], "erro")
                else:
                    self._log_chat("TESTES", resumo, "status")
            elif tipo == "checkpoint":
                cid = str(evento.get("id") or "")
                if cid and cid not in self._checkpoints_pedido:
                    self._checkpoints_pedido.append(cid)
                arquivos = evento.get("arquivos") or []
                self._log_console(f"[CHAT] Checkpoint {cid} criado: {', '.join(map(str, arquivos))}")
        except Exception:
            pass

    def _ao_evento_ferramenta_chat(self, evento: dict):
        nome = str(evento.get("nome") or "").strip() or "ferramenta"
        estado = str(evento.get("estado") or "").strip().lower()
        ok = bool(evento.get("ok"))
        bloqueado = bool(evento.get("bloqueado"))
        comando = str(evento.get("comando") or evento.get("comando_executado") or "").strip()
        descricao = str(evento.get("descricao") or "").strip()
        if estado == "executando":
            if nome == "diagnostico_pc":
                self._ativar_status_chat_frase("Alfred está diagnosticando o PC")
                self._log_chat_bloco(
                    "// DIAGNÓSTICO DO PC :: EXECUTANDO",
                    "Coletando RAM, swap, CPU, discos físicos, partições e espaço livre...",
                    "ferramenta",
                )
            else:
                self._ativar_status_chat_frase("Alfred está executando comando no terminal")
                corpo = f"$ {comando}" if comando else "Executando comando no terminal..."
                if descricao:
                    corpo += f"\n{descricao}"
                self._log_chat_bloco("// TERMINAL :: EXECUTANDO", corpo, "ferramenta")
            return
        saida = str(evento.get("saida") or evento.get("stdout") or "").strip()
        stderr = str(evento.get("stderr") or "").strip()
        erro = str(evento.get("erro") or "").strip()
        duracao = evento.get("duracao_s")
        rc = evento.get("returncode")
        if saida and stderr and stderr not in saida:
            corpo = f"{saida}\n[stderr]\n{stderr}"
        else:
            corpo = saida or stderr or erro or ("Concluído." if ok else "Falha sem saída.")
        if len(corpo) > 6000:
            corpo = corpo[:6000].rstrip() + "\n... [saída truncada]"
        if nome == "diagnostico_pc":
            titulo = "// DIAGNÓSTICO DO PC :: " + ("CONCLUÍDO" if ok else "ERRO")
            tag = "diagnostico" if ok else "erro"
            self._log_chat_bloco(titulo, corpo, tag)
            return
        if bloqueado:
            titulo = "// TERMINAL :: BLOQUEADO"
            tag = "erro"
        elif ok:
            titulo = "// TERMINAL :: CONCLUÍDO"
            tag = "terminal_saida"
        else:
            sufixo_rc = f" (rc={rc})" if rc is not None else ""
            titulo = f"// TERMINAL :: ERRO{sufixo_rc}"
            tag = "erro"
        cabecalho = f"$ {comando}" if comando else "$"
        rodape = ""
        if rc is not None or duracao is not None:
            partes = []
            if rc is not None:
                partes.append(f"rc={rc}")
            if duracao is not None:
                partes.append(f"{float(duracao):.2f}s")
            rodape = "\n[" + " em ".join(partes) + "]"
        self._log_chat_bloco(titulo, f"{cabecalho}\n{corpo}{rodape}", tag)

    def _recarregar_apos_chat(self, arquivos):
        if not arquivos:
            return
        for rel in arquivos:
            bruto = str(rel or "").strip()
            if not bruto:
                continue
            alvo = bruto if os.path.isabs(bruto) else os.path.join(self.projeto_atual, bruto)
            self._cache_arquivos.pop(os.path.abspath(alvo), None)

    def _agendar_poll_chat(self):
        if self._chat_poll_agendado:
            return
        self._chat_poll_agendado = True
        try:
            self.after(40, self._drenar_fila_chat)
        except Exception:
            self._chat_poll_agendado = False

    def _drenar_fila_chat(self):
        self._chat_poll_agendado = False
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        try:
            while True:
                tipo_item, payload = self._chat_fila.get_nowait()
                if tipo_item == "evento":
                    self._ao_evento_chat(payload)
                elif tipo_item == "resultado":
                    self._finalizar_chat(payload)
                elif tipo_item == "reversao":
                    self._finalizar_reversao_chat(payload)
        except queue.Empty:
            pass
        except Exception as exc:
            self._log_console(f"[CHAT] Falha ao processar evento: {exc}")
        if self.gerando or not self._chat_fila.empty():
            try:
                self._chat_poll_agendado = True
                self.after(40, self._drenar_fila_chat)
            except Exception:
                self._chat_poll_agendado = False

    def _finalizar_chat(self, resultado):
        self.gerando = False
        self._parar_animacao_status_chat()
        self._cancelar_chat.clear()
        resultado = resultado if isinstance(resultado, dict) else {}
        self._checkpoints_pedido = [str(c) for c in (resultado.get("checkpoints") or []) if c]
        self._recarregar_apos_chat(resultado.get("arquivos_alterados") or [])
        cancelado = bool(resultado.get("cancelado"))
        ok = bool(resultado.get("ok"))
        if cancelado:
            self._definir_status_chat("CANCELADO", CP_YELLOW)
            tag_resposta = "status"
        elif ok:
            self._definir_status_chat("CONCLUÍDO", CP_AQUA)
            tag_resposta = "alfred"
        else:
            self._definir_status_chat("ERRO", CP_CRIMSON)
            tag_resposta = "erro"
        resposta = str(resultado.get("resposta") or "").strip()
        if not resposta:
            resposta = "Pedido concluído." if ok else "Não consegui concluir o pedido."
        self._log_chat("ALFRED", resposta, tag_resposta)
        duracao = resultado.get("duracao_s", 0)
        estado = "cancelado" if cancelado else ("concluído" if ok else "com erro")
        self._log_console(f"[CHAT] Pedido {estado} em {duracao}s.")
        self._botoes_chat_ocupado(False)
        if not cancelado and ok:
            self._definir_status_chat("PRONTO", CP_AQUA)

    def enviar_prompt_chat(self, modo: str = "auto"):
        if self.gerando:
            return
        modo_norm = str(modo or "auto").strip().lower()
        prompt = self.entry_prompt_code.get("1.0", "end-1c").strip()
        if not prompt:
            prompt = _PROMPTS_CHAT_PADRAO.get(modo_norm, "")
        if not prompt:
            return

        preparo_projeto = preparar_projeto_para_pedido(prompt, self.projeto_atual)
        if not preparo_projeto.get("ok"):
            erro_pasta = str(preparo_projeto.get("erro") or "pasta bloqueada pela política de segurança")
            self._log_chat("ERRO", erro_pasta, "erro")
            self._definir_status_chat("PASTA BLOQUEADA", CP_CRIMSON)
            return
        orientacao = ""
        if preparo_projeto.get("mudou"):
            self.projeto_atual = str(preparo_projeto.get("projeto") or self.projeto_atual)
            self.sessao_programacao = None
            self._sessao_projeto = None
            self._checkpoints_pedido = []
            self._atualizar_rotulo_projeto_chat()
            acao = "criada" if preparo_projeto.get("criado") else "ativada"
            self._log_chat_bloco(
                "// PROJETO",
                f"Pasta {acao}: {self.projeto_atual}\nOs próximos pedidos serão relativos a esta pasta.",
                "status",
            )
            orientacao = (
                f"\n\n[PROJETO ATIVO: {self.projeto_atual}. "
                "A pasta solicitada já foi criada/ativada pelo sistema e é a raiz ativa; a etapa de criação da pasta já está concluída. "
                "NÃO crie uma pasta com esse mesmo nome, NÃO execute mkdir para recriar a pasta e ignore qualquer trecho do pedido "
                "que mande criar essa pasta. Use caminhos relativos a partir dela e crie os arquivos completos do projeto diretamente na raiz.]"
            )
        elif preparo_projeto.get("atual"):
            orientacao = (
                f"\n\n[PROJETO ATIVO: {self.projeto_atual}. "
                "Esta pasta já existe e é a raiz ativa: NÃO crie uma subpasta com o mesmo nome nem execute mkdir para recriar a pasta. "
                "Use caminhos relativos a partir dela.]"
            )

        sessao = self._obter_sessao_programacao()
        if sessao is None:
            return
        self.gerando = True
        self._cancelar_chat.clear()
        self._checkpoints_pedido = []
        self._chat_ultimo_status_log = ""
        anexos_pendentes = list(self._anexos_chat or [])
        self._anexos_chat = []
        self._atualizar_hint_anexos_chat()
        projeto_sessao = str(self._sessao_projeto or self.projeto_atual)
        prompt_modelo_base = prompt
        if preparo_projeto.get("mudou") or preparo_projeto.get("atual"):
            prompt_modelo_base = neutralizar_pedido_pasta_ativa(prompt, Path(self.projeto_atual).name)
        rotulo_modo = modo_norm.upper() if modo_norm not in {"", "auto"} else "AUTO"
        texto_usuario = prompt
        if anexos_pendentes:
            nomes_anexos = ", ".join(Path(p).name for p in anexos_pendentes)
            texto_usuario += f"\n[ANEXOS: {nomes_anexos}]"
        self._log_chat(f"VOCÊ [{rotulo_modo}]", texto_usuario, "user")
        self.entry_prompt_code.delete("1.0", "end")
        self._botoes_chat_ocupado(True)
        self._iniciar_status_chat(prompt)
        self._log_console(f"[CHAT] Pedido enviado ({rotulo_modo}): {prompt[:160]}")
        self._agendar_poll_chat()

        def _worker():
            try:
                with self._lock_ia:
                    prompt_modelo = prompt_modelo_base + orientacao
                    if anexos_pendentes:
                        self._chat_fila.put(("evento", {"tipo": "status", "texto": "Alfred está preparando os anexos..."}))
                        prep = preparar_anexos_chat(projeto_sessao, anexos_pendentes)
                        self._chat_fila.put(("evento", {
                            "tipo": "anexos",
                            "anexos": list(prep.get("anexos") or []),
                            "erros": list(prep.get("erros") or []),
                        }))
                        if prep.get("prompt"):
                            prompt_modelo = f"{prompt_modelo}\n\n{prep['prompt']}"
                        if not prep.get("ok"):
                            erro_anexo = str(prep.get("erro") or "anexos inválidos")
                            self._chat_fila.put(("resultado", {
                                "ok": False,
                                "cancelado": False,
                                "erro": erro_anexo,
                                "resposta": f"Não foi possível preparar os anexos: {erro_anexo}",
                                "arquivos_alterados": [],
                                "checkpoints": [],
                                "duracao_s": 0,
                            }))
                            return
                    resultado = sessao.processar(
                        prompt_modelo,
                        modo=modo_norm,
                        cancelar=self._cancelar_chat.is_set,
                        on_evento=lambda ev: self._chat_fila.put(("evento", dict(ev))),
                    )
            except Exception as exc:
                resultado = {
                    "ok": False,
                    "cancelado": False,
                    "erro": str(exc),
                    "resposta": f"Falha no agente de programação: {exc}",
                    "arquivos_alterados": [],
                    "checkpoints": [],
                    "duracao_s": 0,
                }
            self._chat_fila.put(("resultado", resultado))

        threading.Thread(target=_worker, daemon=True, name="AlfredCodeChat").start()

    def pedir_codigo_ia(self, modo: str = "gerar"):
        self.enviar_prompt_chat(modo or "gerar")

    def cancelar_geracao_chat(self):
        if not self.gerando:
            return
        self._cancelar_chat.set()
        self._parar_animacao_status_chat()
        self._definir_status_chat("CANCELANDO...", CP_YELLOW)
        try:
            self.btn_parar_chat.configure(state="disabled")
        except Exception:
            pass
        self._log_console("[CHAT] Cancelamento solicitado.")

    def reverter_ultima_alteracao_chat(self):
        if self.gerando:
            return
        sessao = self.sessao_programacao
        if sessao is None or not sessao.tem_checkpoint:
            self._log_chat("ALFRED", "Nenhuma alteração para reverter.", "status")
            return
        ids = list(self._checkpoints_pedido or [])
        self.gerando = True
        self._botoes_chat_ocupado(True, rotulo="REVERTENDO...", permitir_parar=False)
        self._parar_animacao_status_chat()
        self._definir_status_chat("REVERTENDO...", CP_YELLOW)
        self._agendar_poll_chat()

        def _worker():
            try:
                with self._lock_ia:
                    resultado = sessao.reverter_ate(ids) if ids else sessao.reverter_ultimo()
            except Exception as exc:
                resultado = {"ok": False, "erro": str(exc), "arquivos": [], "revertidos": []}
            self._chat_fila.put(("reversao", resultado))

        threading.Thread(target=_worker, daemon=True, name="AlfredCodeRevert").start()

    def _finalizar_reversao_chat(self, resultado):
        self.gerando = False
        self._parar_animacao_status_chat()
        resultado = resultado if isinstance(resultado, dict) else {}
        if resultado.get("ok"):
            arquivos = [str(a) for a in (resultado.get("arquivos") or [])]
            self._checkpoints_pedido = []
            self._log_chat(
                "ALFRED",
                "Alterações revertidas: " + (", ".join(arquivos) if arquivos else "checkpoint restaurado."),
                "alfred",
            )
            self._recarregar_apos_chat(arquivos)
            self._definir_status_chat("REVERTIDO", CP_AQUA)
            self._log_console("[CHAT] Último checkpoint revertido.")
        else:
            self._log_chat("ALFRED", f"Não foi possível reverter: {resultado.get('erro') or 'erro desconhecido'}", "erro")
            self._definir_status_chat("ERRO", CP_CRIMSON)
        self._botoes_chat_ocupado(False)

    def limpar_conversa_chat(self):
        if self.gerando:
            return
        try:
            self.chat_code.configure(state="normal")
            self.chat_code.delete("1.0", "end")
            self.chat_code.configure(state="disabled")
        except Exception:
            pass
        self.sessao_programacao = None
        self._sessao_projeto = None
        self._checkpoints_pedido = []
        self._anexos_chat = []
        self._atualizar_hint_anexos_chat()
        self._chat_ultimo_status_log = ""
        self._parar_animacao_status_chat()
        self._definir_status_chat("PRONTO", CP_AQUA)
        self._botoes_chat_ocupado(False)
        self._log_chat_intro()
