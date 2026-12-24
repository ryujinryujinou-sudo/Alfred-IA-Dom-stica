"""Pesquisa web inteligente do ALFRED v13.0.

Camada dedicada para pesquisa orientada a evidências. Usa a infraestrutura web existente
quando disponível e adiciona resolução de tópicos, leitura paralela, síntese opcional e
persistência de aprendizados.
"""
from __future__ import annotations

import os
import re
import threading
import time
from datetime import datetime
from pathlib import Path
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
        pesquisar_e_aprofundar,
        ler_pagina_web,
        validar_url_web,
    )
except Exception as exc:  # pragma: no cover - integração local
    pesquisar_internet = None
    pesquisar_noticias_web = None
    pesquisar_e_aprofundar = None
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
_MODELO_ESTUDO = os.environ.get("ALFRED_MODELO_ESTUDO", "").strip()


def resolver_modelo_estudo() -> str:
    """Escolhe um modelo realmente instalado para a síntese dos estudos."""
    if _MODELO_ESTUDO:
        return _MODELO_ESTUDO
    try:
        from latencia_alfred import _resolver_modelo_rapido
        modelo = _resolver_modelo_rapido()
        if modelo:
            return str(modelo)
    except Exception:
        pass
    try:
        from ferramentas_alfred import MODELO_TEXTO
        if MODELO_TEXTO:
            return str(MODELO_TEXTO)
    except Exception:
        pass
    return "qwen2.5-coder:7b"


def salvar_relatorio_pesquisa(tema: str, conteudo: str, fontes: Any = None) -> str:
    """Salva um relatório Markdown com fontes em dados/relatorios e retorna o caminho."""
    import unicodedata

    titulo = (tema or "pesquisa").strip() or "pesquisa"
    corpo = (conteudo or "").strip()
    if isinstance(fontes, (list, tuple, set)):
        lista_fontes = [str(f).strip() for f in fontes if str(f).strip()]
    else:
        bruto = str(fontes or "")
        urls = re.findall(r"https?://[^\s|)\]>\"']+", bruto)
        if urls:
            lista_fontes = urls
        else:
            lista_fontes = [p.strip() for p in re.split(r"[\n|,]+", bruto) if p.strip()]
    vistos: set[str] = set()
    fontes_unicas: list[str] = []
    for f in lista_fontes:
        if f not in vistos:
            vistos.add(f)
            fontes_unicas.append(f)

    try:
        from caminhos_alfred import PASTA_DADOS
        pasta_padrao = PASTA_DADOS / "relatorios"
    except Exception:
        pasta_padrao = Path(__file__).resolve().parent.parent / "dados" / "relatorios"
    pasta = Path(os.environ.get("ALFRED_RELATORIOS_DIR", str(pasta_padrao))).expanduser()
    pasta.mkdir(parents=True, exist_ok=True)

    base = unicodedata.normalize("NFKD", titulo)
    base = "".join(ch for ch in base if not unicodedata.combining(ch))
    slug = re.sub(r"[^0-9A-Za-z]+", "_", base).strip("_")[:60] or "relatorio"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    destino = pasta / f"{stamp}_{slug}.md"
    agora = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    linhas = [
        f"# Relatório de Pesquisa: {titulo}",
        "",
        f"- Gerado em: {agora}",
        "- Sistema: A.L.F.R.E.D. / NETRUNNER OS",
        "",
        "## Conteúdo",
        "",
        corpo or "(sem conteúdo)",
    ]
    if fontes_unicas:
        linhas.extend(["", "## Fontes citadas", ""])
        for fonte in fontes_unicas[:40]:
            if re.match(r"^https?://", fonte, re.I):
                rotulo = urlparse(fonte).netloc or fonte
                linhas.append(f"- [{rotulo}]({fonte})")
            else:
                linhas.append(f"- {fonte}")
    destino.write_text("\n".join(linhas).strip() + "\n", encoding="utf-8")
    return str(destino.resolve())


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


def _limpar_resposta_voz(texto: str) -> str:
    t = str(texto or "")
    t = re.sub(r"```.*?```", " ", t, flags=re.S)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", t)
    t = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1", t)
    t = re.sub(r"https?://\S+", " ", t)
    t = re.sub(r"^\s{0,3}#{1,6}\s*", "", t, flags=re.M)
    t = re.sub(r"^\s*[-*•]\s+", "", t, flags=re.M)
    t = re.sub(r"[*_`>#]+", "", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def _fontes_do_material(material: str) -> list[dict[str, str]]:
    fontes: list[dict[str, str]] = []
    vistos: set[str] = set()
    texto = str(material or "")
    # Formato numerado da busca: "1. Título\n   resumo\n   URL: ..."
    for bloco in re.split(r"\n(?=\d+\. )", texto):
        m_url = re.search(r"URL:\s*(https?://[^\s|]+)", bloco)
        if not m_url:
            continue
        url = m_url.group(1).rstrip(".,);]")
        chave = url.split("#", 1)[0].rstrip("/").lower()
        if chave in vistos:
            continue
        vistos.add(chave)
        m_titulo = re.search(r"^\s*\d+\.\s*(.+)$", bloco, re.M)
        titulo = (m_titulo.group(1).strip() if m_titulo else "") or _dominio(url)
        fontes.append({"titulo": titulo[:160], "url": url, "dominio": _dominio(url)})
    # Formato de notícias/linhas: "... | URL: ..." ou URLs soltas.
    if not fontes:
        for m in re.finditer(r"(https?://[^\s|)\]]+)", texto):
            url = m.group(1).rstrip(".,);]")
            chave = url.split("#", 1)[0].rstrip("/").lower()
            if chave in vistos:
                continue
            vistos.add(chave)
            fontes.append({"titulo": _dominio(url), "url": url, "dominio": _dominio(url)})
    return fontes[:8]


def _resposta_extrativa(consulta: str, material: str, fontes: list[dict[str, str]], para_voz: bool) -> str:
    trechos: list[str] = []
    for m in re.finditer(r"\n\s{2,}([^\n]{60,360})\n\s+URL:", material or ""):
        frase = re.sub(r"\s+", " ", m.group(1)).strip()
        if frase and frase not in trechos:
            trechos.append(frase)
        if len(trechos) >= 3:
            break
    if not trechos:
        bloco = re.search(r"TRECHOS RELEVANTES DAS FONTES:\s*(.+)$", material or "", flags=re.S)
        if bloco:
            for frase in re.split(r"(?<=[.!?])\s+", re.sub(r"URL:\s*\S+", "", bloco.group(1))):
                frase = re.sub(r"\s+", " ", frase).strip()
                if len(frase) >= 50 and not frase.startswith("["):
                    trechos.append(frase)
                if len(trechos) >= 3:
                    break
    if not trechos:
        for m in re.finditer(
            r"^\s*\d+\.\s+(?:\[[^\]]+\]\s+)?[^:\n]+:\s*(.+?)\s*\|\s*URL:\s*\S+",
            material or "",
            re.M,
        ):
            frase = re.sub(r"\s+", " ", m.group(1)).strip()
            if len(frase) >= 40 and frase not in trechos:
                trechos.append(frase)
            if len(trechos) >= 3:
                break
    if not trechos:
        for n in re.finditer(r"^\s*\d+\.\s*([^\n]+)$", material or "", re.M):
            titulo = n.group(1).strip()
            if titulo and titulo not in trechos:
                trechos.append(titulo)
            if len(trechos) >= 3:
                break
    if not trechos:
        return ""
    corpo = " ".join(trechos)
    if len(corpo) > (520 if para_voz else 900):
        corpo = corpo[: (520 if para_voz else 900)].rsplit(" ", 1)[0] + "…"
    if para_voz:
        dominios = []
        for f in fontes:
            if f["dominio"] and f["dominio"] not in dominios:
                dominios.append(f["dominio"])
        sufixo = f" Fontes: {', '.join(dominios[:3])}." if dominios else ""
        return f"Com base nas fontes consultadas: {corpo}{sufixo}"
    linhas = [f"Resumo com base nas fontes consultadas sobre {consulta}:", "", corpo, ""]
    linhas.extend(_formatar_fontes_chat(fontes))
    return "\n".join(linhas).strip()


def _formatar_fontes_chat(fontes: list[dict[str, str]]) -> list[str]:
    if not fontes:
        return []
    linhas = ["Fontes:"]
    for idx, f in enumerate(fontes[:5], 1):
        linhas.append(f"[{idx}] {f.get('titulo') or f.get('dominio')} — {f.get('url')}")
    return linhas


def _chat_ollama_pesquisa(timeout: float, **kwargs: Any) -> Any:
    if hasattr(ollama, "Client"):
        try:
            return ollama.Client(timeout=timeout).chat(**kwargs)
        except TypeError:
            pass
    return ollama.chat(**kwargs)


def sintetizar_resposta_web(
    consulta: str,
    material: str,
    contexto_extra: str = "",
    noticias: bool = False,
    para_voz: bool = False,
) -> str:
    """Transforma resultados/fontes em resposta direta, curta e fundamentada."""
    termo = (consulta or "").strip() or "sua pergunta"
    bruto = str(material or "").strip()
    try:
        from seguranca_conteudo import sanitizar_conteudo_web
        bruto = sanitizar_conteudo_web(bruto, rotulo="conteúdo web")
    except Exception:
        pass
    ctx = str(contexto_extra or "").strip()
    fontes = _fontes_do_material(bruto)
    bruto_lower = bruto.lower()
    falha_busca = (
        not bruto
        or bruto_lower.startswith("erro")
        or bruto_lower.startswith("nenhum resultado")
        or "camada web indisponível" in bruto_lower
    )
    if falha_busca:
        if ctx:
            fallback_ctx = re.sub(r"\s+", " ", ctx)[:1200]
            return (
                f"Não consegui consultar a web agora, mas este é o contexto disponível: {fallback_ctx}"
                if para_voz
                else f"Não consegui consultar a web agora. Contexto disponível:\n{fallback_ctx}"
            )
        return "Não encontrei resultados suficientes na web para responder com segurança."

    fontes_txt = "\n".join(
        f"[{i}] {f['titulo']} — {f['dominio']} — {f['url']}"
        for i, f in enumerate(fontes[:6], 1)
    )
    limite_palavras = 110 if para_voz else 220
    prompt = (
        f"Pergunta do usuário: {termo}\n"
        f"Tipo: {'notícias recentes' if noticias else 'pesquisa/estudo'}.\n"
        f"Responda em português do Brasil em no máximo {limite_palavras} palavras.\n"
        "Regras obrigatórias:\n"
        "- Responda diretamente à pergunta, em linguagem clara e natural.\n"
        "- Use SOMENTE as informações das fontes e do contexto da tela abaixo.\n"
        "- Cite as fontes usadas no formato [1], [2] pelo número correspondente.\n"
        "- Pense de forma crítica: contraste as fontes, diferencie consenso de hipótese e "
        "registre divergências ou incertezas quando existirem.\n"
        "- Se as fontes não sustentarem algo com segurança, diga isso claramente; não invente "
        "nem complete lacunas com conhecimento externo.\n"
        "- Se houver apenas resumos curtos ou trechos parciais, responda de forma proporcional "
        "à evidência disponível.\n"
        "- Se houver contexto da tela, use-o para entender a dúvida e relacione-o à resposta.\n"
        "- Evite markdown pesado, listas longas, URLs e repetições.\n"
        + ("- Como a resposta será falada em voz alta, prefira frases curtas e diretas.\n" if para_voz else "")
        + f"\nFONTES (numeradas):\n{fontes_txt or '(sem metadados)'}\n"
        + (f"\nCONTEXTO DA TELA:\n{ctx[:3000]}\n" if ctx else "")
        + f"\nEVIDÊNCIAS DA WEB:\n{bruto[:6500]}"
    )
    resposta_llm = ""
    if ollama is not None:
        try:
            padrao_llm = "10" if para_voz else "25"
            try:
                timeout_llm = max(2.0, min(float(os.environ.get("ALFRED_RESEARCH_LLM_TIMEOUT_S", padrao_llm)), 90.0))
            except Exception:
                timeout_llm = float(padrao_llm)
            resp = _chat_ollama_pesquisa(
                timeout_llm,
                model=resolver_modelo_estudo(),
                messages=[
                    {
                        "role": "system",
                        "content": "Você é o ALFRED, assistente local preciso e honesto. Responde em pt-BR com base nas evidências fornecidas.",
                    },
                    {"role": "user", "content": prompt},
                ],
                options={
                    "temperature": 0.12,
                    "num_ctx": int(os.environ.get("ALFRED_NUM_CTX", "4096")),
                    "num_predict": 300 if para_voz else 460,
                },
                keep_alive=os.environ.get("ALFRED_ESTUDO_KEEP_ALIVE", "30m"),
            )
            msg = resp.get("message", {}) if isinstance(resp, dict) else getattr(resp, "message", {})
            texto = msg.get("content", "") if isinstance(msg, dict) else getattr(msg, "content", "")
            resposta_llm = str(texto or "").strip()
        except Exception:
            resposta_llm = ""

    if not resposta_llm:
        resposta_extrativa = _resposta_extrativa(termo, bruto, fontes, para_voz)
        if resposta_extrativa:
            return resposta_extrativa
        if ctx:
            fallback_ctx = re.sub(r"\s+", " ", ctx)[:1200]
            return (
                f"Não consegui sintetizar a resposta com as fontes, mas este é o contexto disponível: {fallback_ctx}"
                if para_voz
                else f"Não consegui sintetizar a resposta com as fontes. Contexto disponível:\n{fallback_ctx}"
            )
        if fontes and not para_voz:
            return "Encontrei fontes, mas não consegui extrair um trecho confiável delas.\n\n" + "\n".join(_formatar_fontes_chat(fontes))
        return "Não encontrei resultados suficientes na web para responder com segurança."

    if para_voz:
        limpa = _limpar_resposta_voz(resposta_llm)
        if len(limpa) > 1200:
            limpa = limpa[:1200].rsplit(" ", 1)[0] + "…"
        dominios: list[str] = []
        for f in fontes:
            if f["dominio"] and f["dominio"] not in dominios:
                dominios.append(f["dominio"])
        if dominios:
            limpa = f"{limpa} Fontes: {', '.join(dominios[:3])}."
        return limpa
    limpa = resposta_llm.strip()
    if fontes:
        limpa = f"{limpa}\n\n" + "\n".join(_formatar_fontes_chat(fontes))
    return limpa


def responder_pesquisa_web(
    consulta: str,
    contexto_extra: str = "",
    noticias: bool = False,
    para_voz: bool = False,
) -> str:
    """Executa busca profunda + síntese curta, pronta para chat ou Voice Link."""
    termo = (consulta or "").strip()
    if not termo:
        return "Pesquisa vazia."
    try:
        if _IMPORT_ERROR is not None:
            raise RuntimeError(f"camada web indisponível: {_IMPORT_ERROR}")
        if noticias:
            material = pesquisar_noticias_web(termo, max_resultados=6)
        else:
            material = pesquisar_e_aprofundar(termo)
    except Exception as exc:
        material = f"ERRO: pesquisa web falhou: {exc}"
    return sintetizar_resposta_web(
        termo,
        material,
        contexto_extra=contexto_extra,
        noticias=noticias,
        para_voz=para_voz,
    )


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
        try:
            timeout_estudo = max(5.0, min(float(os.environ.get("ALFRED_RESEARCH_LLM_TIMEOUT_S", "45")), 120.0))
        except Exception:
            timeout_estudo = 45.0
        resp = _chat_ollama_pesquisa(
            timeout_estudo,
            model=resolver_modelo_estudo(),
            messages=[{"role": "system", "content": "Você é um pesquisador local cuidadoso."}, {"role": "user", "content": prompt}],
            options={"temperature": 0.15, "num_ctx": int(os.environ.get("ALFRED_NUM_CTX", "4096")), "num_predict": 700},
            keep_alive=os.environ.get("ALFRED_ESTUDO_KEEP_ALIVE", "30m"),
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
    todas_fontes: list[str] = []
    for tema in topicos:
        _, bruto, fontes = resultados.get(tema, (tema, "", []))
        emitir_status(on_status, "estruturando", f"Estruturando conhecimento: {tema}")
        sintese = _sintetizar_topico(tema, fontes)
        partes.append(f"## {tema}\n{sintese}")
        urls = [f.url for f in fontes if f.url]
        todas_fontes.extend(urls)
        if urls:
            partes.append("Fontes: " + " | ".join(urls[:4]))
        # Persiste o aprendizado sem depender de uma API nova de banco.
        try:
            from ferramentas_alfred import registrar_pensamento_pesquisa
            registrar_pensamento_pesquisa(tema, sintese[:6000])
        except Exception:
            pass

    dur = time.perf_counter() - inicio
    corpo_relatorio = "\n\n".join(partes)
    try:
        caminho_relatorio = salvar_relatorio_pesquisa(
            "Estudo web: " + ", ".join(topicos[:3]),
            corpo_relatorio,
            todas_fontes,
        )
        partes.append(f"Relatório salvo em: {caminho_relatorio}")
    except Exception:
        pass
    emitir_status(on_status, "concluido", f"Estudo concluído em {dur:.1f}s")
    partes.append(f"\nTempo total de pesquisa/estudo: {dur:.2f}s")
    return "\n\n".join(partes)
