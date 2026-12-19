"""Camada web do ALFRED: busca, extração e proteção contra SSRF.

O ALFRED pode pesquisar livremente na internet, mas não deve ser usado para
acessar serviços locais, metadata endpoints ou redes privadas por meio de uma
URL controlada pelo prompt.
"""
from __future__ import annotations

import ipaddress
import re
import socket
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser
from typing import Any

from ddgs import DDGS

try:
    import trafilatura
except Exception:
    trafilatura = None

_CACHE_WEB: dict[str, tuple[float, Any]] = {}
_LOCK_CACHE = threading.Lock()
_TTL_CACHE = 900
_MAX_HTML_BYTES = 2_500_000


def _get_cache(chave: str):
    with _LOCK_CACHE:
        item = _CACHE_WEB.get(chave)
        if item and (time.time() - item[0]) < _TTL_CACHE:
            return item[1]
    return None


def _set_cache(chave: str, valor: Any):
    with _LOCK_CACHE:
        if len(_CACHE_WEB) > 200:
            antigos = sorted(_CACHE_WEB.items(), key=lambda x: x[1][0])[:40]
            for k, _ in antigos:
                _CACHE_WEB.pop(k, None)
        _CACHE_WEB[chave] = (time.time(), valor)


def _ip_publico(ip: str) -> bool:
    obj = ipaddress.ip_address(ip)
    return not (
        obj.is_private or obj.is_loopback or obj.is_link_local or obj.is_reserved
        or obj.is_multicast or obj.is_unspecified
    )


def validar_url_web(url: str) -> tuple[bool, str, str]:
    """Valida http/https e bloqueia destinos locais/privados para evitar SSRF."""
    raw = (url or "").strip()
    if not raw:
        return False, "URL vazia.", ""
    if not raw.startswith(("http://", "https://")):
        raw = "https://" + raw
    try:
        parsed = urllib.parse.urlsplit(raw)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return False, "Apenas URLs http/https são permitidas.", ""
        if parsed.username or parsed.password:
            return False, "URLs com credenciais embutidas são bloqueadas.", ""
        host = parsed.hostname.rstrip(".").lower()
        if host in {"localhost", "localhost.localdomain"} or host.endswith(".localhost"):
            return False, "Destino local bloqueado pela política SSRF.", ""
        try:
            infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
            ips = {info[4][0] for info in infos}
        except socket.gaierror:
            return False, f"Não foi possível resolver o host '{host}'.", ""
        if not ips or any(not _ip_publico(ip) for ip in ips):
            return False, "Destino privado/local bloqueado pela política SSRF.", ""
        return True, "OK", urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path or "/", parsed.query, ""))
    except ValueError as exc:
        return False, f"URL inválida: {exc}", ""


class _ExtratorTextoHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._profundidade_ignorada = 0
        self.partes: list[str] = []
        self.links: list[tuple[str, str]] = []
        self._link_atual: str | None = None
        self._link_texto: list[str] = []

    def handle_starttag(self, tag, attrs):
        attrs_map = dict(attrs)
        if tag in {"script", "style", "nav", "footer", "header", "noscript", "svg", "iframe", "form"}:
            self._profundidade_ignorada += 1
        if tag == "a" and self._profundidade_ignorada == 0:
            href = attrs_map.get("href", "")
            if href:
                self._link_atual = href
                self._link_texto = []

    def handle_endtag(self, tag):
        if tag == "a" and self._link_atual:
            texto = re.sub(r"\s+", " ", " ".join(self._link_texto)).strip()
            if texto:
                self.links.append((texto[:180], self._link_atual))
            self._link_atual = None
            self._link_texto = []
        if tag in {"script", "style", "nav", "footer", "header", "noscript", "svg", "iframe", "form"} and self._profundidade_ignorada:
            self._profundidade_ignorada -= 1

    def handle_data(self, data):
        if self._profundidade_ignorada == 0:
            txt = data.strip()
            if txt:
                self.partes.append(txt)
                if self._link_atual:
                    self._link_texto.append(txt)


def extrair_texto_html(html: str, max_chars: int = 12000) -> dict[str, Any]:
    bruto = html or ""
    if not bruto:
        return {"texto": "", "titulo": "", "links": []}
    if trafilatura is not None:
        try:
            dados = trafilatura.extract(
                bruto,
                output_format="json",
                with_metadata=True,
                include_links=True,
                favor_precision=True,
            )
            if dados:
                import json
                obj = json.loads(dados) if isinstance(dados, str) else dados
                texto = re.sub(r"\s+", " ", str(obj.get("text") or "")).strip()
                if texto:
                    return {
                        "texto": texto[:max_chars],
                        "titulo": str(obj.get("title") or ""),
                        "autor": str(obj.get("author") or ""),
                        "data": str(obj.get("date") or ""),
                        "site": str(obj.get("sitename") or ""),
                        "links": [],
                    }
        except Exception:
            pass
    parser = _ExtratorTextoHTML()
    parser.feed(bruto)
    texto = re.sub(r"\s+", " ", " ".join(parser.partes)).strip()
    return {"texto": texto[:max_chars], "titulo": "", "links": parser.links[:80]}


def pesquisar_internet(termo_busca: str, max_resultados: int = 6) -> str:
    termo = (termo_busca or "").strip()
    if not termo:
        return "Termo de busca vazio."
    max_resultados = max(1, min(int(max_resultados), 10))
    chave = f"web:{termo.lower()}:{max_resultados}"
    cached = _get_cache(chave)
    if cached:
        return cached
    try:
        resultados = []
        with DDGS(timeout=8) as ddgs:
            for backend in ("auto", "bing,brave,duckduckgo"):
                try:
                    resultados = list(ddgs.text(termo, region="br-pt", max_results=max_resultados, backend=backend))
                    if resultados:
                        break
                except Exception:
                    continue
        if not resultados:
            return f"Nenhum resultado encontrado para '{termo}'."
        vistos = set(); linhas = []
        for i, r in enumerate(resultados, 1):
            url = str(r.get("href", "")).strip()
            if not url or url in vistos:
                continue
            vistos.add(url)
            linhas.append(f"{i}. {r.get('title', 'Sem título')}\n   {str(r.get('body', '')).strip()}\n   URL: {url}")
        saida = "Resultados da Web:\n" + "\n".join(linhas)
        _set_cache(chave, saida)
        return saida
    except Exception as exc:
        return f"Erro ao pesquisar na internet: {exc}"


def pesquisar_noticias_web(tema: str, max_resultados: int = 6) -> str:
    chave = f"news:{tema.lower()}:{max_resultados}"
    cached = _get_cache(chave)
    if cached:
        return cached
    try:
        with DDGS(timeout=8) as ddgs:
            noticias = list(ddgs.news(tema, region="br-pt", max_results=max_resultados))
        if not noticias:
            return pesquisar_internet(f"notícias {tema}", max_resultados)
        linhas = [
            f"- [{n.get('date', 'Recente')}] {n.get('title')} ({n.get('source', 'Fonte')}): {n.get('body', '')} | {n.get('url', '')}"
            for n in noticias
        ]
        saida = "Notícias recentes:\n" + "\n".join(linhas)
        _set_cache(chave, saida)
        return saida
    except Exception as exc:
        return f"Erro ao buscar notícias: {exc}"


def ler_pagina_web(url: str, max_chars: int = 12000) -> str:
    ok, motivo, url_limpa = validar_url_web(url)
    if not ok:
        return f"ERRO DE SEGURANÇA: {motivo}"
    chave = f"url:{url_limpa}:{max_chars}"
    cached = _get_cache(chave)
    if cached:
        return cached
    try:
        req = urllib.request.Request(
            url_limpa,
            headers={
                "User-Agent": "ALFRED-NETRUNNER/5.0 (+local assistant)",
                "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.5",
                "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
            },
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            final_url = resp.geturl()
            ok_final, motivo_final, _ = validar_url_web(final_url)
            if not ok_final:
                return f"ERRO DE SEGURANÇA: redirecionamento bloqueado: {motivo_final}"
            content_type = (resp.headers.get("Content-Type") or "").lower()
            if not any(t in content_type for t in ("text/html", "application/xhtml", "text/plain", "application/xml")):
                return f"Conteúdo não textual não extraído: {content_type or 'tipo desconhecido'}"
            tamanho = int(resp.headers.get("Content-Length") or 0)
            if tamanho > _MAX_HTML_BYTES:
                return "Página excede o limite de 2,5 MB para extração segura."
            chunks = []; total = 0
            while total < _MAX_HTML_BYTES:
                chunk = resp.read(min(65536, _MAX_HTML_BYTES - total))
                if not chunk: break
                chunks.append(chunk); total += len(chunk)
            charset = resp.headers.get_content_charset() or "utf-8"
            html = b"".join(chunks).decode(charset, errors="ignore")
        dados = extrair_texto_html(html, max_chars=max_chars)
        if not dados["texto"]:
            return f"Página '{url_limpa}' acessada, mas sem texto legível."
        meta = []
        for k, label in (("titulo", "Título"), ("autor", "Autor"), ("data", "Data"), ("site", "Site")):
            if dados.get(k): meta.append(f"{label}: {dados[k]}")
        saida = f"Conteúdo extraído de {final_url}:\n" + (" | ".join(meta) + "\n\n" if meta else "\n") + dados["texto"][:max_chars]
        _set_cache(chave, saida)
        return saida
    except Exception as exc:
        return f"Erro ao acessar página '{url_limpa}': {exc}"


def pesquisar_e_aprofundar(tema: str) -> str:
    """Pesquisa até 4 resultados, filtra URLs inseguras e lê as 3 melhores fontes em paralelo."""
    busca = pesquisar_internet(tema, max_resultados=6)
    urls = re.findall(r"URL:\s*(https?://\S+)", busca)
    urls_seguras = []
    for url in urls:
        ok, _, normalizada = validar_url_web(url.rstrip(".,)"))
        if ok and normalizada and normalizada not in urls_seguras:
            urls_seguras.append(normalizada)
        if len(urls_seguras) >= 3:
            break
    if not urls_seguras:
        return busca
    trechos = []
    with ThreadPoolExecutor(max_workers=min(3, len(urls_seguras))) as pool:
        futuros = {pool.submit(ler_pagina_web, u, 4500): u for u in urls_seguras}
        for fut in as_completed(futuros):
            try:
                res = fut.result()
                if res and not res.startswith("ERRO DE SEGURANÇA") and not res.startswith("Erro ao acessar"):
                    trechos.append(res)
            except Exception:
                continue
    conteudo = "\n\n--- FONTE ---\n".join(trechos)
    return f"{busca}\n\n--- LEITURA PROFUNDA DAS FONTES PRINCIPAIS ---\n{conteudo[:13500]}"
