"""Pesquisa web inteligente do ALFRED v9.

Camada dedicada para pesquisa orientada a evidências. Usa a infraestrutura web existente
quando disponível e adiciona resolução de tópicos, leitura paralela, síntese opcional e
persistência de aprendizados.
"""
from __future__ import annotations

import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any, Callable, Iterable
from urllib.parse import urlparse

try:
    import ollama
except Exception:  # pragma: no cover - opcional
    ollama = None

try:
    from internet_alfred import (
        pesquisar_internet,
        pesquisar_noticias_web,
        ler_pagina_web,
        validar_url_web,
    )
except Exception as exc:  # pragma: no cover - integração local
    pesquisar_internet = None
    pesquisar_noticias_web = None
    ler_pagina_web = None
    validar_url_web = None
    _IMPORT_ERROR = exc
else:
    _IMPORT_ERROR = None

_STATUS_PREFIX = "__ALFRED_STATUS__::"
_MAX_TOPICOS = max(1, int(os.environ.get("ALFRED_PESQUISA_MAX_TOPICOS", "10")))
_MAX_FONTES_POR_TOPICO = max(1, int(os.environ.get("ALFRED_PESQUISA_FONTES", "4")))
_MAX_LEITURAS_POR_TOPICO = max(1, int(os.environ.get("ALFRED_PESQUISA_LEITURAS", "2")))
_MAX_WORKERS = max(1, int(os.environ.get("ALFRED_PESQUISA_WORKERS", "5")))
_MODELO_ESTUDO = os.environ.get("ALFRED_MODELO_ESTUDO", "qwen2.5:3b")


def emitir_status(callback: Callable[[str], None] | None, estado: str, texto: str) -> None:
    if callback is None:
        return
    try:
        callback(f"{_STATUS_PREFIX}{estado}::{texto}")
    except Exception:
        pass


@dataclass(slots=True)
class Fonte:
    titulo: str
    url: str
    resumo_busca: str
    conteudo: str = ""
    dominio: str = ""

    def compactar(self, limite: int = 1800) -> str:
        conteudo = (self.conteudo or self.resumo_busca or "").strip()
        if len(conteudo) > limite:
            conteudo = conteudo[:limite].rstrip() + "…"
        return f"[{self.titulo}]\nURL: {self.url}\n{conteudo}"


def _normalizar_url(url: str) -> str:
    raw = (url or "").strip().rstrip(".,);]")
    if not raw:
        return ""
    return raw


def _dominio(url: str) -> str:
    try:
        return urlparse(url).netloc.lower()
    except Exception:
        return ""


def _extrair_urls(texto: str) -> list[str]:
    urls = re.findall(r"URL:\s*(https?://\S+)", texto or "")
    vistos: set[str] = set()
    saida: list[str] = []
    for url in urls:
        url = _normalizar_url(url)
        if not url or url in vistos:
            continue
        if validar_url_web is not None:
            try:
                ok, _, normalizada = validar_url_web(url)
                if not ok:
                    continue
                url = normalizada
            except Exception:
                continue
        vistos.add(url)
        saida.append(url)
    return saida


def _extrair_titulos_busca(texto: str) -> dict[str, str]:
    """Mapeia URL -> título/resumo rudimentar a partir da saída existente."""
    itens: dict[str, str] = {}
    if not texto:
        return itens
    for bloco in re.split(r"\n(?=\d+\. )", texto):
        m_url = re.search(r"URL:\s*(https?://\S+)", bloco)
        if not m_url:
            continue
        url = _normalizar_url(m_url.group(1))
        m_titulo = re.search(r"^\d+\.\s*(.+)$", bloco, re.MULTILINE)
        itens[url] = (m_titulo.group(1).strip() if m_titulo else "Fonte web")
    return itens


def _resolver_topicos_numerados(texto: str) -> list[str]:
    padrao = re.compile(r"^\s*(?:\d+|[•*-])\s*\.?\s*(.+?)\s*$", re.MULTILINE)
    encontrados: list[str] = []
    for m in padrao.finditer(texto or ""):
        item = (m.group(1) or "").strip()
        if item:
            encontrados.append(item)
    return encontrados


def resolver_topicos_pesquisa(mensagem: str, historico: Iterable[dict[str, Any]] | None = None) -> list[str]:
    """Resolve pedidos como 'estude esses assuntos' usando a lista anterior do chat."""
    texto = (mensagem or "").strip()
    lower = texto.lower()
    topicos = _resolver_topicos_numerados(texto)
    referencias_anteriores = (
        "esses assuntos", "esses tópicos", "esses topicos", "esses temas",
        "assuntos acima", "tópicos acima", "topicos acima", "lista acima",
        "lista anterior", "os assuntos", "os tópicos", "os topicos",
    )
    if not topicos and any(r in lower for r in referencias_anteriores):
        hist = list(historico or [])
        for item in reversed(hist):
            if str(item.get("role", "")).lower() != "assistant":
                continue
            topicos = _resolver_topicos_numerados(str(item.get("content") or ""))
            if topicos:
                break

    if not topicos:
        # Remove preâmbulos comuns e mantém a intenção principal.
        tema = texto
        tema = re.sub(r"^\s*(?:por favor,?\s*)?(?:pesquise|pesquisar|pesquisa|busque|buscar|investigue|estude|estudar)\s+", "", tema, flags=re.I)
        tema = re.sub(r"\b(?:na|pela|pela)\s+internet\b", "", tema, flags=re.I)
        tema = re.sub(r"\b(?:para|com o objetivo de|para poder)\s+(?:aprimorar|melhorar|expandir).*?$", "", tema, flags=re.I)
        tema = tema.strip(" .,:;-\n")
        if tema:
            topicos = [tema]

    # Remove duplicatas e itens vazios sem perder ordem.
    saida: list[str] = []
    vistos: set[str] = set()
    for item in topicos[:_MAX_TOPICOS]:
        item = re.sub(r"\s+", " ", str(item)).strip(" .,:;-\n")
        if not item:
            continue
        chave = item.casefold()
        if chave in vistos:
            continue
        vistos.add(chave)
        saida.append(item)
    return saida


def _pesquisar_topico(tema: str) -> tuple[str, str, list[Fonte]]:
    if _IMPORT_ERROR is not None or pesquisar_internet is None or ler_pagina_web is None:
        raise RuntimeError(f"Camada web indisponível: {_IMPORT_ERROR}")

    consulta = pesquisar_internet(tema, max_resultados=_MAX_FONTES_POR_TOPICO)
    urls = _extrair_urls(consulta)[:_MAX_FONTES_POR_TOPICO]
    meta = _extrair_titulos_busca(consulta)
    fontes = [
        Fonte(
            titulo=meta.get(url, f"Fonte {idx}"),
            url=url,
            resumo_busca="",
            dominio=_dominio(url),
        )
        for idx, url in enumerate(urls, 1)
    ]

    selecionadas = fontes[:_MAX_LEITURAS_POR_TOPICO]
    if selecionadas:
        with ThreadPoolExecutor(max_workers=len(selecionadas)) as pool:
            futuros = {pool.submit(ler_pagina_web, f.url, 4200): f for f in selecionadas}
            for future in as_completed(futuros):
                fonte = futuros[future]
                try:
                    conteudo = str(future.result() or "")
                    fonte.conteudo = conteudo
                    if not fonte.titulo or fonte.titulo.startswith("Fonte "):
                        primeira = conteudo.splitlines()[0].strip() if conteudo else ""
                        if primeira:
                            fonte.titulo = primeira[:160]
                except Exception as exc:
                    fonte.conteudo = f"Falha ao ler a fonte: {exc}"

    return tema, consulta, fontes


def pesquisar_web_inteligente(consulta: str, max_resultados: int = 6) -> str:
    """Pesquisa, valida e lê fontes principais, retornando um briefing com evidências."""
    if _IMPORT_ERROR is not None:
        return f"ERRO: camada web indisponível: {_IMPORT_ERROR}"
    termo = (consulta or "").strip()
    if not termo:
        return "ERRO: consulta de pesquisa vazia."
    try:
        busca = pesquisar_internet(termo, max_resultados=max(1, min(int(max_resultados), 10)))
        urls = _extrair_urls(busca)
        fontes: list[Fonte] = []
        meta = _extrair_titulos_busca(busca)
        for idx, url in enumerate(urls[:4], 1):
            fontes.append(Fonte(meta.get(url, f"Fonte {idx}"), url, "", dominio=_dominio(url)))
        with ThreadPoolExecutor(max_workers=min(4, len(fontes))) if fontes else _NullPool() as pool:
            futuros = {pool.submit(ler_pagina_web, f.url, 3500): f for f in fontes}
            for fut in as_completed(futuros):
                f = futuros[fut]
                try:
                    f.conteudo = str(fut.result() or "")
                except Exception as exc:
                    f.conteudo = f"Falha ao ler fonte: {exc}"
        partes = [f"PESQUISA WEB: {termo}", "", busca.strip()]
        if fontes:
            partes.append("\n--- FONTES PRINCIPAIS LIDAS ---")
            partes.extend(f"\n{f.compactar()}" for f in fontes)
        return "\n".join(partes).strip()
    except Exception as exc:
        return f"ERRO: pesquisa web falhou: {exc}"


class _NullPool:
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False


def _sintetizar_topico(tema: str, fontes: list[Fonte]) -> str:
    base = "\n\n---\n\n".join(f.compactar(1500) for f in fontes[:_MAX_LEITURAS_POR_TOPICO])
    if ollama is None:
        return base[:3200]
    prompt = (
        "Você é o módulo de estudo do ALFRED.\n"
        "Resuma o que foi aprendido sobre o tópico com base apenas nas fontes abaixo.\n"
        "Separe em: Conceitos-chave, fatos importantes, aplicações e pontos que exigem verificação futura.\n"
        "Não invente dados e não diga que tem conhecimento prévio fora das fontes.\n\n"
        f"TÓPICO: {tema}\n\nFONTES:\n{base[:7000]}"
    )
    try:
        resp = ollama.chat(
            model=_MODELO_ESTUDO,
            messages=[{"role": "system", "content": "Você é um pesquisador local cuidadoso."}, {"role": "user", "content": prompt}],
            options={"temperature": 0.15, "num_ctx": 4096, "num_predict": 700},
            keep_alive=os.environ.get("ALFRED_ESTUDO_KEEP_ALIVE", "10m"),
        )
        msg = resp.get("message", {}) if isinstance(resp, dict) else getattr(resp, "message", {})
        texto = msg.get("content", "") if isinstance(msg, dict) else getattr(msg, "content", "")
        return str(texto or base[:3200]).strip()
    except Exception:
        return base[:3200]


def estudar_solicitacao(
    mensagem: str,
    historico: Iterable[dict[str, Any]] | None = None,
    on_status: Callable[[str], None] | None = None,
) -> str:
    """Executa pesquisa multi-tópico e registra os aprendizados no armazenamento existente."""
    topicos = resolver_topicos_pesquisa(mensagem, historico)
    if not topicos:
        return "Não consegui identificar quais assuntos deveriam ser pesquisados."

    emitir_status(on_status, "estruturando", f"Estruturando {len(topicos)} tópico(s) para estudo…")
    inicio = time.perf_counter()
    resultados: dict[str, tuple[str, str, list[Fonte]]] = {}

    def worker(tema: str):
        return _pesquisar_topico(tema)

    with ThreadPoolExecutor(max_workers=min(_MAX_WORKERS, len(topicos))) as pool:
        futuros = {pool.submit(worker, tema): tema for tema in topicos}
        for futuro in as_completed(futuros):
            tema = futuros[futuro]
            try:
                resultados[tema] = futuro.result()
                emitir_status(on_status, "pesquisando", f"Pesquisa concluída: {tema}")
            except Exception as exc:
                resultados[tema] = (tema, f"ERRO: {exc}", [])
                emitir_status(on_status, "erro", f"Falha ao pesquisar: {tema}")

    partes: list[str] = [
        "=== ESTUDO WEB DO ALFRED ===",
        f"Tópicos processados: {len(topicos)}",
        "",
    ]
    for tema in topicos:
        _, bruto, fontes = resultados.get(tema, (tema, "", []))
        emitir_status(on_status, "estruturando", f"Estruturando conhecimento: {tema}")
        sintese = _sintetizar_topico(tema, fontes)
        partes.append(f"## {tema}\n{sintese}")
        urls = [f.url for f in fontes if f.url]
        if urls:
            partes.append("Fontes: " + " | ".join(urls[:4]))
        # Persiste o aprendizado sem depender de uma API nova de banco.
        try:
            from ferramentas_alfred import registrar_pensamento_pesquisa
            registrar_pensamento_pesquisa(tema, sintese[:6000])
        except Exception:
            pass

    dur = time.perf_counter() - inicio
    emitir_status(on_status, "concluido", f"Estudo concluído em {dur:.1f}s")
    partes.append(f"\nTempo total de pesquisa/estudo: {dur:.2f}s")
    return "\n\n".join(partes)
