import os
import sys
import json
import socket
import ctypes
import subprocess
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog
import customtkinter as ctk
import ollama

import caminhos_alfred  # registra as subpastas de código no sys.path (precisa vir antes dos imports abaixo)
from caminhos_alfred import PASTA_SERVIDOR, ARQUIVO_ICONE

from ferramentas_alfred import (
    MODELO_TEXTO,
    KEEP_ALIVE_PADRAO,
    montar_prompt_sistema,
    carregar_anotacoes,
    carregar_pensamentos,
    registrar_pensamento_pesquisa,
    chat_ollama_seguro,
    registrar_log,
)
from personalidade import (
    registrar_interacao_personalidade,
    obter_prompt_personalidade,
)
from multitarefa_alfred_2 import OrquestradorMultitarefaAlfred
from nucleo.roteador_capacidades import executar_capacidade
from runtime_alfred import AlfredRuntime
from notificacao_alfred import (
    ARQUIVO_NOTIFICACOES,
    notificar,
    notificar_resposta_concluida_pc,
)
from banco_alfred import (
    inicializar_banco,
    db_listar_metricas_tempo,
    db_estatisticas_tempo,
    db_listar_notificacoes,
    db_registrar_notificacao,
    db_listar_prazos,
    db_concluir_prazo,
    db_sincronizar_aprendizados_legados,
)
from tempo_alfred import (
    CronometroAlfred,
    medir_tempo,
    registrar_pedido_com_prazo,
    GerenciadorPrazosBackground,
    texto_data_hora_atual,
    criar_missao_a_partir_do_prompt,
)

PASTA_BASE = os.path.dirname(os.path.abspath(__file__))
_INSTANCIA_APP: "AlfredApp | None" = None
_SOCKET_TRAVA_GUI: socket.socket | None = None

if os.name == "nt":
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("alfred.netrunner.os.v4.turbo")
    except Exception:
        pass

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


def _adquirir_trava_instancia_unica(porta_trava: int = 47831) -> bool:
    global _SOCKET_TRAVA_GUI
    if os.environ.get("ALFRED_SUBPROCESSO_REMOTO") == "1":
        return False
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", porta_trava))
        sock.listen(1)
        _SOCKET_TRAVA_GUI = sock
        return True
    except OSError:
        sock.close()
        return False


def _porta_em_uso(host: str = "127.0.0.1", porta: int = 8000) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.4)
        return sock.connect_ex((host, porta)) == 0


def iniciar_servidor_remoto(porta: int = 8000) -> None:
    if os.environ.get("ALFRED_SUBPROCESSO_REMOTO") == "1" or _porta_em_uso("127.0.0.1", porta):
        return
    servidor = PASTA_SERVIDOR / "server_alfred.py"
    if not servidor.exists():
        return
    flags = (subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS) if sys.platform == "win32" else 0
    env = os.environ.copy()
    env["ALFRED_SUBPROCESSO_REMOTO"] = "1"
    try:
        subprocess.Popen(
            [sys.executable, str(servidor)],
            cwd=PASTA_BASE,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
    except Exception:
        pass


def _montar_system_prompt_com_personalidade() -> dict[str, str]:
    base = montar_prompt_sistema(modo_rapido=True)
    perso = obter_prompt_personalidade()
    if isinstance(base, dict) and "content" in base:
        return {"role": "system", "content": f"{str(base['content'])}\n\n{str(perso)}".strip()}
    return {"role": "system", "content": f"{str(base)}\n\n{str(perso)}".strip()}


def _sanitizar_historico(historico_bruto) -> list[dict[str, str]]:
    """Garante que o histórico contenha apenas dicts válidos {'role': str, 'content': str}."""
    limpo: list[dict[str, str]] = []
    if not isinstance(historico_bruto, (list, tuple)):
        historico_bruto = []
    for item in historico_bruto:
        if isinstance(item, dict) and "role" in item and "content" in item:
            role_str = str(item["role"]).strip() or "user"
            content_str = str(item["content"])
            if content_str.strip():
                limpo.append({"role": role_str, "content": content_str})
        elif isinstance(item, str) and item.strip():
            limpo.append({"role": "user", "content": item.strip()})
    if not limpo or limpo[0].get("role") != "system":
        limpo.insert(0, _montar_system_prompt_com_personalidade())
    return limpo


def _resposta_ollama_direta(texto: str, hist_snapshot: list[dict[str, str]]) -> str:
    msgs = _sanitizar_historico(hist_snapshot) + [{"role": "user", "content": str(texto)}]
    resp = chat_ollama_seguro(
        modelo=MODELO_TEXTO,
        messages=msgs,
        options={"temperature": 0.25, "num_ctx": 1536, "num_predict": 384},
        keep_alive=KEEP_ALIVE_PADRAO,
    )
    conteudo = resp.message.content if hasattr(resp, "message") else resp["message"]["content"]
    return (conteudo or "").strip()


def responder_alfred(mensagem: str, timeout_segundos: float = 90.0) -> str:
    texto = (mensagem or "").strip()
    if not texto:
        return "Comando vazio recebido."

    # # NETRUNNER OS v12.5 :: capability-routing-hotfix :: responder
    try:
        capability = executar_capacidade(texto, origem="gui")
    except Exception:
        capability = {"handled": False}
    if capability.get("handled"):
        resposta_cap = str(capability.get("resposta") or capability.get("erro") or "Operação concluída.").strip()
        if _INSTANCIA_APP is not None:
            try:
                with _INSTANCIA_APP._lock_chat:
                    if not isinstance(_INSTANCIA_APP.historico, list) or not _INSTANCIA_APP.historico:
                        _INSTANCIA_APP.historico = [_montar_system_prompt_com_personalidade()]
                    _INSTANCIA_APP.historico.append({"role": "user", "content": texto})
                    _INSTANCIA_APP.historico.append({"role": "assistant", "content": resposta_cap})
                try:
                    _INSTANCIA_APP.after(0, _INSTANCIA_APP._append_chat, f"ALFRED > {resposta_cap}\n\n")
                except Exception:
                    pass
            except Exception:
                pass
        if not capability.get("ok", False):
            raise RuntimeError(str(capability.get("erro") or resposta_cap))
        return resposta_cap

    registrar_interacao_personalidade(texto)
    # Pedidos de estudo/pesquisa com deadline viram missões autônomas; o prazo é
    # um limite real para concluir o trabalho, não apenas um lembrete.
    try:
        missao_id = criar_missao_a_partir_do_prompt(texto)
    except Exception as exc:
        missao_id = None
        registrar_log(f"Falha ao interpretar missão com prazo: {exc}", "WARN")
    if missao_id:
        resposta_missao = (
            f"Missão #{missao_id} registrada. Vou interpretar o prompt como tarefa autônoma "
            "e usar o prazo como limite real de execução. O trabalho continuará em segundo plano "
            "e o resultado será salvo na memória quando concluído."
        )
        if _INSTANCIA_APP is not None:
            try:
                _INSTANCIA_APP.after(0, _INSTANCIA_APP._append_chat, f"ALFRED > {resposta_missao}\n\n")
            except Exception:
                pass
        return resposta_missao
    if _INSTANCIA_APP is not None and hasattr(_INSTANCIA_APP, "runtime"):
        _INSTANCIA_APP.runtime.publish("UserMessageReceived", mensagem=texto, origem="user")
    evento = threading.Event()
    resultado_box = {"texto": "", "erro": None}

    if _INSTANCIA_APP is not None:
        orq = _INSTANCIA_APP.orquestrador
        with _INSTANCIA_APP._lock_chat:
            if not isinstance(_INSTANCIA_APP.historico, list) or not _INSTANCIA_APP.historico:
                _INSTANCIA_APP.historico = [_montar_system_prompt_com_personalidade()]
            else:
                _INSTANCIA_APP.historico[0] = _montar_system_prompt_com_personalidade()
            hist_snapshot = _sanitizar_historico(_INSTANCIA_APP.historico)
            _INSTANCIA_APP.historico = hist_snapshot + [{"role": "user", "content": texto}]
            if len(_INSTANCIA_APP.historico) > 9:
                _INSTANCIA_APP.historico = [_INSTANCIA_APP.historico[0]] + _INSTANCIA_APP.historico[-8:]
        try:
            _INSTANCIA_APP.after(0, _INSTANCIA_APP._append_chat, f"MOBILE > {texto}\n")
        except Exception:
            pass
    else:
        orq = OrquestradorMultitarefaAlfred()
        hist_snapshot = [_montar_system_prompt_com_personalidade()]

    def _on_done(texto_final: str, duracao: float, sucesso: bool):
        if sucesso:
            resultado_box["texto"] = texto_final or f"Concluído em {duracao:.2f}s."
        else:
            resultado_box["erro"] = texto_final or "Falha ao processar comando."
        evento.set()

    try:
        orq.submeter_chat(mensagem=texto, historico=hist_snapshot, on_done=_on_done, origem="PWA Remoto")
    except Exception as exc:
        registrar_log(f"Falha ao submeter chat no orquestrador: {exc}", "WARN")
        return _resposta_ollama_direta(texto, hist_snapshot)

    if not evento.wait(timeout=timeout_segundos):
        return "NETRUNNER OS ainda está processando sua solicitação em segundo plano."

    if resultado_box["erro"]:
        err_str = str(resultado_box["erro"])
        registrar_log(f"Erro no orquestrador ({err_str}); tentando fallback direto via Ollama.", "WARN")
        try:
            recuperado = _resposta_ollama_direta(texto, hist_snapshot)
            if recuperado:
                resultado_box["erro"] = None
                resultado_box["texto"] = recuperado
        except Exception as exc_fb:
            raise RuntimeError(f"{err_str} | Fallback falhou: {exc_fb}") from exc_fb

    if resultado_box["erro"]:
        raise RuntimeError(resultado_box["erro"])

    resposta_final = resultado_box["texto"]
    if _INSTANCIA_APP is not None:
        with _INSTANCIA_APP._lock_chat:
            _INSTANCIA_APP.historico.append({"role": "assistant", "content": resposta_final})
        try:
            _INSTANCIA_APP.after(0, _INSTANCIA_APP._append_chat, f"ALFRED > {resposta_final}\n\n")
        except Exception:
            pass
    return resposta_final


class AlfredApp(ctk.CTk):
    def __init__(self):
        global _INSTANCIA_APP
        super().__init__()
        _INSTANCIA_APP = self
        ctk.set_appearance_mode("dark")
        self.title("ALFRED // NETRUNNER OS")
        self.geometry("1340x820")
        self.configure(fg_color=CP_BG_DARK)

        self.notificar_pc_ao_terminar = True
        self.historico = [_montar_system_prompt_com_personalidade()]
        self._lock_chat = threading.Lock()
        self.motor = None
        self.gerenciador_prazos = None
        self._voice_call_window = None
        self._voice_call_stop = None
        self._voice_call_thread = None
        self._voice_engine = None
        self._voice_call_started_at = 0.0
        self.runtime = AlfredRuntime()
        self.runtime.start()

        self.orquestrador = OrquestradorMultitarefaAlfred(
            on_status_change=lambda: self.after(0, self._atualizar_hud_multitarefa),
            runtime=self.runtime,
        )
        self.protocol("WM_DELETE_WINDOW", self._encerrar_aplicacao)

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.sidebar = ctk.CTkFrame(self, width=235, fg_color=CP_PANEL, corner_radius=0, border_width=1, border_color=CP_BORDER)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)
        self.sidebar.grid_rowconfigure(11, weight=1)

        ctk.CTkLabel(self.sidebar, text="ALFRED", font=("Consolas", 22, "bold"), text_color=CP_YELLOW).grid(
            row=0, column=0, padx=16, pady=(18, 0), sticky="w"
        )
        ctk.CTkLabel(
            self.sidebar, text="NETRUNNER OS", font=("Consolas", 10, "bold"), text_color=CP_CYAN
        ).grid(row=1, column=0, padx=16, pady=(0, 14), sticky="w")

        self.botoes_nav = {}
        abas = [
            ("chat", "⚡ TERMINAL NEURAL"),
            ("prazos", "⏳ PRAZOS & MISSÕES"),
            ("multitarefa", "🔀 CENTRO MULTITAREFA"),
            ("code", "💻 CODE STUDIO"),
            ("patches", "🧬 PATCHES TURBO"),
            ("database", "🗄 DATABASE"),
            ("memoria", "🧠 MEMÓRIA & LOGS"),
            ("notificacoes", "🔔 NOTIFICAÇÕES"),
            ("xadrez", "♟ ARENA XADREZ"),
        ]

        for idx, (chave, rotulo) in enumerate(abas, start=2):
            btn = ctk.CTkButton(
                self.sidebar,
                text=rotulo,
                anchor="w",
                height=34,
                corner_radius=6,
                fg_color=CP_CARD,
                hover_color="#23283D",
                text_color=CP_TEXT,
                font=("Consolas", 11, "bold"),
                command=lambda c=chave: self.trocar_aba(c),
            )
            btn.grid(row=idx, column=0, padx=12, pady=2, sticky="ew")
            self.botoes_nav[chave] = btn

        box_auto = ctk.CTkFrame(self.sidebar, fg_color=CP_CARD, corner_radius=8, border_width=1, border_color=CP_BORDER)
        box_auto.grid(row=12, column=0, padx=12, pady=12, sticky="ew")

        ctk.CTkLabel(box_auto, text="// PESQUISA AUTÔNOMA", font=("Consolas", 10, "bold"), text_color=CP_YELLOW).pack(
            anchor="w", padx=10, pady=(8, 4)
        )

        self.btn_toggle_auto = ctk.CTkButton(
            box_auto,
            text="● ATIVO",
            height=26,
            corner_radius=6,
            fg_color=CP_GREEN,
            hover_color="#00CC80",
            text_color="#090A0F",
            font=("Consolas", 11, "bold"),
            command=self._alternar_motor,
        )
        self.btn_toggle_auto.pack(fill="x", padx=10, pady=(0, 6))

        ctk.CTkButton(
            box_auto,
            text="⚡ ESTUDAR AGORA",
            height=26,
            corner_radius=6,
            fg_color=CP_PANEL,
            hover_color="#23283D",
            border_width=1,
            border_color=CP_CYAN,
            text_color=CP_CYAN,
            font=("Consolas", 11, "bold"),
            command=self._forcar_estudo,
        ).pack(fill="x", padx=10, pady=(0, 10))

        self.container = ctk.CTkFrame(self, fg_color="transparent")
        self.container.grid(row=0, column=1, padx=10, pady=10, sticky="nsew")
        self.container.grid_columnconfigure(0, weight=1)
        self.container.grid_rowconfigure(0, weight=1)

        self.telas = {}
        self._montar_tela_chat()
        self.trocar_aba("chat")
        self.after(60, self._boot_servicos_background)

    def _encerrar_aplicacao(self):
        """Encerra serviços do runtime antes de destruir a UI."""
        self._encerrar_voice_call()
        try:
            if self.motor is not None:
                self.motor.parar()
        except Exception:
            pass
        try:
            if self.gerenciador_prazos is not None:
                self.gerenciador_prazos.parar()
        except Exception:
            pass
        try:
            self.runtime.stop("ui_shutdown")
        finally:
            self.destroy()

    def _boot_servicos_background(self):
        caminho_ico = str(ARQUIVO_ICONE)
        if os.path.exists(caminho_ico):
            try:
                self.iconbitmap(caminho_ico)
            except Exception:
                pass

        if os.environ.get("ALFRED_SUBPROCESSO_REMOTO") != "1":
            iniciar_servidor_remoto(porta=8000)

        def _bg():
            try:
                inicializar_banco()
                db_sincronizar_aprendizados_legados(PASTA_BASE)
            except Exception:
                pass
            try:
                from curiosidade_alfred import MotorCuriosidadeAlfred
                self.motor = MotorCuriosidadeAlfred(
                    intervalo_segundos=900,
                    on_update=lambda: self.after(0, self._ao_atualizar_estudo_autonomo),
                    is_busy_fn=self.orquestrador.tem_tarefa_pesada_ativa,
                )
                self.motor.iniciar()
            except Exception:
                pass
            try:
                self.gerenciador_prazos = GerenciadorPrazosBackground(
                    is_busy_fn=self.orquestrador.tem_tarefa_pesada_ativa,
                    on_update=lambda: self.after(0, self.atualizar_prazos_ui),
                )
                self.gerenciador_prazos.iniciar()
            except Exception:
                pass
            try:
                from telegram_alfred import iniciar_bot_telegram  # type: ignore
                iniciar_bot_telegram()
            except Exception:
                pass

        threading.Thread(target=_bg, daemon=True, name="AlfredBootNetrunnerOS").start()

    def _garantir_tela(self, chave: str):
        if chave in self.telas:
            return self.telas[chave]

        if chave == "prazos":
            t = self._montar_tela_prazos()
        elif chave == "multitarefa":
            t = self._montar_tela_multitarefa()
        elif chave == "code":
            from programacao_alfred import EstudioProgramacaoUI
            t = EstudioProgramacaoUI(self.container)
        elif chave == "patches":
            from patches_alfred import PainelPatchesUI
            t = PainelPatchesUI(self.container, pasta_base=PASTA_BASE)
        elif chave == "database":
            from database_ui_alfred import DatabaseNeuralUI
            t = DatabaseNeuralUI(self.container, pasta_base=PASTA_BASE)
        elif chave == "memoria":
            t = self._montar_tela_memoria()
        elif chave == "notificacoes":
            t = self._montar_tela_notificacoes()
        elif chave == "xadrez":
            from xadrez_alfred import TabuleiroXadrezUI
            t = TabuleiroXadrezUI(self.container)
        else:
            return None

        t.grid(row=0, column=0, sticky="nsew")
        self.telas[chave] = t
        return t

    def trocar_aba(self, chave: str):
        try:
            tela = self._garantir_tela(chave)
        except Exception as e:
            erro_msg = f"[ERRO AO ABRIR ABA '{chave}'] {type(e).__name__}: {e}\n"
            print(erro_msg)
            if hasattr(self, "chat_box"):
                self._append_chat(erro_msg)
            return

        for k, btn in self.botoes_nav.items():
            btn.configure(
                fg_color=CP_YELLOW if k == chave else CP_CARD,
                text_color="#090A0F" if k == chave else CP_TEXT,
            )

        if tela:
            tela.tkraise()

        if chave == "database" and hasattr(tela, "ativar_tela"):
            tela.ativar_tela()
        elif chave == "prazos":
            self.atualizar_prazos_ui()
        elif chave == "memoria":
            self.atualizar_memoria_ui()
        elif chave == "patches" and hasattr(tela, "atualizar_dados"):
            tela.atualizar_dados()
        elif chave == "notificacoes":
            self.atualizar_notificacoes_ui()
        elif chave == "multitarefa":
            self._atualizar_hud_multitarefa()

    def _montar_tela_chat(self):
        frame = ctk.CTkFrame(self.container, fg_color=CP_PANEL, corner_radius=12, border_width=1, border_color=CP_BORDER)
        frame.grid(row=0, column=0, sticky="nsew")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=1)
        self.telas["chat"] = frame

        header = ctk.CTkFrame(frame, fg_color=CP_CARD, corner_radius=8, border_width=1, border_color=CP_CYAN)
        header.grid(row=0, column=0, padx=12, pady=(12, 8), sticky="ew")

        ctk.CTkLabel(
            header,
            text="// NETRUNNER OS :: PERSONALIDADE ADAPTATIVA + EXECUÇÃO TURBO",
            font=("Consolas", 12, "bold"),
            text_color=CP_CYAN,
        ).pack(side="left", padx=12, pady=8)

        self.lbl_ultimo_tempo = ctk.CTkLabel(header, text="[TEMPO :: --]", font=("Consolas", 11, "bold"), text_color=CP_YELLOW)
        self.lbl_ultimo_tempo.pack(side="right", padx=(6, 12))

        self.lbl_latencia = ctk.CTkLabel(header, text="[FILA :: 0 ATIVAS]", font=("Consolas", 11, "bold"), text_color=CP_GREEN)
        self.lbl_latencia.pack(side="right", padx=8)

        self.chat_box = ctk.CTkTextbox(
            frame,
            wrap="word",
            font=("Consolas", 13),
            fg_color=CP_BG_DARK,
            text_color=CP_TEXT,
            border_width=1,
            border_color=CP_BORDER,
            corner_radius=10,
        )
        self.chat_box.grid(row=1, column=0, padx=12, pady=(0, 8), sticky="nsew")
        self._append_chat(
            "NETRUNNER OS // Núcleo Neural & Guardião de Auto-Evolução online, Criador.\n"
            "• Database SQLite | Patches Turbo & Dependências | Centro Multitarefa | Prazos & Missões.\n\n"
        )

        barra_input = ctk.CTkFrame(frame, fg_color=CP_CARD, corner_radius=10, border_width=1, border_color=CP_YELLOW)
        barra_input.grid(row=2, column=0, padx=12, pady=(0, 12), sticky="ew")

        ctk.CTkButton(
            barra_input,
            text="🖼 IMG",
            width=75,
            height=36,
            corner_radius=6,
            fg_color=CP_PANEL,
            border_width=1,
            border_color=CP_CYAN,
            text_color=CP_CYAN,
            font=("Consolas", 11, "bold"),
            command=self._anexar_imagem,
        ).pack(side="left", padx=(8, 4), pady=8)

        ctk.CTkButton(
            barra_input,
            text="🎙 VOZ",
            width=72,
            height=36,
            corner_radius=6,
            fg_color=CP_PANEL,
            border_width=1,
            border_color=CP_GREEN,
            text_color=CP_GREEN,
            font=("Consolas", 11, "bold"),
            command=self._preparar_voice_call,
        ).pack(side="left", padx=(0, 6), pady=8)

        self.entry_chat = ctk.CTkEntry(
            barra_input,
            placeholder_text="Envie sua ordem ou mensagem ao NETRUNNER OS...",
            height=36,
            corner_radius=6,
            fg_color=CP_BG_DARK,
            border_color=CP_BORDER,
            text_color=CP_TEXT,
            font=("Consolas", 13),
        )
        self.entry_chat.pack(side="left", fill="x", expand=True, padx=(0, 6), pady=8)
        self.entry_chat.bind("<Return>", lambda e: self.enviar_mensagem())

        ctk.CTkButton(
            barra_input,
            text="ENVIAR ▶",
            width=105,
            height=36,
            corner_radius=6,
            fg_color=CP_YELLOW,
            hover_color="#D9CC00",
            text_color="#090A0F",
            font=("Consolas", 12, "bold"),
            command=self.enviar_mensagem,
        ).pack(side="right", padx=(0, 8), pady=8)

    def _append_chat(self, texto: str):
        self.chat_box.configure(state="normal")
        self.chat_box.insert("end", texto)
        self.chat_box.see("end")
        self.chat_box.configure(state="disabled")

    def enviar_mensagem(self):
        msg = self.entry_chat.get().strip()
        if not msg:
            return
        self.entry_chat.delete(0, "end")
        self._append_chat(f"CRIADOR > {msg}\n")
        registrar_interacao_personalidade(msg)

        with self._lock_chat:
            if not isinstance(self.historico, list) or not self.historico:
                self.historico = [_montar_system_prompt_com_personalidade()]
            else:
                self.historico[0] = _montar_system_prompt_com_personalidade()
            hist_snapshot = _sanitizar_historico(self.historico)
            self.historico = hist_snapshot + [{"role": "user", "content": msg}]
            if len(self.historico) > 9:
                self.historico = [self.historico[0]] + self.historico[-8:]

        iniciou = [False]
        recebeu_chunk = [False]

        def _on_chunk(chunk: str):
            if not chunk:
                return
            recebeu_chunk[0] = True

            def _ui():
                if not iniciou[0]:
                    iniciou[0] = True
                    self._append_chat("ALFRED > ")
                self._append_chat(str(chunk))

            self.after(0, _ui)

        def _on_done(texto_final: str, duracao: float, sucesso: bool):
            texto_limpo = (texto_final or "").strip()
            if not sucesso and ("dictionary update sequence" in texto_limpo or not texto_limpo):
                try:
                    recuperado = _resposta_ollama_direta(msg, hist_snapshot)
                    if recuperado:
                        texto_limpo = recuperado
                        sucesso = True
                except Exception as exc_fb:
                    texto_limpo = f"Erro ao processar resposta: {exc_fb}"

            with self._lock_chat:
                if sucesso and texto_limpo:
                    self.historico.append({"role": "assistant", "content": texto_limpo})

            if self.notificar_pc_ao_terminar and sucesso and texto_limpo:
                notificar_resposta_concluida_pc(texto_limpo, duracao_segundos=duracao)

            def _final_ui():
                if sucesso:
                    if not texto_limpo:
                        self._append_chat("\n[AVISO] Resposta vazia do modelo.")
                    elif not recebeu_chunk[0]:
                        self._append_chat(f"ALFRED > {texto_limpo}")
                    self._append_chat(f"\n[⏱ {duracao:.2f}s]\n\n")
                else:
                    self._append_chat(f"[ERRO] {texto_limpo}\n[⏱ {duracao:.2f}s]\n\n")
                self.lbl_ultimo_tempo.configure(text=f"[TEMPO :: {duracao:.2f}s]")

            self.after(0, _final_ui)

        try:
            self.orquestrador.submeter_chat(
                mensagem=msg,
                historico=hist_snapshot,
                on_chunk=_on_chunk,
                on_done=_on_done,
                origem="Chat HUD",
            )
        except Exception as exc:
            _on_done(str(exc), 0.0, False)

    def _montar_tela_prazos(self):
        frame = ctk.CTkFrame(self.container, fg_color=CP_PANEL, corner_radius=12, border_width=1, border_color=CP_BORDER)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(2, weight=1)

        header = ctk.CTkFrame(frame, fg_color=CP_CARD, corner_radius=8, border_width=1, border_color=CP_YELLOW)
        header.grid(row=0, column=0, padx=12, pady=(12, 8), sticky="ew")

        ctk.CTkLabel(
            header,
            text="// GESTOR DE PRAZOS & MISSÕES AUTÔNOMAS :: EXECUÇÃO GRADUAL SEM TRAVAR O SISTEMA",
            font=("Consolas", 12, "bold"),
            text_color=CP_YELLOW,
        ).pack(side="left", padx=12, pady=8)

        ctk.CTkLabel(
            header,
            text="[WORKER BACKGROUND :: BAIXA PRIORIDADE]",
            font=("Consolas", 11, "bold"),
            text_color=CP_GREEN,
        ).pack(side="right", padx=12)

        form = ctk.CTkFrame(frame, fg_color=CP_CARD, corner_radius=10, border_width=1, border_color=CP_CYAN)
        form.grid(row=1, column=0, padx=12, pady=(0, 8), sticky="ew")

        self.entry_prazo_titulo = ctk.CTkEntry(
            form,
            placeholder_text="Título do pedido (ex: Criar sistema completo de RPG em Python)...",
            font=("Consolas", 11),
            fg_color=CP_BG_DARK,
            border_color=CP_BORDER,
        )
        self.entry_prazo_titulo.pack(side="left", fill="x", expand=True, padx=(10, 6), pady=10)

        self.entry_prazo_obs = ctk.CTkEntry(
            form,
            placeholder_text="Especificações / requisitos...",
            width=260,
            font=("Consolas", 11),
            fg_color=CP_BG_DARK,
            border_color=CP_BORDER,
        )
        self.entry_prazo_obs.pack(side="left", padx=(0, 6), pady=10)

        self.combo_prazo_tempo = ctk.CTkComboBox(
            form,
            values=["15 min", "30 min", "1 hora", "3 horas", "6 horas", "24 horas"],
            width=115,
            font=("Consolas", 11),
            fg_color=CP_BG_DARK,
            border_color=CP_YELLOW,
            button_color=CP_YELLOW,
            text_color=CP_TEXT,
        )
        self.combo_prazo_tempo.set("1 hora")
        self.combo_prazo_tempo.pack(side="left", padx=(0, 6), pady=10)

        self.combo_prazo_prio = ctk.CTkComboBox(
            form,
            values=["Alta", "Normal", "Baixa"],
            width=95,
            font=("Consolas", 11),
            fg_color=CP_BG_DARK,
            border_color=CP_CYAN,
            button_color=CP_CYAN,
            text_color=CP_TEXT,
        )
        self.combo_prazo_prio.set("Normal")
        self.combo_prazo_prio.pack(side="left", padx=(0, 6), pady=10)

        ctk.CTkButton(
            form,
            text="+ REGISTRAR PRAZO",
            width=145,
            height=30,
            corner_radius=6,
            fg_color=CP_GREEN,
            text_color="#090A0F",
            font=("Consolas", 11, "bold"),
            command=self._criar_novo_prazo_ui,
        ).pack(side="left", padx=(0, 6), pady=10)

        ctk.CTkButton(
            form,
            text="↻",
            width=34,
            height=30,
            corner_radius=6,
            fg_color=CP_PANEL,
            border_width=1,
            border_color=CP_YELLOW,
            text_color=CP_YELLOW,
            font=("Consolas", 12, "bold"),
            command=self.atualizar_prazos_ui,
        ).pack(side="right", padx=(0, 10), pady=10)

        painel_lista = ctk.CTkFrame(frame, fg_color=CP_BG_DARK, corner_radius=10, border_width=1, border_color=CP_BORDER)
        painel_lista.grid(row=2, column=0, padx=12, pady=(0, 12), sticky="nsew")
        painel_lista.grid_columnconfigure(0, weight=1)
        painel_lista.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(
            painel_lista,
            text="// FILA DE MISSÕES COM PRAZO & ENTREGAS CONCLUÍDAS",
            font=("Consolas", 11, "bold"),
            text_color=CP_CYAN,
        ).grid(row=0, column=0, padx=12, pady=(8, 4), sticky="w")

        self.box_prazos_lista = ctk.CTkTextbox(
            painel_lista, wrap="word", font=("Consolas", 12), fg_color="#06070B", text_color=CP_TEXT, border_width=0
        )
        self.box_prazos_lista.grid(row=1, column=0, padx=10, pady=(0, 10), sticky="nsew")
        return frame

    def _criar_novo_prazo_ui(self):
        titulo = self.entry_prazo_titulo.get().strip()
        if not titulo:
            return
        obs = self.entry_prazo_obs.get().strip()
        mapa_min = {"15 min": 15, "30 min": 30, "1 hora": 60, "3 horas": 180, "6 horas": 360, "24 horas": 1440}
        minutos = mapa_min.get(self.combo_prazo_tempo.get(), 60)
        prio = self.combo_prazo_prio.get()

        self.entry_prazo_titulo.delete(0, "end")
        self.entry_prazo_obs.delete(0, "end")

        registrar_pedido_com_prazo(titulo=titulo, minutos_prazo=minutos, prioridade=prio, observacao=obs)
        self.atualizar_prazos_ui()

    def atualizar_prazos_ui(self):
        if not hasattr(self, "box_prazos_lista"):
            return
        prazos = db_listar_prazos()
        self.box_prazos_lista.configure(state="normal")
        self.box_prazos_lista.delete("1.0", "end")
        if not prazos:
            self.box_prazos_lista.insert(
                "end",
                "Nenhum pedido com prazo registrado ainda.\n"
                "Registre acima um pedido e defina o prazo: o NETRUNNER OS trabalhará nele em etapas silenciosas sem travar o chat!\n",
            )
        else:
            for p in prazos:
                st = p.get("status", "pendente").upper()
                pct = p.get("progresso_pct", 0)
                icone = "✅" if st == "CONCLUIDO" else ("⚙️" if st == "EM_ANDAMENTO" else "⏳")
                self.box_prazos_lista.insert(
                    "end",
                    f"{icone} PEDIDO #{p['id']} [{st} :: {pct}%] — {p['titulo']}\n"
                    f"   Prazo Limite: {p['prazo_formatado']} | Prioridade: {p['prioridade']} | Criado: {p['criado_em']}\n",
                )
                if p.get("observacao"):
                    self.box_prazos_lista.insert("end", f"   Requisitos: {p['observacao']}\n")
                if p.get("resultado_parcial"):
                    self.box_prazos_lista.insert("end", f"   Resultado / Progresso:\n{p['resultado_parcial']}\n")
                self.box_prazos_lista.insert("end", "=" * 76 + "\n")
        self.box_prazos_lista.configure(state="disabled")

    def _montar_tela_multitarefa(self):
        frame = ctk.CTkFrame(self.container, fg_color=CP_PANEL, corner_radius=12, border_width=1, border_color=CP_BORDER)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(frame, fg_color=CP_CARD, corner_radius=8, border_width=1, border_color=CP_YELLOW)
        header.grid(row=0, column=0, padx=12, pady=(12, 8), sticky="ew")

        ctk.CTkLabel(
            header,
            text="// MONITOR MULTITAREFA v4 :: PIPELINES CONCORRENTES",
            font=("Consolas", 12, "bold"),
            text_color=CP_YELLOW,
        ).pack(side="left", padx=12, pady=8)

        ctk.CTkButton(
            header,
            text="↻ ATUALIZAR",
            width=110,
            height=28,
            corner_radius=6,
            fg_color=CP_CYAN,
            text_color="#090A0F",
            font=("Consolas", 11, "bold"),
            command=self._atualizar_hud_multitarefa,
        ).pack(side="right", padx=(6, 12), pady=6)

        ctk.CTkButton(
            header,
            text="🧹 LIMPAR CONCLUÍDAS",
            width=155,
            height=28,
            corner_radius=6,
            fg_color=CP_PANEL,
            border_width=1,
            border_color=CP_BORDER,
            text_color=CP_TEXT,
            font=("Consolas", 11, "bold"),
            command=self._limpar_tarefas_concluidas,
        ).pack(side="right", padx=(0, 6), pady=6)

        self.lbl_resumo_multitarefa = ctk.CTkLabel(
            header,
            text="[ATIVAS: 0 | CHAT: 0 | CODE: 0 | WEB: 0]",
            font=("Consolas", 11, "bold"),
            text_color=CP_GREEN,
        )
        self.lbl_resumo_multitarefa.pack(side="right", padx=8)

        self.box_multitarefa = ctk.CTkTextbox(
            frame,
            wrap="word",
            font=("Consolas", 11),
            fg_color=CP_BG_DARK,
            text_color=CP_TEXT,
            border_width=1,
            border_color=CP_BORDER,
            corner_radius=10,
        )
        self.box_multitarefa.grid(row=1, column=0, padx=12, pady=(0, 12), sticky="nsew")
        self.after(10, self._atualizar_hud_multitarefa)
        return frame

    def _limpar_tarefas_concluidas(self):
        with self.orquestrador._lock:
            self.orquestrador._tarefas = {
                k: v for k, v in self.orquestrador._tarefas.items() if v.status == "executando"
            }
        self._atualizar_hud_multitarefa()

    def _atualizar_hud_multitarefa(self):
        cont = self.orquestrador.contar_ativas()
        total = cont["total"]
        self.lbl_latencia.configure(text=f"[FILA :: {total} ATIVAS]", text_color=CP_YELLOW if total > 0 else CP_GREEN)

        if hasattr(self, "lbl_resumo_multitarefa"):
            self.lbl_resumo_multitarefa.configure(
                text=(
                    f"[ATIVAS: {total} | CHAT: {cont.get('chat_rapido', 0)} | "
                    f"CODE: {cont.get('programacao', 0)} | WEB: {cont.get('pesquisa', 0)}]"
                ),
                text_color=CP_YELLOW if total > 0 else CP_GREEN,
            )

        if hasattr(self, "box_multitarefa"):
            tarefas = self.orquestrador.listar_tarefas()
            self.box_multitarefa.configure(state="normal")
            self.box_multitarefa.delete("1.0", "end")
            if not tarefas:
                self.box_multitarefa.insert(
                    "end",
                    "Nenhuma tarefa registrada nesta sessão ainda.\n"
                    "Envie mensagens no Terminal Neural, gere códigos no Code Studio ou dispare pesquisas/prazos para acompanhar aqui em tempo real.\n",
                )
            else:
                for t in tarefas:
                    st = str(t.get("status", "")).upper()
                    icone = "⚙️" if st == "EXECUTANDO" else ("✅" if st == "CONCLUIDA" else "❌")
                    self.box_multitarefa.insert(
                        "end",
                        f"{icone} [{t.get('id')}] [{t.get('categoria')}] [{st}] ({t.get('duracao', 0):.2f}s) — {t.get('titulo')}\n"
                        f"   Origem: {t.get('origem')} às {t.get('criado_em')} | Etapa: {t.get('progresso')}\n",
                    )
                    if t.get("resultado") and st != "EXECUTANDO":
                        resumo = str(t["resultado"]).strip()[:320].replace("\n", " ")
                        self.box_multitarefa.insert("end", f"   Saída: {resumo}\n")
                    self.box_multitarefa.insert("end", "-" * 76 + "\n")
            self.box_multitarefa.configure(state="disabled")


    def _preparar_voice_call(self):
        """Abre a UI de voice call ou a tela de instalação quando a pilha ainda não está pronta."""
        from ferramentas_alfred import preparar_voice_call_sessao

        status = preparar_voice_call_sessao(canal="desktop_voice_call", idioma="pt-BR")
        requisitos = {
            "microfone": bool(status.get("microfone")),
            "vad": bool(status.get("vad")),
            "stt": bool(status.get("stt")),
            "tts": bool(status.get("tts")),
        }
        if not all(requisitos.values()):
            self._abrir_instalador_voz(status)
            return
        self._abrir_voice_call(status)

    def _abrir_instalador_voz(self, status: dict):
        janela = ctk.CTkToplevel(self)
        janela.title("NETRUNNER OS // VOICE SETUP")
        janela.geometry("720x560")
        janela.minsize(680, 520)
        janela.configure(fg_color=CP_BG_DARK)
        janela.transient(self)
        janela.grab_set()

        ctk.CTkLabel(
            janela,
            text="// NETRUNNER OS :: VOICE SETUP",
            font=("Consolas", 18, "bold"),
            text_color=CP_CYAN,
        ).pack(anchor="w", padx=24, pady=(22, 4))
        ctk.CTkLabel(
            janela,
            text="A pilha correta é faster-whisper + WebRTC VAD + Piper + sounddevice.\nO botão VOZ antigo estava apenas exibindo dependências legadas.",
            justify="left",
            font=("Consolas", 11),
            text_color=CP_TEXT,
        ).pack(anchor="w", padx=24, pady=(0, 14))

        painel = ctk.CTkFrame(janela, fg_color=CP_PANEL, corner_radius=10, border_width=1, border_color=CP_BORDER)
        painel.pack(fill="x", padx=24, pady=8)
        componentes = [
            ("MICROFONE", status.get("microfone", False)),
            ("WebRTC VAD", status.get("vad", False)),
            ("STT / faster-whisper", status.get("stt", False)),
            ("TTS / Piper + voz pt-BR", status.get("tts", False)),
        ]
        for nome, pronto in componentes:
            linha = ctk.CTkFrame(painel, fg_color="transparent")
            linha.pack(fill="x", padx=14, pady=5)
            ctk.CTkLabel(linha, text=nome, anchor="w", font=("Consolas", 11, "bold"), text_color=CP_TEXT).pack(side="left")
            ctk.CTkLabel(
                linha,
                text="ONLINE" if pronto else "PENDENTE",
                font=("Consolas", 11, "bold"),
                text_color=CP_GREEN if pronto else CP_MAGENTA,
            ).pack(side="right")

        ctk.CTkLabel(
            janela,
            text="Instalador: python scripts/instalar_voz.py\nEle usa o mesmo Python que está executando o ALFRED.",
            justify="left",
            font=("Consolas", 11),
            text_color=CP_YELLOW,
        ).pack(anchor="w", padx=24, pady=(14, 6))

        log_box = ctk.CTkTextbox(
            janela,
            height=210,
            font=("Consolas", 10),
            fg_color=CP_PANEL,
            text_color=CP_TEXT,
            border_width=1,
            border_color=CP_BORDER,
        )
        log_box.pack(fill="both", expand=True, padx=24, pady=(4, 12))
        log_box.insert("end", "Pronto para instalar o pipeline local de voz.\n")
        log_box.configure(state="disabled")

        botoes = ctk.CTkFrame(janela, fg_color="transparent")
        botoes.pack(fill="x", padx=24, pady=(0, 20))

        btn_instalar = ctk.CTkButton(
            botoes,
            text="⚡ INSTALAR / REPARAR VOZ",
            height=40,
            fg_color=CP_YELLOW,
            hover_color="#D9CC00",
            text_color="#090A0F",
            font=("Consolas", 12, "bold"),
        )
        btn_instalar.pack(side="left", fill="x", expand=True, padx=(0, 6))

        btn_fechar = ctk.CTkButton(
            botoes,
            text="FECHAR",
            width=120,
            height=40,
            fg_color=CP_CARD,
            border_width=1,
            border_color=CP_BORDER,
            text_color=CP_TEXT,
            font=("Consolas", 11, "bold"),
            command=janela.destroy,
        )
        btn_fechar.pack(side="right")

        def log_linha(texto: str):
            def _ui():
                try:
                    log_box.configure(state="normal")
                    log_box.insert("end", str(texto).rstrip() + "\n")
                    log_box.see("end")
                    log_box.configure(state="disabled")
                except Exception:
                    pass
            try:
                self.after(0, _ui)
            except Exception:
                pass

        def instalar():
            btn_instalar.configure(state="disabled", text="INSTALANDO...")
            try:
                script = Path(PASTA_BASE) / "scripts" / "instalar_voz.py"
                processo = subprocess.Popen(
                    [sys.executable, str(script)],
                    cwd=PASTA_BASE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                )
                assert processo.stdout is not None
                for linha in processo.stdout:
                    log_linha(linha)
                codigo = processo.wait()
            except Exception as exc:
                codigo = 1
                log_linha(f"ERRO AO INICIAR INSTALADOR: {exc}")

            def finalizar():
                btn_instalar.configure(
                    state="normal",
                    text="⚡ INSTALAR / REPARAR VOZ",
                )
                from ferramentas_alfred import preparar_voice_call_sessao
                novo_status = preparar_voice_call_sessao(canal="desktop_voice_call", idioma="pt-BR")
                if codigo == 0 and all(novo_status.get(k) for k in ("microfone", "vad", "stt", "tts")):
                    log_linha("\n✅ VOZ PRONTA. Feche esta janela e clique em VOZ para iniciar a chamada.")
                else:
                    log_linha("\n⚠ A instalação terminou, mas o diagnóstico ainda mostra componentes pendentes.")
            self.after(0, finalizar)

        btn_instalar.configure(command=lambda: threading.Thread(target=instalar, daemon=True, name="AlfredVoiceInstaller").start())

    def _abrir_voice_call(self, status: dict):
        if self._voice_call_window is not None and self._voice_call_window.winfo_exists():
            self._voice_call_window.lift()
            self._voice_call_window.focus_force()
            return

        janela = ctk.CTkToplevel(self)
        self._voice_call_window = janela
        self._voice_call_stop = threading.Event()
        self._voice_call_started_at = time.monotonic()
        janela.title("ALFRED // NETRUNNER VOICE CALL")
        janela.geometry("860x680")
        janela.minsize(760, 600)
        janela.configure(fg_color=CP_BG_DARK)
        janela.transient(self)
        janela.protocol("WM_DELETE_WINDOW", self._encerrar_voice_call)
        janela.bind("<Escape>", lambda _e: self._encerrar_voice_call())

        top = ctk.CTkFrame(janela, fg_color=CP_PANEL, corner_radius=0, border_width=1, border_color=CP_CYAN)
        top.pack(fill="x", padx=16, pady=(16, 8))
        ctk.CTkLabel(top, text="// NETRUNNER OS :: VOICE CALL", font=("Consolas", 15, "bold"), text_color=CP_CYAN).pack(side="left", padx=14, pady=10)
        self._voice_elapsed_label = ctk.CTkLabel(top, text="[00:00]", font=("Consolas", 12, "bold"), text_color=CP_YELLOW)
        self._voice_elapsed_label.pack(side="right", padx=14)

        chips = ctk.CTkFrame(janela, fg_color="transparent")
        chips.pack(fill="x", padx=22, pady=(0, 4))
        for rotulo, pronto in (("MIC", status.get("microfone")), ("VAD", status.get("vad")), ("STT", status.get("stt")), ("TTS", status.get("tts"))):
            ctk.CTkLabel(
                chips,
                text=f"[{rotulo} :: {'ONLINE' if pronto else 'OFFLINE'}]",
                font=("Consolas", 10, "bold"),
                text_color=CP_GREEN if pronto else CP_MAGENTA,
            ).pack(side="left", padx=(0, 14))

        centro = ctk.CTkFrame(janela, fg_color=CP_BG_DARK)
        centro.pack(fill="x", padx=22, pady=(6, 8))
        canvas = tk.Canvas(centro, width=420, height=300, bg=CP_BG_DARK, highlightthickness=0)
        canvas.pack(side="left", padx=(10, 12))
        self._voice_canvas = canvas
        self._voice_ring_phase = 0
        self._voice_status_label = ctk.CTkLabel(
            centro,
            text="INICIALIZANDO LINK...",
            font=("Consolas", 18, "bold"),
            text_color=CP_YELLOW,
            justify="left",
        )
        self._voice_status_label.pack(side="left", fill="x", expand=True, padx=(8, 20))

        ctk.CTkLabel(
            janela,
            text="// TRANSCRIÇÃO DO CANAL",
            font=("Consolas", 11, "bold"),
            text_color=CP_CYAN,
        ).pack(anchor="w", padx=24, pady=(4, 4))
        log = ctk.CTkTextbox(
            janela,
            height=190,
            wrap="word",
            font=("Consolas", 11),
            fg_color=CP_PANEL,
            text_color=CP_TEXT,
            border_width=1,
            border_color=CP_BORDER,
        )
        log.pack(fill="both", expand=True, padx=22, pady=(0, 10))
        log.configure(state="disabled")
        self._voice_transcript = log

        rodape = ctk.CTkFrame(janela, fg_color=CP_PANEL, corner_radius=10, border_width=1, border_color=CP_BORDER)
        rodape.pack(fill="x", padx=22, pady=(0, 18))
        ctk.CTkLabel(
            rodape,
            text="Fale normalmente. O VAD detecta sua fala e encerra o turno após o silêncio.",
            font=("Consolas", 10),
            text_color=CP_MUTED,
        ).pack(side="left", padx=12, pady=9)
        ctk.CTkButton(
            rodape,
            text="■ ENCERRAR CHAMADA",
            width=170,
            height=34,
            fg_color=CP_MAGENTA,
            hover_color="#C00030",
            text_color="#FFFFFF",
            font=("Consolas", 10, "bold"),
            command=self._encerrar_voice_call,
        ).pack(side="right", padx=8, pady=7)

        self._animar_voice_ring()
        self._atualizar_voice_timer()
        self._voice_call_thread = threading.Thread(
            target=self._loop_voice_call,
            args=(janela,),
            daemon=True,
            name="AlfredVoiceCall",
        )
        self._voice_call_thread.start()

    def _set_voice_status(self, texto: str, cor: str = CP_YELLOW):
        def _ui():
            try:
                if self._voice_call_window is None or not self._voice_call_window.winfo_exists():
                    return
                self._voice_status_label.configure(text=texto, text_color=cor)
            except Exception:
                pass
        try:
            self.after(0, _ui)
        except Exception:
            pass

    def _append_voice_transcript(self, origem: str, texto: str):
        def _ui():
            try:
                if self._voice_call_window is None or not self._voice_call_window.winfo_exists():
                    return
                self._voice_transcript.configure(state="normal")
                cor = "#00F0FF" if origem == "VOCÊ" else "#FCEE0A"
                self._voice_transcript.insert("end", f"{origem} > {texto.strip()}\n\n")
                self._voice_transcript.see("end")
                self._voice_transcript.tag_add(origem, "end-3l linestart", "end-1l lineend")
                self._voice_transcript.tag_config(origem, foreground=cor)
                self._voice_transcript.configure(state="disabled")
            except Exception:
                pass
        try:
            self.after(0, _ui)
        except Exception:
            pass

    def _animar_voice_ring(self):
        janela = self._voice_call_window
        canvas = getattr(self, "_voice_canvas", None)
        if janela is None or canvas is None:
            return
        try:
            if not janela.winfo_exists() or self._voice_call_stop is None or self._voice_call_stop.is_set():
                return
            canvas.delete("all")
            cx, cy = 185, 145
            phase = self._voice_ring_phase
            self._voice_ring_phase = (phase + 1) % 36
            base = 72 + int((phase % 12) * 1.3)
            for extra, largura, cor in ((0, 3, CP_CYAN), (22, 2, CP_MAGENTA), (44, 1, CP_CYAN)):
                raio = base + extra
                canvas.create_oval(cx - raio, cy - raio, cx + raio, cy + raio, outline=cor, width=largura)
            canvas.create_oval(cx - 54, cy - 54, cx + 54, cy + 54, outline=CP_YELLOW, width=2, fill=CP_PANEL)
            canvas.create_text(cx, cy - 8, text="ALFRED", fill=CP_YELLOW, font=("Consolas", 18, "bold"))
            canvas.create_text(cx, cy + 18, text="LIVE", fill=CP_CYAN, font=("Consolas", 10, "bold"))
            janela.after(90, self._animar_voice_ring)
        except Exception:
            pass

    def _atualizar_voice_timer(self):
        janela = self._voice_call_window
        if janela is None:
            return
        try:
            if not janela.winfo_exists() or self._voice_call_stop is None or self._voice_call_stop.is_set():
                return
            elapsed = max(0, int(time.monotonic() - self._voice_call_started_at))
            mm, ss = divmod(elapsed, 60)
            self._voice_elapsed_label.configure(text=f"[{mm:02d}:{ss:02d}]")
            janela.after(500, self._atualizar_voice_timer)
        except Exception:
            pass

    def _loop_voice_call(self, janela):
        try:
            from voz_alfred import AlfredVoice
            engine = AlfredVoice()
            self._voice_engine = engine
            self._set_voice_status("CARREGANDO STT + TTS...", CP_YELLOW)
            engine.precarregar()
            self._set_voice_status("CANAL ABERTO // FALE", CP_GREEN)
            self._append_voice_transcript("ALFRED", "Canal de voz estabelecido. Estou ouvindo.")

            while self._voice_call_stop is not None and not self._voice_call_stop.is_set():
                self._set_voice_status("OUVINDO...", CP_GREEN)
                max_turn_s = float(os.environ.get(
                    "ALFRED_VOICE_MAX_TURN_S",
                    os.environ.get("ALFRED_VOICE_MAX_TURNO", "15"),
                ))
                end_silence_ms = int(os.environ.get(
                    "ALFRED_VOICE_END_SILENCE_MS",
                    os.environ.get("ALFRED_VOICE_SILENCIO_MS", "650"),
                ))
                min_speech_ms = int(os.environ.get("ALFRED_VOICE_MIN_SPEECH_MS", "180"))
                audio_in = engine.gravar_ate_silencio(
                    max_segundos=max(3.0, min(max_turn_s, 30.0)),
                    inicio_silencio_ms=max(320, min(end_silence_ms, 2000)),
                    sample_rate=16000,
                    min_fala_ms=max(80, min(min_speech_ms, 1000)),
                )
                if self._voice_call_stop.is_set():
                    break
                if not audio_in or len(audio_in) <= 44:
                    continue

                self._set_voice_status("TRANSCRIBINDO...", CP_CYAN)
                stt = engine.transcrever_audio(audio_in, suffix=".wav")
                texto = str(stt.get("texto") or "").strip()
                if texto:
                    try:
                        from idioma_alfred import normalizar_comando_ptbr
                        texto = normalizar_comando_ptbr(texto, remover_wake=True)
                    except Exception:
                        pass
                if not texto:
                    self._set_voice_status("NÃO ENTENDI // TENTE NOVAMENTE", CP_YELLOW)
                    continue
                self._append_voice_transcript("VOCÊ", texto)

                if self._voice_call_stop.is_set():
                    break
                self._set_voice_status("ALFRED PROCESSANDO...", CP_YELLOW)
                timeout_resposta = float(os.environ.get("ALFRED_VOICE_CHAT_TIMEOUT_S", "60"))
                resposta = responder_alfred(texto, timeout_segundos=max(10.0, min(timeout_resposta, 180.0)))
                resposta = str(resposta or "").strip()
                if not resposta:
                    resposta = "Não encontrei uma resposta para esse comando."
                self._append_voice_transcript("ALFRED", resposta)

                if self._voice_call_stop.is_set():
                    break
                self._set_voice_status("ALFRED FALANDO...", CP_MAGENTA)
                audio_out = engine.sintetizar(resposta)
                engine.reproduzir_audio(audio_out)
                self._set_voice_status("OUVINDO...", CP_GREEN)
        except Exception as exc:
            self._append_voice_transcript("ALFRED", f"Falha no canal de voz: {exc}")
            self._set_voice_status("VOICE LINK COM FALHA", CP_MAGENTA)
        finally:
            try:
                engine = self._voice_engine
                if engine is not None:
                    engine.parar_reproducao()
            except Exception:
                pass

    def _encerrar_voice_call(self):
        stop = self._voice_call_stop
        if stop is not None:
            stop.set()
        try:
            if self._voice_engine is not None:
                self._voice_engine.parar_reproducao()
        except Exception:
            pass
        janela = self._voice_call_window
        self._voice_call_window = None
        self._voice_call_stop = None
        self._voice_engine = None
        if janela is not None:
            try:
                janela.destroy()
            except Exception:
                pass
        if os.environ.get("ALFRED_VOICE_ONLY") == "1":
            try:
                self.after(120, self.destroy)
            except Exception:
                pass

    def _anexar_imagem(self):
        caminho = filedialog.askopenfilename(title="Selecione uma imagem", filetypes=[("Imagens", "*.png *.jpg *.jpeg *.webp")])
        if not caminho:
            return
        self._append_chat(f"CRIADOR > [Imagem: {os.path.basename(caminho)}]\n")

        def _worker():
            from visao_alfred import analisar_imagem
            res = analisar_imagem(caminho)
            self.after(0, self._append_chat, f"ALFRED > {res}\n\n")

        threading.Thread(target=_worker, daemon=True).start()

    def _montar_tela_memoria(self):
        frame = ctk.CTkFrame(self.container, fg_color=CP_PANEL, corner_radius=12, border_width=1, border_color=CP_BORDER)
        frame.grid_columnconfigure((0, 1), weight=1)
        frame.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(frame, text="// ANOTAÇÕES", font=("Consolas", 12, "bold"), text_color=CP_YELLOW).grid(row=0, column=0, padx=12, pady=8, sticky="w")
        ctk.CTkLabel(frame, text="// PENSAMENTOS", font=("Consolas", 12, "bold"), text_color=CP_CYAN).grid(row=0, column=1, padx=12, pady=8, sticky="w")
        self.box_anotacoes = ctk.CTkTextbox(frame, wrap="word", font=("Consolas", 11), fg_color=CP_BG_DARK, text_color=CP_TEXT)
        self.box_anotacoes.grid(row=1, column=0, padx=(12, 6), pady=(0, 12), sticky="nsew")
        self.box_pensamentos = ctk.CTkTextbox(frame, wrap="word", font=("Consolas", 11), fg_color=CP_BG_DARK, text_color=CP_CYAN)
        self.box_pensamentos.grid(row=1, column=1, padx=(6, 12), pady=(0, 12), sticky="nsew")
        return frame

    def atualizar_memoria_ui(self):
        if not hasattr(self, "box_anotacoes"):
            return
        self.box_anotacoes.configure(state="normal")
        self.box_anotacoes.delete("1.0", "end")
        for a in reversed(carregar_anotacoes()[-30:]):
            self.box_anotacoes.insert("end", f"#{a.get('id')} [{a.get('categoria')}] {a.get('titulo')}\n{a.get('conteudo')}\n{'-'*40}\n")
        self.box_anotacoes.configure(state="disabled")

        self.box_pensamentos.configure(state="normal")
        self.box_pensamentos.delete("1.0", "end")
        for p in reversed(carregar_pensamentos()[-30:]):
            self.box_pensamentos.insert("end", f"[{p.get('data')}] {p.get('titulo')}\n{p.get('detalhes')}\n{'-'*40}\n")
        self.box_pensamentos.configure(state="disabled")

    def _montar_tela_notificacoes(self):
        frame = ctk.CTkFrame(self.container, fg_color=CP_PANEL, corner_radius=12, border_width=1, border_color=CP_BORDER)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(frame, text="// NOTIFICAÇÕES & TELEMETRIA NETRUNNER OS", font=("Consolas", 12, "bold"), text_color=CP_YELLOW).grid(
            row=0, column=0, padx=12, pady=8, sticky="w"
        )
        self.box_notificacoes = ctk.CTkTextbox(frame, wrap="word", font=("Consolas", 11), fg_color=CP_BG_DARK, text_color=CP_TEXT)
        self.box_notificacoes.grid(row=1, column=0, padx=12, pady=(0, 12), sticky="nsew")
        return frame

    def atualizar_notificacoes_ui(self):
        if not hasattr(self, "box_notificacoes"):
            return
        notifs = db_listar_notificacoes(limite=40)
        self.box_notificacoes.configure(state="normal")
        self.box_notificacoes.delete("1.0", "end")
        for n in notifs:
            self.box_notificacoes.insert("end", f"[{n.get('data_hora')}] {n.get('titulo')}: {n.get('mensagem')}\n")
        self.box_notificacoes.configure(state="disabled")

    def _ao_atualizar_estudo_autonomo(self):
        if "memoria" in self.telas:
            self.atualizar_memoria_ui()

    def _alternar_motor(self):
        if not self.motor:
            return
        ativo = self.motor.alternar_ativo()
        self.btn_toggle_auto.configure(
            text="● ATIVO" if ativo else "❚❚ PAUSADO",
            fg_color=CP_GREEN if ativo else CP_MAGENTA,
            text_color="#090A0F" if ativo else "#FFFFFF",
        )

    def _forcar_estudo(self):
        if self.motor:
            self.motor.disparar_agora()


if __name__ == "__main__":
    if _adquirir_trava_instancia_unica():
        app = AlfredApp()
        # NETRUNNER OS v12.3 :: auto voice UI
        if os.environ.get("ALFRED_AUTO_VOICE_CALL") == "1":
            def _auto_voice_call() -> None:
                try:
                    app._preparar_voice_call()
                    if os.environ.get("ALFRED_VOICE_ONLY") == "1":
                        try:
                            app.after(100, app.iconify)
                        except Exception:
                            pass
                except Exception as exc:
                    print(f"[ALFRED] Falha ao abrir Voice Call automático: {exc}")
            delay_ms = max(100, int(os.environ.get("ALFRED_VOICE_START_DELAY_MS", "450")))
            app.after(delay_ms, _auto_voice_call)
        app.mainloop()