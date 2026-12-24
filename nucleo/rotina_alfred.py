"""Análise local da rotina do operador: apps e sites mais usados.

Registra apenas nomes de aplicativos e domínios (sem conteúdo, caminhos ou
parâmetros de URL), com retenção configurável e isolamento por usuário.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

BASE = Path(__file__).resolve().parent.parent
ARQUIVO_PADRAO = BASE / "dados" / "rotina_alfred.json"
_MAX_EVENTOS = 5000
_lock = threading.RLock()


def _config():
    try:
        try:
            import configuracoes_alfred as cfg
        except Exception:
            from nucleo import configuracoes_alfred as cfg
        return cfg
    except Exception:
        return None


def caminho_rotina() -> Path:
    bruto = os.environ.get("ALFRED_ROTINA_FILE")
    if bruto:
        return Path(bruto).expanduser()
    return ARQUIVO_PADRAO


def _uid(usuario_id: str | None) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "", str(usuario_id or ""))[:80]


def _monitoramento_ativo() -> bool:
    cfg = _config()
    if cfg is None:
        return True
    try:
        return bool(cfg.rotina_monitoramento_ativo())
    except Exception:
        return True


def _usar_no_prompt() -> bool:
    cfg = _config()
    if cfg is None:
        return True
    try:
        return bool(cfg.obter_valor("usar_rotina_no_prompt", True))
    except Exception:
        return True


def _reter_dias() -> int:
    cfg = _config()
    if cfg is None:
        return 30
    try:
        return max(1, min(365, int(cfg.obter_valor("rotina_reter_dias", 30))))
    except Exception:
        return 30


def _sanitizar_valor(tipo: str, valor: Any) -> str:
    texto = str(valor or "").strip()
    if not texto:
        return ""
    if tipo == "site":
        if "://" in texto:
            bruto = texto
        elif re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", texto):
            return ""
        else:
            bruto = f"https://{texto}"
        try:
            parsed = urlparse(bruto)
            if parsed.scheme.lower() not in {"http", "https"}:
                return ""
            host = (parsed.hostname or "").strip().lower().rstrip(".")
        except Exception:
            host = ""
        if host.startswith("www."):
            host = host[4:]
        if not host or not re.match(r"^[a-z0-9.-]+$", host):
            return ""
        return host[:120]
    if tipo == "app":
        limpo = re.sub(r"\s+", " ", texto).strip()
        return limpo[:120]
    return ""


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
        tipo = str(item.get("tipo") or "")
        uid = _uid(item.get("usuario_id"))
        valor = _sanitizar_valor(tipo, item.get("valor"))
        if not uid or tipo not in {"app", "site"} or not valor:
            continue
        try:
            ts = float(item.get("ts") or 0.0)
        except (TypeError, ValueError):
            ts = 0.0
        if ts > 0:
            saida.append({"ts": ts, "usuario_id": uid, "tipo": tipo, "valor": valor})
    return saida


def _gravar(caminho: Path, eventos: list[dict[str, Any]]) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_name(f".{caminho.name}.{os.getpid()}.tmp")
    temporario.write_text(json.dumps({"eventos": eventos}, ensure_ascii=False), encoding="utf-8")
    try:
        os.chmod(temporario, 0o600)
    except OSError:
        pass
    os.replace(temporario, caminho)


def _podar(eventos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    corte = time.time() - _reter_dias() * 86400.0
    podados = [e for e in eventos if float(e.get("ts") or 0.0) >= corte]
    if len(podados) > _MAX_EVENTOS:
        podados = podados[-_MAX_EVENTOS:]
    return podados


def registrar_uso(
    tipo: str,
    valor: Any,
    usuario_id: str | None = None,
    *,
    ts: float | None = None,
) -> bool:
    uid = _uid(usuario_id)
    papel = str(tipo or "").strip().lower()
    if not uid or papel not in {"app", "site"} or not _monitoramento_ativo():
        return False
    limpo = _sanitizar_valor(papel, valor)
    if not limpo:
        return False
    momento = float(ts) if ts is not None else time.time()
    caminho = caminho_rotina()
    with _lock:
        eventos = _podar(_ler(caminho))
        eventos.append({"ts": momento, "usuario_id": uid, "tipo": papel, "valor": limpo})
        if len(eventos) > _MAX_EVENTOS:
            eventos = eventos[-_MAX_EVENTOS:]
        try:
            _gravar(caminho, eventos)
        except Exception:
            return False
    return True


def registrar_uso_app(nome: str, usuario_id: str | None = None) -> bool:
    return registrar_uso("app", nome, usuario_id)


def registrar_uso_site(url_ou_host: str, usuario_id: str | None = None) -> bool:
    return registrar_uso("site", url_ou_host, usuario_id)


def _eventos_usuario(usuario_id: str | None, dias: int = 7) -> list[dict[str, Any]]:
    uid = _uid(usuario_id)
    if not uid:
        return []
    dias = max(1, min(365, int(dias or 7)))
    corte = time.time() - dias * 86400.0
    with _lock:
        eventos = _ler(caminho_rotina())
    return [e for e in eventos if e["usuario_id"] == uid and e["ts"] >= corte]


def _periodo(hora: int) -> str:
    if 0 <= hora < 6:
        return "madrugada"
    if 6 <= hora < 12:
        return "manhã"
    if 12 <= hora < 18:
        return "tarde"
    return "noite"


def analisar_rotina(usuario_id: str | None = None, dias: int = 7, limite: int = 8) -> dict[str, Any]:
    uid = _uid(usuario_id)
    dias = max(1, min(365, int(dias or 7)))
    limite = max(1, min(20, int(limite or 8)))
    eventos = _eventos_usuario(uid, dias)
    por_tipo: dict[str, Counter] = {"app": Counter(), "site": Counter()}
    ultimo: dict[tuple[str, str], float] = {}
    periodos: Counter = Counter()
    for evento in eventos:
        tipo = evento["tipo"]
        valor = evento["valor"]
        por_tipo[tipo][valor] += 1
        chave = (tipo, valor)
        ultimo[chave] = max(ultimo.get(chave, 0.0), evento["ts"])
        try:
            periodos[_periodo(time.localtime(evento["ts"]).tm_hour)] += 1
        except Exception:
            pass

    def _lista(tipo: str) -> list[dict[str, Any]]:
        return [
            {
                "nome": nome,
                "usos": int(contagem),
                "ultimo_uso": time.strftime("%d/%m %H:%M", time.localtime(ultimo.get((tipo, nome), 0.0))),
            }
            for nome, contagem in por_tipo[tipo].most_common(limite)
        ]

    apps = _lista("app")
    sites = _lista("site")
    periodo_top = periodos.most_common(1)[0][0] if periodos else ""
    total = len(eventos)
    partes: list[str] = []
    if apps:
        partes.append("Apps mais usados: " + ", ".join(f"{a['nome']} ({a['usos']})" for a in apps[:5]) + ".")
    if sites:
        partes.append("Sites mais visitados: " + ", ".join(f"{s['nome']} ({s['usos']})" for s in sites[:5]) + ".")
    if periodo_top:
        partes.append(f"Período mais ativo: {periodo_top}.")
    resumo = (
        f"Rotina dos últimos {dias} dias ({total} registros). " + " ".join(partes)
        if total
        else f"Ainda não há registros de rotina nos últimos {dias} dias."
    )
    return {
        "ok": True,
        "usuario_id": uid,
        "dias": dias,
        "total_eventos": total,
        "apps": apps,
        "sites": sites,
        "periodo_mais_ativo": periodo_top,
        "resumo": resumo,
    }


def resumo_rotina(usuario_id: str | None = None, dias: int = 7) -> str:
    return str(analisar_rotina(usuario_id, dias=dias).get("resumo") or "")


def contexto_rotina_para_prompt(usuario_id: str | None = None, dias: int = 7) -> str:
    if not _usar_no_prompt() or not _monitoramento_ativo():
        return ""
    uid = _uid(usuario_id)
    if not uid:
        return ""
    try:
        dados = analisar_rotina(uid, dias=dias, limite=5)
    except Exception:
        return ""
    if not dados.get("total_eventos"):
        return ""
    apps = ", ".join(f"{a['nome']} ({a['usos']})" for a in dados.get("apps", [])[:4])
    sites = ", ".join(f"{s['nome']} ({s['usos']})" for s in dados.get("sites", [])[:4])
    trechos = []
    if apps:
        trechos.append(f"apps: {apps}")
    if sites:
        trechos.append(f"sites: {sites}")
    if dados.get("periodo_mais_ativo"):
        trechos.append(f"período mais ativo: {dados['periodo_mais_ativo']}")
    if not trechos:
        return ""
    linha = "; ".join(trechos)
    if len(linha) > 420:
        linha = linha[:417].rstrip() + "..."
    return f"Rotina recente do usuário (dados locais, use só se for útil): {linha}."


def limpar_rotina(usuario_id: str | None = None) -> int:
    uid = _uid(usuario_id)
    caminho = caminho_rotina()
    with _lock:
        eventos = _ler(caminho)
        if uid:
            restantes = [e for e in eventos if e["usuario_id"] != uid]
        else:
            restantes = []
        removidos = len(eventos) - len(restantes)
        try:
            _gravar(caminho, restantes)
        except Exception:
            return 0
    return removidos
