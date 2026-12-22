"""Lembretes, agenda e rotinas persistentes do ALFRED."""
from __future__ import annotations

import json
import os
import re
import threading
import time
import unicodedata
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from armazenamento_alfred import trava_armazenamento

BASE = Path(__file__).resolve().parent.parent
AGENDA_ARQUIVO = Path(os.environ.get("ALFRED_AGENDA_FILE", str(BASE / "dados" / "agenda_alfred.json")))
_lock = threading.RLock()

_DIAS_SEMANA = {
    "segunda": 0, "segunda-feira": 0, "terca": 1, "terça": 1, "terca-feira": 1, "terça-feira": 1,
    "quarta": 2, "quarta-feira": 2, "quinta": 3, "quinta-feira": 3, "sexta": 4, "sexta-feira": 4,
    "sabado": 5, "sábado": 5, "sabado-feira": 5, "domingo": 6,
}


def _norm(texto: str) -> str:
    base = unicodedata.normalize("NFKD", str(texto or ""))
    base = "".join(ch for ch in base if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", base.lower()).strip()


def _ler() -> dict[str, Any]:
    try:
        dados = json.loads(AGENDA_ARQUIVO.read_text(encoding="utf-8"))
        if isinstance(dados, dict):
            dados.setdefault("lembretes", [])
            dados.setdefault("rotinas", [])
            return dados
    except Exception:
        pass
    return {"lembretes": [], "rotinas": []}


def _gravar(dados: dict[str, Any]) -> None:
    try:
        AGENDA_ARQUIVO.parent.mkdir(parents=True, exist_ok=True)
        temporario = AGENDA_ARQUIVO.with_suffix(".tmp")
        temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        temporario.replace(AGENDA_ARQUIVO)
    except Exception:
        pass


def _agora() -> datetime:
    return datetime.now()


def _proxima_recorrencia(quando_ts: float, recorrencia: str | None) -> float | None:
    if not recorrencia:
        return None
    base = datetime.fromtimestamp(quando_ts)
    rec = _norm(recorrencia)
    m = re.match(r"^(?:a cada|de)\s+(\d+)\s*(minuto|minutos|hora|horas|dia|dias|semana|semanas)$", rec)
    if m:
        n = int(m.group(1))
        unidade = m.group(2)
        delta = timedelta(minutes=n) if "minuto" in unidade else timedelta(hours=n) if "hora" in unidade else timedelta(days=n * (7 if "semana" in unidade else 1))
        return (base + delta).timestamp()
    if rec.startswith("diari") or rec in {"todo dia", "todos os dias", "diariamente"}:
        return (base + timedelta(days=1)).timestamp()
    if rec.startswith("semanal") or rec in {"toda semana", "semanalmente"}:
        return (base + timedelta(days=7)).timestamp()
    if rec.startswith("mensal") or rec in {"todo mes", "todos os meses", "mensalmente"}:
        return (base + timedelta(days=30)).timestamp()
    if rec.startswith("horaria") or rec in {"toda hora", "a cada hora"}:
        return (base + timedelta(hours=1)).timestamp()
    m_dia = re.match(r"^(?:toda|todo|todas as|todos os)\s+(.+)$", rec)
    if m_dia:
        alvo_txt = m_dia.group(1).replace("-feira", "").strip()
        alvo = _DIAS_SEMANA.get(alvo_txt)
        if alvo is not None:
            dias = (alvo - base.weekday()) % 7 or 7
            return (base + timedelta(days=dias)).timestamp()
    return None


def _extrair_horario(texto_norm: str) -> tuple[datetime | None, str]:
    """Extrai 'em N minutos', 'às HH:MM', 'amanhã às HHh', 'meio-dia' etc."""
    agora = _agora()
    m = re.search(r"\bem\s+(\d+)\s*(segundo|segundos|minuto|minutos|hora|horas|dia|dias)\b", texto_norm)
    if m:
        n = int(m.group(1))
        unidade = m.group(2)
        delta = timedelta(seconds=n) if "segundo" in unidade else timedelta(minutes=n) if "minuto" in unidade else timedelta(hours=n) if "hora" in unidade else timedelta(days=n)
        return agora + delta, m.group(0)
    base = agora
    trecho = texto_norm
    if re.search(r"\bamanha\b", texto_norm):
        base = agora + timedelta(days=1)
        trecho = re.sub(r"\bamanha\b", " ", trecho)
    elif re.search(r"\bhoje\b", texto_norm):
        trecho = re.sub(r"\bhoje\b", " ", trecho)
    m_data = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", texto_norm)
    if m_data:
        dia, mes = int(m_data.group(1)), int(m_data.group(2))
        ano = int(m_data.group(3)) if m_data.group(3) else agora.year
        if ano < 100:
            ano += 2000
        try:
            base = base.replace(year=ano, month=mes, day=dia)
        except ValueError:
            pass
        trecho = trecho.replace(m_data.group(0), " ")
    hora = minuto = None
    m_hora = re.search(r"\b(?:as|a\s+partir\s+das|para\s+as|pelas)\s+(\d{1,2})(?:\s*[:h]\s*(\d{2}))?\s*(?:h|horas?)?\b", trecho)
    if m_hora:
        hora, minuto = int(m_hora.group(1)), int(m_hora.group(2) or 0)
    elif re.search(r"\bmeio-dia\b|\bmeio dia\b", trecho):
        hora, minuto = 12, 0
    elif re.search(r"\bmeia-noite\b|\bmeia noite\b", trecho):
        hora, minuto = 0, 0
    if hora is not None and 0 <= hora <= 23 and 0 <= (minuto or 0) <= 59:
        alvo = base.replace(hour=hora, minute=minuto or 0, second=0, microsecond=0)
        if alvo <= agora and not re.search(r"\bamanha\b", texto_norm):
            alvo += timedelta(days=1)
        return alvo, (m_hora.group(0) if m_hora else "horario")
    return None, ""


def _extrair_recorrencia(texto_norm: str) -> tuple[str | None, str]:
    m = re.search(r"\ba cada\s+\d+\s*(?:minutos?|horas?|dias?|semanas?)\b", texto_norm)
    if m:
        return m.group(0), m.group(0)
    m = re.search(r"\b(?:todos os dias|todo dia|diariamente|toda semana|semanalmente|todo mes|mensalmente|toda hora)\b", texto_norm)
    if m:
        return m.group(0), m.group(0)
    m = re.search(r"\b(?:toda|todo|todas as|todos os)\s+(?:segunda|terca|quarta|quinta|sexta|sabado|domingo)(?:-feira)?\b", texto_norm)
    if m:
        return m.group(0), m.group(0)
    return None, ""


def interpretar_lembrete(texto: str) -> dict[str, Any] | None:
    """Interpreta pedidos de lembrete/agendamento em português."""
    original = " ".join(str(texto or "").split()).strip()
    if not original:
        return None
    norm = _norm(original)
    if not re.search(r"\b(me lembre|lembre-me|lembrar-me|lembrete|agende|agendar|crie um lembrete|adicionar lembrete|programe um lembrete)\b", norm):
        return None
    quando, trecho_horario = _extrair_horario(norm)
    recorrencia, trecho_rec = _extrair_recorrencia(norm)
    if quando is None and recorrencia is None:
        quando = _agora() + timedelta(minutes=10)
        trecho_horario = "em 10 minutos"
    if quando is None and recorrencia is not None:
        amanha = _agora() + timedelta(days=1)
        quando = amanha.replace(hour=9, minute=0, second=0, microsecond=0)
        trecho_horario = "09:00"
    conteudo = re.sub(
        r"^(?:(?:ol[aá]|oi|ei)\s*[,!.:;-]?\s*)?(?:alfred\s*[,!.:;-]?\s*)?(?:por favor[,\s]+)?(?:me\s+lembre(?:-me)?|lembre-me|lembrar-me|crie\s+um\s+lembrete|adicione\s+(?:um\s+)?lembrete|adicionar\s+(?:um\s+)?lembrete|programe\s+um\s+lembrete|agende|agendar|lembrete)\s*(?:de\s+|para\s+|que\s+)?",
        "", original, flags=re.I,
    ).strip()
    # Remove expressões de tempo do conteúdo.
    for trecho in (trecho_rec, trecho_horario):
        if trecho:
            conteudo = re.sub(re.escape(trecho), " ", conteudo, flags=re.I)
    conteudo = re.sub(r"\b(?:as|às|a partir das|para as|pelas)\s+\d{1,2}(?:\s*[:h]\s*\d{2})?\s*(?:h|horas?)?\b", " ", conteudo, flags=re.I)
    conteudo = re.sub(r"\b(?:amanha|amanhã|hoje|por favor)\b", " ", conteudo, flags=re.I)
    conteudo = re.sub(r"\s+", " ", conteudo).strip(" .,:;!?-–")
    if not conteudo:
        conteudo = "Lembrete agendado"
    return {
        "texto": conteudo[:300],
        "quando_ts": float(quando.timestamp()) if quando else None,
        "quando_iso": quando.isoformat(timespec="minutes") if quando else None,
        "recorrencia": recorrencia,
        "trecho_horario": trecho_horario,
        "texto_original": original,
    }


def adicionar_lembrete(texto: str, quando_ts: float | None = None, recorrencia: str | None = None) -> dict[str, Any]:
    agora = time.time()
    item = {
        "id": uuid.uuid4().hex[:10],
        "texto": str(texto or "").strip() or "Lembrete",
        "criado_em": agora,
        "quando_ts": float(quando_ts if quando_ts is not None else agora + 600),
        "recorrencia": recorrencia,
        "ativo": True,
        "concluido": False,
        "notificado_em": None,
    }
    with _lock, trava_armazenamento(AGENDA_ARQUIVO):
        dados = _ler()
        dados["lembretes"].append(item)
        _gravar(dados)
    return item


def adicionar_rotina(nome: str, descricao: str, horario: str = "09:00", dias: list[int] | None = None, acao: str = "notificar") -> dict[str, Any]:
    m = re.match(r"^(\d{1,2}):?(\d{2})?$", str(horario or "").strip())
    hora = min(23, max(0, int(m.group(1)))) if m else 9
    minuto = min(59, max(0, int(m.group(2) or 0))) if m else 0
    item = {
        "id": uuid.uuid4().hex[:10],
        "nome": str(nome or "Rotina").strip(),
        "descricao": str(descricao or "").strip(),
        "horario": f"{hora:02d}:{minuto:02d}",
        "dias": list(dias) if dias is not None else list(range(7)),
        "acao": acao or "notificar",
        "ativo": True,
        "ultima_execucao": "",
        "criado_em": time.time(),
    }
    with _lock, trava_armazenamento(AGENDA_ARQUIVO):
        dados = _ler()
        dados["rotinas"].append(item)
        _gravar(dados)
    return item


def listar_agenda(incluir_concluidos: bool = False) -> dict[str, Any]:
    with _lock, trava_armazenamento(AGENDA_ARQUIVO):
        dados = _ler()
    lembretes = [l for l in dados.get("lembretes", []) if incluir_concluidos or (l.get("ativo") and not l.get("concluido"))]
    lembretes.sort(key=lambda x: float(x.get("quando_ts") or 0))
    rotinas = [r for r in dados.get("rotinas", []) if r.get("ativo")]
    return {"lembretes": lembretes, "rotinas": rotinas, "total_lembretes": len(lembretes), "total_rotinas": len(rotinas)}


def concluir_lembrete(identificador: str) -> dict[str, Any] | None:
    alvo = str(identificador or "").strip().lower()
    alvo_norm = _norm(alvo)
    with _lock, trava_armazenamento(AGENDA_ARQUIVO):
        dados = _ler()
        for l in dados.get("lembretes", []):
            if alvo and (l["id"].lower() == alvo or (alvo_norm and alvo_norm in _norm(l.get("texto", "")))):
                l["concluido"] = True
                l["ativo"] = False
                l["concluido_em"] = time.time()
                _gravar(dados)
                return l
    return None


def remover_lembrete(identificador: str) -> bool:
    alvo = str(identificador or "").strip().lower()
    alvo_norm = _norm(alvo)
    with _lock, trava_armazenamento(AGENDA_ARQUIVO):
        dados = _ler()
        antes = len(dados.get("lembretes", []))
        dados["lembretes"] = [
            l for l in dados.get("lembretes", [])
            if not (alvo and (l["id"].lower() == alvo or (alvo_norm and alvo_norm in _norm(l.get("texto", "")))))
        ]
        if len(dados["lembretes"]) != antes:
            _gravar(dados)
            return True
    return False


def _notificar_padrao(titulo: str, mensagem: str) -> None:
    try:
        from notificacao_alfred import notificar
        notificar("agenda", titulo, mensagem, canal="pc")
    except Exception:
        pass


def verificar_vencidos(agora: float | None = None, notificar_fn: Callable[[str, str], Any] | None = None) -> list[dict[str, Any]]:
    """Dispara lembretes vencidos e reprograma os recorrentes."""
    ts_agora = time.time() if agora is None else float(agora)
    disparados: list[dict[str, Any]] = []
    with _lock, trava_armazenamento(AGENDA_ARQUIVO):
        dados = _ler()
        mudou = False
        for l in dados.get("lembretes", []):
            if not l.get("ativo") or l.get("concluido") or l.get("notificado_em"):
                continue
            if float(l.get("quando_ts") or 0) <= ts_agora:
                (notificar_fn or _notificar_padrao)("ALFRED // Lembrete", str(l.get("texto") or "Lembrete"))
                l["notificado_em"] = ts_agora
                proxima = _proxima_recorrencia(float(l.get("quando_ts") or ts_agora), l.get("recorrencia"))
                if proxima is not None:
                    l["quando_ts"] = proxima
                    l["notificado_em"] = None
                else:
                    l["concluido"] = True
                    l["ativo"] = False
                disparados.append(dict(l))
                mudou = True
        if mudou:
            _gravar(dados)
    return disparados


def verificar_rotinas(agora: datetime | None = None, executar_fn: Callable[[dict[str, Any]], Any] | None = None, notificar_fn: Callable[[str, str], Any] | None = None) -> list[dict[str, Any]]:
    dt = agora or _agora()
    hhmm = dt.strftime("%H:%M")
    chave_dia = dt.strftime("%Y-%m-%d")
    executadas: list[dict[str, Any]] = []
    with _lock, trava_armazenamento(AGENDA_ARQUIVO):
        dados = _ler()
        mudou = False
        for r in dados.get("rotinas", []):
            if not r.get("ativo") or hhmm not in str(r.get("horario", "")):
                continue
            if dt.weekday() not in (r.get("dias") or list(range(7))):
                continue
            if str(r.get("ultima_execucao") or "").startswith(chave_dia):
                continue
            r["ultima_execucao"] = f"{chave_dia} {hhmm}"
            mudou = True
            try:
                if executar_fn is not None:
                    executar_fn(dict(r))
                else:
                    (notificar_fn or _notificar_padrao)(f"ALFRED // Rotina: {r.get('nome')}", str(r.get("descricao") or r.get("nome")))
            except Exception:
                pass
            executadas.append(dict(r))
        if mudou:
            _gravar(dados)
    return executadas


def processar_comando_agenda(texto: str) -> dict[str, Any]:
    """Rota local determinística para comandos de agenda/lembretes."""
    original = " ".join(str(texto or "").split()).strip()
    norm = _norm(original)
    if not norm:
        return {"handled": False}
    if re.search(r"\b(meus lembretes|minha agenda|listar lembretes|liste (?:os )?lembretes|o que tenho (?:hoje|agendado)|agenda de hoje|proximos lembretes)\b", norm):
        agenda = listar_agenda()
        if not agenda["lembretes"] and not agenda["rotinas"]:
            return {"handled": True, "ok": True, "resposta": "Sua agenda está vazia."}
        linhas = []
        for l in agenda["lembretes"][:10]:
            q = datetime.fromtimestamp(float(l["quando_ts"])).strftime("%d/%m %H:%M")
            rec = f" (recorrente: {l['recorrencia']})" if l.get("recorrencia") else ""
            linhas.append(f"- [{l['id']}] {q} — {l['texto']}{rec}")
        for r in agenda["rotinas"][:5]:
            linhas.append(f"- rotina [{r['id']}] {r['horario']} — {r['nome']}")
        return {"handled": True, "ok": True, "resposta": "Agenda atual:\n" + "\n".join(linhas), "agenda": agenda}
    m_concluir = re.match(r"^(?:alfred[,\s]+)?(?:concluir|conclua|concluí|marque como feito|cumpri)\s+(?:o\s+)?lembrete\s+(.+)$", original, flags=re.I)
    if m_concluir:
        item = concluir_lembrete(m_concluir.group(1))
        if item:
            return {"handled": True, "ok": True, "resposta": f"Lembrete concluído: {item['texto']}."}
        return {"handled": True, "ok": False, "resposta": "Não encontrei esse lembrete na agenda."}
    m_remover = re.match(r"^(?:alfred[,\s]+)?(?:cancelar|cancele|remover|remova|apagar|apague)\s+(?:o\s+)?lembrete\s+(.+)$", original, flags=re.I)
    if m_remover:
        if remover_lembrete(m_remover.group(1)):
            return {"handled": True, "ok": True, "resposta": "Lembrete removido."}
        return {"handled": True, "ok": False, "resposta": "Não encontrei esse lembrete na agenda."}
    interpretado = interpretar_lembrete(original)
    if interpretado:
        item = adicionar_lembrete(interpretado["texto"], interpretado["quando_ts"], interpretado["recorrencia"])
        quando_txt = datetime.fromtimestamp(float(item["quando_ts"])).strftime("%d/%m às %H:%M")
        extra = f" (repete: {item['recorrencia']})" if item.get("recorrencia") else ""
        resposta = f"Lembrete #{item['id']} agendado para {quando_txt}: {item['texto']}{extra}."
        return {"handled": True, "ok": True, "resposta": resposta, "lembrete": item}
    return {"handled": False}


class GerenciadorAgendaBackground:
    def __init__(self, intervalo_s: float = 15.0):
        self.intervalo_s = max(2.0, float(os.environ.get("ALFRED_AGENDA_POLL_S", intervalo_s)))
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.disparados = 0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="AlfredAgendaBackground")
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.disparados += len(verificar_vencidos())
                verificar_rotinas()
            except Exception:
                pass
            self._stop.wait(self.intervalo_s)

    def stop(self) -> None:
        self._stop.set()

    def status(self) -> dict[str, Any]:
        return {"ativo": bool(self._thread and self._thread.is_alive()), "intervalo_s": self.intervalo_s, "disparados": self.disparados}
