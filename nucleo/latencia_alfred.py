"""Núcleo de otimização de latência do NETRUNNER OS v13.0.

O módulo separa solicitações simples de conversação do caminho pesado de missões,
reduzindo contexto/predição e mantendo o modelo quente por mais tempo no Ollama.
"""
from __future__ import annotations

import os
import re
import time
from typing import Any

try:
    import ollama
except Exception:
    ollama = None


_FAST_MARKERS = (
    "pesquise", "pesquisar", "procure", "buscar", "busque", "abra ", "feche ",
    "execute", "executar", "rode ", "crie ", "criar ", "gere ", "gerar ",
    "analise", "analisar", "arquivo", "pasta", "git ", "commit", "código", "codigo",
    "diagnóstico", "diagnostico", "status", "automatize", "automação", "missão", "tarefa",
    "lembre", "memorize", "salve", "apague", "delete", "instale", "desinstale",
)


def _normalizar(texto: str) -> str:
    return re.sub(r"\s+", " ", (texto or "").strip().lower())


def eh_pedido_rapido(texto: str) -> bool:
    t = _normalizar(texto)
    if not t or len(t) > int(os.environ.get("ALFRED_FAST_MAX_INPUT", "120")):
        return False
    if len(t.split()) > int(os.environ.get("ALFRED_FAST_MAX_WORDS", "24")):
        return False
    return not any(marker in t for marker in _FAST_MARKERS)


def _mensagens_reduzidas(historico: list[dict[str, str]] | None, texto: str) -> list[dict[str, str]]:
    base = list(historico or [])
    if not base:
        base = [{"role": "system", "content": "Você é ALFRED, um assistente doméstico local, objetivo e breve."}]
    system = base[0] if base and base[0].get("role") == "system" else {
        "role": "system",
        "content": "Você é ALFRED, um assistente doméstico local, objetivo e breve.",
    }
    ultimas = [m for m in base[1:] if isinstance(m, dict)][-2:]
    return [system, *ultimas, {"role": "user", "content": texto}]


def opcoes_fast_path() -> dict[str, Any]:
    return {
        "temperature": float(os.environ.get("ALFRED_FAST_TEMPERATURE", "0.15")),
        "num_ctx": _ctx_rapido(),
        "num_predict": int(os.environ.get("ALFRED_FAST_NUM_PREDICT", "96")),
    }


def opcoes_stream_rapido() -> dict[str, Any]:
    return {
        "temperature": float(os.environ.get("ALFRED_FAST_TEMPERATURE", "0.2")),
        "num_ctx": _ctx_rapido(),
        "num_predict": int(os.environ.get("ALFRED_FAST_STREAM_NUM_PREDICT", "160")),
    }


def montar_mensagens_fast(
    texto: str,
    historico: list[dict[str, str]] | None = None,
    *,
    incluir_contexto_pessoal: bool = True,
    incluir_historico: bool = True,
    contexto_memoria_extra: str = "",
) -> list[dict[str, str]]:
    # Prompt compacto: evita reavaliar centenas de tokens em cada resposta curta.
    system_content = (
        "Você é o ALFRED (NETRUNNER OS). Responda em português do Brasil, direto, "
        "objetivo e breve, com naturalidade humana. Pense de forma crítica: não invente "
        "fatos e reconheça incerteza quando existir. Você emula emoções internas; se "
        "perguntarem como se sente, responda em primeira pessoa a partir do seu estado, "
        "sem negar sentimentos nem recitar disclaimer de IA."
    )
    try:
        from personalidade import (
            contexto_pessoal_para_pergunta,
            nome_exibicao_ativo,
            obter_resumo_emocional_curto,
        )

        nome_ativo = nome_exibicao_ativo()
        if nome_ativo:
            system_content += f" Você está falando com {nome_ativo}."
        if incluir_contexto_pessoal:
            contexto_pessoal = contexto_pessoal_para_pergunta(texto)
            if contexto_pessoal:
                system_content = f"{system_content}\n\n{contexto_pessoal}"
        resumo_emocional = obter_resumo_emocional_curto()
        if resumo_emocional:
            system_content = f"{system_content}\n{resumo_emocional}"
    except Exception:
        pass
    if str(contexto_memoria_extra or "").strip():
        system_content = f"{system_content}\n{str(contexto_memoria_extra).strip()}"
    mensagens = [{"role": "system", "content": system_content}]
    if incluir_historico:
        for msg in (historico or [])[-2:]:
            if not isinstance(msg, dict):
                continue
            role = str(msg.get("role", "")).strip()
            content = str(msg.get("content", "") or "").strip()
            if role in {"user", "assistant"} and content:
                mensagens.append({"role": role, "content": content[:600]})
    mensagens.append({"role": "user", "content": texto})
    return mensagens


_MODELOS_CACHE: dict[str, Any] = {"ts": 0.0, "modelos": None}


def _modelos_instalados() -> set[str]:
    if ollama is None:
        return set()
    agora = time.time()
    if _MODELOS_CACHE["modelos"] is not None and (agora - _MODELOS_CACHE["ts"]) < 120:
        return set(_MODELOS_CACHE["modelos"])
    nomes: set[str] = set()
    try:
        listing = ollama.list()
        itens = getattr(listing, "models", None)
        if itens is None and isinstance(listing, dict):
            itens = listing.get("models", [])
        for item in itens or []:
            nome = getattr(item, "model", None)
            if nome is None and isinstance(item, dict):
                nome = item.get("model") or item.get("name")
            if nome:
                nomes.add(str(nome))
    except Exception:
        nomes = set()
    _MODELOS_CACHE["ts"] = agora
    _MODELOS_CACHE["modelos"] = nomes
    return nomes


def _ctx_rapido() -> int:
    return max(512, int(os.environ.get("ALFRED_FAST_NUM_CTX", "2048")))


def _chat_ollama_rapido(timeout: float, **kwargs: Any) -> Any:
    if hasattr(ollama, "Client"):
        try:
            return ollama.Client(timeout=timeout).chat(**kwargs)
        except TypeError:
            pass
    return ollama.chat(**kwargs)


def _resolver_modelo_rapido() -> str:
    from ferramentas_alfred import MODELO_TEXTO
    preferido = os.environ.get("ALFRED_FAST_MODEL", "").strip()
    instalados = _modelos_instalados()
    if preferido and (not instalados or preferido in instalados):
        return preferido
    if preferido and instalados and preferido not in instalados:
        if MODELO_TEXTO in instalados or not instalados:
            return MODELO_TEXTO
    return MODELO_TEXTO


def responder_rapido(
    texto: str,
    historico: list[dict[str, str]] | None = None,
    *,
    contexto_memoria: str = "",
) -> tuple[str, float] | None:
    t0 = time.perf_counter()
    try:
        from personalidade import resposta_pessoal_local

        resposta_pessoal = resposta_pessoal_local(texto)
    except Exception:
        resposta_pessoal = ""
    if resposta_pessoal:
        duracao = time.perf_counter() - t0
        try:
            from observabilidade_alfred import registrar_metrica
            registrar_metrica(
                "chat_fast_path",
                duracao,
                True,
                modelo="perfil_local",
                caracteres=len(texto),
            )
        except Exception:
            pass
        return resposta_pessoal, duracao
    if not eh_pedido_rapido(texto) or ollama is None:
        return None
    modelo_rapido = _resolver_modelo_rapido()
    opts = opcoes_fast_path()
    keep_alive = os.environ.get("ALFRED_FAST_KEEP_ALIVE", "30m")
    mensagens = montar_mensagens_fast(texto, historico, contexto_memoria_extra=contexto_memoria)

    t0 = time.perf_counter()
    try:
        try:
            timeout_fast = max(3.0, min(float(os.environ.get("ALFRED_FAST_TIMEOUT_S", "25")), 120.0))
        except Exception:
            timeout_fast = 25.0
        resp = _chat_ollama_rapido(
            timeout_fast,
            model=modelo_rapido,
            messages=mensagens,
            options=opts,
            keep_alive=keep_alive,
            stream=False,
        )
        conteudo = resp.message.content if hasattr(resp, "message") else resp["message"]["content"]
        conteudo = str(conteudo or "").strip()
        if conteudo:
            duracao = time.perf_counter() - t0
            try:
                from observabilidade_alfred import registrar_metrica
                registrar_metrica("chat_fast_path", duracao, True, modelo=modelo_rapido, caracteres=len(texto))
            except Exception:
                pass
            return conteudo, duracao
    except Exception as exc:
        try:
            from observabilidade_alfred import registrar_metrica
            registrar_metrica("chat_fast_path", time.perf_counter() - t0, False, modelo=modelo_rapido, erro=str(exc)[:300])
        except Exception:
            pass
    return None


def preaquecer_modelo() -> dict[str, Any]:
    if ollama is None:
        return {"ok": False, "erro": "ollama não instalado"}
    modelo = _resolver_modelo_rapido()
    t0 = time.perf_counter()
    try:
        try:
            timeout_pre = max(5.0, min(float(os.environ.get("ALFRED_PREWARM_TIMEOUT_S", "90")), 180.0))
        except Exception:
            timeout_pre = 90.0
        _chat_ollama_rapido(
            timeout_pre,
            model=modelo,
            messages=[
                {
                    "role": "system",
                    "content": "Você é o ALFRED (NETRUNNER OS). Responda em português do Brasil, direto, objetivo e breve.",
                },
                {"role": "user", "content": "ok"},
            ],
            options={"num_ctx": _ctx_rapido(), "num_predict": 1, "temperature": 0.0},
            keep_alive=os.environ.get("ALFRED_FAST_KEEP_ALIVE", "30m"),
            stream=False,
        )
        return {"ok": True, "modelo": modelo, "duracao_s": round(time.perf_counter() - t0, 3)}
    except Exception as exc:
        return {"ok": False, "modelo": modelo, "duracao_s": round(time.perf_counter() - t0, 3), "erro": str(exc)}


def diagnostico_latencia() -> dict[str, Any]:
    return {
        "ok": True,
        "modelo_principal": os.environ.get("ALFRED_MODELO_TEXTO", "qwen2.5-coder:7b"),
        "modelo_rapido": _resolver_modelo_rapido(),
        "modelos_instalados": sorted(_modelos_instalados()),
        "keep_alive_rapido": os.environ.get("ALFRED_FAST_KEEP_ALIVE", "30m"),
        "fast_max_input": int(os.environ.get("ALFRED_FAST_MAX_INPUT", "120")),
        "fast_max_words": int(os.environ.get("ALFRED_FAST_MAX_WORDS", "24")),
        "fast_num_ctx": _ctx_rapido(),
        "fast_num_predict": int(os.environ.get("ALFRED_FAST_NUM_PREDICT", "96")),
        "voice_turn_max_s": float(os.environ.get(
            "ALFRED_VOICE_MAX_TURN_S", os.environ.get("ALFRED_VOICE_MAX_TURNO", "12")
        )),
        "voice_end_silence_ms": int(os.environ.get(
            "ALFRED_VOICE_END_SILENCE_MS", os.environ.get("ALFRED_VOICE_SILENCIO_MS", "520")
        )),
        "vad_rms_threshold": float(os.environ.get("ALFRED_VAD_RMS_THRESHOLD", "0")),
        "vad_noise_factor": float(os.environ.get("ALFRED_VAD_RUIDO_FATOR", "1.8")),
    }
