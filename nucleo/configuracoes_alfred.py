"""Configurações persistentes do ALFRED independentes de sistema operacional.

O tema é salvo por usuário ativo (``temas_usuarios``), com fallback global em
``tema``/``tema_cor``. Os antigos nomes abissal, matrix, âmbar e violeta são
cores do tema oficial NETRUNNER e migrados automaticamente.
"""
from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path
from typing import Any

BASE = Path(__file__).resolve().parent.parent
ARQUIVO_PADRAO = BASE / "dados" / "configuracoes_alfred.json"

_LEGACY_CORES = {"abissal", "matrix", "ambar", "violeta"}

_padroes = {
    "tema": "netrunner",
    "tema_cor": "netrunner",
    "temas_usuarios": {},
    "notificar_pc_ao_terminar": True,
    "rotina_monitoramento": True,
    "rotina_reter_dias": 30,
    "usar_rotina_no_prompt": True,
    "video_quadros": 4,
    "calendario_fontes_ics": [],
}
_cache: dict[str, Any] | None = None
_cache_assinatura: tuple[str, int, int] | None = None
_lock = threading.RLock()


def caminho_configuracao() -> Path:
    bruto = os.environ.get("ALFRED_CONFIG_FILE")
    if bruto:
        return Path(bruto).expanduser()
    return ARQUIVO_PADRAO


def _bool(valor: Any, padrao: bool) -> bool:
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, (int, float)):
        return bool(valor)
    texto = str(valor or "").strip().lower()
    if texto in {"1", "true", "sim", "on", "ligado", "ativo"}:
        return True
    if texto in {"0", "false", "nao", "não", "off", "desligado", "inativo"}:
        return False
    return padrao


def _int_limite(valor: Any, padrao: int, minimo: int, maximo: int) -> int:
    try:
        numero = int(valor)
    except (TypeError, ValueError):
        return padrao
    return max(minimo, min(maximo, numero))


def _tema(valor: Any) -> str:
    texto = re.sub(r"[^a-z0-9_-]", "", str(valor or "").strip().lower())[:32]
    return texto or str(_padroes["tema"])


def _par_tema_cor(tema: Any, cor: Any = None) -> tuple[str, str]:
    nome = _tema(tema)
    cor_txt = _tema(cor) if cor not in (None, "") else ""
    if nome in _LEGACY_CORES:
        return "netrunner", nome
    if cor_txt in _LEGACY_CORES or cor_txt:
        pass
    if nome == "netrunner":
        escolhida = cor_txt or "netrunner"
        return "netrunner", escolhida
    return nome, "netrunner"


def _normalizar_temas_usuarios(bruto: Any) -> dict[str, dict[str, str]]:
    resultado: dict[str, dict[str, str]] = {}
    if not isinstance(bruto, dict):
        return resultado
    for uid, dados in list(bruto.items())[:200]:
        chave = str(uid or "").strip()[:96]
        if not chave or not isinstance(dados, dict):
            continue
        tema, cor = _par_tema_cor(dados.get("tema", "netrunner"), dados.get("cor", dados.get("tema_cor")))
        resultado[chave] = {"tema": tema, "cor": cor}
    return resultado


def _normalizar(dados: Any) -> dict[str, Any]:
    base = dict(_padroes)
    if not isinstance(dados, dict):
        return base
    tema, cor = _par_tema_cor(dados.get("tema", base["tema"]), dados.get("tema_cor"))
    base["tema"] = tema
    base["tema_cor"] = cor
    base["temas_usuarios"] = _normalizar_temas_usuarios(dados.get("temas_usuarios"))
    base["notificar_pc_ao_terminar"] = _bool(
        dados.get("notificar_pc_ao_terminar", base["notificar_pc_ao_terminar"]),
        bool(base["notificar_pc_ao_terminar"]),
    )
    base["rotina_monitoramento"] = _bool(
        dados.get("rotina_monitoramento", base["rotina_monitoramento"]),
        bool(base["rotina_monitoramento"]),
    )
    base["usar_rotina_no_prompt"] = _bool(
        dados.get("usar_rotina_no_prompt", base["usar_rotina_no_prompt"]),
        bool(base["usar_rotina_no_prompt"]),
    )
    base["rotina_reter_dias"] = _int_limite(dados.get("rotina_reter_dias"), 30, 1, 365)
    base["video_quadros"] = _int_limite(dados.get("video_quadros"), 4, 2, 6)
    fontes = dados.get("calendario_fontes_ics", [])
    if isinstance(fontes, str):
        fontes = [fontes]
    if isinstance(fontes, (list, tuple)):
        limpas: list[str] = []
        for item in fontes[:20]:
            texto = str(item or "").strip()[:500]
            if texto and texto not in limpas:
                limpas.append(texto)
        base["calendario_fontes_ics"] = limpas
    return base


def _assinatura(caminho: Path) -> tuple[str, int, int] | None:
    try:
        info = caminho.stat()
    except OSError:
        return None
    return (str(caminho), int(info.st_mtime_ns), int(info.st_size))


def _ler_disco(caminho: Path) -> dict[str, Any]:
    global _cache, _cache_assinatura
    assinatura = _assinatura(caminho)
    with _lock:
        if _cache is not None and assinatura == _cache_assinatura:
            return dict(_cache)
        if assinatura is None:
            dados = _normalizar({})
        else:
            try:
                bruto = json.loads(caminho.read_text(encoding="utf-8"))
            except Exception:
                bruto = {}
            dados = _normalizar(bruto)
        _cache = dict(dados)
        _cache_assinatura = assinatura
        return dict(dados)


def _gravar_disco(caminho: Path, dados: dict[str, Any]) -> None:
    global _cache, _cache_assinatura
    with _lock:
        caminho.parent.mkdir(parents=True, exist_ok=True)
        temporario = caminho.with_name(f".{caminho.name}.{os.getpid()}.tmp")
        temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            os.chmod(temporario, 0o600)
        except OSError:
            pass
        os.replace(temporario, caminho)
        _cache = dict(dados)
        _cache_assinatura = _assinatura(caminho)


def _uid_ativo(usuario_id: str | None = None) -> str:
    if usuario_id is not None:
        return str(usuario_id or "").strip()[:96]
    try:
        try:
            from sessao_desktop_alfred import usuario_ativo_id
        except Exception:
            from nucleo.sessao_desktop_alfred import usuario_ativo_id
        return str(usuario_ativo_id() or "").strip()[:96]
    except Exception:
        return ""


def _tema_do_usuario(dados: dict[str, Any], uid: str) -> tuple[str, str]:
    mapa = dados.get("temas_usuarios") or {}
    if uid and isinstance(mapa, dict) and isinstance(mapa.get(uid), dict):
        item = mapa[uid]
        return _par_tema_cor(item.get("tema", "netrunner"), item.get("cor"))
    return _par_tema_cor(dados.get("tema", "netrunner"), dados.get("tema_cor"))


def obter_configuracoes() -> dict[str, Any]:
    dados = _ler_disco(caminho_configuracao())
    uid = _uid_ativo()
    if uid:
        tema, cor = _tema_do_usuario(dados, uid)
        dados["tema"] = tema
        dados["tema_cor"] = cor
    return dados


def obter_valor(chave: str, padrao: Any = None) -> Any:
    return obter_configuracoes().get(str(chave), padrao)


def salvar_configuracoes(**alteracoes: Any) -> dict[str, Any]:
    caminho = caminho_configuracao()
    uid = _uid_ativo()
    with _lock:
        atual = _ler_disco(caminho)
        alterou_tema = False
        tema_pedido = alteracoes.get("tema", None)
        cor_pedida = alteracoes.get("tema_cor", None)
        for chave, valor in alteracoes.items():
            if chave in {"tema", "tema_cor"}:
                alterou_tema = True
                continue
            if chave in _padroes:
                atual[chave] = valor
        if alterou_tema:
            if tema_pedido is None:
                base_tema, base_cor = _tema_do_usuario(atual, uid)
                tema_pedido = base_tema
            if cor_pedida is None and _tema(tema_pedido) in _LEGACY_CORES:
                tema, cor = _par_tema_cor(tema_pedido)
            elif cor_pedida is None:
                nome = _tema(tema_pedido)
                if nome == "netrunner":
                    _, cor_atual = _tema_do_usuario(atual, uid)
                    tema, cor = "netrunner", cor_atual
                else:
                    tema, cor = nome, "netrunner"
            else:
                tema, cor = _par_tema_cor(tema_pedido, cor_pedida)
            if uid:
                mapa = dict(atual.get("temas_usuarios") or {})
                mapa[uid] = {"tema": tema, "cor": cor}
                atual["temas_usuarios"] = mapa
                if tema == "netrunner":
                    atual["tema"] = "netrunner"
                    atual["tema_cor"] = cor
                else:
                    atual["tema"] = tema
                    atual["tema_cor"] = "netrunner"
            else:
                atual["tema"] = tema
                atual["tema_cor"] = cor
        normalizado = _normalizar(atual)
        _gravar_disco(caminho, normalizado)
        resposta = dict(normalizado)
        if uid:
            tema, cor = _tema_do_usuario(resposta, uid)
            resposta["tema"] = tema
            resposta["tema_cor"] = cor
        return resposta


def definir_valor(chave: str, valor: Any) -> dict[str, Any]:
    return salvar_configuracoes(**{str(chave): valor})


def tema_ativo(usuario_id: str | None = None) -> str:
    dados = _ler_disco(caminho_configuracao())
    uid = _uid_ativo(usuario_id)
    return _tema_do_usuario(dados, uid)[0]


def tema_cor_ativa(usuario_id: str | None = None) -> str:
    dados = _ler_disco(caminho_configuracao())
    uid = _uid_ativo(usuario_id)
    return _tema_do_usuario(dados, uid)[1]


def definir_tema(tema: str, *, usuario_id: str | None = None, tema_cor: str | None = None) -> str:
    chave = caminho_configuracao()
    uid = _uid_ativo(usuario_id)
    with _lock:
        atual = _ler_disco(chave)
        if tema_cor is None and _tema(tema) in _LEGACY_CORES:
            escolhido, cor = _par_tema_cor(tema)
        elif tema_cor is None and _tema(tema) == "netrunner":
            _, cor_atual = _tema_do_usuario(atual, uid)
            escolhido, cor = "netrunner", cor_atual or "netrunner"
        else:
            escolhido, cor = _par_tema_cor(tema, tema_cor)
        if uid:
            mapa = dict(atual.get("temas_usuarios") or {})
            mapa[uid] = {"tema": escolhido, "cor": cor}
            atual["temas_usuarios"] = mapa
            if escolhido == "netrunner":
                atual["tema"] = "netrunner"
                atual["tema_cor"] = cor
            else:
                atual["tema"] = escolhido
                atual["tema_cor"] = "netrunner"
        else:
            atual["tema"] = escolhido
            atual["tema_cor"] = cor
        normalizado = _normalizar(atual)
        _gravar_disco(chave, normalizado)
    return escolhido


def definir_cor_netrunner(cor: str, *, usuario_id: str | None = None) -> str:
    definir_tema("netrunner", usuario_id=usuario_id, tema_cor=_tema(cor))
    return tema_cor_ativa(usuario_id)


def rotina_monitoramento_ativo() -> bool:
    return bool(obter_valor("rotina_monitoramento", True))


def notificar_pc_ativo() -> bool:
    return bool(obter_valor("notificar_pc_ao_terminar", True))


def limpar_cache_configuracoes() -> None:
    global _cache, _cache_assinatura
    with _lock:
        _cache = None
        _cache_assinatura = None
