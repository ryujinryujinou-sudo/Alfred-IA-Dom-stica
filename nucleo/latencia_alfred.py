"""Núcleo de otimização de latência do NETRUNNER OS v8.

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


def responder_rapido(texto: str, historico: list[dict[str, str]] | None = None) -> tuple[str, float] | None:
    if not eh_pedido_rapido(texto) or ollama is None:
        return None
    from ferramentas_alfred import MODELO_TEXTO
    modelo_rapido = os.environ.get("ALFRED_FAST_MODEL", "qwen2.5:3b").strip() or MODELO_TEXTO
    modelos = [modelo_rapido]
    if modelo_rapido != MODELO_TEXTO:
        modelos.append(MODELO_TEXTO)
    opts = {
        "temperature": float(os.environ.get("ALFRED_FAST_TEMPERATURE", "0.15")),
        "num_ctx": int(os.environ.get("ALFRED_FAST_NUM_CTX", "768")),
        "num_predict": int(os.environ.get("ALFRED_FAST_NUM_PREDICT", "96")),
    }
    keep_alive = os.environ.get("ALFRED_FAST_KEEP_ALIVE", "15m")
    mensagens = _mensagens_reduzidas(historico, texto)
    for modelo in modelos:
        t0 = time.perf_counter()
        try:
            resp = ollama.chat(
                model=modelo,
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
                    registrar_metrica("chat_fast_path", duracao, True, modelo=modelo, caracteres=len(texto))
                except Exception:
                    pass
                return conteudo, duracao
        except Exception as exc:
            try:
                from observabilidade_alfred import registrar_metrica
                registrar_metrica("chat_fast_path", time.perf_counter() - t0, False, modelo=modelo, erro=str(exc)[:300])
            except Exception:
                pass
    return None


def preaquecer_modelo() -> dict[str, Any]:
    if ollama is None:
        return {"ok": False, "erro": "ollama não instalado"}
    modelo = os.environ.get("ALFRED_FAST_MODEL", "qwen2.5:3b").strip()
    if not modelo:
        from ferramentas_alfred import MODELO_TEXTO
        modelo = MODELO_TEXTO
    t0 = time.perf_counter()
    try:
        ollama.generate(
            model=modelo,
            prompt="Responda apenas OK.",
            options={"num_ctx": 256, "num_predict": 2, "temperature": 0.0},
            keep_alive=os.environ.get("ALFRED_FAST_KEEP_ALIVE", "15m"),
            stream=False,
        )
        return {"ok": True, "modelo": modelo, "duracao_s": round(time.perf_counter() - t0, 3)}
    except Exception as exc:
        return {"ok": False, "modelo": modelo, "duracao_s": round(time.perf_counter() - t0, 3), "erro": str(exc)}


def diagnostico_latencia() -> dict[str, Any]:
    return {
        "ok": True,
        "modelo_principal": os.environ.get("ALFRED_MODELO_TEXTO", "qwen2.5-coder:7b"),
        "modelo_rapido": os.environ.get("ALFRED_FAST_MODEL", "qwen2.5:3b"),
        "keep_alive_rapido": os.environ.get("ALFRED_FAST_KEEP_ALIVE", "15m"),
        "fast_max_input": int(os.environ.get("ALFRED_FAST_MAX_INPUT", "120")),
        "fast_max_words": int(os.environ.get("ALFRED_FAST_MAX_WORDS", "24")),
        "fast_num_ctx": int(os.environ.get("ALFRED_FAST_NUM_CTX", "768")),
        "fast_num_predict": int(os.environ.get("ALFRED_FAST_NUM_PREDICT", "96")),
        "voice_turn_max_s": float(os.environ.get(
            "ALFRED_VOICE_MAX_TURN_S", os.environ.get("ALFRED_VOICE_MAX_TURNO", "15")
        )),
        "voice_end_silence_ms": int(os.environ.get(
            "ALFRED_VOICE_END_SILENCE_MS", os.environ.get("ALFRED_VOICE_SILENCIO_MS", "650")
        )),
        "vad_rms_threshold": float(os.environ.get("ALFRED_VAD_RMS_THRESHOLD", "0")),
        "vad_noise_factor": float(os.environ.get("ALFRED_VAD_RUIDO_FATOR", "2.2")),
    }
