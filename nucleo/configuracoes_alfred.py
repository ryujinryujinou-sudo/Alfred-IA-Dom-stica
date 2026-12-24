"""Configurações persistentes do ALFRED independentes de sistema operacional."""
from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path
from typing import Any

BASE = Path(__file__).resolve().parent.parent
ARQUIVO_PADRAO = BASE / "dados" / "configuracoes_alfred.json"

_padroes = {
    "tema": "netrunner",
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


def _normalizar(dados: Any) -> dict[str, Any]:
    base = dict(_padroes)
    if not isinstance(dados, dict):
        return base
    base["tema"] = _tema(dados.get("tema", base["tema"]))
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


def obter_configuracoes() -> dict[str, Any]:
    return _ler_disco(caminho_configuracao())


def obter_valor(chave: str, padrao: Any = None) -> Any:
    return obter_configuracoes().get(str(chave), padrao)


def salvar_configuracoes(**alteracoes: Any) -> dict[str, Any]:
    caminho = caminho_configuracao()
    with _lock:
        atual = _ler_disco(caminho)
        for chave, valor in alteracoes.items():
            if chave in _padroes:
                atual[chave] = valor
        normalizado = _normalizar(atual)
        _gravar_disco(caminho, normalizado)
        return dict(normalizado)


def definir_valor(chave: str, valor: Any) -> dict[str, Any]:
    return salvar_configuracoes(**{str(chave): valor})


def tema_ativo() -> str:
    return _tema(obter_valor("tema", _padroes["tema"]))


def definir_tema(tema: str) -> str:
    escolhido = _tema(tema)
    salvar_configuracoes(tema=escolhido)
    return escolhido


def rotina_monitoramento_ativo() -> bool:
    return bool(obter_valor("rotina_monitoramento", True))


def notificar_pc_ativo() -> bool:
    return bool(obter_valor("notificar_pc_ao_terminar", True))


def limpar_cache_configuracoes() -> None:
    global _cache, _cache_assinatura
    with _lock:
        _cache = None
        _cache_assinatura = None
