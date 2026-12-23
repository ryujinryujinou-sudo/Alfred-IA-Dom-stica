import os
import json
import time
import threading
import datetime
import re
from contextlib import contextmanager
from typing import Optional, Dict, Any, List

from banco_alfred import (
    inicializar_banco,
    db_registrar_metrica_tempo,
    db_listar_metricas_tempo,
    db_estatisticas_tempo,
    db_inserir_prazo,
    db_listar_prazos,
    db_atualizar_progresso_prazo,
    db_concluir_prazo,
    db_obter_prazo,
    db_iniciar_prazo,
    db_registrar_erro_prazo,
    db_expirar_prazo,
    db_cancelar_prazo,
)

import caminhos_alfred as _cam

PASTA_BASE = str(_cam.PASTA_BASE)
ARQUIVO_METRICAS_TEMPO = str(_cam.ARQUIVO_METRICAS_TEMPO)
ARQUIVO_PRAZOS = str(_cam.ARQUIVO_PRAZOS)


def _agora_dt() -> datetime.datetime:
    tz_local = datetime.datetime.now().astimezone().tzinfo
    return datetime.datetime.now(tz_local)


def obter_data_hora_local() -> Dict[str, Any]:
    agora = _agora_dt()
    dias_semana = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]
    return {
        "data": agora.strftime("%d/%m/%Y"),
        "hora": agora.strftime("%H:%M:%S"),
        "dia_semana": dias_semana[agora.weekday()],
        "completo": f"{agora.strftime('%d/%m/%Y %H:%M:%S')} ({dias_semana[agora.weekday()]})",
    }


def texto_data_hora_atual() -> str:
    return obter_data_hora_local()["completo"]


def obter_tempo_legivel() -> str:
    """Retorna o horário local atual em formato legível e ordenável."""
    return _agora_dt().strftime("%Y-%m-%d %H:%M:%S")


class CronometroAlfred:
    def __init__(self, tipo: str = "acao", nome: str = "operacao", detalhes: str = ""):
        self.tipo = tipo
        self.nome = nome
        self.detalhes = detalhes
        self._inicio = 0.0

    def iniciar(self) -> "CronometroAlfred":
        self._inicio = time.perf_counter()
        return self

    def parar(self, sucesso: bool = True, detalhes: Optional[str] = None) -> float:
        duracao = round(time.perf_counter() - self._inicio, 4) if self._inicio else 0.0
        det = detalhes if detalhes is not None else self.detalhes
        try:
            db_registrar_metrica_tempo(
                data_hora=texto_data_hora_atual(),
                timestamp=time.time(),
                tipo=self.tipo,
                nome=self.nome,
                duracao_segundos=duracao,
                sucesso=sucesso,
                detalhes=det,
            )
        except Exception:
            pass
        return duracao


@contextmanager
def medir_tempo(tipo: str = "acao", nome: str = "operacao", detalhes: str = ""):
    cron = CronometroAlfred(tipo=tipo, nome=nome, detalhes=detalhes).iniciar()
    try:
        yield cron
        cron.parar(sucesso=True)
    except Exception as e:
        cron.parar(sucesso=False, detalhes=str(e))
        raise


def resumir_metricas_tempo() -> str:
    stats = db_estatisticas_tempo()
    mr = f"{stats['media_respostas']:.2f}s" if stats["media_respostas"] is not None else "--"
    mf = f"{stats['media_ferramentas']:.2f}s" if stats["media_ferramentas"] is not None else "--"
    return f"Total medições: {stats['total']} | Média respostas: {mr} | Média ferramentas: {mf}"


def interpretar_prazo_prompt(texto: str) -> Dict[str, Any] | None:
    """Interpreta prazos naturais usados em pedidos de estudo/execução.

    Exemplos aceitos: "em 30 minutos", "em 2 horas", "até 18:30",
    "até amanhã 14h". O retorno contém a mensagem original e o deadline.
    """
    raw = (texto or "").strip()
    if not raw:
        return None
    low = raw.lower()
    palavras = ("estude", "estudar", "pesquise", "pesquisar", "investigue", "investigar", "aprenda", "aprimore", "desenvolva", "prepare", "faça", "faca", "trabalhe")
    if not any(p in low for p in palavras):
        return None

    agora = _agora_dt()
    alvo = None
    m = re.search(r"\b(?:em|dentro de)\s+(\d+)\s*(min(?:uto)?s?|h(?:ora)?s?|dia?s?)\b", low)
    if m:
        valor = int(m.group(1))
        unidade = m.group(2)
        if unidade.startswith("min"):
            delta = datetime.timedelta(minutes=valor)
        elif unidade.startswith("h"):
            delta = datetime.timedelta(hours=valor)
        else:
            delta = datetime.timedelta(days=valor)
        alvo = agora + delta

    m = re.search(r"\bat[eé]\s+(?:hoje\s+)?(?:[aà]s?\s*)?(\d{1,2})(?::(\d{2}))?\s*h?\b", low)
    if m and alvo is None:
        hora = int(m.group(1)); minuto = int(m.group(2) or 0)
        if 0 <= hora <= 23 and 0 <= minuto <= 59:
            alvo = agora.replace(hour=hora, minute=minuto, second=0, microsecond=0)
            if alvo <= agora:
                alvo += datetime.timedelta(days=1)

    m = re.search(r"\bat[eé]\s+amanh[ãa]\s+(?:[aà]s?\s*)?(\d{1,2})(?::(\d{2}))?\s*h?\b", low)
    if m:
        hora = int(m.group(1)); minuto = int(m.group(2) or 0)
        if 0 <= hora <= 23 and 0 <= minuto <= 59:
            base = agora + datetime.timedelta(days=1)
            alvo = base.replace(hour=hora, minute=minuto, second=0, microsecond=0)

    if alvo is None:
        return None

    return {
        "prompt": raw,
        "prazo_alvo": alvo,
        "minutos": max(1, int((alvo - agora).total_seconds() / 60)),
        "titulo": raw[:120],
        "observacao": "Missão criada automaticamente a partir do prompt; o prazo é limite para concluir a execução.",
    }


def registrar_pedido_com_prazo(
    titulo: str,
    minutos_prazo: int = 60,
    prioridade: str = "Normal",
    observacao: str = "",
    prompt: str = "",
    prazo_alvo: datetime.datetime | None = None,
    tipo: str = "missao",
) -> int:
    """Registra uma missão com deadline real para execução em segundo plano."""
    inicializar_banco()
    agora = _agora_dt()
    alvo = prazo_alvo or (agora + datetime.timedelta(minutes=max(1, int(minutos_prazo))))
    return db_inserir_prazo(
        titulo=titulo.strip(),
        prazo_alvo_iso=alvo.isoformat(),
        prazo_formatado=alvo.strftime("%d/%m/%Y %H:%M"),
        prioridade=prioridade,
        observacao=observacao.strip(),
        tipo=tipo,
        prompt=prompt.strip(),
    )


def criar_missao_a_partir_do_prompt(prompt: str, prioridade: str = "Normal") -> int | None:
    interpretado = interpretar_prazo_prompt(prompt)
    if not interpretado:
        return None
    return registrar_pedido_com_prazo(
        titulo=interpretado["titulo"],
        prioridade=prioridade,
        observacao=interpretado["observacao"],
        prompt=interpretado["prompt"],
        prazo_alvo=interpretado["prazo_alvo"],
    )


def verificar_prazos() -> str:
    prazos = db_listar_prazos()
    if not prazos:
        return "Nenhuma missão registrada no momento."
    linhas = []
    agora = _agora_dt()
    for p in prazos[:30]:
        st = p.get("status", "pendente").upper()
        pct = p.get("progresso_pct", 0)
        try:
            alvo = datetime.datetime.fromisoformat(str(p.get("prazo_alvo")))
            restante = max(0, int((alvo - agora).total_seconds()))
            h, rem = divmod(restante, 3600); m, sec = divmod(rem, 60)
            contagem = f"{h}h {m:02d}m {sec:02d}s"
        except Exception:
            contagem = "--"
        linhas.append(f"#{p['id']} [{st} - {pct}%] {p['titulo']} | Limite: {p['prazo_formatado']} | Restante: {contagem}")
    return "\n".join(linhas)


class GerenciadorPrazosBackground:
    """Executor de missões com deadline real e trabalho incremental de estudo."""

    def __init__(self, is_busy_fn=None, on_update=None):
        self.is_busy_fn = is_busy_fn
        self.on_update = on_update
        self._ativo = True
        self._thread = None
        self._lock = threading.Lock()

    def iniciar(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, daemon=True, name="GerenciadorMissoesBG")
        self._thread.start()

    def parar(self):
        self._ativo = False

    def _loop(self):
        time.sleep(5)
        while self._ativo:
            try:
                voz_ativa = GerenciadorPrazosBackground._voice_link_ativo()
                if not voz_ativa and not (callable(self.is_busy_fn) and self.is_busy_fn()):
                    self._processar_proxima_missao()
            except Exception as exc:
                try:
                    from ferramentas_alfred import registrar_log
                    registrar_log(f"Falha no gerenciador de missões: {exc}", "ERROR")
                except Exception:
                    pass
            time.sleep(8)

    @staticmethod
    def _voice_link_ativo() -> bool:
        try:
            from recursos_alfred import voice_link_ativo
            return bool(voice_link_ativo())
        except Exception:
            return False

    @staticmethod
    def _prazo_expirou(tarefa: Dict[str, Any]) -> bool:
        try:
            return _agora_dt() >= datetime.datetime.fromisoformat(str(tarefa["prazo_alvo"]))
        except Exception:
            return False

    def _processar_proxima_missao(self):
        pendentes = [p for p in db_listar_prazos() if p.get("status") in ("pendente", "em_andamento")]
        if not pendentes:
            return

        def _prioridade(p):
            mapa = {"alta": 0, "normal": 1, "baixa": 2}
            prioridade = mapa.get(str(p.get("prioridade", "Normal")).lower(), 1)
            try:
                deadline = datetime.datetime.fromisoformat(str(p.get("prazo_alvo")))
                timestamp = deadline.timestamp()
            except Exception:
                timestamp = float("inf")
            tentativas = int(p.get("tentativas") or 0)
            # Deadline first, then priority, then fewer tentativas.
            return (timestamp, prioridade, tentativas)

        pendentes.sort(key=_prioridade)
        tarefa = pendentes[0]
        pid = int(tarefa["id"])
        if self._prazo_expirou(tarefa):
            db_expirar_prazo(pid)
            if callable(self.on_update): self.on_update()
            return
        if not db_iniciar_prazo(pid):
            return

        try:
            from ferramentas_alfred import realizar_estudo_autonomo, criar_anotacao_pessoal, registrar_pensamento_pesquisa
            prompt = tarefa.get("prompt") or tarefa.get("titulo")
            parcial = tarefa.get("resultado_parcial") or ""
            pct = int(tarefa.get("progresso_pct") or 0)
            restante = max(1, int((datetime.datetime.fromisoformat(str(tarefa["prazo_alvo"])) - _agora_dt()).total_seconds()))
            limite_etapa = min(120, max(20, restante // 2 if restante > 40 else restante))
            instrucao = (
                f"MISSÃO: {tarefa['titulo']}\nPROMPT ORIGINAL: {prompt}\n"
                f"PRAZO ABSOLUTO: {tarefa['prazo_formatado']}\n"
                f"TEMPO RESTANTE APROXIMADO: {restante}s\n"
                f"RESULTADO ANTERIOR: {parcial[-1200:]}\n\n"
                "Execute a próxima etapa de pesquisa/estudo. Busque fontes atuais, extraia fatos úteis,"
                " compare informações e registre uma síntese técnica. Não invente dados. "
                "Respeite o deadline: priorize progresso útil e deixe explícito o que ainda falta."
            )
            registrar_pensamento_pesquisa(f"Missão #{pid}: {tarefa['titulo'][:70]}", instrucao[:1800])
            resultado = realizar_estudo_autonomo(instrucao)
            if not resultado or str(resultado).startswith("Erro"):
                raise RuntimeError(str(resultado) or "Estudo sem resultado.")

            if self._prazo_expirou(tarefa):
                db_expirar_prazo(pid)
                return

            novo_texto = (parcial + "\n\n--- NOVA ETAPA ---\n" + str(resultado)).strip()
            novo_pct = min(90, max(pct + 25, 25))
            # Se a pesquisa já produziu uma síntese robusta, concluímos a missão.
            if len(novo_texto) >= 1800 or novo_pct >= 90:
                criar_anotacao_pessoal(
                    titulo=f"Missão concluída: {tarefa['titulo'][:80]}",
                    conteudo=novo_texto[:6000],
                    categoria="Missão / Autoestudo",
                )
                db_concluir_prazo(pid, resultado_final=novo_texto, no_prazo=not self._prazo_expirou(tarefa))
            else:
                db_atualizar_progresso_prazo(pid, novo_pct, novo_texto, status="em_andamento")
        except Exception as exc:
            db_registrar_erro_prazo(pid, str(exc))
        finally:
            if callable(self.on_update): self.on_update()

