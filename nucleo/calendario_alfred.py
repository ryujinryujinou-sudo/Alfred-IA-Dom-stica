"""Calendário local do ALFRED com importação e exportação de arquivos ICS."""
from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

BASE = Path(__file__).resolve().parent.parent
ARQUIVO_PADRAO = BASE / "dados" / "calendario_alfred.json"
_lock = threading.RLock()
_ICS_MAX_BYTES = 5 * 1024 * 1024


def caminho_calendario() -> Path:
    bruto = os.environ.get("ALFRED_CALENDARIO_FILE")
    if bruto:
        return Path(bruto).expanduser()
    return ARQUIVO_PADRAO


def _uid(usuario_id: str | None) -> str:
    uid = re.sub(r"[^a-zA-Z0-9_-]", "", str(usuario_id or ""))[:80]
    return uid or "local"


def _ler(caminho: Path) -> list[dict[str, Any]]:
    if not caminho.exists():
        return []
    try:
        bruto = json.loads(caminho.read_text(encoding="utf-8"))
    except Exception:
        return []
    eventos = bruto.get("eventos") if isinstance(bruto, dict) else bruto
    if not isinstance(eventos, list):
        return []
    saida: list[dict[str, Any]] = []
    for item in eventos:
        if not isinstance(item, dict):
            continue
        titulo = str(item.get("titulo") or "").strip()
        if not titulo:
            continue
        try:
            inicio = float(item.get("inicio"))
        except (TypeError, ValueError):
            continue
        try:
            fim = float(item.get("fim") or inicio)
        except (TypeError, ValueError):
            fim = inicio
        if fim < inicio:
            fim = inicio
        saida.append({
            "id": str(item.get("id") or uuid.uuid4().hex),
            "titulo": titulo[:200],
            "descricao": str(item.get("descricao") or "")[:2000],
            "local": str(item.get("local") or "")[:200],
            "inicio": inicio,
            "fim": fim,
            "dia_inteiro": bool(item.get("dia_inteiro")),
            "usuario_id": _uid(item.get("usuario_id")),
            "origem": str(item.get("origem") or "manual")[:40],
            "ics_uid": str(item.get("ics_uid") or "")[:200],
        })
    return saida


def _gravar(caminho: Path, eventos: list[dict[str, Any]]) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_name(f".{caminho.name}.{os.getpid()}.tmp")
    temporario.write_text(json.dumps({"eventos": eventos}, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(temporario, 0o600)
    except OSError:
        pass
    os.replace(temporario, caminho)


def _parse_data_hora(valor: Any) -> tuple[float, bool]:
    if isinstance(valor, (int, float)):
        return float(valor), False
    texto = str(valor or "").strip()
    if not texto:
        raise ValueError("Data/hora vazia.")
    if re.fullmatch(r"\d{8}", texto):
        dt = datetime.strptime(texto, "%Y%m%d")
        return dt.timestamp(), True
    if re.fullmatch(r"\d{8}T\d{6}Z", texto):
        dt = datetime.strptime(texto, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        return dt.timestamp(), False
    if re.fullmatch(r"\d{8}T\d{6}", texto):
        return datetime.strptime(texto, "%Y%m%dT%H%M%S").timestamp(), False
    for formato in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%d/%m/%Y %H:%M", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(texto, formato)
            return dt.timestamp(), formato in {"%d/%m/%Y", "%Y-%m-%d"}
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(texto.replace("Z", "+00:00")).timestamp(), False
    except ValueError as exc:
        raise ValueError(f"Data/hora inválida: {valor}") from exc


def _formatar_ts(ts: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(float(ts)))


def _normalizar_evento(evento: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": evento["id"],
        "titulo": evento["titulo"],
        "descricao": evento.get("descricao", ""),
        "local": evento.get("local", ""),
        "inicio": evento["inicio"],
        "fim": evento.get("fim", evento["inicio"]),
        "dia_inteiro": bool(evento.get("dia_inteiro")),
        "usuario_id": evento.get("usuario_id", "local"),
        "origem": evento.get("origem", "manual"),
        "inicio_formatado": _formatar_ts(evento["inicio"]),
        "fim_formatado": _formatar_ts(evento.get("fim", evento["inicio"])),
    }


def adicionar_evento(
    titulo: str,
    inicio: Any,
    *,
    fim: Any = None,
    descricao: str = "",
    local: str = "",
    dia_inteiro: bool | None = None,
    usuario_id: str | None = None,
    origem: str = "manual",
    ics_uid: str = "",
) -> dict[str, Any]:
    nome = re.sub(r"\s+", " ", str(titulo or "")).strip()[:200]
    if not nome:
        raise ValueError("Informe um título para o evento.")
    ts_inicio, inicio_dia = _parse_data_hora(inicio)
    if fim is None or str(fim).strip() == "":
        ts_fim = ts_inicio + (86400 if inicio_dia else 3600)
        fim_dia = inicio_dia
    else:
        ts_fim, fim_dia = _parse_data_hora(fim)
        if ts_fim <= ts_inicio:
            ts_fim = ts_inicio + (86400 if (inicio_dia or fim_dia) else 3600)
    evento = {
        "id": uuid.uuid4().hex,
        "titulo": nome,
        "descricao": str(descricao or "").strip()[:2000],
        "local": str(local or "").strip()[:200],
        "inicio": ts_inicio,
        "fim": ts_fim,
        "dia_inteiro": bool(inicio_dia if dia_inteiro is None else dia_inteiro),
        "usuario_id": _uid(usuario_id),
        "origem": str(origem or "manual")[:40],
        "ics_uid": str(ics_uid or "")[:200],
    }
    caminho = caminho_calendario()
    with _lock:
        eventos = _ler(caminho)
        eventos.append(evento)
        _gravar(caminho, eventos)
    return _normalizar_evento(evento)


def listar_eventos(
    usuario_id: str | None = None,
    *,
    inicio: Any = None,
    fim: Any = None,
    limite: int = 100,
) -> list[dict[str, Any]]:
    uid = _uid(usuario_id) if usuario_id else ""
    ts_ini = _parse_data_hora(inicio)[0] if inicio not in (None, "") else None
    ts_fim = _parse_data_hora(fim)[0] if fim not in (None, "") else None
    with _lock:
        eventos = _ler(caminho_calendario())
    filtrados = []
    for ev in eventos:
        if uid and ev["usuario_id"] != uid:
            continue
        if ts_ini is not None and ev["fim"] < ts_ini:
            continue
        if ts_fim is not None and ev["inicio"] > ts_fim:
            continue
        filtrados.append(ev)
    filtrados.sort(key=lambda e: (e["inicio"], e["titulo"]))
    return [_normalizar_evento(e) for e in filtrados[: max(1, min(500, int(limite)))]]


def _intervalo_periodo(periodo: str) -> tuple[float, float, str]:
    agora = datetime.now()
    hoje = agora.replace(hour=0, minute=0, second=0, microsecond=0)
    chave = str(periodo or "hoje").strip().lower()
    if chave in {"amanha", "amanhã"}:
        ini = hoje + timedelta(days=1)
        return ini.timestamp(), (ini + timedelta(days=1)).timestamp() - 1, "amanhã"
    if chave in {"semana", "7d", "sete_dias"}:
        return hoje.timestamp(), (hoje + timedelta(days=7)).timestamp() - 1, "próximos 7 dias"
    if chave in {"mes", "mês"}:
        proximo = (hoje.replace(day=28) + timedelta(days=4)).replace(day=1)
        return hoje.timestamp(), proximo.timestamp() - 1, "este mês"
    if chave in {"proximos", "próximos", "agenda"}:
        return agora.timestamp(), (hoje + timedelta(days=30)).timestamp() - 1, "próximos 30 dias"
    return hoje.timestamp(), (hoje + timedelta(days=1)).timestamp() - 1, "hoje"


def resumo_eventos(usuario_id: str | None = None, periodo: str = "hoje") -> dict[str, Any]:
    ini, fim, rotulo = _intervalo_periodo(periodo)
    eventos = listar_eventos(usuario_id, inicio=ini, fim=fim, limite=50)
    linhas = []
    for ev in eventos:
        if ev["dia_inteiro"]:
            quando = time.strftime("%d/%m", time.localtime(ev["inicio"])) + " (dia inteiro)"
        else:
            quando = time.strftime("%d/%m %H:%M", time.localtime(ev["inicio"]))
        extra = f" // {ev['local']}" if ev.get("local") else ""
        linhas.append(f"- {quando} :: {ev['titulo']}{extra}")
    if linhas:
        resumo = f"Calendário ({rotulo}):\n" + "\n".join(linhas)
    else:
        resumo = f"Calendário ({rotulo}): nenhum evento encontrado."
    return {"ok": True, "periodo": rotulo, "total": len(eventos), "eventos": eventos, "resumo": resumo}


def _desdobrar_ics(texto: str) -> list[str]:
    linhas: list[str] = []
    for bruta in texto.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if bruta.startswith((" ", "\t")) and linhas:
            linhas[-1] += bruta[1:]
        else:
            linhas.append(bruta)
    return linhas


def _desescapar_ics(valor: str) -> str:
    return (
        valor.replace("\\n", "\n").replace("\\N", "\n")
        .replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")
    )


def _parse_ics(texto: str) -> list[dict[str, str]]:
    eventos: list[dict[str, str]] = []
    atual: dict[str, str] | None = None
    for linha in _desdobrar_ics(texto):
        if linha == "BEGIN:VEVENT":
            atual = {}
            continue
        if linha == "END:VEVENT":
            if atual is not None:
                eventos.append(atual)
            atual = None
            continue
        if atual is None or ":" not in linha:
            continue
        chave, valor = linha.split(":", 1)
        nome = chave.split(";", 1)[0].strip().upper()
        if nome in {"DTSTART", "DTEND", "SUMMARY", "DESCRIPTION", "LOCATION", "UID"}:
            atual[nome] = valor.strip()
    return eventos


def importar_ics(conteudo_ou_caminho: str | Path, usuario_id: str | None = None) -> dict[str, Any]:
    bruto = str(conteudo_ou_caminho or "").strip()
    if not bruto:
        return {"ok": False, "erro": "Conteúdo ICS vazio.", "importados": 0, "eventos": []}
    texto = ""
    caminho_txt = Path(bruto).expanduser()
    if "\n" not in bruto and caminho_txt.exists() and caminho_txt.is_file():
        try:
            if caminho_txt.stat().st_size > _ICS_MAX_BYTES:
                return {"ok": False, "erro": "Arquivo ICS maior que 5 MB.", "importados": 0, "eventos": []}
            texto = caminho_txt.read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            return {"ok": False, "erro": f"Falha ao ler ICS: {exc}", "importados": 0, "eventos": []}
    else:
        texto = bruto
    if "BEGIN:VCALENDAR" not in texto.upper():
        return {"ok": False, "erro": "Conteúdo não parece ser um calendário ICS.", "importados": 0, "eventos": []}
    brutos = _parse_ics(texto)
    uid = _uid(usuario_id)
    caminho = caminho_calendario()
    importados: list[dict[str, Any]] = []
    pulados = 0
    with _lock:
        eventos = _ler(caminho)
        existentes = {(e["ics_uid"], round(e["inicio"])) for e in eventos if e["usuario_id"] == uid and e["ics_uid"]}
        for item in brutos:
            titulo = _desescapar_ics(str(item.get("SUMMARY") or "")).strip()
            inicio_txt = str(item.get("DTSTART") or "").strip()
            if not titulo or not inicio_txt:
                pulados += 1
                continue
            try:
                inicio_ts, dia = _parse_data_hora(inicio_txt)
                fim_txt = str(item.get("DTEND") or "").strip()
                if fim_txt:
                    fim_ts, _ = _parse_data_hora(fim_txt)
                    if fim_ts <= inicio_ts:
                        fim_ts = inicio_ts + (86400 if dia else 3600)
                else:
                    fim_ts = inicio_ts + (86400 if dia else 3600)
            except Exception:
                pulados += 1
                continue
            ics_uid = str(item.get("UID") or "")[:200]
            if ics_uid and (ics_uid, round(inicio_ts)) in existentes:
                pulados += 1
                continue
            eventos.append({
                "id": uuid.uuid4().hex,
                "titulo": titulo[:200],
                "descricao": _desescapar_ics(str(item.get("DESCRIPTION") or ""))[:2000],
                "local": _desescapar_ics(str(item.get("LOCATION") or ""))[:200],
                "inicio": inicio_ts,
                "fim": fim_ts,
                "dia_inteiro": bool(dia),
                "usuario_id": uid,
                "origem": "ics",
                "ics_uid": ics_uid,
            })
            if ics_uid:
                existentes.add((ics_uid, round(inicio_ts)))
            importados.append(_normalizar_evento(eventos[-1]))
        if importados:
            _gravar(caminho, eventos)
    return {"ok": True, "importados": len(importados), "pulados": pulados, "eventos": importados}


def _escapar_ics(texto: str) -> str:
    return (
        str(texto or "").replace("\\", "\\\\").replace("\n", "\\n")
        .replace(",", "\\,").replace(";", "\\;")
    )


def exportar_ics(usuario_id: str | None = None, caminho_destino: str | Path | None = None) -> str:
    eventos = listar_eventos(usuario_id, limite=500)
    linhas = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//ALFRED//CALENDARIO LOCAL//PT"]
    for ev in eventos:
        linhas.append("BEGIN:VEVENT")
        linhas.append(f"UID:{_escapar_ics(ev.get('id') or uuid.uuid4().hex)}")
        if ev.get("dia_inteiro"):
            ini = time.strftime("%Y%m%d", time.localtime(ev["inicio"]))
            fim = time.strftime("%Y%m%d", time.localtime(ev["fim"]))
        else:
            ini = time.strftime("%Y%m%dT%H%M%S", time.localtime(ev["inicio"]))
            fim = time.strftime("%Y%m%dT%H%M%S", time.localtime(ev["fim"]))
        linhas.append(f"DTSTART:{ini}")
        linhas.append(f"DTEND:{fim}")
        linhas.append(f"SUMMARY:{_escapar_ics(ev['titulo'])}")
        if ev.get("descricao"):
            linhas.append(f"DESCRIPTION:{_escapar_ics(ev['descricao'])}")
        if ev.get("local"):
            linhas.append(f"LOCATION:{_escapar_ics(ev['local'])}")
        linhas.append("END:VEVENT")
    linhas.append("END:VCALENDAR")
    texto = "\r\n".join(linhas) + "\r\n"
    if caminho_destino:
        destino = Path(caminho_destino).expanduser()
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(texto, encoding="utf-8")
    return texto


def importar_fontes_configuradas(usuario_id: str | None = None) -> dict[str, Any]:
    try:
        try:
            import configuracoes_alfred as cfg
        except Exception:
            from nucleo import configuracoes_alfred as cfg
        fontes = list(cfg.obter_valor("calendario_fontes_ics", []) or [])
    except Exception:
        fontes = []
    total = 0
    erros: list[str] = []
    for fonte in fontes:
        texto = str(fonte or "").strip()
        if not texto:
            continue
        if texto.lower().startswith(("http://", "https://")):
            try:
                try:
                    from internet_alfred import baixar_texto_ics_seguro
                except Exception:
                    from servicos.internet_alfred import baixar_texto_ics_seguro
                conteudo = baixar_texto_ics_seguro(texto)
            except Exception as exc:
                erros.append(f"{texto}: {exc}")
                continue
            resultado = importar_ics(conteudo, usuario_id=usuario_id)
        else:
            resultado = importar_ics(texto, usuario_id=usuario_id)
        if resultado.get("ok"):
            total += int(resultado.get("importados") or 0)
        else:
            erros.append(f"{texto}: {resultado.get('erro')}")
    return {"ok": not erros, "importados": total, "erros": erros}


def limpar_eventos(usuario_id: str | None = None, *, origem: str | None = None) -> int:
    uid = _uid(usuario_id) if usuario_id else ""
    caminho = caminho_calendario()
    with _lock:
        eventos = _ler(caminho)
        restantes = []
        for ev in eventos:
            remover = True
            if uid and ev["usuario_id"] != uid:
                remover = False
            if origem and ev["origem"] != origem:
                remover = False
            if not remover:
                restantes.append(ev)
        removidos = len(eventos) - len(restantes)
        if removidos:
            _gravar(caminho, restantes)
    return removidos
