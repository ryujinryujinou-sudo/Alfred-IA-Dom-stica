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
import customtkinter as ctk
import ollama

import caminhos_alfred  # registra as subpastas de código no sys.path (precisa vir antes dos imports abaixo)

import sessao_desktop_alfred as sessao_desktop
from ferramentas_alfred import (
    NUM_CTX_PADRAO,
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
    definir_usuario_ativo,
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
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("alfred.netrunner.os.v12.turbo")
    except Exception:
        pass

from tema_netrunner import (
    CP_BLACK, CP_CRIMSON, CP_MAROON, CP_YELLOW, CP_AQUA,
    CP_CRIMSON_HOVER, CP_CRIMSON_DARK, CP_YELLOW_HOVER, CP_AQUA_HOVER, CP_CARD_HOVER,
    CP_BG_DARK, CP_PANEL, CP_CARD, CP_BORDER, CP_CYAN, CP_MAGENTA, CP_GREEN, CP_TEXT, CP_MUTED,
    CP_SIDEBAR, CP_SIDEBAR_TEXTO, CP_SIDEBAR_SUB, TEMA_CLARO,
    TEMA_RAIO_CARD, TEMA_RAIO_BOTAO, TEMA_RAIO_INPUT, CP_TEXTO_DESTAQUE, CP_TEXTO_AQUA,
    FONTE_MONO, FONTE_DISPLAY, fonte_display, fonte_mono, cor_texto_sobre,
    avatar_ctk, avatar_pil, avatar_arquivo, garantir_fontes_instaladas, ARQUIVO_AVATAR,
    aplicar_icone_janela, assinatura_tema_atual,
)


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


def _relancar_alfred_apos_sair() -> subprocess.Popen | None:
    """Agenda um novo processo do ALFRED depois que a janela atual fechar."""
    executavel = Path(sys.argv[0]).resolve() if sys.argv and sys.argv[0] else Path(PASTA_BASE) / "alfred.py"
    if executavel.name != "alfred.py" or not executavel.exists():
        executavel = Path(PASTA_BASE) / "alfred.py"
    if not executavel.exists():
        return None
    argumentos = list(sys.argv[1:]) if sys.argv and Path(sys.argv[0]).name == "alfred.py" else []
    codigo = (
        "import subprocess,sys,time;"
        "time.sleep(1.2);"
        "cwd,script=sys.argv[1],sys.argv[2];"
        "kw={'cwd':cwd,'stdin':subprocess.DEVNULL,'stdout':subprocess.DEVNULL,'stderr':subprocess.DEVNULL};"
        "kw.update({'creationflags':getattr(subprocess,'CREATE_NEW_PROCESS_GROUP',0)|getattr(subprocess,'DETACHED_PROCESS',0)} if sys.platform=='win32' else {'start_new_session':True});"
        "subprocess.Popen([sys.executable,script,*sys.argv[3:]],**kw)"
    )
    return subprocess.Popen(
        [sys.executable, "-c", codigo, str(PASTA_BASE), str(executavel), *argumentos],
        cwd=PASTA_BASE,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=(os.name != "nt"),
    )


def _usuario_contexto_atual() -> str:
    try:
        from personalidade import usuario_ativo
        ativo = usuario_ativo()
        if ativo:
            return str(ativo)
    except Exception:
        pass
    app = _INSTANCIA_APP
    if app is None:
        return ""
    try:
        usuario = getattr(app, "usuario_atual", None) or {}
        return str(usuario.get("id") or "")
    except Exception:
        return ""


def _nome_exibicao_chat(usuario: dict | None = None) -> str:
    dados = usuario if isinstance(usuario, dict) else {}
    if not dados and _INSTANCIA_APP is not None:
        dados = getattr(_INSTANCIA_APP, "usuario_atual", None) or {}
    nome = " ".join(str(dados.get("display_name") or "").split())
    if nome:
        return nome
    uid = str(dados.get("id") or _usuario_contexto_atual() or "")
    if uid:
        try:
            from usuarios_alfred import nome_exibicao_usuario

            nome = nome_exibicao_usuario(uid)
            if nome:
                return nome
        except Exception:
            pass
    return "Usuário"


def _registrar_interacao_no_contexto(texto: str) -> None:
    uid = _usuario_contexto_atual()
    if uid:
        registrar_interacao_personalidade(texto, usuario_id=uid)
    else:
        registrar_interacao_personalidade(texto)


def _absorver_aprendizado_do_prompt(texto: str) -> None:
    try:
        from personalidade import processar_mensagem_personalidade
        uid = _usuario_contexto_atual() or None
        processar_mensagem_personalidade(texto, uid)
    except Exception:
        pass


def _montar_system_prompt_com_personalidade(usuario_id: str | None = None) -> dict[str, str]:
    base = montar_prompt_sistema(modo_rapido=True)
    uid = str(usuario_id or _usuario_contexto_atual() or "").strip() or None
    perso = obter_prompt_personalidade(uid)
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
        options={"temperature": 0.25, "num_ctx": NUM_CTX_PADRAO, "num_predict": 384},
        keep_alive=KEEP_ALIVE_PADRAO,
    )
    conteudo = resp.message.content if hasattr(resp, "message") else resp["message"]["content"]
    return (conteudo or "").strip()


def _registrar_resposta_direta(usuario: str, resposta: str) -> None:
    try:
        from memoria_conversa_alfred import registrar_turno
        uid = _usuario_contexto_atual() or None
        registrar_turno(uid, usuario, resposta, origem="direto")
    except Exception:
        pass
    if _INSTANCIA_APP is None:
        return
    try:
        with _INSTANCIA_APP._lock_chat:
            if not isinstance(_INSTANCIA_APP.historico, list) or not _INSTANCIA_APP.historico:
                _INSTANCIA_APP.historico = [_montar_system_prompt_com_personalidade()]
            _INSTANCIA_APP.historico.append({"role": "user", "content": str(usuario)})
            _INSTANCIA_APP.historico.append({"role": "assistant", "content": str(resposta)})
        try:
            _INSTANCIA_APP.after(0, _INSTANCIA_APP._append_chat, f"ALFRED > {resposta}\n\n")
        except Exception:
            pass
    except Exception:
        pass


def _executar_com_timeout(nome: str, funcao, timeout_segundos: float, cancelar=None):
    resultado: dict[str, object] = {}
    concluido = threading.Event()
    cancelado = threading.Event()

    def _cancelamento() -> bool:
        if cancelado.is_set():
            return True
        if callable(cancelar):
            try:
                return bool(cancelar())
            except Exception:
                return False
        return False

    def _runner():
        try:
            resultado["valor"] = funcao(_cancelamento)
        except BaseException as exc:
            resultado["erro"] = exc
        finally:
            concluido.set()

    thread = threading.Thread(
        target=_runner,
        daemon=True,
        name=f"AlfredVozTimeout-{nome}",
    )
    thread.start()
    if not concluido.wait(max(0.1, float(timeout_segundos))):
        cancelado.set()
        raise TimeoutError(f"{nome} excedeu {timeout_segundos:.1f}s")
    if "erro" in resultado:
        raise resultado["erro"]
    return resultado.get("valor")


def responder_alfred(mensagem: str, timeout_segundos: float = 90.0, origem: str = "gui",
                     on_chunk=None, cancelar=None) -> str:
    texto = (mensagem or "").strip()
    if not texto:
        return "Comando vazio recebido."
    origem_nome = str(origem or "gui").strip().lower() or "gui"
    _absorver_aprendizado_do_prompt(texto)

    # Comandos rápidos de desktop: apps, URLs, volume, captura, comandos confirmados.
    try:
        from roteador_desktop_alfred import interpretar_comando_rapido, executar_acao_rapida
        acao_rapida = interpretar_comando_rapido(texto)
        if acao_rapida:
            resposta_acao = executar_acao_rapida(acao_rapida, origem=origem_nome)
            if resposta_acao:
                resposta_acao = str(resposta_acao).strip()
                _registrar_resposta_direta(texto, resposta_acao)
                return resposta_acao
    except Exception as exc:
        registrar_log(f"Falha no roteador de comandos rápidos: {exc}", "WARN")

    # Perguntas pessoais usam o perfil local sem depender do modelo (resposta imediata).
    try:
        from personalidade import resposta_pessoal_local
        resposta_pessoal = resposta_pessoal_local(texto)
        if resposta_pessoal:
            _registrar_resposta_direta(texto, resposta_pessoal)
            return resposta_pessoal
    except Exception as exc:
        registrar_log(f"Falha na resposta local de perfil: {exc}", "WARN")

    # Percepção de tela sob demanda (inclui dúvidas de estudo com aba/janela aberta).
    if origem_nome in {"voice", "gui", "desktop"}:
        try:
            from tela_alfred import precisa_contexto_tela, responder_sobre_tela
            if precisa_contexto_tela(texto, origem=origem_nome):
                resposta_tela = str(responder_sobre_tela(texto, origem=origem_nome) or "").strip()
                if resposta_tela:
                    _registrar_resposta_direta(texto, resposta_tela)
                    return resposta_tela
        except Exception as exc:
            registrar_log(f"Falha na percepção de tela: {exc}", "WARN")

    # Roteamento determinístico v9: memória, agenda, monitores, pesquisa profunda,
    # email, perfil e diagnóstico — sem depender do LLM para comandos explícitos.
    try:
        from roteador_v9_alfred import processar_comando_v9
        rota_v9 = processar_comando_v9(texto, origem=origem_nome)
        if rota_v9.get("handled"):
            resposta_v9 = str(rota_v9.get("resposta") or rota_v9.get("erro") or "Operação concluída.").strip()
            _registrar_resposta_direta(texto, resposta_v9)
            if not rota_v9.get("ok", False):
                raise RuntimeError(str(rota_v9.get("erro") or resposta_v9))
            return resposta_v9
    except RuntimeError:
        raise
    except Exception as exc:
        registrar_log(f"Falha no roteador v9: {exc}", "WARN")

    # # NETRUNNER OS v12.5 :: capability-routing-hotfix :: responder
    try:
        capability = executar_capacidade(texto, origem=origem_nome)
    except Exception:
        capability = {"handled": False}
    if capability.get("handled"):
        resposta_cap = str(capability.get("resposta") or capability.get("erro") or "Operação concluída.").strip()
        _registrar_resposta_direta(texto, resposta_cap)
        if not capability.get("ok", False):
            raise RuntimeError(str(capability.get("erro") or resposta_cap))
        return resposta_cap

    _registrar_interacao_no_contexto(texto)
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
    if callable(cancelar):
        try:
            if cancelar():
                return "Resposta cancelada."
        except Exception:
            pass
    evento = threading.Event()
    resultado_box = {"texto": "", "erro": None, "parcial": ""}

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
        try:
            uid_hist = _usuario_contexto_atual()
            if uid_hist:
                from memoria_conversa_alfred import historico_recente
                hist_snapshot.extend(historico_recente(uid_hist, limite=8))
        except Exception:
            pass

    def _on_chunk(chunk: str):
        if not chunk:
            return
        resultado_box["parcial"] += str(chunk)
        if on_chunk:
            try:
                on_chunk(chunk)
            except Exception:
                pass

    def _on_done(texto_final: str, duracao: float, sucesso: bool):
        if sucesso:
            resultado_box["texto"] = texto_final or f"Concluído em {duracao:.2f}s."
        else:
            resultado_box["erro"] = texto_final or "Falha ao processar comando."
        evento.set()

    try:
        tarefa_id = orq.submeter_chat(
            mensagem=texto,
            historico=hist_snapshot,
            on_chunk=_on_chunk if on_chunk else None,
            on_done=_on_done,
            origem="PWA Remoto",
            cancelar=cancelar,
        )
    except Exception as exc:
        registrar_log(f"Falha ao submeter chat no orquestrador: {exc}", "WARN")
        return _resposta_ollama_direta(texto, hist_snapshot)

    prazo = time.monotonic() + max(0.1, float(timeout_segundos))
    cancelado = False
    while not evento.is_set():
        if callable(cancelar):
            try:
                pedir_cancelamento = bool(cancelar())
            except Exception:
                pedir_cancelamento = False
            if pedir_cancelamento:
                if hasattr(orq, "cancelar_tarefa") and orq.cancelar_tarefa(tarefa_id):
                    cancelado = True
                    restante = max(0.05, min(1.0, prazo - time.monotonic()))
                    evento.wait(restante)
                    if not evento.is_set():
                        parcial = str(resultado_box.get("parcial") or "").strip()
                        return parcial or "Resposta cancelada."
                    break
        restante = prazo - time.monotonic()
        if restante <= 0:
            return "NETRUNNER OS ainda está processando sua solicitação em segundo plano."
        evento.wait(min(0.2, restante))

    if cancelado:
        parcial = str(resultado_box.get("parcial") or "").strip()
        return parcial or "Resposta cancelada."

    if resultado_box["erro"]:
        err_str = str(resultado_box["erro"])
        registrar_log(f"Erro no orquestrador ({err_str}); tentando fallback direto via Ollama.", "WARN")
        try:
            recuperado = _resposta_ollama_direta(texto, hist_snapshot)
            if recuperado:
                resultado_box["erro"] = None
                resultado_box["texto"] = recuperado
                if on_chunk:
                    try:
                        on_chunk(recuperado)
                    except Exception:
                        pass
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
        super().__init__(className="AlfredApp")
        _INSTANCIA_APP = self
        ctk.set_appearance_mode("light" if TEMA_CLARO else "dark")
        self.title("ALFRED // NETRUNNER OS")
        largura_tela = max(640, int(self.winfo_screenwidth() or 1340))
        altura_tela = max(480, int(self.winfo_screenheight() or 820))
        largura = min(1340, max(760, largura_tela - 24))
        altura = min(820, max(560, altura_tela - 72))
        pos_x = max(0, (largura_tela - largura) // 2)
        pos_y = max(0, (altura_tela - altura) // 2)
        self.geometry(f"{largura}x{altura}+{pos_x}+{pos_y}")
        self.minsize(min(900, largura), min(600, altura))
        aplicar_icone_janela(self)
        self.configure(fg_color=CP_BG_DARK)

        self.usuario_atual: dict | None = None
        self.sessao_atual = ""
        definir_usuario_ativo(None)
        self._login_overlay = None
        self._tour_overlay = None
        self._servicos_iniciados = False
        self._auto_voice_pending = False
        self._reinicio_solicitado = False
        try:
            self._assinatura_tema_inicial = assinatura_tema_atual()
        except Exception:
            self._assinatura_tema_inicial = ("netrunner", "")
        self.notificar_pc_ao_terminar = True
        self.historico = [_montar_system_prompt_com_personalidade()]
        self._lock_chat = threading.Lock()
        self._anexos_pendentes: list[str] = []
        self.motor = None
        self._estudo_timer_after = None
        self.gerenciador_prazos = None
        self._voice_call_window = None
        self._voice_call_stop = None
        self._voice_call_thread = None
        self._voice_engine = None
        self._voice_overlay = None
        self._voice_call_started_at = 0.0
        self._status_ia_token = 0
        self._status_ia_after = None
        self._status_ia_frases: list[str] = []
        self._status_ia_inicio = 0.0
        self.runtime = AlfredRuntime()
        self.runtime.start()

        self.orquestrador = OrquestradorMultitarefaAlfred(
            on_status_change=lambda: self.after(0, self._atualizar_hud_multitarefa),
            runtime=self.runtime,
        )
        self.protocol("WM_DELETE_WINDOW", self._encerrar_aplicacao)

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # ---------------- SIDEBAR ----------------
        self.sidebar = ctk.CTkFrame(self, width=226, fg_color=CP_SIDEBAR, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)
        self.sidebar.grid_columnconfigure(0, weight=1)
        self.sidebar.grid_rowconfigure(3, weight=1)

        marca = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        marca.grid(row=0, column=0, padx=12, pady=(10, 6), sticky="ew")
        marca.grid_columnconfigure(1, weight=1)
        self._img_avatar_sidebar = None
        try:
            self._img_avatar_sidebar = avatar_ctk(56, recortar_moldura=True)
            ctk.CTkLabel(marca, image=self._img_avatar_sidebar, text="").grid(row=0, column=0, rowspan=2, padx=(0, 8))
        except Exception:
            pass
        ctk.CTkLabel(marca, text="ALFRED", font=fonte_display(22), text_color=CP_SIDEBAR_TEXTO).grid(row=0, column=1, sticky="sw")
        ctk.CTkLabel(marca, text="NETRUNNER OS", font=fonte_mono(8), text_color=CP_SIDEBAR_SUB).grid(row=1, column=1, sticky="nw")

        ctk.CTkFrame(self.sidebar, height=1, fg_color=CP_CRIMSON_DARK).grid(row=1, column=0, padx=10, sticky="ew")

        nav = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        nav.grid(row=2, column=0, padx=8, pady=(6, 0), sticky="ew")
        nav.grid_columnconfigure(0, weight=1)

        self.botoes_nav = {}
        abas = [
            ("chat", "01 // TERMINAL NEURAL"),
            ("prazos", "02 // PRAZOS & MISSÕES"),
            ("multitarefa", "03 // CENTRO MULTITAREFA"),
            ("code", "04 // CODE STUDIO"),
            ("patches", "05 // PATCHES TURBO"),
            ("database", "06 // DATABASE"),
            ("memoria", "07 // MEMÓRIA & LOGS"),
            ("notificacoes", "08 // NOTIFICAÇÕES"),
            ("xadrez", "09 // ARENA XADREZ"),
            ("perfil", "10 // CONFIGURAÇÕES"),
        ]

        for idx, (chave, rotulo) in enumerate(abas):
            btn = ctk.CTkButton(
                nav,
                text=rotulo,
                anchor="w",
                height=27,
                corner_radius=TEMA_RAIO_CARD,
                fg_color=CP_CARD,
                hover_color=CP_CARD_HOVER,
                border_width=1,
                border_color=CP_BORDER,
                text_color=CP_TEXT,
                font=fonte_display(10),
                command=lambda c=chave: self.trocar_aba(c),
            )
            btn.grid(row=idx, column=0, pady=1, sticky="ew")
            self.botoes_nav[chave] = btn

        self.box_usuario = ctk.CTkFrame(
            self.sidebar, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_CRIMSON
        )
        self.box_usuario.grid(row=4, column=0, padx=10, pady=(4, 3), sticky="ew")
        self.box_usuario.grid_columnconfigure(1, weight=1)
        self._img_sidebar_usuario = None
        self.lbl_sidebar_avatar = ctk.CTkLabel(
            self.box_usuario,
            text="?",
            width=32,
            height=32,
            fg_color=CP_BG_DARK,
            text_color=CP_YELLOW,
            font=fonte_display(14),
            corner_radius=TEMA_RAIO_CARD,
        )
        self.lbl_sidebar_avatar.grid(row=0, column=0, rowspan=2, padx=(6, 6), pady=(5, 2))
        self.lbl_sidebar_nome = ctk.CTkLabel(
            self.box_usuario,
            text="SEM SESSÃO",
            font=fonte_display(10),
            text_color=CP_YELLOW,
            anchor="w",
        )
        self.lbl_sidebar_nome.grid(row=0, column=1, padx=(0, 6), pady=(5, 0), sticky="sw")
        self.lbl_sidebar_login = ctk.CTkLabel(
            self.box_usuario,
            text="// aguardando login",
            font=fonte_mono(7),
            text_color=CP_MUTED,
            anchor="w",
        )
        self.lbl_sidebar_login.grid(row=1, column=1, padx=(0, 6), pady=(0, 2), sticky="nw")
        botoes_usuario = ctk.CTkFrame(self.box_usuario, fg_color="transparent")
        botoes_usuario.grid(row=2, column=0, columnspan=2, padx=6, pady=(0, 6), sticky="ew")
        botoes_usuario.grid_columnconfigure((0, 1), weight=1)
        self.btn_sidebar_perfil = ctk.CTkButton(
            botoes_usuario,
            text="PERFIL",
            height=22,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_PANEL,
            hover_color=CP_CARD_HOVER,
            border_width=1,
            border_color=CP_AQUA,
            text_color=CP_AQUA,
            font=fonte_display(8),
            command=lambda: self.trocar_aba("perfil"),
        )
        self.btn_sidebar_perfil.grid(row=0, column=0, padx=(0, 3), sticky="ew")
        self.btn_sidebar_sair = ctk.CTkButton(
            botoes_usuario,
            text="SAIR",
            height=22,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_PANEL,
            hover_color=CP_CRIMSON_HOVER,
            border_width=1,
            border_color=CP_CRIMSON,
            text_color=CP_CRIMSON,
            font=fonte_display(8),
            command=self._sair_conta_atual,
        )
        self.btn_sidebar_sair.grid(row=0, column=1, padx=(3, 0), sticky="ew")

        box_auto = ctk.CTkFrame(self.sidebar, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER)
        box_auto.grid(row=5, column=0, padx=10, pady=(3, 8), sticky="ew")

        ctk.CTkLabel(box_auto, text="// PESQUISA AUTÔNOMA", font=fonte_display(10), text_color=CP_YELLOW).pack(
            anchor="w", padx=8, pady=(6, 3)
        )

        self.btn_toggle_auto = ctk.CTkButton(
            box_auto,
            text="[ ATIVO ]",
            height=24,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_GREEN,
            hover_color=CP_AQUA_HOVER,
            text_color=cor_texto_sobre(CP_GREEN),
            font=fonte_display(10),
            command=self._alternar_motor,
        )
        self.btn_toggle_auto.pack(fill="x", padx=8, pady=(0, 4))

        self.btn_estudar_agora = ctk.CTkButton(
            box_auto,
            text=">> ESTUDAR AGORA",
            height=24,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_PANEL,
            hover_color=CP_CARD_HOVER,
            border_width=1,
            border_color=CP_AQUA,
            text_color=CP_AQUA,
            font=fonte_display(10),
            command=self._forcar_estudo,
        )
        self.btn_estudar_agora.pack(fill="x", padx=8, pady=(0, 4))
        self.lbl_estudo_tema = ctk.CTkLabel(
            box_auto,
            text="",
            font=fonte_mono(7),
            text_color=CP_AQUA,
            anchor="w",
            justify="left",
            wraplength=184,
        )

        # ---------------- COLUNA PRINCIPAL ----------------
        self.coluna_conteudo = ctk.CTkFrame(self, fg_color=CP_BG_DARK)
        self.coluna_conteudo.grid(row=0, column=1, sticky="nsew")
        self.coluna_conteudo.grid_columnconfigure(0, weight=1)
        self.coluna_conteudo.grid_rowconfigure(1, weight=1)

        barra_topo = ctk.CTkFrame(
            self.coluna_conteudo, fg_color=CP_PANEL, corner_radius=TEMA_RAIO_CARD, height=34, border_width=1, border_color=CP_BORDER
        )
        barra_topo.grid(row=0, column=0, sticky="ew", padx=8, pady=(6, 0))
        barra_topo.grid_propagate(False)
        ctk.CTkLabel(
            barra_topo, text="// NETRUNNER OS :: CENTRAL DE OPERAÇÕES", font=fonte_display(11), text_color=CP_YELLOW
        ).pack(side="left", padx=8)
        self.lbl_relogio_topo = ctk.CTkLabel(barra_topo, text="[ --:--:-- ]", font=fonte_mono(9), text_color=CP_AQUA)
        self.lbl_relogio_topo.pack(side="right", padx=8)
        self.lbl_status_topo = ctk.CTkLabel(barra_topo, text="[ LINK :: ONLINE ]", font=fonte_mono(9), text_color=CP_CRIMSON)
        self.lbl_status_topo.pack(side="right", padx=8)
        self.lbl_usuario_topo = ctk.CTkLabel(
            barra_topo,
            text="[ OPERADOR :: -- ]",
            font=fonte_mono(9),
            text_color=CP_YELLOW,
        )
        self.lbl_usuario_topo.pack(side="right", padx=6)
        try:
            self.lbl_usuario_topo.configure(cursor="hand2")
        except Exception:
            pass
        self.lbl_usuario_topo.bind("<Button-1>", lambda _e: self.trocar_aba("perfil"))

        self.container = ctk.CTkFrame(self.coluna_conteudo, fg_color="transparent")
        self.container.grid(row=1, column=0, padx=8, pady=6, sticky="nsew")
        self.container.grid_columnconfigure(0, weight=1)
        self.container.grid_rowconfigure(0, weight=1)

        rodape = ctk.CTkFrame(
            self.coluna_conteudo, fg_color=CP_PANEL, corner_radius=TEMA_RAIO_CARD, height=24, border_width=1, border_color=CP_BORDER
        )
        rodape.grid(row=2, column=0, sticky="ew", padx=8, pady=(0, 6))
        rodape.grid_propagate(False)
        ctk.CTkLabel(
            rodape, text="POWERED BY ALFRED CORE   //   PROTECTED BY NETRUNNER OS", font=fonte_mono(8), text_color=CP_CRIMSON
        ).pack(side="left", padx=10)
        ctk.CTkLabel(rodape, text="[ NETRUNNER FRONTEND :: v13.0 ]", font=fonte_mono(8), text_color=CP_MUTED).pack(side="right", padx=10)

        self.telas = {}
        self._montar_tela_chat()
        self.trocar_aba("chat")
        self._atualizar_relogio_topo()
        self._atualizar_card_usuario()
        self._inicializar_autenticacao()
        try:
            self.after(1500, self._monitorar_tema_externo)
        except Exception:
            pass

    def _atualizar_relogio_topo(self):
        try:
            self.lbl_relogio_topo.configure(text=f"[ {time.strftime('%H:%M:%S')} ]")
            self.after(1000, self._atualizar_relogio_topo)
        except Exception:
            pass

    def reiniciar_para_aplicar_tema(self):
        """Salva o encerramento limpo e relança o Terminal Neural com o novo tema."""
        if getattr(self, "_reinicio_solicitado", False):
            return
        self._reinicio_solicitado = True
        try:
            registrar_log(f"Tema alterado ({assinatura_tema_atual()}); reiniciando Terminal Neural.", "INFO")
        except Exception:
            pass
        try:
            _relancar_alfred_apos_sair()
        except Exception:
            pass
        try:
            self.after(350, self._encerrar_aplicacao)
        except Exception:
            self._encerrar_aplicacao()

    def _monitorar_tema_externo(self):
        if getattr(self, "_reinicio_solicitado", False):
            return
        try:
            if assinatura_tema_atual() != getattr(self, "_assinatura_tema_inicial", None):
                self.reiniciar_para_aplicar_tema()
                return
        except Exception:
            pass
        try:
            self.after(1500, self._monitorar_tema_externo)
        except Exception:
            pass

    def _aplicar_tema_da_sessao_se_necessario(self):
        try:
            if assinatura_tema_atual() != getattr(self, "_assinatura_tema_inicial", None):
                self.after(150, self.reiniciar_para_aplicar_tema)
        except Exception:
            pass

    def _encerrar_aplicacao(self):
        """Encerra serviços do runtime antes de destruir a UI."""
        definir_usuario_ativo(None)
        self._fechar_tour()
        self._cancelar_timer_estudo()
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
        aplicar_icone_janela(self)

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
            if os.environ.get("ALFRED_PREWARM_LLM", "1") == "1":
                try:
                    from latencia_alfred import preaquecer_modelo
                    preaquecer_modelo()
                except Exception:
                    pass

        threading.Thread(target=_bg, daemon=True, name="AlfredBootNetrunnerOS").start()
        if os.environ.get("ALFRED_PREWARM_VOZ", "1") == "1":
            threading.Thread(
                target=self._preaquecer_voz_background,
                daemon=True,
                name="AlfredVoicePrewarm",
            ).start()

    def _preaquecer_voz_background(self):
        try:
            from voz_alfred import AlfredVoice
            engine = AlfredVoice()
            engine.precarregar()
            self._voice_engine_prewarm = engine
        except Exception:
            self._voice_engine_prewarm = None

    @staticmethod
    def _voice_flag_path() -> str:
        return os.path.join(PASTA_BASE, "dados", "runtime", "voice_active.flag")

    def _marcar_voice_flag(self, ativo: bool) -> None:
        caminho = self._voice_flag_path()
        try:
            if ativo:
                os.makedirs(os.path.dirname(caminho), exist_ok=True)
                with open(caminho, "w", encoding="utf-8") as f:
                    f.write(str(os.getpid()))
            elif os.path.exists(caminho):
                os.remove(caminho)
        except Exception:
            pass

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
        elif chave == "perfil":
            from tela_configuracoes_alfred import TelaConfiguracoesUI
            t = TelaConfiguracoesUI(self.container, self)
        else:
            return None

        t.grid(row=0, column=0, sticky="nsew")
        self.telas[chave] = t
        return t

    def trocar_aba(self, chave: str):
        if chave == "configuracoes":
            chave = "perfil"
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
                text_color=CP_TEXTO_DESTAQUE if k == chave else CP_TEXT,
                border_width=0 if k == chave else 1,
                border_color=CP_BORDER,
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
        elif chave == "perfil" and hasattr(tela, "atualizar"):
            tela.atualizar()

    # ------------------------------------------------------------------ #
    # Autenticação, perfil e contas do desktop
    # ------------------------------------------------------------------ #
    def _inicializar_autenticacao(self):
        try:
            cfg = sessao_desktop.obter_config()
            self.notificar_pc_ao_terminar = bool(cfg.get("notificar_pc_ao_terminar", True))
        except Exception:
            pass
        resultado = None
        try:
            resultado = sessao_desktop.sessao_ativa()
        except Exception as exc:
            registrar_log(f"Falha ao carregar sessão desktop: {exc}", "WARN")
        if resultado:
            self._aplicar_sessao(resultado, primeira=True)
        else:
            self._atualizar_card_usuario()
            self._mostrar_login()

    def _mensagem_boas_vindas(self) -> str:
        usuario = self.usuario_atual or {}
        nome = str(usuario.get("display_name") or "").strip()
        if not nome:
            return (
                "NETRUNNER OS // Núcleo Neural & Guardião de Auto-Evolução em espera.\n"
                "// Autentique-se para iniciar a sessão.\n\n"
            )
        return (
            f"NETRUNNER OS // Núcleo Neural & Guardião de Auto-Evolução online, {nome}.\n"
            "// Database SQLite  //  Patches Turbo & Dependências  //  Centro Multitarefa  //  Prazos & Missões.\n\n"
        )

    def _reiniciar_chat_usuario(self):
        if not hasattr(self, "chat_box"):
            return
        try:
            sistema = _montar_system_prompt_com_personalidade()
            recentes = []
            try:
                uid = _usuario_contexto_atual()
                if uid:
                    from memoria_conversa_alfred import historico_recente
                    recentes = historico_recente(uid, limite=8)
            except Exception:
                recentes = []
            with self._lock_chat:
                self.historico = [sistema, *recentes]
            self.chat_box.configure(state="normal")
            self.chat_box.delete("1.0", "end")
            self.chat_box.configure(state="disabled")
            self._append_chat(self._mensagem_boas_vindas())
        except Exception:
            pass

    def _aplicar_sessao(self, resultado: dict, *, primeira: bool = False):
        usuario = dict((resultado or {}).get("usuario") or {})
        if not usuario.get("id"):
            return
        try:
            if getattr(self, "orquestrador", None) is not None and hasattr(self.orquestrador, "cancelar_todas"):
                self.orquestrador.cancelar_todas()
        except Exception:
            pass
        self.usuario_atual = usuario
        self.sessao_atual = str((resultado or {}).get("session") or "")
        definir_usuario_ativo(str(usuario.get("id") or ""))
        try:
            from personalidade import sincronizar_perfil_usuario
            sincronizar_perfil_usuario(str(usuario.get("id")), str(usuario.get("display_name") or ""))
        except Exception:
            pass
        self._atualizar_card_usuario()
        self._reiniciar_chat_usuario()
        self._fechar_login_overlay()
        try:
            if usuario.get("is_admin") or usuario.get("tour_concluido") is not False:
                self._fechar_tour()
            else:
                self._mostrar_tour_boas_vindas()
        except Exception:
            pass
        try:
            tela_perfil = self.telas.get("perfil")
            if tela_perfil is not None and hasattr(tela_perfil, "atualizar"):
                tela_perfil.atualizar()
        except Exception:
            pass
        try:
            if "memoria" in self.telas:
                self.atualizar_memoria_ui()
        except Exception:
            pass
        if not self._servicos_iniciados:
            self._servicos_iniciados = True
            self.after(60, self._boot_servicos_background)
        if self._auto_voice_pending:
            self._auto_voice_pending = False
            self.after(200, self._preparar_voice_call)
            if os.environ.get("ALFRED_VOICE_ONLY") == "1":
                try:
                    self.after(250, self.iconify)
                except Exception:
                    pass
        if not primeira and self.usuario_atual:
            try:
                registrar_log(f"Sessão desktop ativa para {usuario.get('display_name')}", "INFO")
            except Exception:
                pass
        self._aplicar_tema_da_sessao_se_necessario()

    def _aplicar_usuario_atualizado(self, resultado: dict):
        usuario = dict((resultado or {}).get("usuario") or {})
        if not usuario:
            return
        self.usuario_atual = usuario
        if (resultado or {}).get("session"):
            self.sessao_atual = str(resultado.get("session"))
        try:
            from personalidade import sincronizar_perfil_usuario
            sincronizar_perfil_usuario(str(usuario.get("id")), str(usuario.get("display_name") or ""))
        except Exception:
            pass
        self._atualizar_card_usuario()
        try:
            with self._lock_chat:
                if isinstance(self.historico, list) and self.historico:
                    self.historico[0] = _montar_system_prompt_com_personalidade()
                else:
                    self.historico = [_montar_system_prompt_com_personalidade()]
        except Exception:
            pass
        try:
            tela_perfil = self.telas.get("perfil")
            if tela_perfil is not None and hasattr(tela_perfil, "atualizar"):
                tela_perfil.atualizar()
        except Exception:
            pass
        try:
            if "memoria" in self.telas:
                self.atualizar_memoria_ui()
        except Exception:
            pass

    def _atualizar_card_usuario(self):
        usuario = getattr(self, "usuario_atual", None) or {}
        if not hasattr(self, "lbl_sidebar_nome"):
            return
        if not usuario:
            try:
                self.lbl_sidebar_avatar.configure(image=None, text="?")
                self._img_sidebar_usuario = None
                self.lbl_sidebar_nome.configure(text="SEM SESSÃO")
                self.lbl_sidebar_login.configure(text="// aguardando login")
                self.lbl_usuario_topo.configure(text="[ OPERADOR :: -- ]")
                self.btn_sidebar_sair.configure(state="disabled")
                self.btn_sidebar_perfil.configure(state="normal")
            except Exception:
                pass
            return
        nome = str(usuario.get("display_name") or "Operador").strip() or "Operador"
        is_admin = bool(usuario.get("is_admin"))
        username = str(usuario.get("username") or "")
        try:
            from perfil_contas_alfred import avatar_img_de_data_url
            img = avatar_img_de_data_url(str(usuario.get("avatar") or ""), 40)
        except Exception:
            img = None
        try:
            if img is not None:
                self._img_sidebar_usuario = img
                self.lbl_sidebar_avatar.configure(image=img, text="")
            else:
                self._img_sidebar_usuario = None
                self.lbl_sidebar_avatar.configure(image=None, text=nome[:1].upper())
            self.lbl_sidebar_nome.configure(text=nome[:22])
            self.lbl_sidebar_login.configure(
                text="ADMIN // protegido" if is_admin else f"@{username}"
            )
            self.lbl_usuario_topo.configure(text=f"[ OPERADOR :: {nome[:18]} ]")
            self.btn_sidebar_sair.configure(state="normal")
            self.btn_sidebar_perfil.configure(state="normal")
        except Exception:
            pass

    def _mostrar_tour_boas_vindas(self):
        usuario = getattr(self, "usuario_atual", None) or {}
        if not usuario.get("id") or usuario.get("is_admin"):
            return
        if usuario.get("tour_concluido") is not False:
            return
        if getattr(self, "_tour_overlay", None) is not None:
            try:
                self._tour_overlay.lift()
            except Exception:
                pass
            return
        try:
            from tour_alfred import TourAlfredUI

            self._fechar_login_overlay()
            self._tour_overlay = TourAlfredUI(
                self,
                self,
                on_finish=lambda pulado=False: self._concluir_tour(pulado),
            )
            self._tour_overlay.place(relx=0, rely=0, relwidth=1, relheight=1)
            self._tour_overlay.lift()
        except Exception as exc:
            registrar_log(f"Falha ao abrir tour de boas-vindas: {exc}", "WARN")
            self._tour_overlay = None

    def _fechar_tour(self):
        overlay = getattr(self, "_tour_overlay", None)
        self._tour_overlay = None
        if overlay is not None:
            try:
                overlay.destroy()
            except Exception:
                pass

    def _concluir_tour(self, pulado: bool = False):
        overlay = getattr(self, "_tour_overlay", None)
        self._tour_overlay = None
        if overlay is not None:
            try:
                overlay.destroy()
            except Exception:
                pass
        usuario = getattr(self, "usuario_atual", None) or {}
        uid = str(usuario.get("id") or "")
        if uid:
            user = dict(usuario)
            user["tour_concluido"] = True
            self.usuario_atual = user
            try:
                sessao_desktop.marcar_tour_concluido(uid)
            except Exception as exc:
                registrar_log(f"Falha ao salvar conclusão do tour: {exc}", "WARN")
            try:
                registrar_log(
                    f"Tour de boas-vindas {'pulado' if pulado else 'concluído'} para {user.get('display_name')}",
                    "INFO",
                )
            except Exception:
                pass
        try:
            tela_perfil = self.telas.get("perfil")
            if tela_perfil is not None and hasattr(tela_perfil, "atualizar"):
                tela_perfil.atualizar()
        except Exception:
            pass

    def _mostrar_login(
        self,
        *,
        modo_adicionar: bool = False,
        abrir_cadastro: bool = False,
        usuario_prefill: str = "",
        mensagem: str = "",
    ):
        from perfil_contas_alfred import OverlayLoginUI

        self._fechar_tour()
        self._fechar_login_overlay()
        self._login_overlay = OverlayLoginUI(
            self,
            self,
            modo_adicionar=modo_adicionar,
            abrir_cadastro=abrir_cadastro,
            usuario_prefill=usuario_prefill,
            mensagem=mensagem,
        )
        self._login_overlay.place(relx=0, rely=0, relwidth=1, relheight=1)
        self._login_overlay.lift()

    def _fechar_login_overlay(self):
        overlay = getattr(self, "_login_overlay", None)
        self._login_overlay = None
        if overlay is not None:
            try:
                overlay.destroy()
            except Exception:
                pass

    def _cancelar_login_adicionar(self):
        if self.usuario_atual and self.sessao_atual:
            self._fechar_login_overlay()
        else:
            self._mostrar_login()

    def _abrir_login_adicionar(self):
        self._mostrar_login(modo_adicionar=bool(self.usuario_atual and self.sessao_atual))

    def _abrir_login_conta_salva(self, username: str = ""):
        if self.usuario_atual and self.sessao_atual:
            self._mostrar_login(
                modo_adicionar=True,
                usuario_prefill=username,
                mensagem="Digite a senha desta conta para entrar novamente.",
            )
        else:
            self._mostrar_login(
                usuario_prefill=username,
                mensagem="Digite a senha desta conta para entrar novamente.",
            )

    def _trocar_conta_rapida(self, user_id: str):
        try:
            resultado = sessao_desktop.trocar_conta(user_id)
        except Exception as exc:
            username = ""
            try:
                for conta in sessao_desktop.listar_contas_salvas():
                    if conta.get("user_id") == user_id and not conta.get("is_admin"):
                        username = str(conta.get("username") or "")
                        break
            except Exception:
                pass
            self._mostrar_login(
                modo_adicionar=bool(self.usuario_atual and self.sessao_atual),
                usuario_prefill=username,
                mensagem=str(exc),
            )
            return False
        self._aplicar_sessao(resultado)
        return True

    def _sair_conta_atual(self):
        if not self.usuario_atual and not self.sessao_atual:
            return
        from tkinter import messagebox
        if not messagebox.askyesno(
            "Sair da conta",
            "Sair da conta atual? Ela ficará salva neste dispositivo, mas pedirá senha novamente.",
            parent=self,
        ):
            return
        username_anterior = ""
        try:
            usuario = self.usuario_atual or {}
            if not usuario.get("is_admin"):
                username_anterior = str(usuario.get("username") or "")
        except Exception:
            pass
        try:
            self._encerrar_voice_call()
        except Exception:
            pass
        try:
            if getattr(self, "orquestrador", None) is not None and hasattr(self.orquestrador, "cancelar_todas"):
                self.orquestrador.cancelar_todas()
        except Exception:
            pass
        try:
            sessao_desktop.sair_conta_atual()
        except Exception as exc:
            registrar_log(f"Falha ao sair da conta desktop: {exc}", "WARN")
        self.usuario_atual = None
        self.sessao_atual = ""
        definir_usuario_ativo(None)
        self._atualizar_card_usuario()
        self._reiniciar_chat_usuario()
        self._mostrar_login(
            usuario_prefill=username_anterior,
            mensagem="Você saiu. A conta ficou salva neste dispositivo, mas pede senha novamente.",
        )

    def _conta_excluida(self):
        try:
            if getattr(self, "orquestrador", None) is not None and hasattr(self.orquestrador, "cancelar_todas"):
                self.orquestrador.cancelar_todas()
        except Exception:
            pass
        self.usuario_atual = None
        self.sessao_atual = ""
        definir_usuario_ativo(None)
        self._atualizar_card_usuario()
        self._reiniciar_chat_usuario()
        self._mostrar_login(
            abrir_cadastro=True,
            mensagem="Conta excluída. É necessário criar uma nova conta para continuar.",
        )

    def _montar_tela_chat(self):
        frame = ctk.CTkFrame(self.container, fg_color=CP_PANEL, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER)
        frame.grid(row=0, column=0, sticky="nsew")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=1)
        self.telas["chat"] = frame

        header = ctk.CTkFrame(frame, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_CRIMSON)
        header.grid(row=0, column=0, padx=12, pady=(12, 8), sticky="ew")

        ctk.CTkLabel(
            header,
            text="// TERMINAL NEURAL :: PERSONALIDADE ADAPTATIVA + EXECUÇÃO TURBO",
            font=fonte_display(10),
            text_color=CP_YELLOW,
        ).pack(side="left", padx=10, pady=6)

        self.lbl_ultimo_tempo = ctk.CTkLabel(header, text="[TEMPO :: --]", font=fonte_mono(9), text_color=CP_YELLOW)
        self.lbl_ultimo_tempo.pack(side="right", padx=(4, 10))

        self.lbl_latencia = ctk.CTkLabel(header, text="[FILA :: 0 ATIVAS]", font=fonte_mono(9), text_color=CP_AQUA)
        self.lbl_latencia.pack(side="right", padx=6)

        self.chat_box = ctk.CTkTextbox(
            frame,
            wrap="word",
            font=fonte_mono(13),
            fg_color=CP_BG_DARK,
            text_color=CP_TEXT,
            border_width=1,
            border_color=CP_BORDER,
            corner_radius=TEMA_RAIO_CARD,
        )
        self.chat_box.grid(row=1, column=0, padx=12, pady=(0, 4), sticky="nsew")
        self.lbl_status_ia = ctk.CTkLabel(
            frame,
            text="",
            font=fonte_mono(11),
            text_color=CP_AQUA,
            anchor="w",
            justify="left",
            height=18,
        )
        self.lbl_status_ia.grid(row=2, column=0, padx=14, pady=(0, 4), sticky="ew")
        self.lbl_status_ia.grid_remove()
        self._append_chat(self._mensagem_boas_vindas())

        barra_input = ctk.CTkFrame(frame, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_CRIMSON)
        barra_input.grid(row=3, column=0, padx=12, pady=(0, 12), sticky="ew")

        self.btn_anexar_chat = ctk.CTkButton(
            barra_input,
            text="ANEXAR",
            width=92,
            height=36,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_PANEL,
            hover_color=CP_CARD_HOVER,
            border_width=1,
            border_color=CP_AQUA,
            text_color=CP_AQUA,
            font=fonte_display(11),
            command=self._abrir_dialogo_anexos,
        )
        self.btn_anexar_chat.pack(side="left", padx=(8, 4), pady=8)

        ctk.CTkButton(
            barra_input,
            text="VOZ",
            width=72,
            height=36,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_PANEL,
            hover_color=CP_CARD_HOVER,
            border_width=1,
            border_color=CP_YELLOW,
            text_color=CP_YELLOW,
            font=fonte_display(12),
            command=self._preparar_voice_call,
        ).pack(side="left", padx=(0, 6), pady=8)

        self.entry_chat = ctk.CTkEntry(
            barra_input,
            placeholder_text="Envie sua ordem ou mensagem ao NETRUNNER OS...",
            height=36,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_BG_DARK,
            border_color=CP_BORDER,
            text_color=CP_TEXT,
            font=fonte_mono(13),
        )
        self.entry_chat.pack(side="left", fill="x", expand=True, padx=(0, 6), pady=8)
        self.entry_chat.bind("<Return>", lambda e: self.enviar_mensagem())

        ctk.CTkButton(
            barra_input,
            text="ENVIAR >>",
            width=110,
            height=36,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_YELLOW,
            hover_color=CP_YELLOW_HOVER,
            text_color=CP_TEXTO_DESTAQUE,
            font=fonte_display(12),
            command=self.enviar_mensagem,
        ).pack(side="right", padx=(0, 8), pady=8)

    def _append_chat(self, texto: str):
        self.chat_box.configure(state="normal")
        self.chat_box.insert("end", texto)
        self.chat_box.see("end")
        self.chat_box.configure(state="disabled")

    def _mostrar_status_ia(self, texto: str, cor: str = CP_AQUA):
        label = getattr(self, "lbl_status_ia", None)
        if label is None:
            return
        try:
            label.configure(text=str(texto or ""), text_color=cor)
            if texto:
                label.grid()
            else:
                label.grid_remove()
        except Exception:
            pass

    def _iniciar_status_ia(self, mensagem: str):
        try:
            from nucleo.status_alfred import frase_com_animacao, sequencia_atividade
            frases = sequencia_atividade(mensagem) or ["Alfred está pensando"]
        except Exception:
            frase_com_animacao = lambda frase, passo=0: f"{frase}{'.' * (1 + int(passo) % 3)}"
            frases = ["Alfred está pensando", "Alfred está organizando as ideias", "Alfred está preparando a resposta"]
        token = int(getattr(self, "_status_ia_token", 0)) + 1
        self._status_ia_token = token
        self._status_ia_frases = frases
        self._status_ia_inicio = time.monotonic()
        anterior = getattr(self, "_status_ia_after", None)
        if anterior is not None:
            try:
                self.after_cancel(anterior)
            except Exception:
                pass
        self._status_ia_after = None
        self._mostrar_status_ia(frase_com_animacao(frases[0], 0), CP_AQUA)
        self._passo_status_ia(token)

    def _passo_status_ia(self, token: int):
        if token != getattr(self, "_status_ia_token", 0):
            return
        try:
            from nucleo.status_alfred import frase_com_animacao
            frases = getattr(self, "_status_ia_frases", None) or ["Alfred está pensando"]
            decorrido = max(0.0, time.monotonic() - getattr(self, "_status_ia_inicio", time.monotonic()))
            indice = min(len(frases) - 1, int(decorrido / 2.2))
            passo = int(decorrido / 0.38)
            self._mostrar_status_ia(frase_com_animacao(frases[indice], passo), CP_AQUA)
            self._status_ia_after = self.after(380, lambda t=token: self._passo_status_ia(t))
        except Exception:
            pass

    def _finalizar_status_ia(self, sucesso: bool = True):
        token = int(getattr(self, "_status_ia_token", 0)) + 1
        self._status_ia_token = token
        anterior = getattr(self, "_status_ia_after", None)
        if anterior is not None:
            try:
                self.after_cancel(anterior)
            except Exception:
                pass
        self._status_ia_after = None
        try:
            from nucleo.status_alfred import STATUS
            texto_status = STATUS["concluido" if sucesso else "erro"]
        except Exception:
            texto_status = "Alfred está pronto" if sucesso else "Alfred encontrou um problema"
        self._mostrar_status_ia(texto_status, CP_AQUA if sucesso else CP_CRIMSON)

        def _ocultar():
            if token != getattr(self, "_status_ia_token", 0):
                return
            self._mostrar_status_ia("", CP_MUTED)
            self._status_ia_after = None

        try:
            self._status_ia_after = self.after(1400, _ocultar)
        except Exception:
            pass

    def _atualizar_botao_anexos(self):
        botao = getattr(self, "btn_anexar_chat", None)
        if botao is None:
            return
        qtd = len(getattr(self, "_anexos_pendentes", []) or [])
        try:
            botao.configure(text=f"ANEXAR ({qtd})" if qtd else "ANEXAR")
        except Exception:
            pass

    def _abrir_dialogo_anexos(self):
        try:
            from anexo_dialogo_alfred import DialogoAnexos
            DialogoAnexos(
                self,
                caminhos_iniciais=list(getattr(self, "_anexos_pendentes", []) or []),
                ao_confirmar=self._definir_anexos_pendentes,
            )
        except Exception as exc:
            self._append_chat(f"[ERRO] Não foi possível abrir o seletor de anexos: {exc}\n")

    def _definir_anexos_pendentes(self, caminhos):
        limpos: list[str] = []
        for caminho in caminhos or []:
            texto = str(caminho or "").strip()
            if texto and texto not in limpos:
                limpos.append(texto)
        self._anexos_pendentes = limpos
        self._atualizar_botao_anexos()
        if limpos:
            nomes = ", ".join(Path(caminho).name or caminho for caminho in limpos[:6])
            extra = f" (+{len(limpos) - 6})" if len(limpos) > 6 else ""
            self._append_chat(f"[ANEXOS] {len(limpos)} selecionado(s): {nomes}{extra}\n")

    def _preparar_envio_chat(self, msg: str):
        self._registrar_interacao_no_contexto(msg)
        self._iniciar_status_ia(msg)
        with self._lock_chat:
            if not isinstance(self.historico, list) or not self.historico:
                self.historico = [_montar_system_prompt_com_personalidade()]
            else:
                self.historico[0] = _montar_system_prompt_com_personalidade()
            hist_snapshot = _sanitizar_historico(self.historico)
            self.historico = hist_snapshot + [{"role": "user", "content": msg}]
            if len(self.historico) > 9:
                self.historico = [self.historico[0]] + self.historico[-8:]
        return hist_snapshot

    def _submeter_chat_agora(self, msg: str, hist_snapshot: list, contexto_anexos: str = ""):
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
                    self._append_chat(f"\n[T+ {duracao:.2f}s]\n\n")
                else:
                    self._append_chat(f"[ERRO] {texto_limpo}\n[T+ {duracao:.2f}s]\n\n")
                self.lbl_ultimo_tempo.configure(text=f"[TEMPO :: {duracao:.2f}s]")
                self._finalizar_status_ia(sucesso)

            self.after(0, _final_ui)

        try:
            self.orquestrador.submeter_chat(
                mensagem=msg,
                historico=hist_snapshot,
                on_chunk=_on_chunk,
                on_done=_on_done,
                origem="Chat HUD",
                contexto_anexos=contexto_anexos,
            )
        except Exception as exc:
            _on_done(str(exc), 0.0, False)

    def enviar_mensagem(self):
        if not self.usuario_atual:
            self._mostrar_login()
            return
        msg = self.entry_chat.get().strip()
        anexos = list(getattr(self, "_anexos_pendentes", []) or [])
        if not msg and not anexos:
            return
        if not msg and anexos:
            msg = "Analise os anexos enviados."
        self.entry_chat.delete(0, "end")
        if not anexos:
            self._append_chat(f"{_nome_exibicao_chat(self.usuario_atual)} > {msg}\n")
            hist_snapshot = self._preparar_envio_chat(msg)
            self._submeter_chat_agora(msg, hist_snapshot)
            return

        self._anexos_pendentes = []
        self._atualizar_botao_anexos()
        nomes = ", ".join(Path(caminho).name or caminho for caminho in anexos[:6])
        extra = f" (+{len(anexos) - 6})" if len(anexos) > 6 else ""
        self._append_chat(f"{_nome_exibicao_chat(self.usuario_atual)} > {msg}\n[Anexos: {len(anexos)} arquivo(s)/pasta(s) - {nomes}{extra}]\n")
        hist_snapshot = self._preparar_envio_chat(msg)

        def _worker():
            try:
                from anexos_alfred import processar_anexos
                res = processar_anexos(anexos, pergunta=msg, analisar_midias=True)
            except Exception as exc:
                res = {"ok": False, "itens": [], "erros": [str(exc)], "resumo": "", "contexto": ""}

            def _continuar():
                if not res.get("itens"):
                    erro = "; ".join(res.get("erros") or ["nenhum anexo pôde ser lido"])
                    self._append_chat(f"[ERRO] Não foi possível processar os anexos: {erro}\n\n")
                    self._finalizar_status_ia(False)
                    return
                self._append_chat(f"[ANEXOS] {res.get('resumo', 'processados')}\n")
                for aviso in (res.get("erros") or [])[:5]:
                    self._append_chat(f"[ANEXOS/AVISO] {aviso}\n")
                self._submeter_chat_agora(msg, hist_snapshot, contexto_anexos=res.get("contexto", ""))

            self.after(0, _continuar)

        threading.Thread(target=_worker, daemon=True).start()

    def _montar_tela_prazos(self):
        frame = ctk.CTkFrame(self.container, fg_color=CP_PANEL, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(2, weight=1)

        header = ctk.CTkFrame(frame, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_YELLOW)
        header.grid(row=0, column=0, padx=10, pady=(10, 6), sticky="ew")

        ctk.CTkLabel(
            header,
            text="// GESTOR DE PRAZOS & MISSÕES",
            font=fonte_display(11),
            text_color=CP_YELLOW,
        ).pack(side="left", padx=10, pady=6)

        ctk.CTkLabel(
            header,
            text="[WORKER :: BACKGROUND]",
            font=(FONTE_MONO, 9, "bold"),
            text_color=CP_GREEN,
        ).pack(side="right", padx=10)

        form = ctk.CTkFrame(frame, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_CYAN)
        form.grid(row=1, column=0, padx=10, pady=(0, 6), sticky="ew")
        form.grid_columnconfigure(0, weight=1)

        self.entry_prazo_titulo = ctk.CTkEntry(
            form,
            placeholder_text="Título do pedido (ex: Criar sistema completo de RPG em Python)...",
            font=(FONTE_MONO, 11),
            fg_color=CP_BG_DARK,
            border_color=CP_BORDER,
        )
        self.entry_prazo_titulo.grid(row=0, column=0, columnspan=5, sticky="ew", padx=(10, 10), pady=(10, 4))

        self.entry_prazo_obs = ctk.CTkEntry(
            form,
            placeholder_text="Especificações / requisitos...",
            font=(FONTE_MONO, 11),
            fg_color=CP_BG_DARK,
            border_color=CP_BORDER,
        )
        self.entry_prazo_obs.grid(row=1, column=0, sticky="ew", padx=(10, 6), pady=(0, 10))

        self.combo_prazo_tempo = ctk.CTkComboBox(
            form,
            values=["15 min", "30 min", "1 hora", "3 horas", "6 horas", "24 horas"],
            width=96,
            font=(FONTE_MONO, 10),
            fg_color=CP_BG_DARK,
            border_color=CP_YELLOW,
            button_color=CP_YELLOW,
            text_color=CP_TEXT,
        )
        self.combo_prazo_tempo.set("1 hora")
        self.combo_prazo_tempo.grid(row=1, column=1, padx=(0, 6), pady=(0, 10))

        self.combo_prazo_prio = ctk.CTkComboBox(
            form,
            values=["Alta", "Normal", "Baixa"],
            width=84,
            font=(FONTE_MONO, 10),
            fg_color=CP_BG_DARK,
            border_color=CP_CYAN,
            button_color=CP_CYAN,
            text_color=CP_TEXT,
        )
        self.combo_prazo_prio.set("Normal")
        self.combo_prazo_prio.grid(row=1, column=2, padx=(0, 6), pady=(0, 10))

        ctk.CTkButton(
            form,
            text="+ NOVO PRAZO",
            width=124,
            height=30,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_GREEN,
            text_color=cor_texto_sobre(CP_GREEN),
            font=fonte_display(10),
            command=self._criar_novo_prazo_ui,
        ).grid(row=1, column=3, padx=(0, 6), pady=(0, 10))

        ctk.CTkButton(
            form,
            text=">>",
            width=34,
            height=30,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_PANEL,
            border_width=1,
            border_color=CP_YELLOW,
            text_color=CP_YELLOW,
            font=fonte_display(12),
            command=self.atualizar_prazos_ui,
        ).grid(row=1, column=4, padx=(0, 10), pady=(0, 10))

        painel_lista = ctk.CTkFrame(frame, fg_color=CP_BG_DARK, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER)
        painel_lista.grid(row=2, column=0, padx=12, pady=(0, 12), sticky="nsew")
        painel_lista.grid_columnconfigure(0, weight=1)
        painel_lista.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(
            painel_lista,
            text="// FILA DE MISSÕES COM PRAZO & ENTREGAS CONCLUÍDAS",
            font=fonte_display(11),
            text_color=CP_CYAN,
        ).grid(row=0, column=0, padx=12, pady=(8, 4), sticky="w")

        self.box_prazos_lista = ctk.CTkTextbox(
            painel_lista, wrap="word", font=(FONTE_MONO, 12), fg_color="#000000", text_color=CP_TEXT, border_width=0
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
                icone = "[OK]" if st == "CONCLUIDO" else ("[..]" if st == "EM_ANDAMENTO" else "[--]")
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
        frame = ctk.CTkFrame(self.container, fg_color=CP_PANEL, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(frame, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_YELLOW)
        header.grid(row=0, column=0, padx=10, pady=(10, 6), sticky="ew")
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header,
            text="// MONITOR MULTITAREFA v13.0 :: PIPELINES CONCORRENTES",
            font=fonte_display(11),
            text_color=CP_YELLOW,
        ).grid(row=0, column=0, padx=10, pady=(6, 0), sticky="w")

        self.lbl_resumo_multitarefa = ctk.CTkLabel(
            header,
            text="[ATIVAS: 0 | CHAT: 0 | CODE: 0 | WEB: 0]",
            font=(FONTE_MONO, 9, "bold"),
            text_color=CP_GREEN,
        )
        self.lbl_resumo_multitarefa.grid(row=1, column=0, padx=10, pady=(0, 6), sticky="w")

        botoes_multi = ctk.CTkFrame(header, fg_color="transparent")
        botoes_multi.grid(row=0, column=1, rowspan=2, padx=(4, 10), pady=6, sticky="e")
        ctk.CTkButton(
            botoes_multi,
            text="X LIMPAR CONCLUÍDAS",
            width=145,
            height=26,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_PANEL,
            border_width=1,
            border_color=CP_BORDER,
            text_color=CP_TEXT,
            font=fonte_display(9),
            command=self._limpar_tarefas_concluidas,
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            botoes_multi,
            text=">> ATUALIZAR",
            width=105,
            height=26,
            corner_radius=TEMA_RAIO_CARD,
            fg_color=CP_CYAN,
            text_color=CP_TEXTO_AQUA,
            font=fonte_display(9),
            command=self._atualizar_hud_multitarefa,
        ).pack(side="left")

        self.box_multitarefa = ctk.CTkTextbox(
            frame,
            wrap="word",
            font=(FONTE_MONO, 11),
            fg_color=CP_BG_DARK,
            text_color=CP_TEXT,
            border_width=1,
            border_color=CP_BORDER,
            corner_radius=TEMA_RAIO_CARD,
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
                    icone = "[..]" if st == "EXECUTANDO" else ("[OK]" if st == "CONCLUIDA" else "[XX]")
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
        if not getattr(self, "usuario_atual", None):
            self._mostrar_login()
            return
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
        janela.geometry("740x660")
        janela.minsize(700, 620)
        janela.configure(fg_color=CP_BG_DARK)
        janela.transient(self)
        janela.grab_set()
        janela.update_idletasks()
        x = self.winfo_rootx() + max(0, (self.winfo_width() - 740) // 2)
        y = self.winfo_rooty() + max(0, (self.winfo_height() - 660) // 2)
        janela.geometry(f"740x660+{x}+{y}")

        ctk.CTkLabel(
            janela,
            text="// NETRUNNER OS :: VOICE SETUP",
            font=fonte_display(18),
            text_color=CP_CYAN,
        ).pack(anchor="w", padx=24, pady=(22, 4))
        ctk.CTkLabel(
            janela,
            text="A pilha correta é faster-whisper + WebRTC VAD + Piper + sounddevice.\nO botão VOZ antigo estava apenas exibindo dependências legadas.",
            justify="left",
            font=(FONTE_MONO, 11),
            text_color=CP_TEXT,
        ).pack(anchor="w", padx=24, pady=(0, 14))

        painel = ctk.CTkFrame(janela, fg_color=CP_PANEL, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER)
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
            ctk.CTkLabel(linha, text=nome, anchor="w", font=(FONTE_MONO, 11, "bold"), text_color=CP_TEXT).pack(side="left")
            ctk.CTkLabel(
                linha,
                text="ONLINE" if pronto else "PENDENTE",
                font=(FONTE_MONO, 11, "bold"),
                text_color=CP_GREEN if pronto else CP_MAGENTA,
            ).pack(side="right")

        ctk.CTkLabel(
            janela,
            text="Instalador: python scripts/instalar_voz.py\nEle usa o mesmo Python que está executando o ALFRED.",
            justify="left",
            font=(FONTE_MONO, 11),
            text_color=CP_YELLOW,
        ).pack(anchor="w", padx=24, pady=(14, 6))

        log_box = ctk.CTkTextbox(
            janela,
            height=150,
            corner_radius=TEMA_RAIO_CARD,
            font=(FONTE_MONO, 10),
            fg_color=CP_BG_DARK,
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
            text=">> INSTALAR / REPARAR VOZ",
            height=40,
            fg_color=CP_YELLOW,
            hover_color=CP_YELLOW_HOVER,
            text_color=CP_TEXTO_DESTAQUE,
            font=fonte_display(12),
        )
        btn_instalar.pack(side="left", fill="x", expand=True, padx=(0, 6))

        btn_fechar = ctk.CTkButton(
            botoes,
            text="FECHAR",
            width=120,
            height=40,
            fg_color=CP_CARD,
            hover_color=CP_CARD_HOVER,
            border_width=1,
            border_color=CP_BORDER,
            text_color=CP_TEXT,
            font=fonte_display(11),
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
                    text=">> INSTALAR / REPARAR VOZ",
                )
                from ferramentas_alfred import preparar_voice_call_sessao
                novo_status = preparar_voice_call_sessao(canal="desktop_voice_call", idioma="pt-BR")
                if codigo == 0 and all(novo_status.get(k) for k in ("microfone", "vad", "stt", "tts")):
                    log_linha("\n[OK] VOZ PRONTA. Feche esta janela e clique em VOZ para iniciar a chamada.")
                else:
                    log_linha("\n[AVISO] A instalação terminou, mas o diagnóstico ainda mostra componentes pendentes.")
            self.after(0, finalizar)

        btn_instalar.configure(command=lambda: threading.Thread(target=instalar, daemon=True, name="AlfredVoiceInstaller").start())

    _FEEDBACK_VOZ = {
        "CARREGANDO STT + TTS...": ("IDLE", "Inicializando...", "Carregando STT + TTS"),
        "CANAL ABERTO // FALE": ("IDLE", "Aguardando fala...", "Canal aberto // fale normalmente"),
        "OUVINDO...": ("LISTENING", "Ouvindo...", "VAD ativo // corte por silêncio"),
        "TRANSCRIBINDO...": ("PROCESSING", "Transcrevendo...", "faster-whisper // pt-BR"),
        "NÃO ENTENDI // TENTE NOVAMENTE": ("LISTENING", "Ouvindo...", "Não entendi // tente novamente"),
        "ALFRED PROCESSANDO...": ("THINKING", "Alfred está pensando...", "roteador de capacidades // núcleo"),
        "ALFRED FALANDO...": ("SPEAKING", "Respondendo...", "Piper TTS // pt-BR"),
        "VOICE LINK COM FALHA": ("IDLE", "Falha no link", "Canal de voz interrompido"),
    }

    @classmethod
    def _classificar_feedback_voz(cls, texto: str) -> tuple[str, str]:
        try:
            from nucleo.status_alfred import detalhe_atividade, sequencia_atividade
            frases = sequencia_atividade(texto)
            return (frases[0] if frases else "Alfred está pensando", detalhe_atividade(texto))
        except Exception:
            return ("Alfred está pensando", "roteador de capacidades // núcleo")

    def _registrar_metrica_voz(self, nome: str, duracao: float | None = None, sucesso: bool = True, **detalhes):
        try:
            from observabilidade_alfred import registrar_metrica
            registrar_metrica(nome, duracao=duracao, sucesso=sucesso, **detalhes)
        except Exception:
            pass

    def _falar_resposta_voz(self, engine, overlay, resposta: str, stop: threading.Event | None):
        """Sintetiza e reproduz por frases, atualizando os sprites do overlay."""
        try:
            from voz_sprites_alfred import classificar_emocao
        except Exception:
            def classificar_emocao(texto, energia=0.5, taxa=2.5, emocao_interna="", intensidade_interna=0.0):
                return "talking"

        emocao_interna = ""
        intensidade_interna = 0.0
        try:
            from personalidade import obter_estado_emocional_personalidade
            estado_emocional = obter_estado_emocional_personalidade()
            emocao_interna = str(estado_emocional.get("emocao_dominante") or "").strip().lower()
            intensidade_interna = float(estado_emocional.get("intensidade") or 0.0)
        except Exception:
            pass

        frases: list[str] = []
        try:
            frases = [f for f in engine.dividir_texto_tts(resposta) if str(f).strip()]
        except Exception:
            frases = []
        if not frases:
            frases = [resposta]
        total = len(frases)
        if overlay is not None:
            try:
                overlay.iniciar_fala(total)
            except Exception:
                pass
        t0_fala = time.perf_counter()
        prefetch_ativa = os.environ.get("ALFRED_TTS_PREFETCH", "1") != "0"
        executor = None
        futuro = None

        def _sintetizar_seguro(frase_alvo):
            if stop is not None and stop.is_set():
                return None
            return engine.sintetizar(frase_alvo)

        if prefetch_ativa and not (stop is not None and stop.is_set()):
            try:
                from concurrent.futures import ThreadPoolExecutor
                executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="AlfredTTSPrefetch")
            except Exception:
                executor = None
        sessao_voz = None
        usar_barge_in = os.environ.get("ALFRED_BARGE_IN", "0") == "1" and callable(getattr(engine, "parar_reproducao", None))
        if usar_barge_in:
            try:
                from voice_session import VoiceSession
                sessao_voz = VoiceSession(engine, stop if stop is not None else threading.Event())
            except Exception:
                sessao_voz = None
        interrompido_por_barge = False
        try:
            for idx, frase in enumerate(frases):
                if stop is not None and stop.is_set():
                    break
                t0_frase = time.perf_counter()
                if executor is not None:
                    if futuro is None:
                        if stop is not None and stop.is_set():
                            break
                        futuro = executor.submit(_sintetizar_seguro, frase)
                    try:
                        audio_out = futuro.result()
                    finally:
                        futuro = None
                    if audio_out and idx + 1 < total and not (stop is not None and stop.is_set()):
                        futuro = executor.submit(_sintetizar_seguro, frases[idx + 1])
                else:
                    audio_out = _sintetizar_seguro(frase)
                t_sintese = time.perf_counter() - t0_frase
                if stop is not None and stop.is_set():
                    break
                if not audio_out:
                    continue
                duracao, envelope = 0.0, []
                try:
                    duracao, envelope = engine.analisar_envelope_wav(audio_out)
                except Exception:
                    duracao, envelope = 0.0, []
                if duracao <= 0.0:
                    try:
                        import io
                        import wave
                        with wave.open(io.BytesIO(audio_out), "rb") as w:
                            duracao = w.getnframes() / float(w.getframerate() or 1)
                    except Exception:
                        duracao = 0.0
                n_palavras = len(str(frase).split())
                taxa = (n_palavras / max(0.2, duracao)) if duracao > 0 else 2.5
                if envelope:
                    ordenados = sorted(envelope)
                    energia_media = float(ordenados[min(len(ordenados) - 1, int(len(ordenados) * 0.65))])
                else:
                    energia_media = 0.5
                try:
                    emocao = classificar_emocao(
                        frase,
                        energia=energia_media,
                        taxa=taxa,
                        emocao_interna=emocao_interna,
                        intensidade_interna=intensidade_interna,
                    )
                except TypeError:
                    emocao = classificar_emocao(frase, energia=energia_media, taxa=taxa)
                if overlay is not None:
                    try:
                        overlay.atualizar_fala(
                            emocao=emocao,
                            energia=energia_media,
                            progresso=0.0,
                            indice=idx,
                            total=total,
                        )
                    except Exception:
                        pass

                def _ao_progredir(energia, progresso, _idx=idx, _total=total):
                    if overlay is not None:
                        try:
                            overlay.atualizar_fala(
                                energia=energia,
                                progresso=progresso,
                                indice=_idx,
                                total=_total,
                            )
                        except Exception:
                            pass

                t0_play = time.perf_counter()
                cancelar = stop.is_set if stop is not None else None
                if sessao_voz is not None:
                    try:
                        interrompido_por_barge = bool(sessao_voz.play_interruptible(
                            audio_out,
                            ao_progredir=_ao_progredir,
                            cancelar=cancelar,
                        ))
                    except Exception:
                        try:
                            engine.reproduzir_audio(
                                audio_out,
                                bloquear=True,
                                ao_progredir=_ao_progredir,
                                cancelar=cancelar,
                            )
                        except TypeError:
                            engine.reproduzir_audio(audio_out)
                else:
                    try:
                        engine.reproduzir_audio(
                            audio_out,
                            bloquear=True,
                            ao_progredir=_ao_progredir,
                            cancelar=cancelar,
                        )
                    except TypeError:
                        engine.reproduzir_audio(audio_out)
                self._registrar_metrica_voz(
                    "voice_tts_frase",
                    time.perf_counter() - t0_frase,
                    True,
                    indice=idx,
                    total=total,
                    caracteres=len(str(frase)),
                    emocao=emocao,
                    energia=round(energia_media, 3),
                    taxa=round(taxa, 2),
                    sintese_s=round(t_sintese, 3),
                    reproducao_s=round(time.perf_counter() - t0_play, 3),
                )
                if interrompido_por_barge or (stop is not None and stop.is_set()):
                    if interrompido_por_barge:
                        self._registrar_metrica_voz("voice_barge_in", None, True, indice=idx, total=total)
                    break
        finally:
            if futuro is not None:
                try:
                    futuro.cancel()
                except Exception:
                    pass
            if executor is not None:
                try:
                    executor.shutdown(wait=False, cancel_futures=True)
                except Exception:
                    pass
            if overlay is not None:
                try:
                    overlay.encerrar_fala()
                except Exception:
                    pass
            self._registrar_metrica_voz(
                "voice_fala",
                time.perf_counter() - t0_fala,
                True,
                frases=total,
                barge_in=interrompido_por_barge,
            )

    def _abrir_voice_call(self, status: dict):
        if self._voice_call_window is not None and self._voice_call_window.winfo_exists():
            self._voice_call_window.lift()
            self._voice_call_window.focus_force()
            return
        from voice_overlay_alfred import VoiceOverlay

        self._voice_call_stop = threading.Event()
        self._voice_call_started_at = time.monotonic()
        self._marcar_voice_flag(True)
        overlay = VoiceOverlay(
            self,
            status=status,
            on_close=self._encerrar_voice_call,
        )
        self._voice_overlay = overlay
        self._voice_call_window = overlay.janela
        self._voice_call_thread = threading.Thread(
            target=self._loop_voice_call,
            daemon=True,
            name="AlfredVoiceCall",
        )
        self._voice_call_thread.start()

    def _set_voice_status(self, texto: str, cor: str = CP_YELLOW):
        overlay = getattr(self, "_voice_overlay", None)
        if overlay is None:
            return
        estado, rotulo, detalhe = self._FEEDBACK_VOZ.get(str(texto).upper(), (None, None, None))
        if estado is None:
            overlay.set_state(overlay._estado, texto, None)
            return
        overlay.set_state(estado, rotulo, detalhe)

    def _append_voice_transcript(self, origem: str, texto: str):
        overlay = getattr(self, "_voice_overlay", None)
        if overlay is not None:
            overlay.append(origem, texto)

    def _loop_voice_call(self):
        stop = self._voice_call_stop
        overlay = self._voice_overlay
        engine = None
        try:
            from voz_alfred import AlfredVoice
            engine = getattr(self, "_voice_engine_prewarm", None)
            self._set_voice_status("CARREGANDO VOZ...", CP_YELLOW)
            if engine is None:
                engine = AlfredVoice()
            tem_preload_separado = callable(getattr(engine, "precarregar_tts", None)) and callable(
                getattr(engine, "precarregar_stt", None)
            )
            if tem_preload_separado:
                # TTS é rápido (~1s) e libera a saudação; o STT carrega em paralelo
                # enquanto ALFRED fala, em vez de atrasar o canal em ~7s.
                try:
                    engine.precarregar_tts()
                except Exception:
                    engine = AlfredVoice()
                    engine.precarregar_tts()
                threading.Thread(
                    target=engine.precarregar_stt,
                    daemon=True,
                    name="AlfredVoicePreloadSTT",
                ).start()
            else:
                try:
                    engine.precarregar()
                except Exception:
                    engine = AlfredVoice()
                    engine.precarregar()
            self._voice_engine = engine
            self._voice_engine_prewarm = engine
            self._set_voice_status("CANAL ABERTO // FALE", CP_GREEN)
            self._append_voice_transcript("ALFRED", "Canal de voz estabelecido. Estou ouvindo.")
            saudacao = str(os.environ.get("ALFRED_VOICE_GREETING") or "").strip()
            if saudacao and stop is not None and not stop.is_set():
                self._append_voice_transcript("ALFRED", saudacao)
                self._set_voice_status("ALFRED FALANDO...", CP_MAGENTA)
                self._falar_resposta_voz(engine, overlay, saudacao, stop)
                if stop.is_set():
                    return
                self._set_voice_status("OUVINDO...", CP_GREEN)
            falhas_consecutivas = 0

            while stop is not None and not stop.is_set():
                try:
                    self._set_voice_status("OUVINDO...", CP_GREEN)
                    max_turn_s = float(os.environ.get(
                        "ALFRED_VOICE_MAX_TURN_S",
                        os.environ.get("ALFRED_VOICE_MAX_TURNO", "12"),
                    ))
                    end_silence_ms = int(os.environ.get(
                        "ALFRED_VOICE_END_SILENCE_MS",
                        os.environ.get("ALFRED_VOICE_SILENCIO_MS", "520"),
                    ))
                    min_speech_ms = int(os.environ.get("ALFRED_VOICE_MIN_SPEECH_MS", "160"))
                    audio_in = engine.gravar_ate_silencio(
                        max_segundos=max(3.0, min(max_turn_s, 30.0)),
                        inicio_silencio_ms=max(320, min(end_silence_ms, 2000)),
                        sample_rate=16000,
                        min_fala_ms=max(80, min(min_speech_ms, 1000)),
                        parar=stop.is_set if stop is not None else None,
                    )
                    if stop.is_set():
                        break
                    if not audio_in or len(audio_in) <= 44:
                        continue

                    self._set_voice_status("TRANSCRIBINDO...", CP_CYAN)
                    t0_stt = time.perf_counter()
                    timeout_stt = max(0.1, float(os.environ.get("ALFRED_VOICE_STT_TIMEOUT_S", "45")))
                    try:
                        stt = _executar_com_timeout(
                            "stt",
                            lambda _cancelar: engine.transcrever_audio(audio_in, suffix=".wav"),
                            timeout_stt,
                            cancelar=stop.is_set if stop is not None else None,
                        )
                    except TimeoutError:
                        self._registrar_metrica_voz(
                            "voice_stt",
                            time.perf_counter() - t0_stt,
                            False,
                            erro="timeout",
                        )
                        try:
                            engine._stt = None
                        except Exception:
                            pass
                        self._set_voice_status("NÃO ENTENDI // TENTE NOVAMENTE", CP_YELLOW)
                        continue
                    t0_turno = time.monotonic()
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
                    self._registrar_metrica_voz(
                        "voice_stt",
                        time.perf_counter() - t0_stt,
                        True,
                        caracteres=len(texto),
                        modelo=str(stt.get("modelo") or getattr(engine, "model_name", "")),
                    )
                    self._append_voice_transcript("VOCÊ", texto)

                    if stop.is_set():
                        break
                    feedback, detalhe = self._classificar_feedback_voz(texto)
                    try:
                        from nucleo.status_alfred import frase_com_animacao, sequencia_atividade
                        frases_status = sequencia_atividade(texto) or [feedback]
                    except Exception:
                        frases_status = [feedback]
                        frase_com_animacao = lambda frase, passo=0: f"{frase}{'.' * (1 + int(passo) % 3)}"
                    if overlay is not None:
                        overlay.set_state("THINKING", frase_com_animacao(frases_status[0], 0), detalhe)
                    timeout_resposta = max(0.1, min(float(os.environ.get("ALFRED_VOICE_CHAT_TIMEOUT_S", "60")), 180.0))
                    t0_resp = time.monotonic()
                    parar_ticker = threading.Event()

                    def _ticker():
                        while not parar_ticker.wait(0.38):
                            if stop is not None and stop.is_set():
                                return
                            try:
                                if overlay is not None:
                                    decorrido = max(0.0, time.monotonic() - t0_resp)
                                    indice = min(len(frases_status) - 1, int(decorrido / 2.2))
                                    passo = int(decorrido / 0.38)
                                    overlay.set_state(
                                        "THINKING",
                                        frase_com_animacao(frases_status[indice], passo),
                                        f"{detalhe} // {decorrido:.0f}s",
                                    )
                            except Exception:
                                return

                    threading.Thread(target=_ticker, daemon=True, name="AlfredVoiceTicker").start()
                    resposta_ok = True
                    try:
                        limite_interno = timeout_resposta - min(1.0, timeout_resposta * 0.1)
                        resposta = _executar_com_timeout(
                            "resposta",
                            lambda cancelar_extra: responder_alfred(
                                texto,
                                timeout_segundos=max(0.05, limite_interno),
                                origem="voice",
                                cancelar=lambda: (stop is not None and stop.is_set()) or cancelar_extra(),
                            ),
                            timeout_resposta,
                            cancelar=stop.is_set if stop is not None else None,
                        )
                    except TimeoutError:
                        resposta_ok = False
                        resposta = "Esse pedido demorou mais do que o esperado. Pode tentar de novo ou reformular?"
                    finally:
                        parar_ticker.set()

                    if stop is not None and stop.is_set():
                        break
                    resposta = str(resposta or "").strip()
                    if not resposta:
                        resposta = "Não encontrei uma resposta para esse comando."
                    self._registrar_metrica_voz(
                        "voice_llm",
                        time.monotonic() - t0_resp,
                        resposta_ok,
                        caracteres=len(resposta),
                        **({} if resposta_ok else {"erro": "timeout"}),
                    )
                    self._append_voice_transcript("ALFRED", resposta)

                    if stop.is_set():
                        break
                    self._set_voice_status("ALFRED FALANDO...", CP_MAGENTA)
                    self._falar_resposta_voz(engine, overlay, resposta, stop)
                    falhas_consecutivas = 0
                    if stop.is_set():
                        break
                    self._registrar_metrica_voz(
                        "voice_turn",
                        time.monotonic() - t0_turno,
                        True,
                        texto_chars=len(texto),
                        resposta_chars=len(resposta),
                    )
                    self._set_voice_status("OUVINDO...", CP_GREEN)
                except Exception as exc:
                    falhas_consecutivas += 1
                    self._registrar_metrica_voz("voice_turn", None, False, erro=str(exc)[:160])
                    self._append_voice_transcript("ALFRED", f"Falha no ciclo de voz ({exc}). Retomando escuta...")
                    if falhas_consecutivas >= 4:
                        raise
                    if stop is not None:
                        stop.wait(0.6)
        except Exception as exc:
            self._append_voice_transcript("ALFRED", f"Falha no canal de voz: {exc}")
            self._set_voice_status("VOICE LINK COM FALHA", CP_MAGENTA)
        finally:
            try:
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
        thread = getattr(self, "_voice_call_thread", None)
        if thread is not None and thread is not threading.current_thread() and thread.is_alive():
            try:
                thread.join(timeout=1.5)
            except Exception:
                pass
        self._marcar_voice_flag(False)
        overlay = getattr(self, "_voice_overlay", None)
        self._voice_overlay = None
        self._voice_call_window = None
        self._voice_call_stop = None
        self._voice_call_thread = None
        self._voice_engine = None
        if overlay is not None:
            try:
                overlay.destroy()
            except Exception:
                pass
        if os.environ.get("ALFRED_VOICE_ONLY") == "1":
            try:
                self.after(120, self.destroy)
            except Exception:
                pass

    def _montar_tela_memoria(self):
        frame = ctk.CTkFrame(self.container, fg_color=CP_PANEL, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER)
        frame.grid_columnconfigure((0, 1), weight=1, uniform="mem")
        frame.grid_rowconfigure(0, weight=1)

        col_a = ctk.CTkFrame(frame, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_MAROON)
        col_a.grid(row=0, column=0, padx=(10, 5), pady=10, sticky="nsew")
        col_a.grid_columnconfigure(0, weight=1)
        col_a.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(col_a, text="// ANOTAÇÕES", font=fonte_display(12), text_color=CP_YELLOW).grid(row=0, column=0, padx=12, pady=(8, 4), sticky="w")
        self.box_anotacoes = ctk.CTkTextbox(
            col_a, wrap="word", font=(FONTE_MONO, 11), fg_color=CP_BG_DARK, text_color=CP_TEXT,
            border_width=0, corner_radius=TEMA_RAIO_CARD,
        )
        self.box_anotacoes.grid(row=1, column=0, padx=10, pady=(0, 10), sticky="nsew")

        col_b = ctk.CTkFrame(frame, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_MAROON)
        col_b.grid(row=0, column=1, padx=(5, 10), pady=10, sticky="nsew")
        col_b.grid_columnconfigure(0, weight=1)
        col_b.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(col_b, text="// PENSAMENTOS", font=fonte_display(12), text_color=CP_AQUA).grid(row=0, column=0, padx=12, pady=(8, 4), sticky="w")
        self.box_pensamentos = ctk.CTkTextbox(
            col_b, wrap="word", font=(FONTE_MONO, 11), fg_color=CP_BG_DARK, text_color=CP_AQUA,
            border_width=0, corner_radius=TEMA_RAIO_CARD,
        )
        self.box_pensamentos.grid(row=1, column=0, padx=10, pady=(0, 10), sticky="nsew")
        return frame

    def atualizar_memoria_ui(self):
        if not hasattr(self, "box_anotacoes"):
            return
        usuario = getattr(self, "usuario_atual", None) or {}
        uid = str(usuario.get("id") or "")
        if uid:
            try:
                from usuarios_alfred import (
                    carregar_anotacoes_usuario,
                    carregar_pensamentos_usuario,
                )
                anotacoes = carregar_anotacoes_usuario(uid)
                pensamentos = carregar_pensamentos_usuario(uid)
            except Exception:
                anotacoes = carregar_anotacoes()
                pensamentos = carregar_pensamentos()
        else:
            anotacoes = carregar_anotacoes()
            pensamentos = carregar_pensamentos()
        self.box_anotacoes.configure(state="normal")
        self.box_anotacoes.delete("1.0", "end")
        for a in reversed(anotacoes[-30:]):
            self.box_anotacoes.insert("end", f"#{a.get('id')} [{a.get('categoria')}] {a.get('titulo')}\n{a.get('conteudo')}\n{'-'*40}\n")
        self.box_anotacoes.configure(state="disabled")

        self.box_pensamentos.configure(state="normal")
        self.box_pensamentos.delete("1.0", "end")
        for p in reversed(pensamentos[-30:]):
            self.box_pensamentos.insert("end", f"[{p.get('data')}] {p.get('titulo')}\n{p.get('detalhes')}\n{'-'*40}\n")
        self.box_pensamentos.configure(state="disabled")

    def _montar_tela_notificacoes(self):
        frame = ctk.CTkFrame(self.container, fg_color=CP_PANEL, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_BORDER)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=1)
        cab = ctk.CTkFrame(frame, fg_color=CP_CARD, corner_radius=TEMA_RAIO_CARD, border_width=1, border_color=CP_YELLOW)
        cab.grid(row=0, column=0, padx=12, pady=(12, 8), sticky="ew")
        ctk.CTkLabel(cab, text="// NOTIFICAÇÕES & TELEMETRIA NETRUNNER OS", font=fonte_display(12), text_color=CP_YELLOW).pack(
            side="left", padx=12, pady=8
        )
        ctk.CTkLabel(cab, text="[STREAM :: ATIVO]", font=(FONTE_MONO, 10, "bold"), text_color=CP_AQUA).pack(side="right", padx=12)
        self.box_notificacoes = ctk.CTkTextbox(
            frame, wrap="word", font=(FONTE_MONO, 11), fg_color=CP_BG_DARK, text_color=CP_TEXT,
            border_width=1, border_color=CP_BORDER, corner_radius=TEMA_RAIO_CARD,
        )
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
        self._atualizar_estudo_ui()
        if "memoria" in self.telas:
            self.atualizar_memoria_ui()

    def _alternar_motor(self):
        if not self.motor:
            return
        ativo = self.motor.alternar_ativo()
        self.btn_toggle_auto.configure(
            text="[ ATIVO ]" if ativo else "[ PAUSADO ]",
            fg_color=CP_GREEN if ativo else CP_MAGENTA,
            text_color=cor_texto_sobre(CP_GREEN) if ativo else CP_YELLOW,
        )

    def _forcar_estudo(self):
        if not getattr(self, "motor", None):
            return
        try:
            self.motor.disparar_agora()
        except Exception:
            pass
        self._atualizar_estudo_ui()

    @staticmethod
    def _formatar_timer_estudo(segundos: float) -> str:
        total = max(0, int(segundos))
        horas, resto = divmod(total, 3600)
        minutos, seg = divmod(resto, 60)
        if horas:
            return f"{horas:02d}:{minutos:02d}:{seg:02d}"
        return f"{minutos:02d}:{seg:02d}"

    def _cancelar_timer_estudo(self):
        aid = getattr(self, "_estudo_timer_after", None)
        if aid is not None:
            try:
                self.after_cancel(aid)
            except Exception:
                pass
            self._estudo_timer_after = None

    def _mostrar_timer_estudo(self, estado: dict):
        inicio = float(estado.get("inicio_mono") or time.monotonic())
        decorrido = max(0.0, time.monotonic() - inicio)
        texto = f"// ESTUDANDO {self._formatar_timer_estudo(decorrido)}"
        try:
            self.btn_estudar_agora.configure(
                state="disabled",
                text=texto,
                fg_color=CP_CRIMSON_DARK,
                hover_color=CP_CRIMSON_DARK,
                border_color=CP_CRIMSON,
                text_color=CP_YELLOW,
            )
        except Exception:
            return
        tema = str(estado.get("tema") or "").strip()
        if tema and hasattr(self, "lbl_estudo_tema"):
            try:
                self.lbl_estudo_tema.configure(text=f"// {tema}")
                if not self.lbl_estudo_tema.winfo_ismapped():
                    self.lbl_estudo_tema.pack(fill="x", padx=8, pady=(0, 7))
            except Exception:
                pass
        self._agendar_timer_estudo()

    def _restaurar_botao_estudo(self):
        self._cancelar_timer_estudo()
        try:
            self.btn_estudar_agora.configure(
                state="normal",
                text=">> ESTUDAR AGORA",
                fg_color=CP_PANEL,
                hover_color=CP_CARD_HOVER,
                border_color=CP_AQUA,
                text_color=CP_AQUA,
            )
        except Exception:
            pass
        try:
            if hasattr(self, "lbl_estudo_tema") and self.lbl_estudo_tema.winfo_ismapped():
                self.lbl_estudo_tema.pack_forget()
        except Exception:
            pass

    def _agendar_timer_estudo(self):
        if getattr(self, "_estudo_timer_after", None) is not None:
            return
        try:
            self._estudo_timer_after = self.after(250, self._tick_timer_estudo)
        except Exception:
            self._estudo_timer_after = None

    def _tick_timer_estudo(self):
        self._estudo_timer_after = None
        self._atualizar_estudo_ui()

    def _atualizar_estudo_ui(self):
        motor = getattr(self, "motor", None)
        if motor is None or not hasattr(motor, "obter_estado_estudo"):
            return
        try:
            estado = motor.obter_estado_estudo()
        except Exception:
            return
        if estado.get("ativo"):
            self._mostrar_timer_estudo(estado)
        else:
            self._restaurar_botao_estudo()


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