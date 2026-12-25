import time
import os
import uuid
import threading
import datetime
import json
import contextvars
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Dict, Any, List, Optional
import ollama

from seguranca_alfred import ToolPermissionError, executar_ferramenta
from runtime_alfred import AlfredRuntime

from tool_registry import ToolRegistry, RiskLevel
from registro_ferramentas_alfred import registrar_ferramentas_padrao
from roteador_capacidades import resolver_capacidade, executar_capacidade

from ferramentas_alfred import (
    MODELO_TEXTO,
    KEEP_ALIVE_PADRAO,
    OPCOES_ULTRA_RAPIDAS,
    OPCOES_RAPIDAS,
    OPCOES_CODIGO,
    LISTA_FERRAMENTAS,
    MAPA_FERRAMENTAS,
    montar_prompt_sistema,
    precisa_ferramentas,
    corrigir_codigo_com_ia,
    executar_codigo_universal,
    pesquisar_e_aprofundar,
    criar_arquivo,
    chat_ollama_seguro,
)


def _garantir_dict(valor: Any) -> Dict[str, Any]:
    if isinstance(valor, dict):
        return dict(valor)
    return {}


def _garantir_mensagens(msgs_brutas: Any, prompt_sistema: Any) -> List[Dict[str, Any]]:
    """Garante uma lista de mensagens onde cada item é um dict válido com 'role' e 'content'."""
    limpas: List[Dict[str, Any]] = []
    if isinstance(msgs_brutas, (list, tuple)):
        for m in msgs_brutas:
            if isinstance(m, dict) and "role" in m and "content" in m:
                role_s = str(m["role"]).strip() or "user"
                content_s = str(m["content"])
                if content_s.strip():
                    limpas.append({"role": role_s, "content": content_s})
            elif hasattr(m, "role") and hasattr(m, "content"):
                item: Dict[str, Any] = {
                    "role": str(getattr(m, "role") or "assistant"),
                    "content": str(getattr(m, "content") or ""),
                }
                if getattr(m, "tool_calls", None):
                    item["tool_calls"] = getattr(m, "tool_calls")
                limpas.append(item)
            elif isinstance(m, str) and m.strip():
                limpas.append({"role": "user", "content": m.strip()})

    if isinstance(prompt_sistema, dict) and "content" in prompt_sistema:
        sys_msg = {
            "role": str(prompt_sistema.get("role") or "system"),
            "content": str(prompt_sistema["content"]),
        }
    else:
        sys_msg = {"role": "system", "content": str(prompt_sistema or "")}

    if limpas and limpas[0].get("role") == "system":
        limpas[0] = sys_msg
    else:
        limpas.insert(0, sys_msg)
    return limpas


def _extrair_conteudo_resposta(resp: Any) -> str:
    if resp is None:
        return ""
    msg = resp.get("message") if isinstance(resp, dict) else getattr(resp, "message", None)
    if isinstance(msg, dict):
        return str(msg.get("content") or "")
    if msg is not None:
        return str(getattr(msg, "content", "") or "")
    return ""


def _extrair_chunk_stream(parte: Any) -> str:
    if parte is None:
        return ""
    msg_obj = parte.get("message") if isinstance(parte, dict) else getattr(parte, "message", None)
    if isinstance(msg_obj, dict):
        return str(msg_obj.get("content") or "")
    if msg_obj is not None:
        return str(getattr(msg_obj, "content", "") or "")
    return ""


class TarefaParalela:
    def __init__(self, task_id: str, categoria: str, titulo: str, origem: str = "HUD"):
        self.id = task_id
        self.categoria = categoria
        self.titulo = titulo
        self.origem = origem
        self.status = "executando"
        self.progresso = "Iniciando..."
        self.inicio = time.perf_counter()
        self.criado_em = datetime.datetime.now().strftime("%H:%M:%S")
        self.duracao = 0.0
        self.resultado = ""
        self.cancelar_evento = threading.Event()

    def to_dict(self) -> Dict[str, Any]:
        dur = self.duracao if self.status != "executando" else (time.perf_counter() - self.inicio)
        return {
            "id": self.id,
            "categoria": self.categoria,
            "titulo": self.titulo,
            "origem": self.origem,
            "status": self.status,
            "progresso": self.progresso,
            "criado_em": self.criado_em,
            "duracao": round(dur, 2),
            "resultado": self.resultado,
        }


class OrquestradorMultitarefaAlfred:
    """Motor de concorrência do ALFRED (NETRUNNER OS) otimizado para 16 GB de RAM."""

    def __init__(self, on_status_change: Optional[Callable[[], None]] = None, runtime: Optional[AlfredRuntime] = None):
        self.on_status_change = on_status_change
        self.runtime = runtime or AlfredRuntime()
        if not self.runtime.started:
            self.runtime.start()
        self._lock = threading.RLock()
        self._tarefas: Dict[str, TarefaParalela] = {}

        self._pool_chat = ThreadPoolExecutor(max_workers=2, thread_name_prefix="AlfredChat")
        self._pool_code = ThreadPoolExecutor(max_workers=1, thread_name_prefix="AlfredCode")
        self._pool_pesquisa = ThreadPoolExecutor(max_workers=2, thread_name_prefix="AlfredSearch")
        self._semaforo_llm = threading.Semaphore(1)
        self.tool_registry = ToolRegistry()
        registrar_ferramentas_padrao(self.tool_registry)

    def _notificar(self):
        if self.on_status_change:
            try:
                self.on_status_change()
            except Exception:
                pass

    def _atualizar_tarefa(
        self,
        tarefa: TarefaParalela,
        *,
        status: Optional[str] = None,
        progresso: Optional[str] = None,
        duracao: Optional[float] = None,
        resultado: Optional[str] = None,
        notificar: bool = True,
    ):
        with self._lock:
            if status is not None:
                tarefa.status = status
            if progresso is not None:
                tarefa.progresso = progresso
            if duracao is not None:
                tarefa.duracao = duracao
            if resultado is not None:
                tarefa.resultado = resultado
        if status in {"concluida", "erro", "cancelada"}:
            evento = "TaskCompleted" if status == "concluida" else ("TaskCancelled" if status == "cancelada" else "TaskFailed")
            self.runtime.publish(
                evento,
                task_id=tarefa.id,
                categoria=tarefa.categoria,
                status=status,
                resultado=tarefa.resultado,
                duracao=tarefa.duracao,
            )
        if notificar:
            self._notificar()

    def _registrar_tarefa(self, categoria: str, titulo: str, origem: str = "HUD") -> TarefaParalela:
        tid = uuid.uuid4().hex[:6].upper()
        tarefa = TarefaParalela(tid, categoria, titulo, origem)
        with self._lock:
            self._tarefas[tid] = tarefa
            self.runtime.publish(
                "TaskCreated",
                task_id=tid,
                categoria=categoria,
                titulo=titulo,
                origem=origem,
            )
            if len(self._tarefas) > 30:
                antigas = [k for k, v in self._tarefas.items() if v.status != "executando"]
                for k in antigas[: max(0, len(self._tarefas) - 30)]:
                    self._tarefas.pop(k, None)
        self._notificar()
        return tarefa

    def listar_tarefas(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [t.to_dict() for t in reversed(list(self._tarefas.values()))]

    def obter_tarefa(self, task_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            tarefa = self._tarefas.get(str(task_id))
            return tarefa.to_dict() if tarefa is not None else None

    def cancelar_tarefa(self, task_id: str) -> bool:
        with self._lock:
            tarefa = self._tarefas.get(str(task_id))
            if tarefa is None or tarefa.status != "executando":
                return False
            tarefa.cancelar_evento.set()
            tarefa.progresso = "Cancelando..."
        self._notificar()
        return True

    def cancelar_todas(self) -> int:
        canceladas = 0
        with self._lock:
            for tarefa in self._tarefas.values():
                if tarefa.status == "executando":
                    tarefa.cancelar_evento.set()
                    tarefa.progresso = "Cancelando..."
                    canceladas += 1
        if canceladas:
            self._notificar()
        return canceladas

    def contar_ativas(self) -> Dict[str, int]:
        with self._lock:
            ativas = [t for t in self._tarefas.values() if t.status == "executando"]
            return {
                "total": len(ativas),
                "chat_rapido": sum(1 for t in ativas if t.categoria == "chat_rapido"),
                "programacao": sum(1 for t in ativas if t.categoria == "programacao"),
                "pesquisa": sum(1 for t in ativas if t.categoria == "pesquisa"),
            }

    def tem_tarefa_pesada_ativa(self) -> bool:
        with self._lock:
            return any(
                t.status == "executando" and t.categoria in {"programacao", "pesquisa"}
                for t in self._tarefas.values()
            )

    @staticmethod
    def classificar_intencao(mensagem: str) -> str:
        txt = (mensagem or "").lower().strip()
        if any(
            k in txt
            for k in (
                "programe", "programar", "crie um script", "crie um codigo", "crie uma funcao",
                "refatore", "corrija o codigo", "audite", "python", "java", "c++", "javascript",
                "html", "sql", "compile", "execute o codigo", "bug", "classe", "algoritmo",
            )
        ):
            return "programacao"
        if any(
            k in txt
            for k in (
                "pesquise", "pesquisar", "busque", "buscar", "internet", "web", "noticia",
                "site", "url", "http", "link", "leia a pagina", "estude sobre", "investigue",
                "obscura", "headless", "navegador", "browser", "renderiz",
            )
        ):
            return "pesquisa"
        if precisa_ferramentas(txt):
            return "ferramentas"
        return "chat_rapido"

    def _selecionar_ferramentas(self, texto: str) -> Optional[List[str]]:
        """Envia ao modelo apenas o subconjunto de ferramentas relevante para o pedido.

        Reduz bastante o prompt (e o tempo de avaliação em CPU) sem perder capacidades.
        """
        t = (texto or "").lower()
        base = {
            "obter_horario_atual", "carregar_anotacoes", "salvar_anotacao",
            "registrar_log", "carregar_log", "obter_licoes_recentes",
        }
        arquivo = {
            "ler_arquivo", "listar_diretorio", "buscar_em_arquivos", "criar_arquivo",
            "editar_arquivo", "executar_comando_sistema", "abrir_no_vscode",
            "validar_sintaxe_arquivo", "analisar_codigo_profundo", "corrigir_codigo_com_ia",
            "executar_codigo_universal", "inspecionar_arquitetura_sistema", "criar_backup_arquivo",
            "aplicar_patch", "previsualizar_patch", "reverter_patch", "verificar_projeto",
            "indexar_projeto", "buscar_no_indice", "status_indice",
        }
        pesquisa = {
            "pesquisar_e_aprofundar", "ler_pagina_web", "pesquisar_noticias_web",
            "extrair_texto_html", "realizar_estudo_autonomo", "registrar_pensamento_pesquisa",
            "salvar_relatorio_pesquisa", "buscar_informacao", "navegar_pagina_web",
            "navegar_com_obscura", "avaliar_js_obscura", "capturar_tela_obscura", "status_obscura",
        }
        desktop = {
            "listar_aplicativos_sistema", "abrir_aplicativo_sistema",
            "abrir_url_sistema", "controlar_volume", "capturar_tela", "analisar_tela",
        }
        memoria = {
            "carregar_pensamentos", "registrar_pensamento_pesquisa", "registrar_licao_aprendida",
            "criar_anotacao_pessoal",
        }
        sistema = {
            "carregar_sugestoes_atualizacao", "propor_sugestao_atualizacao",
            "atualizar_status_sugestao", "status_elevacao_sistema", "preparar_voice_call_sessao",
        }
        memoria_unificada = {
            "memorizar_contexto", "buscar_memoria", "esquecer_memoria", "status_memoria",
            "indexar_conhecimento", "buscar_conhecimento", "listar_sessoes_pesquisa",
            "continuar_pesquisa_profunda",
        }
        agenda = {
            "adicionar_lembrete_agenda", "listar_agenda_alfred",
            "concluir_lembrete_agenda", "remover_lembrete_agenda",
        }
        monitores = {
            "adicionar_monitor_topico", "listar_monitores_topicos",
            "remover_monitor_topico", "verificar_monitores_agora",
        }
        documentos = {
            "ler_documento_alfred", "criar_documento_alfred", "criar_planilha_alfred",
        }
        email = {
            "resumir_emails_alfred", "preparar_rascunho_email_alfred", "criar_rascunho_email_alfred",
        }
        code_studio = {
            "diagnosticar_projeto_alfred", "git_status_alfred", "git_diff_alfred",
            "executar_testes_projeto", "executar_comando_terminal_alfred",
        }
        desktop_v9 = {
            "capturar_tela_anotada_alfred", "ler_area_transferencia_alfred",
            "definir_area_transferencia_alfred", "aplicar_perfil_desempenho",
            "status_perfil_desempenho", "diagnosticar_alfred",
        }
        selecionados = set(base)
        if any(k in t for k in (
            "arquivo", "ficheiro", "pasta", "diretório", "diretorio", "ler ", "leia ", "abrir ", "abra ",
            "listar", "liste", "escrever", "escreva", "criar ", "crie ", "editar", "edite", "modificar",
            "apagar", "apague", "deletar", "delete", "executar", "execute", "rodar", "rode ", "terminal",
            "comando", "script", "código", "codigo", "programa", "refator", "corrig", "bug", "teste",
            "vscode", "git ", "commit", "patch", "onde está", "onde esta", "índice", "indice",
            "símbolo", "simbolo", "definid", "verificar", "reverter",
        )):
            selecionados |= arquivo
        if any(k in t for k in ("pesquis", "busque", "buscar", "web", "internet", "notícia", "noticia", "url", "página", "pagina", "site", "estudo", "estudar", "relatório", "relatorio", "profund", "compare", "comparar", "fontes", "obscura", "headless", "navegador", "browser", "renderiz", "javascript", "spa")):
            selecionados |= pesquisa
        if any(k in t for k in ("aplicativo", "navegador", "volume", "mudo", "mutar", "captura",
                                "screenshot", "print", "tirar print", "abrir url", "abrir site",
                                "abrir http", "abrir aplicativo", "abra o", "abra a",
                                "minha tela", "na tela", "tela atual", "janela ativa", "analisar tela",
                                "analisa a tela", "olha a tela", "o que estou vendo", "área de transferência", "clipboard")):
            selecionados |= desktop | desktop_v9
        if ("abrir " in t or "abra " in t) and not any(
            k in t for k in ("arquivo", "pasta", "diretório", "diretorio", "vscode", "editor", "código", "codigo")
        ):
            selecionados |= desktop | desktop_v9
        if any(k in t for k in ("anota", "lembr", "memória", "memoria", "pensamento", "lição", "licao", "conhecimento", "indexar", "indexe", "esquecer", "esqueça")):
            selecionados |= memoria | memoria_unificada
        if any(k in t for k in ("sugest", "atualiz", "patch", "eleva", "voz", "voice", "status", "índice", "indice", "verificar", "perfil", "desempenho", "diagnóstico", "diagnostico")):
            selecionados |= sistema | desktop_v9
        if any(k in t for k in ("lembrete", "agenda", "me lembre", "agendar", "agende", "compromisso", "rotina", "recorrente")):
            selecionados |= agenda
        if any(k in t for k in ("monitor", "me avise quando", "acompanhe ", "novidades sobre")):
            selecionados |= monitores
        if any(k in t for k in ("documento", "docx", "planilha", "xlsx", "pdf", "csv", "ler arquivo", "leia o arquivo")):
            selecionados |= documentos
        if any(k in t for k in ("e-mail", "email", "gmail", "caixa de entrada", "rascunho", "inbox")):
            selecionados |= email
        if any(k in t for k in ("projeto", "repositório", "repositorio", "git", "testes", "pytest", "diff", "branch", "code studio", "lint")):
            selecionados |= code_studio
        if any(k in t for k in ("pesquisa profunda", "pesquise profundo", "continuar pesquisa", "sessões de pesquisa", "sessoes de pesquisa", "exportar pdf")):
            selecionados |= {"pesquisar_profundo", "continuar_pesquisa_profunda", "listar_sessoes_pesquisa"}
        nomes = [n for n in self.tool_registry.names() if n in selecionados]
        if len(nomes) <= len(base):
            return None
        return nomes

    def submeter_chat(
        self,
        mensagem: str,
        historico: List[Dict[str, Any]],
        on_chunk: Optional[Callable[[str], None]] = None,
        on_done: Optional[Callable[[str, float, bool], None]] = None,
        origem: str = "HUD",
        cancelar: Optional[Callable[[], bool]] = None,
        contexto_anexos: str = "",
    ) -> str:
        msg_limpa = str(mensagem or "").strip()
        try:
            from personalidade import processar_mensagem_personalidade
            processar_mensagem_personalidade(msg_limpa)
        except Exception:
            pass
        uid_conversa = None
        contexto_memoria = ""
        try:
            from personalidade import usuario_ativo
            uid_conversa = usuario_ativo()
        except Exception:
            uid_conversa = None
        if uid_conversa and msg_limpa:
            try:
                from memoria_conversa_alfred import contexto_para_prompt, registrar_mensagem_usuario
                contexto_memoria = contexto_para_prompt(msg_limpa, uid_conversa)
                registrar_mensagem_usuario(msg_limpa, uid_conversa, origem=origem)
            except Exception:
                contexto_memoria = ""
            try:
                from rotina_alfred import contexto_rotina_para_prompt
                contexto_rotina = contexto_rotina_para_prompt(uid_conversa)
                if contexto_rotina:
                    contexto_memoria = f"{contexto_memoria}\n\n{contexto_rotina}".strip()
            except Exception:
                pass
        anexos_txt = str(contexto_anexos or "").strip()
        if anexos_txt:
            contexto_memoria = f"{contexto_memoria}\n\n{anexos_txt}".strip()
        capacidade = resolver_capacidade(msg_limpa)
        usar_tools = precisa_ferramentas(msg_limpa)
        cat = "capacidades" if capacidade else ("ferramentas" if usar_tools else "chat_rapido")
        tarefa = self._registrar_tarefa(cat, msg_limpa[:55] or "Chat", origem)
        contexto_exec = contextvars.copy_context()

        def _exec():
            t0 = time.perf_counter()
            acumulado: List[str] = []
            primeiro_token_publicado = [False]

            def _cancelada() -> bool:
                if tarefa.cancelar_evento.is_set():
                    return True
                if callable(cancelar):
                    try:
                        if cancelar():
                            tarefa.cancelar_evento.set()
                            return True
                    except Exception:
                        pass
                return False

            def _emitir_chunk(chunk: str) -> None:
                if on_chunk and chunk:
                    try:
                        on_chunk(chunk)
                    except Exception:
                        pass
                if not primeiro_token_publicado[0] and chunk:
                    primeiro_token_publicado[0] = True
                    try:
                        self.runtime.publish(
                            "FirstToken",
                            task_id=tarefa.id,
                            latencia_ms=round((time.perf_counter() - t0) * 1000, 2),
                        )
                    except Exception:
                        pass

            def _finalizar_cancelada() -> None:
                dur = time.perf_counter() - t0
                parcial = "".join(acumulado)
                self._atualizar_tarefa(
                    tarefa,
                    status="cancelada",
                    progresso="Cancelado pelo usuário",
                    duracao=dur,
                    resultado=parcial,
                )
                if on_done:
                    try:
                        on_done(parcial, dur, False)
                    except Exception:
                        pass

            def _persistir_resposta_conversa(texto_final: str) -> None:
                if not uid_conversa or not str(texto_final or "").strip():
                    return
                try:
                    from memoria_conversa_alfred import registrar_resposta_alfred
                    registrar_resposta_alfred(
                        str(texto_final),
                        mensagem_usuario=msg_limpa,
                        usuario_id=uid_conversa,
                        origem=origem,
                    )
                except Exception:
                    pass

            try:
                if _cancelada():
                    _finalizar_cancelada()
                    return
                eh_analise_tela = False
                try:
                    from tela_alfred import precisa_contexto_tela
                    eh_analise_tela = bool(precisa_contexto_tela(msg_limpa, origem=origem))
                except Exception:
                    eh_analise_tela = False
                if eh_analise_tela:
                    self._atualizar_tarefa(tarefa, progresso="Analisando a tela ativa...")
                    origem_lower = str(origem or "").lower()
                    origem_tela = "voice" if any(t in origem_lower for t in ("voice", "voz")) else "gui"
                    try:
                        from tela_alfred import responder_sobre_tela
                        texto_final = str(responder_sobre_tela(msg_limpa, origem=origem_tela) or "").strip()
                    except Exception as exc:
                        texto_final = f"Não consegui analisar a tela agora: {exc}"
                    if _cancelada():
                        _finalizar_cancelada()
                        return
                    dur = time.perf_counter() - t0
                    self._atualizar_tarefa(
                        tarefa,
                        status="concluida",
                        progresso=f"Tela analisada em {dur:.2f}s",
                        duracao=dur,
                        resultado=texto_final,
                    )
                    _emitir_chunk(texto_final)
                    _persistir_resposta_conversa(texto_final)
                    if on_done:
                        on_done(texto_final, dur, True)
                    return
                if capacidade:
                    nome_capacidade = str(capacidade.get("capacidade") or "capacidade")
                    self._atualizar_tarefa(tarefa, progresso=f"Executando capacidade: {nome_capacidade}...")
                    self.runtime.publish(
                        "CapabilityRouted",
                        task_id=tarefa.id,
                        capacidade=nome_capacidade,
                        consulta=str(capacidade.get("consulta") or ""),
                        origem=origem,
                    )
                    resultado_capacidade = executar_capacidade(msg_limpa, capacidade)
                    if resultado_capacidade.get("ok"):
                        texto_final = str(resultado_capacidade.get("resposta") or "")
                    else:
                        texto_final = str(
                            resultado_capacidade.get("erro")
                            or "Não consegui concluir a capacidade solicitada."
                        )
                    if _cancelada():
                        _finalizar_cancelada()
                        return
                    dur = time.perf_counter() - t0
                    self.runtime.publish(
                        "CapabilityCompleted",
                        task_id=tarefa.id,
                        capacidade=nome_capacidade,
                        sucesso=bool(resultado_capacidade.get("ok")),
                        duracao=round(dur, 4),
                    )
                    self._atualizar_tarefa(
                        tarefa,
                        status="concluida" if resultado_capacidade.get("ok") else "erro",
                        progresso=f"Capacidade concluída em {dur:.2f}s" if resultado_capacidade.get("ok") else "Falha na capacidade",
                        duracao=dur,
                        resultado=texto_final,
                    )
                    _emitir_chunk(texto_final)
                    _persistir_resposta_conversa(texto_final)
                    if on_done:
                        on_done(texto_final, dur, bool(resultado_capacidade.get("ok")))
                    return

                prompt_sys = montar_prompt_sistema(modo_rapido=not usar_tools)
                try:
                    from personalidade import obter_prompt_personalidade

                    personalidade_txt = obter_prompt_personalidade()
                    if contexto_memoria:
                        personalidade_txt = f"{personalidade_txt}\n\n{contexto_memoria}".strip()
                    if personalidade_txt:
                        base_txt = (
                            str(prompt_sys.get("content", ""))
                            if isinstance(prompt_sys, dict)
                            else str(prompt_sys or "")
                        )
                        conteudo_sys = f"{base_txt}\n\n{personalidade_txt}".strip()
                        prompt_sys = {
                            "role": str(prompt_sys.get("role") or "system") if isinstance(prompt_sys, dict) else "system",
                            "content": conteudo_sys,
                        }
                except Exception:
                    pass
                msgs = _garantir_mensagens(historico, prompt_sys)
                msgs.append({"role": "user", "content": msg_limpa})
                opts_rapidas = _garantir_dict(OPCOES_ULTRA_RAPIDAS)
                opts_tools = _garantir_dict(OPCOES_RAPIDAS)

                if not usar_tools:
                    # Caminho rápido para conversa curta; se o modelo compacto falhar,
                    # o fallback mantém prompt curto para não reavaliar contexto pesado.
                    rapido = None
                    try:
                        from latencia_alfred import responder_rapido
                        rapido = responder_rapido(
                            msg_limpa,
                            historico,
                            contexto_memoria=contexto_memoria,
                        )
                    except Exception:
                        rapido = None
                    if rapido:
                        texto_rapido, dur_rapido = rapido
                        texto_final = str(texto_rapido or "").strip()
                        if texto_final:
                            if _cancelada():
                                _finalizar_cancelada()
                                return
                            self._atualizar_tarefa(
                                tarefa,
                                status="concluida",
                                progresso=f"Resposta rápida em {dur_rapido:.2f}s",
                                duracao=float(dur_rapido),
                                resultado=texto_final,
                            )
                            _emitir_chunk(texto_final)
                            _persistir_resposta_conversa(texto_final)
                            if on_done:
                                on_done(texto_final, float(dur_rapido), True)
                            return

                    msgs_stream = msgs
                    opts_stream = opts_rapidas
                    try:
                        from latencia_alfred import eh_pedido_rapido, montar_mensagens_fast, opcoes_stream_rapido
                        if eh_pedido_rapido(msg_limpa):
                            msgs_stream = montar_mensagens_fast(
                                msg_limpa,
                                historico,
                                incluir_contexto_pessoal=False,
                                contexto_memoria_extra=contexto_memoria,
                            )
                            opts_stream = opcoes_stream_rapido()
                    except Exception:
                        pass
                    self._atualizar_tarefa(tarefa, progresso="Gerando resposta em streaming...")
                    adquiriu_semaforo = False
                    cancelada_stream = False
                    while not adquiriu_semaforo:
                        if _cancelada():
                            cancelada_stream = True
                            break
                        adquiriu_semaforo = self._semaforo_llm.acquire(timeout=0.2)
                    if cancelada_stream:
                        _finalizar_cancelada()
                        return
                    stream_ollama = None
                    try:
                        stream_ollama = ollama.chat(
                            model=MODELO_TEXTO,
                            messages=msgs_stream,
                            options=opts_stream,
                            keep_alive=KEEP_ALIVE_PADRAO,
                            stream=True,
                        )
                        for parte in stream_ollama:
                            if _cancelada():
                                cancelada_stream = True
                                break
                            chunk_s = _extrair_chunk_stream(parte)
                            if chunk_s:
                                acumulado.append(chunk_s)
                                _emitir_chunk(chunk_s)
                            if _cancelada():
                                cancelada_stream = True
                                break
                    finally:
                        fechar_stream = getattr(stream_ollama, "close", None)
                        if callable(fechar_stream):
                            try:
                                fechar_stream()
                            except Exception:
                                pass
                        self._semaforo_llm.release()
                    if cancelada_stream:
                        _finalizar_cancelada()
                        return
                    texto_final = "".join(acumulado)
                else:
                    self._atualizar_tarefa(tarefa, progresso="Agente de ferramentas ativo...")
                    opts_tools = _garantir_dict(OPCOES_RAPIDAS)
                    texto_final = ""
                    max_tool_rounds = 4
                    try:
                        from budgets_alfred import orcamento_tarefa
                        max_tool_rounds = max(1, min(8, int(orcamento_tarefa("ferramentas").get("max_rounds", 4))))
                    except Exception:
                        pass
                    max_tool_rounds = max(1, int(os.environ.get("ALFRED_AGENT_MAX_ROUNDS", str(max_tool_rounds))))
                    try:
                        from agente_contratos import contrato_ferramenta, verificar_resultado
                    except Exception:
                        contrato_ferramenta = None
                        verificar_resultado = None

                    cancelada_tools = False
                    for rodada in range(max_tool_rounds):
                        if _cancelada():
                            cancelada_tools = True
                            break
                        self._atualizar_tarefa(tarefa, progresso=f"Raciocinando / ferramentas — rodada {rodada + 1}/{max_tool_rounds}...")
                        adquiriu_tools = False
                        while not adquiriu_tools:
                            if _cancelada():
                                cancelada_tools = True
                                break
                            adquiriu_tools = self._semaforo_llm.acquire(timeout=0.2)
                        if cancelada_tools:
                            break
                        try:
                            resp = chat_ollama_seguro(
                                modelo=MODELO_TEXTO,
                                messages=msgs,
                                tools=self.tool_registry.ollama_tools(self._selecionar_ferramentas(msg_limpa)),
                                options=opts_tools,
                                keep_alive=KEEP_ALIVE_PADRAO,
                            )
                        finally:
                            self._semaforo_llm.release()
                        if _cancelada():
                            cancelada_tools = True
                            break
                        resp_msg = resp.get("message") if isinstance(resp, dict) else getattr(resp, "message", None)
                        tool_calls = (
                            resp_msg.get("tool_calls")
                            if isinstance(resp_msg, dict)
                            else getattr(resp_msg, "tool_calls", None)
                        ) or []

                        if resp_msg is not None:
                            msgs.append(resp_msg)

                        if not tool_calls:
                            texto_final = _extrair_conteudo_resposta(resp)
                            if _cancelada():
                                cancelada_tools = True
                                break
                            _emitir_chunk(texto_final)
                            break

                        for chamada in tool_calls:
                            if _cancelada():
                                cancelada_tools = True
                                break
                            fn_obj = (
                                chamada.get("function")
                                if isinstance(chamada, dict)
                                else getattr(chamada, "function", None)
                            )
                            nome_fn = (
                                fn_obj.get("name")
                                if isinstance(fn_obj, dict)
                                else getattr(fn_obj, "name", "")
                            )
                            args_raw = (
                                fn_obj.get("arguments", {})
                                if isinstance(fn_obj, dict)
                                else getattr(fn_obj, "arguments", {})
                            )
                            if isinstance(args_raw, str):
                                try:
                                    args_raw = json.loads(args_raw)
                                except (TypeError, ValueError):
                                    args_raw = {}
                            args = args_raw if isinstance(args_raw, dict) else {}
                            nome_tool = str(nome_fn)
                            self._atualizar_tarefa(tarefa, progresso=f"Executando {nome_tool}...")
                            self.runtime.publish(
                                "ToolCalled",
                                task_id=tarefa.id,
                                tool=nome_tool,
                                origem=origem,
                                rodada=rodada + 1,
                            )

                            origem_interativa = str(origem).strip().lower() in {
                                "hud", "pwa remoto", "celular", "mobile", "criador", "user"
                            }
                            texto_aprovacao = msg_limpa.lower()
                            aprovacao_critica = origem_interativa and any(k in texto_aprovacao for k in (
                                "como administrador", "privilégios de administrador", "com privilégio de administrador",
                                "eleve", "elevação", "elevado", "uac", "sudo", "executar código", "execute o código",
                                "rode ", "rodar ", "executar ", "execute ", "terminal", "comando", "testes", "script",
                            ))
                            inicio_tool = time.perf_counter()
                            spec_tool = self.tool_registry.get(nome_tool)
                            ferramenta_critica = spec_tool.risk == RiskLevel.CRITICAL
                            contrato_tool = contrato_ferramenta(nome_tool) if contrato_ferramenta else {}
                            tentativas = 2 if (not ferramenta_critica and contrato_tool.get("reversivel", True) and spec_tool.risk == RiskLevel.SAFE) else 1
                            res_tool = ""
                            for tentativa in range(1, tentativas + 1):
                                try:
                                    res_tool = self.tool_registry.call(
                                        nome_tool,
                                        args,
                                        autonomia=3 if origem_interativa else None,
                                        aprovado=aprovacao_critica if ferramenta_critica else origem_interativa,
                                    )
                                    if verificar_resultado:
                                        _ok_tool, _motivo_tool = verificar_resultado(nome_tool, res_tool, contrato_tool or None)
                                    else:
                                        _ok_tool, _motivo_tool = True, "ok"
                                    self.runtime.publish(
                                        "ToolCompleted",
                                        task_id=tarefa.id,
                                        tool=nome_tool,
                                        duracao=round(time.perf_counter() - inicio_tool, 4),
                                        sucesso=bool(_ok_tool),
                                        tentativa=tentativa,
                                    )
                                    if _ok_tool:
                                        break
                                    if tentativa < tentativas:
                                        continue
                                    res_tool = f"{res_tool}\n[verificação: {_motivo_tool}]"
                                except ToolPermissionError as exc:
                                    res_tool = f"AÇÃO BLOQUEADA PELA POLÍTICA DE SEGURANÇA: {exc}"
                                    self.runtime.publish(
                                        "ToolBlocked",
                                        task_id=tarefa.id,
                                        tool=nome_tool,
                                        motivo=str(exc),
                                    )
                                    break
                                except Exception as exc:
                                    res_tool = f"ERRO NA FERRAMENTA {nome_tool}: {exc}"
                                    self.runtime.publish(
                                        "ToolFailed",
                                        task_id=tarefa.id,
                                        tool=nome_tool,
                                        erro=str(exc),
                                        tentativa=tentativa,
                                    )
                                    if tentativa < tentativas:
                                        continue
                                    break

                            # O formato tool_name é importante para o loop multi-turn do Ollama.
                            msgs.append({
                                "role": "tool",
                                "tool_name": nome_tool,
                                "content": str(res_tool),
                            })
                            if _cancelada():
                                cancelada_tools = True
                                break
                        if cancelada_tools:
                            break
                    else:
                        texto_final = "Não foi possível concluir o ciclo de ferramentas dentro do limite de rodadas."
                        _emitir_chunk(texto_final)
                    if cancelada_tools:
                        _finalizar_cancelada()
                        return

                _persistir_resposta_conversa(texto_final)
                dur = time.perf_counter() - t0
                self._atualizar_tarefa(
                    tarefa,
                    status="concluida",
                    progresso=f"Concluído em {dur:.2f}s",
                    duracao=dur,
                    resultado=texto_final,
                )
                if on_done:
                    on_done(texto_final, dur, True)
            except Exception as e:
                dur = time.perf_counter() - t0
                self._atualizar_tarefa(
                    tarefa,
                    status="erro",
                    progresso=f"Erro: {str(e)[:45]}",
                    duracao=dur,
                    resultado=str(e),
                )
                if on_done:
                    on_done(f"[ERRO] {e}", dur, False)

        self._pool_chat.submit(contexto_exec.run, _exec)
        return tarefa.id

    def submeter_programacao(
        self,
        especificacao: str,
        linguagem: str = "python",
        salvar_em: str = "",
        executar_teste: bool = True,
        on_done: Optional[Callable[[str, str, float], None]] = None,
        origem: str = "HUD",
    ) -> str:
        tarefa = self._registrar_tarefa("programacao", f"[{linguagem.upper()}] {especificacao[:45]}", origem)

        def _exec():
            t0 = time.perf_counter()
            try:
                self._atualizar_tarefa(tarefa, progresso=f"Arquitetando código {linguagem}...")
                prompt = (
                    f"Escreva código completo, limpo, otimizado e pronto para produção em {linguagem}.\n"
                    f"Objetivo: {especificacao}\n"
                    "Retorne APENAS o código dentro de um bloco markdown."
                )
                with self._semaforo_llm:
                    resp = chat_ollama_seguro(
                        modelo=MODELO_TEXTO,
                        messages=[
                            {
                                "role": "system",
                                "content": "Voce e um engenheiro de software especialista. Retorne apenas codigo funcional.",
                            },
                            {"role": "user", "content": prompt},
                        ],
                        options=_garantir_dict(OPCOES_CODIGO),
                        keep_alive=KEEP_ALIVE_PADRAO,
                    )
                bruto = _extrair_conteudo_resposta(resp)
                codigo = bruto or ""
                if "```" in codigo:
                    partes = codigo.split("```")
                    if len(partes) >= 3:
                        bloco = partes[1]
                        linhas = bloco.splitlines()
                        if linhas and linhas[0].strip().isalpha():
                            bloco = "\n".join(linhas[1:])
                        codigo = bloco.strip()

                relatorio = [f"=== CÓDIGO GERADO ({linguagem.upper()}) ===", codigo]

                if executar_teste and linguagem.lower() in {"python", "py", "javascript", "js", "sql"}:
                    from ferramentas_alfred import validar_sintaxe_arquivo
                    self._atualizar_tarefa(tarefa, progresso="Validando e executando sandbox...")
                    for tentativa in range(3):
                        ok_sint, msg_sint = validar_sintaxe_arquivo(codigo, f"codigo.{linguagem}")
                        if ok_sint:
                            break
                        if tentativa == 2:
                            relatorio.append(f"\n=== VALIDAÇÃO ===\nFalhou: {msg_sint}")
                            break
                        self._atualizar_tarefa(tarefa, progresso=f"Auto-corrigindo sintaxe (tentativa {tentativa + 1}/2)...")
                        codigo = str(corrigir_codigo_com_ia(codigo, msg_sint, linguagem) or codigo)
                        relatorio[1] = codigo
                    saida_exec = str(executar_codigo_universal(codigo, linguagem=linguagem) or "")
                    if "ERRO" in saida_exec and "SyntaxError" in saida_exec:
                        self._atualizar_tarefa(tarefa, progresso="Auto-corrigindo sintaxe...")
                        codigo = str(corrigir_codigo_com_ia(codigo, saida_exec, linguagem) or codigo)
                        saida_exec = str(executar_codigo_universal(codigo, linguagem=linguagem) or "")
                        relatorio[1] = codigo
                    relatorio.append(f"\n=== TESTE DE EXECUÇÃO ===\n{saida_exec}")

                if salvar_em:
                    self._atualizar_tarefa(tarefa, progresso=f"Salvando {salvar_em}...")
                    msg_save = str(criar_arquivo(salvar_em, codigo, validar=True) or "")
                    relatorio.append(f"\n=== ARQUIVO ===\n{msg_save}")

                resultado_final = "\n".join(relatorio)
                dur = time.perf_counter() - t0
                self._atualizar_tarefa(
                    tarefa,
                    status="concluida",
                    progresso=f"Código pronto em {dur:.2f}s",
                    duracao=dur,
                    resultado=resultado_final,
                )
                if on_done:
                    on_done(codigo, resultado_final, dur)
            except Exception as e:
                dur = time.perf_counter() - t0
                self._atualizar_tarefa(
                    tarefa,
                    status="erro",
                    progresso=f"Falha: {str(e)[:40]}",
                    duracao=dur,
                    resultado=str(e),
                )
                if on_done:
                    on_done("", f"Erro na programação paralela: {e}", dur)

        self._pool_code.submit(_exec)
        return tarefa.id

    def submeter_pesquisa(
        self,
        tema: str,
        sintetizar_com_ia: bool = True,
        on_done: Optional[Callable[[str, float], None]] = None,
        origem: str = "HUD",
    ) -> str:
        tarefa = self._registrar_tarefa("pesquisa", f"Web: {tema[:48]}", origem)

        def _exec():
            t0 = time.perf_counter()
            try:
                self._atualizar_tarefa(tarefa, progresso="Buscando fontes na web...")
                dados_web = str(pesquisar_e_aprofundar(tema) or "")

                if sintetizar_com_ia and not dados_web.startswith("Erro"):
                    self._atualizar_tarefa(tarefa, progresso="Sintetizando achados com IA...")
                    with self._semaforo_llm:
                        resp = chat_ollama_seguro(
                            modelo=MODELO_TEXTO,
                            messages=[
                                {
                                    "role": "system",
                                    "content": "Sintetize os dados pesquisados em topicos tecnicos claros e diretos em portugues.",
                                },
                                {
                                    "role": "user",
                                    "content": f"Tema: {tema}\n\nFontes:\n{dados_web[:3000]}",
                                },
                            ],
                            options=_garantir_dict(OPCOES_ULTRA_RAPIDAS),
                            keep_alive=KEEP_ALIVE_PADRAO,
                        )
                    sintese = _extrair_conteudo_resposta(resp).strip()
                    resultado_final = (
                        f"=== SÍNTESE NEURAL: {tema} ===\n{sintese}\n\n"
                        f"=== FONTES COLETADAS ===\n{dados_web[:1800]}"
                    )
                else:
                    resultado_final = dados_web

                try:
                    from pesquisa_web_alfred import salvar_relatorio_pesquisa
                    caminho_rel = salvar_relatorio_pesquisa(tema, resultado_final, dados_web[:2500])
                    resultado_final = f"{resultado_final}\n\nRelatório salvo em: {caminho_rel}"
                except Exception:
                    pass

                dur = time.perf_counter() - t0
                self._atualizar_tarefa(
                    tarefa,
                    status="concluida",
                    progresso=f"Pesquisa concluída em {dur:.2f}s",
                    duracao=dur,
                    resultado=resultado_final,
                )
                if on_done:
                    on_done(resultado_final, dur)
            except Exception as e:
                dur = time.perf_counter() - t0
                self._atualizar_tarefa(
                    tarefa,
                    status="erro",
                    progresso=f"Erro web: {str(e)[:40]}",
                    duracao=dur,
                    resultado=str(e),
                )
                if on_done:
                    on_done(f"Erro na pesquisa paralela: {e}", dur)

        self._pool_pesquisa.submit(_exec)
        return tarefa.id
