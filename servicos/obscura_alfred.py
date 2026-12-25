"""Integração segura com o navegador headless Obscura para agentes do ALFRED.

O Obscura renderiza JavaScript/V8 sem Chromium e serve para páginas dinâmicas
(SPAs). Toda URL passa antes pela política SSRF do ALFRED e o processo filho
roda sem permissão de rede privada.
"""
from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from internet_alfred import validar_url_web

FORMATOS_DUMP = ("markdown", "text", "links", "html")
FORMATOS_ESPERA = ("load", "domcontentloaded", "networkidle0")
TIMEOUT_PADRAO = 30
TIMEOUT_MIN = 5
TIMEOUT_MAX = 60
TIMEOUT_PROCESSO_EXTRA = 10
MAX_SAIDA_BYTES = 1_500_000
MAX_CAPTURA_BYTES = 50_000_000
MAX_EXPRESSAO_JS = 4000
_ORIGEM = "conteúdo Obscura"

_PASTA_DADOS = Path(__file__).resolve().parent.parent / "dados"
PASTA_FERRAMENTA = _PASTA_DADOS / "ferramentas" / "obscura"
PASTA_CAPTURAS = _PASTA_DADOS / "capturas_obscura"


def _sanitizar_externo(texto: str) -> str:
    try:
        from seguranca_conteudo import sanitizar_conteudo_web
        return sanitizar_conteudo_web(texto, rotulo=_ORIGEM)
    except Exception:
        return str(texto or "")


def _registrar_site(url: str) -> None:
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


def _nome_binario() -> str:
    return "obscura.exe" if os.name == "nt" else "obscura"


def _executavel_valido(caminho: Path) -> bool:
    try:
        if not caminho.is_file():
            return False
        return os.name == "nt" or os.access(caminho, os.X_OK)
    except OSError:
        return False


def localizar_executavel_obscura() -> Path | None:
    """Procura o binário via ALFRED_OBSCURA_BIN, PATH ou pasta local do runtime."""
    env = (os.environ.get("ALFRED_OBSCURA_BIN") or "").strip()
    if env:
        candidato = Path(env).expanduser()
        if _executavel_valido(candidato):
            return candidato
    no_path = shutil.which("obscura")
    if no_path:
        candidato = Path(no_path)
        if _executavel_valido(candidato):
            return candidato
    for nome in (_nome_binario(), "obscura"):
        candidato = PASTA_FERRAMENTA / nome
        if _executavel_valido(candidato):
            return candidato
    return None


def _ler_fluxo_limitado(fluxo: Any, limite_bytes: int) -> bytes:
    dados = bytearray()
    truncado = False
    try:
        while True:
            bloco = fluxo.read(65536)
            if not bloco:
                break
            if len(dados) < limite_bytes:
                restante = limite_bytes - len(dados)
                dados.extend(bloco[:restante])
                if len(bloco) > restante:
                    truncado = True
            else:
                truncado = True
    except Exception:
        pass
    finally:
        try:
            fluxo.close()
        except Exception:
            pass
    return bytes(dados) if not truncado else bytes(dados) + b"\n[saida limitada]"


def _executar_comando(args: list[str], timeout_s: float, limite_bytes: int = MAX_SAIDA_BYTES) -> tuple[int, str, str, bool]:
    """Executa o binário com timeout, saída limitada e ambiente sem bypass de SSRF."""
    ambiente = os.environ.copy()
    ambiente.pop("OBSCURA_ALLOW_PRIVATE_NETWORK", None)
    ambiente["NO_COLOR"] = "1"
    try:
        proc = subprocess.Popen(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=ambiente,
            start_new_session=os.name != "nt",
        )
    except Exception as exc:
        return -1, "", str(exc), False

    saida: dict[str, bytes] = {"out": b"", "err": b""}

    def _coletar(fluxo: Any, chave: str, limite: int) -> None:
        saida[chave] = _ler_fluxo_limitado(fluxo, limite)

    threads = [
        threading.Thread(target=_coletar, args=(proc.stdout, "out", limite_bytes), daemon=True),
        threading.Thread(target=_coletar, args=(proc.stderr, "err", min(65_536, limite_bytes)), daemon=True),
    ]
    for t in threads:
        t.start()

    expirou = False
    try:
        proc.wait(timeout=max(0.2, float(timeout_s)))
    except subprocess.TimeoutExpired:
        expirou = True
        try:
            if os.name != "nt":
                os.killpg(proc.pid, signal.SIGKILL)
            else:
                proc.kill()
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        try:
            proc.wait(timeout=5)
        except Exception:
            pass

    for t in threads:
        t.join(timeout=5)

    codigo = proc.returncode if proc.returncode is not None else -1
    stdout = saida["out"].decode("utf-8", errors="replace")
    stderr = saida["err"].decode("utf-8", errors="replace")
    return codigo, stdout, stderr, expirou


def _normalizar_timeout(timeout: Any) -> int:
    try:
        valor = int(timeout)
    except (TypeError, ValueError):
        valor = TIMEOUT_PADRAO
    return max(TIMEOUT_MIN, min(TIMEOUT_MAX, valor))


def _normalizar_espera(esperar_ate: str) -> str | None:
    valor = str(esperar_ate or "load").strip().lower()
    return valor if valor in FORMATOS_ESPERA else None


def _validar_seletor(seletor: str) -> tuple[bool, str]:
    texto = str(seletor or "").strip()
    if not texto:
        return True, ""
    if len(texto) > 300 or "\x00" in texto or "\n" in texto or "\r" in texto:
        return False, "seletor CSS inválido."
    return True, texto


def _validar_url_e_binario(url: str) -> tuple[bool, str, str, Path | None]:
    ok, motivo, url_limpa = validar_url_web(url)
    if not ok:
        return False, f"ERRO DE SEGURANÇA: {motivo}", "", None
    exe = localizar_executavel_obscura()
    if exe is None:
        return (
            False,
            "ERRO: navegador Obscura não instalado. Rode o instalador do ALFRED ou instale o binário em "
            f"{PASTA_FERRAMENTA} (ou defina ALFRED_OBSCURA_BIN).",
            "",
            None,
        )
    return True, "", url_limpa, exe


def _mensagem_falha(prefixo: str, codigo: int, stdout: str, stderr: str, expirou: bool, timeout_s: float) -> str:
    if expirou:
        return f"ERRO: {prefixo} excedeu o tempo limite de {int(timeout_s)}s."
    detalhe = re.sub(r"\s+", " ", str(stderr or stdout or "").strip())[:600]
    detalhe = _sanitizar_externo(detalhe)
    if detalhe:
        return f"ERRO: {prefixo} falhou (código {codigo}): {detalhe}"
    return f"ERRO: {prefixo} falhou com código {codigo}, sem detalhes."


def _opcoes_comuns(timeout: Any, esperar_ate: str, seletor: str) -> tuple[bool, list[str], int, str]:
    espera = _normalizar_espera(esperar_ate)
    if espera is None:
        return False, [f"ERRO: esperar_ate inválido. Use um de: {', '.join(FORMATOS_ESPERA)}."], 0, ""
    ok_sel, sel = _validar_seletor(seletor)
    if not ok_sel:
        return False, [f"ERRO: {sel}"], 0, ""
    segundos = _normalizar_timeout(timeout)
    flags = [f"--timeout={segundos}", f"--wait-until={espera}", "--quiet"]
    if sel:
        flags.append(f"--selector={sel}")
    return True, flags, segundos, espera


def navegar_com_obscura(
    url: str,
    formato: str = "markdown",
    max_chars: int = 8000,
    timeout: int = TIMEOUT_PADRAO,
    esperar_ate: str = "load",
    seletor: str = "",
) -> str:
    """Renderiza uma URL com o navegador Obscura e retorna o conteúdo em markdown/text/links/html."""
    modo = str(formato or "markdown").strip().lower()
    if modo not in FORMATOS_DUMP:
        return f"ERRO: formato inválido. Use um de: {', '.join(FORMATOS_DUMP)}."
    ok, erro, url_limpa, exe = _validar_url_e_binario(url)
    if not ok or exe is None:
        return erro
    ok_opts, flags, segundos, _espera = _opcoes_comuns(timeout, esperar_ate, seletor)
    if not ok_opts:
        return flags[0]

    try:
        limite_chars = max(200, min(int(max_chars), 30_000))
    except (TypeError, ValueError):
        limite_chars = 8000

    comando = [str(exe), "fetch", url_limpa, f"--dump={modo}", *flags]
    codigo, stdout, stderr, expirou = _executar_comando(comando, segundos + TIMEOUT_PROCESSO_EXTRA)
    if expirou or codigo != 0:
        return _mensagem_falha("navegação Obscura", codigo, stdout, stderr, expirou, segundos + TIMEOUT_PROCESSO_EXTRA)

    bruto = stdout.strip()
    if not bruto:
        return f"Obscura acessou {url_limpa}, mas não retornou conteúdo no formato '{modo}'."
    truncado = len(bruto) > limite_chars
    texto = _sanitizar_externo(bruto[:limite_chars])
    if truncado:
        texto = (texto + f"\n... [truncado em {limite_chars} caracteres]").strip()
    _registrar_site(url_limpa)
    return f"OBSCURA :: {url_limpa} (formato={modo})\n{texto}"


def avaliar_js_obscura(
    url: str,
    expressao: str,
    max_chars: int = 6000,
    timeout: int = TIMEOUT_PADRAO,
    esperar_ate: str = "load",
    seletor: str = "",
) -> str:
    """Renderiza a página no Obscura e avalia uma expressão JavaScript no DOM."""
    expr = str(expressao or "").strip()
    if not expr:
        return "ERRO: expressão JavaScript vazia."
    if len(expr) > MAX_EXPRESSAO_JS:
        return f"ERRO: expressão JavaScript excede {MAX_EXPRESSAO_JS} caracteres."
    if "\x00" in expr:
        return "ERRO: expressão JavaScript contém caractere inválido."
    ok, erro, url_limpa, exe = _validar_url_e_binario(url)
    if not ok or exe is None:
        return erro
    ok_opts, flags, segundos, _espera = _opcoes_comuns(timeout, esperar_ate, seletor)
    if not ok_opts:
        return flags[0]

    try:
        limite_chars = max(200, min(int(max_chars), 20_000))
    except (TypeError, ValueError):
        limite_chars = 6000

    comando = [str(exe), "fetch", url_limpa, f"--eval={expr}", *flags]
    codigo, stdout, stderr, expirou = _executar_comando(comando, segundos + TIMEOUT_PROCESSO_EXTRA)
    if expirou or codigo != 0:
        return _mensagem_falha("avaliação JavaScript no Obscura", codigo, stdout, stderr, expirou, segundos + TIMEOUT_PROCESSO_EXTRA)

    bruto = stdout.strip()
    if not bruto:
        return f"Obscura avaliou a expressão em {url_limpa}, mas não retornou resultado."
    truncado = len(bruto) > limite_chars
    texto = _sanitizar_externo(bruto[:limite_chars])
    if truncado:
        texto = (texto + f"\n... [truncado em {limite_chars} caracteres]").strip()
    _registrar_site(url_limpa)
    return f"OBSCURA JS :: {url_limpa}\n{texto}"


def _nome_captura_seguro(nome: str) -> str:
    base = str(nome or "").strip()
    if base.lower().endswith(".png"):
        base = base[:-4]
    base = re.sub(r"[^A-Za-z0-9_-]+", "_", base).strip("_")[:48]
    if not base:
        base = f"obscura_{time.strftime('%Y%m%d_%H%M%S')}_{int(time.time() * 1000) % 1000:03d}"
    return base


def _caminho_captura(nome: str) -> Path:
    base = _nome_captura_seguro(nome)
    alvo = PASTA_CAPTURAS / f"{base}.png"
    contador = 2
    while alvo.exists():
        alvo = PASTA_CAPTURAS / f"{base}_{contador}.png"
        contador += 1
        if contador > 100:
            alvo = PASTA_CAPTURAS / f"{base}_{int(time.time() * 1000)}.png"
            break
    return alvo


def capturar_tela_obscura(
    url: str,
    nome: str = "",
    timeout: int = TIMEOUT_PADRAO,
    esperar_ate: str = "load",
    seletor: str = "",
) -> str:
    """Captura um screenshot PNG de uma URL renderizada pelo Obscura em dados/capturas_obscura."""
    ok, erro, url_limpa, exe = _validar_url_e_binario(url)
    if not ok or exe is None:
        return erro
    ok_opts, flags, segundos, _espera = _opcoes_comuns(timeout, esperar_ate, seletor)
    if not ok_opts:
        return flags[0]
    try:
        PASTA_CAPTURAS.mkdir(parents=True, exist_ok=True)
        destino = _caminho_captura(nome)
    except Exception as exc:
        return f"ERRO: não foi possível preparar a pasta de capturas: {exc}"

    comando = [str(exe), "fetch", url_limpa, "-s", str(destino), *flags]
    codigo, stdout, stderr, expirou = _executar_comando(comando, segundos + TIMEOUT_PROCESSO_EXTRA)
    if expirou or codigo != 0:
        try:
            if destino.exists():
                destino.unlink()
        except Exception:
            pass
        return _mensagem_falha("captura de tela no Obscura", codigo, stdout, stderr, expirou, segundos + TIMEOUT_PROCESSO_EXTRA)

    try:
        if not destino.exists() or destino.stat().st_size < 8:
            return f"ERRO: Obscura não gerou o arquivo de captura em {destino}."
        tamanho = destino.stat().st_size
        if tamanho > MAX_CAPTURA_BYTES:
            destino.unlink(missing_ok=True)
            return f"ERRO: captura excedeu o limite de {MAX_CAPTURA_BYTES // 1_000_000} MB."
        with destino.open("rb") as arq:
            cabecalho = arq.read(8)
        if cabecalho != b"\x89PNG\r\n\x1a\n":
            destino.unlink(missing_ok=True)
            return "ERRO: o arquivo gerado pelo Obscura não é um PNG válido."
    except Exception as exc:
        return f"ERRO: falha ao verificar a captura: {exc}"

    _registrar_site(url_limpa)
    return f"Captura Obscura salva em {destino} ({tamanho} bytes)."


def status_obscura() -> str:
    """Informa se o navegador Obscura está instalado e qual versão está disponível."""
    exe = localizar_executavel_obscura()
    if exe is None:
        return (
            "Navegador Obscura: não instalado. Esperado em "
            f"{PASTA_FERRAMENTA} ou no PATH; rode o instalador ou defina ALFRED_OBSCURA_BIN."
        )
    codigo, stdout, stderr, expirou = _executar_comando([str(exe), "--version"], 8)
    versao = re.sub(r"\s+", " ", (stdout or stderr or "").strip())[:120]
    if expirou or codigo != 0:
        return f"Navegador Obscura instalado em {exe}, mas --version falhou (código {codigo})."
    return f"Navegador Obscura: {versao or 'versão desconhecida'} em {exe}."
