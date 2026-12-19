import os
import re
import time
import threading
from tkinter import filedialog
import customtkinter as ctk
import ollama
from ferramentas_alfred import (
    MODELO_TEXTO,
    PASTA_BASE,
    OPCOES_CODIGO,
    abrir_no_vscode,
    criar_arquivo,
    executar_codigo_universal,
    corrigir_codigo_com_ia,
    analisar_codigo_profundo,
    _validar_codigo_antes_de_aplicar,
)

CP_BG_DARK = "#090A0F"
CP_PANEL = "#11131D"
CP_CARD = "#171A28"
CP_BORDER = "#2A2F45"
CP_YELLOW = "#FCEE0A"
CP_CYAN = "#00F0FF"
CP_MAGENTA = "#FF003C"
CP_GREEN = "#00FF9F"
CP_TEXT = "#E2E8F0"
CP_MUTED = "#8B95B0"

_OPCOES_CODE_TURBO = dict(OPCOES_CODIGO) if isinstance(OPCOES_CODIGO, dict) else {}
_OPCOES_CODE_TURBO.setdefault("num_ctx", 4096)
_OPCOES_CODE_TURBO.setdefault("num_predict", 2048)
_OPCOES_CODE_TURBO["temperature"] = min(float(_OPCOES_CODE_TURBO.get("temperature", 0.2)), 0.2)


class EstudioProgramacaoUI(ctk.CTkFrame):
    def __init__(self, master, **kwargs):
        super().__init__(master, fg_color=CP_BG_DARK, corner_radius=12, **kwargs)
        self.projeto_atual = PASTA_BASE
        self.arquivo_atual = None
        self.gerando = False
        self._cache_auditoria = {}
        self._cache_arquivos = {}
        self._lock_ia = threading.Lock()

        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.sidebar = ctk.CTkFrame(
            self, width=250, fg_color=CP_PANEL, corner_radius=10,
            border_width=1, border_color=CP_CYAN
        )
        self.sidebar.grid(row=0, column=0, padx=(10, 8), pady=10, sticky="ns")
        self.sidebar.grid_propagate(False)
        self.sidebar.grid_rowconfigure(3, weight=1)
        self.sidebar.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            self.sidebar,
            text="// CODE STUDIO 2077 TURBO",
            font=("Consolas", 13, "bold"),
            text_color=CP_YELLOW
        ).grid(row=0, column=0, padx=14, pady=(12, 2), sticky="w")

        self.lbl_projeto = ctk.CTkLabel(
            self.sidebar,
            text=os.path.basename(self.projeto_atual),
            font=("Consolas", 11),
            text_color=CP_CYAN
        )
        self.lbl_projeto.grid(row=1, column=0, padx=14, pady=(0, 8), sticky="w")

        barra_proj = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        barra_proj.grid(row=2, column=0, padx=10, pady=(0, 8), sticky="ew")

        ctk.CTkButton(
            barra_proj,
            text="Pasta",
            width=66,
            height=30,
            corner_radius=6,
            fg_color=CP_CARD,
            hover_color="#23283D",
            border_width=1,
            border_color=CP_BORDER,
            font=("Consolas", 11, "bold"),
            command=self.escolher_pasta_projeto
        ).pack(side="left", padx=(0, 4))

        ctk.CTkButton(
            barra_proj,
            text="Novo",
            width=66,
            height=30,
            corner_radius=6,
            fg_color=CP_CARD,
            hover_color="#23283D",
            border_width=1,
            border_color=CP_BORDER,
            font=("Consolas", 11, "bold"),
            command=self.novo_arquivo_rapido
        ).pack(side="left", padx=(0, 4))

        ctk.CTkButton(
            barra_proj,
            text="VSCode",
            width=76,
            height=30,
            corner_radius=6,
            fg_color=CP_YELLOW,
            hover_color="#D9CC00",
            text_color="#090A0F",
            font=("Consolas", 11, "bold"),
            command=self.abrir_projeto_vscode
        ).pack(side="left")

        self.lista_arquivos = ctk.CTkScrollableFrame(
            self.sidebar, fg_color=CP_BG_DARK, corner_radius=8
        )
        self.lista_arquivos.grid(row=3, column=0, padx=10, pady=(0, 10), sticky="nsew")

        self.main_area = ctk.CTkFrame(self, fg_color="transparent")
        self.main_area.grid(row=0, column=1, padx=(0, 10), pady=10, sticky="nsew")
        self.main_area.grid_columnconfigure(0, weight=1)
        self.main_area.grid_rowconfigure(1, weight=3)
        self.main_area.grid_rowconfigure(3, weight=1)

        self.top_bar = ctk.CTkFrame(
            self.main_area, fg_color=CP_PANEL, corner_radius=10,
            border_width=1, border_color=CP_BORDER
        )
        self.top_bar.grid(row=0, column=0, pady=(0, 8), sticky="ew")

        self.entry_nome_arquivo = ctk.CTkEntry(
            self.top_bar,
            placeholder_text="ex: script.py, Main.java, app.js, main.cpp, algo.go...",
            height=34,
            corner_radius=6,
            fg_color=CP_BG_DARK,
            border_color=CP_CYAN,
            text_color=CP_TEXT,
            font=("Consolas", 12)
        )
        self.entry_nome_arquivo.pack(side="left", fill="x", expand=True, padx=(10, 6), pady=8)

        self.combo_linguagem = ctk.CTkOptionMenu(
            self.top_bar,
            values=[
                "Auto (Extensão)", "python", "javascript", "typescript", "java",
                "cpp", "c", "go", "rust", "php", "ruby", "lua", "powershell",
                "batch", "bash", "sql", "html"
            ],
            width=130,
            height=34,
            corner_radius=6,
            fg_color=CP_CARD,
            button_color="#23283D",
            text_color=CP_YELLOW,
            font=("Consolas", 11, "bold"),
        )
        self.combo_linguagem.set("Auto (Extensão)")
        self.combo_linguagem.pack(side="left", padx=(0, 6), pady=8)

        ctk.CTkButton(
            self.top_bar,
            text="Validar & Salvar",
            width=125,
            height=34,
            corner_radius=6,
            fg_color=CP_CARD,
            hover_color="#23283D",
            border_width=1,
            border_color=CP_CYAN,
            text_color=CP_CYAN,
            font=("Consolas", 11, "bold"),
            command=self.salvar_editor
        ).pack(side="left", padx=(0, 6), pady=8)

        ctk.CTkButton(
            self.top_bar,
            text="▶ EXECUTAR",
            width=110,
            height=34,
            corner_radius=6,
            fg_color=CP_GREEN,
            hover_color="#00CC80",
            text_color="#090A0F",
            font=("Consolas", 11, "bold"),
            command=self.executar_codigo_editor
        ).pack(side="left", padx=(0, 6), pady=8)

        ctk.CTkButton(
            self.top_bar,
            text="VSCode",
            width=75,
            height=34,
            corner_radius=6,
            fg_color=CP_YELLOW,
            hover_color="#D9CC00",
            text_color="#090A0F",
            font=("Consolas", 11, "bold"),
            command=self.abrir_arquivo_vscode
        ).pack(side="left", padx=(0, 10), pady=8)

        self.editor = ctk.CTkTextbox(
            self.main_area,
            wrap="none",
            font=("Consolas", 13),
            fg_color=CP_BG_DARK,
            text_color=CP_TEXT,
            border_width=1,
            border_color=CP_BORDER,
            corner_radius=10
        )
        self.editor.grid(row=1, column=0, sticky="nsew")

        self.barra_ia = ctk.CTkFrame(
            self.main_area, fg_color=CP_PANEL, corner_radius=10,
            border_width=1, border_color=CP_MAGENTA
        )
        self.barra_ia.grid(row=2, column=0, pady=8, sticky="ew")

        self.entry_prompt_code = ctk.CTkEntry(
            self.barra_ia,
            placeholder_text="Descreva o código para gerar, auditar AST/bugs ou refatorar...",
            height=36,
            corner_radius=6,
            fg_color=CP_BG_DARK,
            border_color=CP_BORDER,
            text_color=CP_TEXT,
            font=("Consolas", 12)
        )
        self.entry_prompt_code.pack(side="left", fill="x", expand=True, padx=(10, 6), pady=8)
        self.entry_prompt_code.bind("<Return>", lambda e: self.pedir_codigo_ia("gerar"))

        self.btn_gerar_code = ctk.CTkButton(
            self.barra_ia,
            text="✦ GERAR",
            width=105,
            height=36,
            corner_radius=6,
            fg_color=CP_YELLOW,
            hover_color="#D9CC00",
            text_color="#090A0F",
            font=("Consolas", 11, "bold"),
            command=lambda: self.pedir_codigo_ia("gerar")
        )
        self.btn_gerar_code.pack(side="left", padx=(0, 6), pady=8)

        self.btn_auditar_code = ctk.CTkButton(
            self.barra_ia,
            text="🔍 AUDITORIA AST",
            width=135,
            height=36,
            corner_radius=6,
            fg_color=CP_CYAN,
            hover_color="#00C4D4",
            text_color="#090A0F",
            font=("Consolas", 11, "bold"),
            command=self.auditar_codigo_editor
        )
        self.btn_auditar_code.pack(side="left", padx=(0, 6), pady=8)

        self.btn_debug_code = ctk.CTkButton(
            self.barra_ia,
            text="⚡ AUTO-CORRIGIR",
            width=130,
            height=36,
            corner_radius=6,
            fg_color=CP_MAGENTA,
            hover_color="#C9002F",
            text_color="#FFFFFF",
            font=("Consolas", 11, "bold"),
            command=lambda: self.pedir_codigo_ia("depurar")
        )
        self.btn_debug_code.pack(side="left", padx=(0, 10), pady=8)

        self.console = ctk.CTkTextbox(
            self.main_area,
            height=150,
            wrap="word",
            font=("Consolas", 12),
            fg_color="#06070B",
            text_color=CP_GREEN,
            border_width=1,
            border_color=CP_BORDER,
            corner_radius=10
        )
        self.console.grid(row=3, column=0, sticky="nsew")
        self._log_console(
            "[NETRUNNER CODE STUDIO TURBO :: ONLINE]\n"
            "Streaming rápido, cache AST/arquivos e validação pré-save ativos."
        )

        self.atualizar_arvore_arquivos()

    def _log_console(self, texto: str):
        self.console.configure(state="normal")
        self.console.delete("1.0", "end")
        self.console.insert("1.0", texto)
        self.console.configure(state="disabled")

    def escolher_pasta_projeto(self):
        pasta = filedialog.askdirectory(title="Selecione a pasta do projeto")
        if pasta:
            self.projeto_atual = pasta
            self.lbl_projeto.configure(text=os.path.basename(pasta) or pasta)
            self._cache_arquivos.clear()
            self.atualizar_arvore_arquivos()
            self._log_console(f"Projeto ativo: {pasta}")

    def atualizar_arvore_arquivos(self):
        for w in self.lista_arquivos.winfo_children():
            w.destroy()

        try:
            itens = sorted(os.listdir(self.projeto_atual))
        except Exception as e:
            ctk.CTkLabel(self.lista_arquivos, text=f"Erro: {e}", text_color=CP_MAGENTA).pack(anchor="w")
            return

        ignorados = {"__pycache__", ".git", "venv", ".venv", ".backups_alfred", "backups", "node_modules"}
        for nome in itens:
            if nome in ignorados:
                continue
            caminho = os.path.join(self.projeto_atual, nome)
            eh_dir = os.path.isdir(caminho)
            icone = "📁" if eh_dir else "📄"
            btn = ctk.CTkButton(
                self.lista_arquivos,
                text=f"{icone} {nome}",
                anchor="w",
                height=28,
                corner_radius=6,
                fg_color="transparent",
                hover_color=CP_CARD,
                text_color=CP_TEXT if not eh_dir else CP_CYAN,
                font=("Consolas", 11),
                command=lambda p=caminho, d=eh_dir: self._ao_clicar_item(p, d)
            )
            btn.pack(fill="x", pady=1)

    def _ao_clicar_item(self, caminho: str, eh_dir: bool):
        if eh_dir:
            self.projeto_atual = caminho
            self.lbl_projeto.configure(text=os.path.basename(caminho))
            self.atualizar_arvore_arquivos()
            return

        self.arquivo_atual = caminho
        self.entry_nome_arquivo.delete(0, "end")
        self.entry_nome_arquivo.insert(0, os.path.basename(caminho))
        try:
            mtime = os.path.getmtime(caminho)
            cached = self._cache_arquivos.get(caminho)
            if cached and cached[0] == mtime:
                conteudo = cached[1]
            else:
                with open(caminho, "r", encoding="utf-8", errors="ignore") as f:
                    conteudo = f.read(60000)
                self._cache_arquivos[caminho] = (mtime, conteudo)

            self.editor.delete("1.0", "end")
            self.editor.insert("1.0", conteudo)
            self._log_console(f"Arquivo carregado: {caminho}")
        except Exception as e:
            self._log_console(f"Erro ao abrir arquivo: {e}")

    def novo_arquivo_rapido(self):
        self.arquivo_atual = None
        self.entry_nome_arquivo.delete(0, "end")
        self.entry_nome_arquivo.insert(0, "novo_codigo.py")
        self.editor.delete("1.0", "end")
        self._log_console("Novo buffer criado.")

    def _resolver_caminho_destino(self) -> str:
        nome = self.entry_nome_arquivo.get().strip() or "novo_codigo.py"
        if os.path.isabs(nome):
            return nome
        return os.path.join(self.projeto_atual, nome)

    def _detectar_linguagem(self, destino: str) -> str:
        escolha = self.combo_linguagem.get()
        if escolha and escolha != "Auto (Extensão)":
            return escolha
        ext = os.path.splitext(destino)[1].lower().lstrip(".")
        mapa = {
            "py": "python", "js": "javascript", "ts": "typescript",
            "java": "java", "cpp": "cpp", "cc": "cpp", "c": "c",
            "go": "go", "rs": "rust", "php": "php", "rb": "ruby",
            "lua": "lua", "ps1": "powershell", "bat": "batch",
            "cmd": "batch", "sh": "bash", "sql": "sql", "html": "html",
        }
        return mapa.get(ext, ext or "python")

    def _validar_rapido_local(self, nome_base: str, codigo: str):
        if nome_base.lower().endswith(".py"):
            try:
                ast.parse(codigo)
                return True, "OK"
            except SyntaxError as exc:
                return False, f"SyntaxError linha {exc.lineno}: {exc.msg}"
        return _validar_codigo_antes_de_aplicar(nome_base, codigo)

    def salvar_editor(self) -> str:
        t0 = time.perf_counter()
        destino = self._resolver_caminho_destino()
        nome_base = os.path.basename(destino)
        conteudo = self.editor.get("1.0", "end-1c")

        ok, msg_val = self._validar_rapido_local(nome_base, conteudo)
        if not ok:
            self._log_console(f"⚠ Erro detectado ({msg_val}). Corrigindo automaticamente...")
            lang = self._detectar_linguagem(destino)
            corrigido = corrigir_codigo_com_ia(conteudo, msg_val, lang)
            ok2, msg_val2 = self._validar_rapido_local(nome_base, corrigido)
            if ok2:
                self.editor.delete("1.0", "end")
                self.editor.insert("1.0", corrigido)
                conteudo = corrigido
            else:
                self._log_console(f"❌ Não foi possível salvar: {msg_val2}")
                return ""

        res = criar_arquivo(destino, conteudo, validar=False)
        self.arquivo_atual = destino
        if os.path.exists(destino):
            self._cache_arquivos[destino] = (os.path.getmtime(destino), conteudo)
        self.atualizar_arvore_arquivos()
        dt = time.perf_counter() - t0
        self._log_console(f"{res} ({dt:.2f}s)")
        return destino

    def abrir_projeto_vscode(self):
        res = abrir_no_vscode(self.projeto_atual)
        self._log_console(res)

    def abrir_arquivo_vscode(self):
        destino = self.salvar_editor()
        if destino:
            res = abrir_no_vscode(destino)
            self._log_console(res)

    def auditar_codigo_editor(self):
        codigo = self.editor.get("1.0", "end-1c").strip()
        if not codigo:
            self._log_console("Editor vazio. Escreva ou abra um arquivo para auditar.")
            return
        destino = self._resolver_caminho_destino()
        lang = self._detectar_linguagem(destino)
        chave_cache = (lang, hash(codigo))
        if chave_cache in self._cache_auditoria:
            self._log_console(f"[CACHE] {self._cache_auditoria[chave_cache]}")
            return

        self._log_console(f"Executando auditoria AST + IA em [{lang.upper()}]...")
        t0 = time.perf_counter()

        def _worker():
            relatorio = analisar_codigo_profundo(codigo, lang)
            dt = time.perf_counter() - t0
            final_txt = f"{relatorio}\n[⏱ Auditoria concluída em {dt:.2f}s]"
            self._cache_auditoria[chave_cache] = final_txt
            self.after(0, self._log_console, final_txt)

        threading.Thread(target=_worker, daemon=True).start()

    def executar_codigo_editor(self):
        destino = self.salvar_editor()
        if not destino:
            return
        conteudo = self.editor.get("1.0", "end-1c")
        lang = self._detectar_linguagem(destino)
        self._log_console(f"Executando em [{lang.upper()}]...")
        t0 = time.perf_counter()

        def _rodar():
            saida = executar_codigo_universal(
                codigo=conteudo,
                linguagem=lang,
                arquivo_alvo=destino if os.path.exists(destino) else "",
            )
            dt = time.perf_counter() - t0
            self.after(0, self._log_console, f"{saida}\n[⏱ Execução: {dt:.2f}s]")

        threading.Thread(target=_rodar, daemon=True).start()

    def _extrair_bloco_codigo(self, texto: str) -> str:
        cerca = chr(96) * 3
        padrao = rf"{cerca}(?:[a-zA-Z0-9_+-]*)\n([\s\S]*?){cerca}"
        blocos = re.findall(padrao, texto)
        if blocos:
            return blocos[0].strip()
        limpo = texto.strip()
        if limpo.startswith(cerca):
            limpo = limpo[3:]
        if limpo.endswith(cerca):
            limpo = limpo[:-3]
        return limpo.strip()

    def pedir_codigo_ia(self, modo: str = "gerar"):
        if self.gerando:
            return
        pedido = self.entry_prompt_code.get().strip()
        codigo_atual = self.editor.get("1.0", "end-1c").strip()
        nome_arq = self.entry_nome_arquivo.get().strip() or "codigo.py"
        destino = self._resolver_caminho_destino()
        lang = self._detectar_linguagem(destino)

        if not pedido and modo == "gerar":
            return

        self.gerando = True
        self.btn_gerar_code.configure(state="disabled", text="GERANDO...")
        self.btn_debug_code.configure(state="disabled")
        self._log_console(f"Sintetizando código {lang.upper()} em stream turbo...")
        t0 = time.perf_counter()

        def _worker():
            with self._lock_ia:
                try:
                    cerca = chr(96) * 3
                    if modo == "depurar":
                        prompt_user = (
                            f"Linguagem: {lang}\nArquivo: {nome_arq}\n"
                            f"Instrução: {pedido or 'Corrija bugs e otimize desempenho.'}\n\n"
                            f"Código:\n{cerca}\n{codigo_atual[:18000]}\n{cerca}"
                        )
                    else:
                        prompt_user = (
                            f"Linguagem: {lang}\nArquivo: {nome_arq}\n"
                            f"Tarefa: {pedido}\n"
                            + (f"\nBase existente:\n{cerca}\n{codigo_atual[:14000]}\n{cerca}" if codigo_atual else "")
                        )

                    chunks = []
                    for parte in ollama.chat(
                        model=MODELO_TEXTO,
                        messages=[
                            {
                                "role": "system",
                                "content": (
                                    "Engenheiro de software sênior. Retorne APENAS código funcional e limpo "
                                    "dentro de um único bloco markdown, sem explicações longas."
                                ),
                            },
                            {"role": "user", "content": prompt_user},
                        ],
                        options=_OPCOES_CODE_TURBO,
                        keep_alive="60m",
                        stream=True,
                    ):
                        piece = parte.message.content or ""
                        if piece:
                            chunks.append(piece)

                    bruto = "".join(chunks)
                    codigo_limpo = self._extrair_bloco_codigo(bruto)

                    ok, msg_val = self._validar_rapido_local(os.path.basename(destino), codigo_limpo)
                    if not ok:
                        codigo_limpo = corrigir_codigo_com_ia(codigo_limpo, msg_val, lang)

                    dt = time.perf_counter() - t0

                    def _aplicar():
                        self.editor.delete("1.0", "end")
                        self.editor.insert("1.0", codigo_limpo)
                        self.entry_prompt_code.delete(0, "end")
                        self._log_console(f"Código gerado e validado em {dt:.2f}s!")

                    self.after(0, _aplicar)
                except Exception as e:
                    self.after(0, self._log_console, f"Erro ao gerar código: {e}")
                finally:
                    self.gerando = False
                    self.after(0, lambda: self.btn_gerar_code.configure(state="normal", text="✦ GERAR"))
                    self.after(0, lambda: self.btn_debug_code.configure(state="normal"))

        threading.Thread(target=_worker, daemon=True).start()
