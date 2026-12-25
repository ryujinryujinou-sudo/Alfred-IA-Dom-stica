"""Camada web do ALFRED: busca, extração e proteção contra SSRF.

O ALFRED pode pesquisar livremente na internet, mas não deve ser usado para
acessar serviços locais, metadata endpoints ou redes privadas por meio de uma
URL controlada pelo prompt.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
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
_TTL_CACHE = max(60, int(os.environ.get("ALFRED_WEB_CACHE_TTL", "900")))
_MAX_HTML_BYTES = 2_500_000
_CACHE_ARQUIVO = Path(os.environ.get("ALFRED_WEB_CACHE_FILE", str(Path(__file__).resolve().parent.parent / "dados" / "cache_web.json")))
_CACHE_CARREGADO = False
_ULTIMO_SAVE_CACHE = 0.0


def _sanitizar_externo(texto: str) -> str:
    try:
        from seguranca_conteudo import sanitizar_conteudo_web
        return sanitizar_conteudo_web(texto, rotulo="conteúdo web")
    except Exception:
        return str(texto or "")


def _carregar_cache_disco() -> None:
    global _CACHE_CARREGADO
    if _CACHE_CARREGADO or os.environ.get("ALFRED_WEB_CACHE_PERSISTENTE", "1") == "0":
        _CACHE_CARREGADO = True
        return
    _CACHE_CARREGADO = True
    try:
        if not _CACHE_ARQUIVO.exists():
            return
        dados = json.loads(_CACHE_ARQUIVO.read_text(encoding="utf-8"))
        agora = time.time()
        if isinstance(dados, dict):
            for chave, item in dados.items():
                if isinstance(item, list) and len(item) == 2 and (agora - float(item[0])) < _TTL_CACHE:
                    _CACHE_WEB.setdefault(chave, (float(item[0]), item[1]))
    except Exception:
        pass


def _salvar_cache_disco() -> None:
    global _ULTIMO_SAVE_CACHE
    if os.environ.get("ALFRED_WEB_CACHE_PERSISTENTE", "1") == "0":
        return
    agora = time.time()
    if agora - _ULTIMO_SAVE_CACHE < 2.0:
        return
    _ULTIMO_SAVE_CACHE = agora
    try:
        _CACHE_ARQUIVO.parent.mkdir(parents=True, exist_ok=True)
        validos = {k: [ts, v] for k, (ts, v) in _CACHE_WEB.items() if (agora - ts) < _TTL_CACHE}
        temporario = _CACHE_ARQUIVO.with_suffix(".tmp")
        temporario.write_text(json.dumps(validos, ensure_ascii=False, default=str), encoding="utf-8")
        temporario.replace(_CACHE_ARQUIVO)
    except Exception:
        pass


def _get_cache(chave: str):
    with _LOCK_CACHE:
        _carregar_cache_disco()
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
        _salvar_cache_disco()


def _ip_publico(ip: str) -> bool:
    obj = ipaddress.ip_address(ip)
    return not (
        obj.is_private or obj.is_loopback or obj.is_link_local or obj.is_reserved
        or obj.is_multicast or obj.is_unspecified
    )


def validar_ip(ip: str) -> bool:
    """Valida endereços IPv4 e IPv6 usando a biblioteca padrão."""
    texto = str(ip or "").strip()
    if not texto:
        return False
    try:
        ipaddress.ip_address(texto)
        return True
    except ValueError:
        return False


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
                    links: list[tuple[str, str]] = []
                    try:
                        parser_links = _ExtratorTextoHTML()
                        parser_links.feed(bruto)
                        links = parser_links.links[:80]
                    except Exception:
                        links = []
                    return {
                        "texto": texto[:max_chars],
                        "titulo": str(obj.get("title") or ""),
                        "autor": str(obj.get("author") or ""),
                        "data": str(obj.get("date") or ""),
                        "site": str(obj.get("sitename") or ""),
                        "links": links,
                    }
        except Exception:
            pass
    parser = _ExtratorTextoHTML()
    parser.feed(bruto)
    texto = re.sub(r"\s+", " ", " ".join(parser.partes)).strip()
    return {"texto": texto[:max_chars], "titulo": "", "links": parser.links[:80]}


_STOPWORDS_BUSCA = {
    "a", "o", "as", "os", "um", "uma", "de", "do", "da", "dos", "das", "em", "no",
    "na", "nos", "nas", "por", "para", "com", "sem", "sobre", "que", "qual", "quais",
    "quem", "onde", "quando", "como", "porque", "porquê", "e", "ou", "é", "sao", "são",
    "ser", "estar", "está", "esta", "isso", "isto", "aquilo", "meu", "minha", "seu",
    "sua", "nao", "não", "sim", "mais", "menos", "muito", "pouco", "the", "of", "and",
    "to", "in", "is", "are", "for", "on", "what", "how", "why", "who",
}
_DOMINIOS_QUALIDADE = (
    "wikipedia.org", ".gov", ".edu", "docs.python.org", "developer.mozilla.org",
    "khanacademy.org", "brasilescola.uol.com.br", "mundoeducacao.uol.com.br",
    "todamateria.com.br", "infoescola.com", "sobiologia.com.br", "brasilescola.com",
    "support.google.com", "learn.microsoft.com", "stackoverflow.com", "github.com",
)
_DOMINIOS_RUIDO = ("pinterest.", "quora.com", "facebook.com", "instagram.com", "tiktok.com", "reddit.com")


def _normalizar_ascii(texto: str) -> str:
    import unicodedata

    base = unicodedata.normalize("NFKD", texto or "")
    base = "".join(ch for ch in base if not unicodedata.combining(ch))
    return base.lower()


def _tokens_relevancia(texto: str) -> set[str]:
    norm = _normalizar_ascii(texto)
    return {t for t in re.findall(r"[a-z0-9]{3,}", norm) if t not in _STOPWORDS_BUSCA}


def _dominio_url(url: str) -> str:
    try:
        return urllib.parse.urlsplit(url).netloc.lower()
    except Exception:
        return ""


def _score_resultado(item: dict[str, Any], tokens: set[str]) -> float:
    titulo = _normalizar_ascii(str(item.get("titulo") or ""))
    resumo = _normalizar_ascii(str(item.get("resumo") or ""))
    dominio = _dominio_url(str(item.get("url") or ""))
    score = 0.0
    for tok in tokens:
        if tok in titulo:
            score += 2.5
        elif tok in resumo:
            score += 1.0
        elif tok in _normalizar_ascii(dominio):
            score += 0.8
    if any(d in dominio for d in _DOMINIOS_QUALIDADE):
        score += 1.5
    if any(d in dominio for d in _DOMINIOS_RUIDO):
        score -= 2.0
    return score


def buscar_resultados_web(termo_busca: str, max_resultados: int = 6) -> list[dict[str, str]]:
    """Busca resultados estruturados, sem duplicatas, com cache curto."""
    termo = (termo_busca or "").strip()
    if not termo:
        return []
    max_resultados = max(1, min(int(max_resultados), 10))
    chave = f"resultados:{termo.lower()}:{max_resultados}"
    cached = _get_cache(chave)
    if cached is not None:
        return [dict(item) for item in cached]
    try:
        brutos: list[dict[str, Any]] = []
        with DDGS(timeout=float(os.environ.get("ALFRED_WEB_TIMEOUT", "5"))) as ddgs:
            for backend in ("auto", "bing,brave,duckduckgo"):
                try:
                    brutos = list(ddgs.text(termo, region="br-pt", max_results=max_resultados * 2, backend=backend))
                    if brutos:
                        break
                except Exception:
                    continue
        vistos: set[str] = set()
        saida: list[dict[str, str]] = []
        for r in brutos:
            url = str(r.get("href", "")).strip()
            if not url:
                continue
            chave_url = url.split("#", 1)[0].rstrip("/").lower()
            if chave_url in vistos:
                continue
            vistos.add(chave_url)
            saida.append({
                "titulo": re.sub(r"\s+", " ", str(r.get("title") or "Sem título")).strip(),
                "resumo": _sanitizar_externo(re.sub(r"\s+", " ", str(r.get("body") or "")).strip()),
                "url": url,
            })
            if len(saida) >= max_resultados:
                break
        _set_cache(chave, saida)
        return [dict(item) for item in saida]
    except Exception:
        return []


def pesquisar_internet(termo_busca: str, max_resultados: int = 6) -> str:
    termo = (termo_busca or "").strip()
    if not termo:
        return "Termo de busca vazio."
    resultados = buscar_resultados_web(termo, max_resultados=max_resultados)
    if not resultados:
        return f"Nenhum resultado encontrado para '{termo}'."
    linhas = []
    for i, r in enumerate(resultados, 1):
        linhas.append(
            f"{i}. {r.get('titulo', 'Sem título')}\n"
            f"   {str(r.get('resumo', '')).strip()}\n"
            f"   URL: {r.get('url', '')}"
        )
    return "Resultados da Web:\n" + "\n".join(linhas)


def pesquisar_noticias_web(tema: str, max_resultados: int = 6) -> str:
    chave = f"news:{tema.lower()}:{max_resultados}"
    cached = _get_cache(chave)
    if cached:
        return cached
    try:
        with DDGS(timeout=float(os.environ.get("ALFRED_WEB_TIMEOUT", "6"))) as ddgs:
            noticias = list(ddgs.news(tema, region="br-pt", max_results=max_resultados))
        if not noticias:
            return pesquisar_internet(tema, max_resultados)
        linhas = []
        for n in noticias:
            titulo = re.sub(r"\s+", " ", str(n.get("title") or "Sem título")).strip()
            corpo = re.sub(r"\s+", " ", str(n.get("body") or "")).strip()
            linhas.append(
                f"{len(linhas) + 1}. [{n.get('date', 'Recente')}] {titulo} "
                f"({n.get('source', 'Fonte')}): {corpo} | URL: {n.get('url', '')}"
            )
        saida = "Notícias recentes:\n" + "\n".join(linhas)
        _set_cache(chave, saida)
        return saida
    except Exception as exc:
        return f"Erro ao buscar notícias: {exc}"


def extrair_trechos_relevantes(texto: str, termo: str, max_chars: int = 1800, max_frases: int = 6) -> str:
    """Seleciona frases da fonte que mais respondem à consulta, preservando a ordem."""
    bruto = re.sub(r"\s+", " ", str(texto or "")).strip()
    if not bruto:
        return ""
    # Remove cabeçalhos técnicos do extrator de página.
    bruto = re.sub(r"^Conteúdo extraído de \S+:\s*", "", bruto)
    frases = [f.strip() for f in re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-Ý0-9])", bruto) if len(f.strip()) >= 30]
    if not frases:
        frases = [bruto]
    tokens = _tokens_relevancia(termo)
    if not tokens:
        return " ".join(frases[:max_frases])[:max_chars]
    pontuadas: list[tuple[float, int, str]] = []
    for idx, frase in enumerate(frases[:400]):
        norm = _normalizar_ascii(frase)
        hits = {t for t in tokens if t in norm}
        score = float(len(hits))
        if any(p in norm for p in ("significa", "consiste", "definicao", "definição", "e um", "e uma", "sao ", "são ", "porque", "portanto", "formula", "fórmula")):
            score += 0.5
        if score > 0:
            pontuadas.append((score, idx, frase))
    if not pontuadas:
        return " ".join(frases[:2])[:max_chars]
    top = sorted(pontuadas, key=lambda item: (-item[0], item[1]))[:max_frases]
    top.sort(key=lambda item: item[1])
    saida = ""
    for _, _, frase in top:
        if len(saida) + len(frase) + 1 > max_chars:
            break
        saida = f"{saida} {frase}".strip()
    if len(saida) < 120:
        saida = (saida + " " + frases[0]).strip()
    return saida[:max_chars]


def _registrar_site_rotina(url: str) -> None:
    try:
        try:
            from personalidade import usuario_ativo
            from rotina_alfred import registrar_uso_site
        except Exception:
            from nucleo.personalidade import usuario_ativo
            from nucleo.rotina_alfred import registrar_uso_site
        uid = usuario_ativo()
        if uid:
            registrar_uso_site(url, uid)
    except Exception:
        pass


def baixar_texto_seguro(
    url: str,
    *,
    max_bytes: int = 1_000_000,
    tipos_permitidos: tuple[str, ...] = ("text/calendar", "text/plain", "application/ics"),
) -> str:
    """Baixa conteúdo textual de uma URL validada contra SSRF, incluindo redirects."""
    ok, motivo, url_limpa = validar_url_web(url)
    if not ok:
        raise ValueError(f"ERRO DE SEGURANÇA: {motivo}")
    limite = max(1024, min(int(max_bytes), _MAX_HTML_BYTES))
    try:
        req = urllib.request.Request(
            url_limpa,
            headers={
                "User-Agent": "ALFRED-NETRUNNER/13.1 (+local assistant)",
                "Accept": "text/calendar,text/plain,application/ics,*/*;q=0.2",
            },
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            final_url = resp.geturl()
            ok_final, motivo_final, _ = validar_url_web(final_url)
            if not ok_final:
                raise ValueError(f"ERRO DE SEGURANÇA: redirecionamento bloqueado: {motivo_final}")
            content_type = (resp.headers.get("Content-Type") or "").lower()
            if content_type and not any(t in content_type for t in (*tipos_permitidos, "application/octet-stream")):
                raise ValueError(f"Conteúdo não textual permitido: {content_type}")
            tamanho = int(resp.headers.get("Content-Length") or 0)
            if tamanho > limite:
                raise ValueError(f"Conteúdo excede o limite de {limite} bytes.")
            chunks: list[bytes] = []
            total = 0
            while total < limite:
                chunk = resp.read(min(65536, limite - total))
                if not chunk:
                    break
                chunks.append(chunk)
                total += len(chunk)
            charset = resp.headers.get_content_charset() or "utf-8"
            return b"".join(chunks).decode(charset, errors="replace")
    except ValueError:
        raise
    except Exception as exc:
        raise RuntimeError(f"Erro ao baixar '{url_limpa}': {exc}") from exc


def baixar_texto_ics_seguro(url: str) -> str:
    return baixar_texto_seguro(url)


def _baixar_html_validado(url_limpa: str) -> tuple[bool, str, str, str]:
    """Baixa HTML de uma URL já validada, aplicando limites e checagem de redirect."""
    try:
        req = urllib.request.Request(
            url_limpa,
            headers={
                "User-Agent": "ALFRED-NETRUNNER/13.1 (+local assistant)",
                "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.5",
                "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
            },
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            final_url = resp.geturl()
            ok_final, motivo_final, _ = validar_url_web(final_url)
            if not ok_final:
                return False, "", "", f"ERRO DE SEGURANÇA: redirecionamento bloqueado: {motivo_final}"
            content_type = (resp.headers.get("Content-Type") or "").lower()
            if not any(t in content_type for t in ("text/html", "application/xhtml", "text/plain", "application/xml")):
                return False, "", "", f"Conteúdo não textual não extraído: {content_type or 'tipo desconhecido'}"
            tamanho = int(resp.headers.get("Content-Length") or 0)
            if tamanho > _MAX_HTML_BYTES:
                return False, "", "", "Página excede o limite de 2,5 MB para extração segura."
            chunks = []; total = 0
            while total < _MAX_HTML_BYTES:
                chunk = resp.read(min(65536, _MAX_HTML_BYTES - total))
                if not chunk:
                    break
                chunks.append(chunk); total += len(chunk)
            charset = resp.headers.get_content_charset() or "utf-8"
            html = b"".join(chunks).decode(charset, errors="ignore")
        return True, final_url, html, ""
    except Exception as exc:
        return False, "", "", f"Erro ao acessar página '{url_limpa}': {exc}"


def ler_pagina_web(url: str, max_chars: int = 12000) -> str:
    ok, motivo, url_limpa = validar_url_web(url)
    if not ok:
        return f"ERRO DE SEGURANÇA: {motivo}"
    chave = f"url:{url_limpa}:{max_chars}"
    cached = _get_cache(chave)
    if cached:
        return cached
    ok_html, final_url, html, erro = _baixar_html_validado(url_limpa)
    if not ok_html:
        return erro
    _registrar_site_rotina(final_url)
    try:
        dados = extrair_texto_html(html, max_chars=max_chars)
        if not dados["texto"]:
            return f"Página '{url_limpa}' acessada, mas sem texto legível."
        meta = []
        for k, label in (("titulo", "Título"), ("autor", "Autor"), ("data", "Data"), ("site", "Site")):
            if dados.get(k): meta.append(f"{label}: {dados[k]}")
        texto_limpo = _sanitizar_externo(dados["texto"][:max_chars])
        saida = f"Conteúdo extraído de {final_url}:\n" + (" | ".join(meta) + "\n\n" if meta else "\n") + texto_limpo
        _set_cache(chave, saida)
        return saida
    except Exception as exc:
        return f"Erro ao acessar página '{url_limpa}': {exc}"


def navegar_pagina_web(url: str, max_chars: int = 6000, max_links: int = 12) -> str:
    """Abre uma página com validação SSRF e devolve texto principal e links navegáveis."""
    ok, motivo, url_limpa = validar_url_web(url)
    if not ok:
        return f"ERRO DE SEGURANÇA: {motivo}"
    limite_links = max(1, min(int(max_links), 30))
    chave = f"nav:{url_limpa}:{max_chars}:{limite_links}"
    cached = _get_cache(chave)
    if cached:
        return cached
    ok_html, final_url, html, erro = _baixar_html_validado(url_limpa)
    if not ok_html:
        return erro
    _registrar_site_rotina(final_url)
    try:
        dados = extrair_texto_html(html, max_chars=max_chars)
        texto = _sanitizar_externo(str(dados.get("texto") or "")[:max_chars])
        links_saida: list[tuple[str, str]] = []
        vistos: set[str] = set()
        for rotulo, href in dados.get("links", []) or []:
            href_txt = str(href or "").strip()
            if not href_txt or href_txt.startswith(("#", "javascript:", "mailto:", "tel:", "data:")):
                continue
            absoluto = urllib.parse.urljoin(final_url, href_txt)
            partes = urllib.parse.urlsplit(absoluto)
            if partes.scheme not in {"http", "https"} or not partes.hostname:
                continue
            host = partes.hostname.rstrip(".").lower()
            if host in {"localhost", "localhost.localdomain"} or host.endswith(".localhost"):
                continue
            chave_link = absoluto.split("#", 1)[0].rstrip("/").lower()
            if chave_link in vistos:
                continue
            vistos.add(chave_link)
            rotulo_limpo = _sanitizar_externo(re.sub(r"\s+", " ", str(rotulo or "")).strip())[:120]
            links_saida.append((rotulo_limpo or partes.hostname, absoluto))
            if len(links_saida) >= limite_links:
                break
        partes_saida = [f"NAVEGAÇÃO WEB: {final_url}"]
        meta = []
        for k, label in (("titulo", "Título"), ("autor", "Autor"), ("data", "Data"), ("site", "Site")):
            if dados.get(k):
                meta.append(f"{label}: {_sanitizar_externo(str(dados[k]))[:180]}")
        if meta:
            partes_saida.append(" | ".join(meta))
        if texto:
            partes_saida.append("Texto principal:\n" + texto)
        else:
            partes_saida.append("A página foi acessada, mas não continha texto principal legível.")
        if links_saida:
            linhas_links = [f"- {rotulo} -> {link}" for rotulo, link in links_saida]
            partes_saida.append("Links encontrados:\n" + "\n".join(linhas_links))
        else:
            partes_saida.append("Nenhum link interno relevante encontrado.")
        saida = "\n\n".join(partes_saida)
        _set_cache(chave, saida)
        return saida
    except Exception as exc:
        return f"Erro ao navegar pela página '{url_limpa}': {exc}"


def buscar_informacao(query: str, max_resultados: int = 5, aprofundar: bool = True) -> dict[str, Any]:
    """Busca informações na web usando a camada segura (DDGS, cache e SSRF)."""
    termo = str(query or "").strip()
    if not termo:
        return {
            "ok": False, "consulta": "", "resultados": [], "fontes": [], "resumo": "",
            "erro": "Consulta vazia.",
        }
    max_resultados = max(1, min(int(max_resultados), 10))
    chave = f"info:{termo.lower()}:{max_resultados}:{int(bool(aprofundar))}"
    cached = _get_cache(chave)
    if cached is not None:
        return {
            **cached,
            "resultados": [dict(r) for r in cached.get("resultados", [])],
            "fontes": [dict(f) for f in cached.get("fontes", [])],
        }
    resultados = buscar_resultados_web(termo, max_resultados=max_resultados)
    if not resultados:
        saida = {
            "ok": False, "consulta": termo, "resultados": [], "fontes": [],
            "resumo": "", "erro": f"Nenhum resultado encontrado para '{termo}'.",
        }
        _set_cache(chave, saida)
        return saida
    if aprofundar:
        resumo = pesquisar_e_aprofundar(termo)
    else:
        linhas = []
        for i, r in enumerate(resultados, 1):
            linhas.append(
                f"{i}. {r.get('titulo', 'Sem título')}\n"
                f"   {str(r.get('resumo', '')).strip()}\n"
                f"   URL: {r.get('url', '')}"
            )
        resumo = "Resultados da Web:\n" + "\n".join(linhas)
    fontes = [
        {
            "titulo": str(r.get("titulo") or _dominio_url(str(r.get("url") or ""))),
            "url": str(r.get("url") or ""),
            "dominio": _dominio_url(str(r.get("url") or "")),
        }
        for r in resultados
    ]
    saida = {
        "ok": True,
        "consulta": termo,
        "resultados": [dict(r) for r in resultados],
        "fontes": fontes,
        "resumo": _sanitizar_externo(str(resumo or "")),
        "erro": "",
    }
    _set_cache(chave, saida)
    return {**saida, "resultados": [dict(r) for r in saida["resultados"]], "fontes": [dict(f) for f in saida["fontes"]]}


def pesquisar_e_aprofundar(tema: str) -> str:
    """Busca, ranqueia fontes confiáveis, lê páginas em paralelo e extrai os trechos mais relevantes."""
    termo = (tema or "").strip()
    if not termo:
        return "Termo de busca vazio."
    max_resultados = max(1, min(int(os.environ.get("ALFRED_RESEARCH_RESULTS", "6")), 10))
    resultados = buscar_resultados_web(termo, max_resultados=max_resultados)
    if not resultados:
        return f"Nenhum resultado encontrado para '{termo}'."

    tokens = _tokens_relevancia(termo)
    ranqueados = sorted(resultados, key=lambda item: _score_resultado(item, tokens), reverse=True)

    max_paginas = max(0, min(int(os.environ.get("ALFRED_RESEARCH_PAGES", "4")), 6))
    selecionados: list[tuple[int, dict[str, Any], str]] = []
    dominios_usados: dict[str, int] = {}
    for idx, item in enumerate(ranqueados, 1):
        ok, _, normalizada = validar_url_web(str(item.get("url") or "").rstrip(".,);]"))
        if not ok or not normalizada:
            continue
        dom = _dominio_url(normalizada)
        if dominios_usados.get(dom, 0) >= 2:
            continue
        if any(normalizada.lower() == existente.lower() for _, _, existente in selecionados):
            continue
        selecionados.append((idx, {**item, "url": normalizada}, normalizada))
        dominios_usados[dom] = dominios_usados.get(dom, 0) + 1
        if len(selecionados) >= max_paginas:
            break

    deadline = float(os.environ.get("ALFRED_RESEARCH_DEADLINE_S", "8"))
    chars_pagina = int(os.environ.get("ALFRED_RESEARCH_PAGE_CHARS", "6000"))
    trechos_por_indice: dict[int, str] = {}
    if selecionados:
        pool = ThreadPoolExecutor(max_workers=min(4, len(selecionados)))
        futuros = {pool.submit(ler_pagina_web, url, chars_pagina): (idx, titulo) for idx, item, url in selecionados for titulo in [item.get("titulo", "Fonte")]}
        try:
            for fut in as_completed(futuros, timeout=deadline):
                idx, _titulo = futuros[fut]
                try:
                    res = str(fut.result() or "")
                except Exception:
                    continue
                if not res or res.startswith("ERRO DE SEGURANÇA") or res.startswith("Erro ao acessar"):
                    continue
                trecho = extrair_trechos_relevantes(res, termo, max_chars=int(os.environ.get("ALFRED_RESEARCH_EXCERPT_CHARS", "1700")))
                if trecho:
                    trechos_por_indice[idx] = trecho
        except Exception:
            pass
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    linhas = [f"RESULTADOS DA WEB PARA: {termo}", ""]
    for idx, item in enumerate(ranqueados, 1):
        linhas.append(
            f"{idx}. {item.get('titulo', 'Sem título')}\n"
            f"   {str(item.get('resumo', ''))[:350]}\n"
            f"   URL: {item.get('url', '')}"
        )
    if trechos_por_indice:
        linhas.append("")
        linhas.append("TRECHOS RELEVANTES DAS FONTES:")
        for idx, item, _url in selecionados:
            trecho = trechos_por_indice.get(idx)
            if not trecho:
                continue
            linhas.append(f"[{idx}] {item.get('titulo', 'Fonte')}\nURL: {item.get('url', '')}\n{trecho}")
    saida = "\n".join(linhas)
    limite = max(2500, int(os.environ.get("ALFRED_RESEARCH_MAX_CHARS", "8000")))
    if len(saida) > limite:
        saida = saida[:limite].rstrip() + "\n[fontes truncadas pelo limite de contexto]"
    return saida
