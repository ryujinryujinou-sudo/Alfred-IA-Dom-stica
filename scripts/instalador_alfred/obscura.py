"""Download, verificação e instalação do navegador headless Obscura para o ALFRED."""
from __future__ import annotations

import hashlib
import os
import platform
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

RELEASE_BASE = "https://github.com/h4ckf0r0day/obscura/releases/latest/download"
USER_AGENT = "ALFRED-INSTALADOR/13.1"
MAX_ARQUIVO_BYTES = 250 * 1024 * 1024
MAX_EXTRAIDO_BYTES = 300 * 1024 * 1024
_MAX_CHECKSUM_BYTES = 256 * 1024

_EXECUTAVEIS = {"obscura", "obscura.exe", "obscura-worker", "obscura-worker.exe"}


def pasta_destino(root: Path) -> Path:
    return Path(root).expanduser().resolve() / "dados" / "ferramentas" / "obscura"


def detectar_asset(sistema: str | None = None, maquina: str | None = None) -> str | None:
    sis = (sistema or platform.system() or "").strip().lower()
    maq = (maquina or platform.machine() or "").strip().lower()
    maq = {"amd64": "x86_64", "x64": "x86_64", "arm64": "aarch64"}.get(maq, maq)
    if sis.startswith("linux"):
        if maq in {"x86_64", "aarch64"}:
            return f"obscura-{maq}-linux.tar.gz"
    elif sis in {"darwin", "macos", "mac os x"}:
        if maq in {"x86_64", "aarch64"}:
            return f"obscura-{maq}-macos.tar.gz"
    elif sis.startswith("win"):
        if maq == "x86_64":
            return "obscura-x86_64-windows.zip"
    return None


def _baixar_texto(url: str, limite_bytes: int = _MAX_CHECKSUM_BYTES) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        dados = resp.read(limite_bytes + 1)
    if len(dados) > limite_bytes:
        raise RuntimeError(f"Resposta de {url} excede o limite de {limite_bytes} bytes.")
    return dados.decode("utf-8", errors="replace")


def _baixar_arquivo(url: str, destino: Path, limite_bytes: int) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as resp:
        tamanho_declarado = int(resp.headers.get("Content-Length") or 0)
        if tamanho_declarado > limite_bytes:
            raise RuntimeError(f"Arquivo de {url} excede o limite de {limite_bytes} bytes.")
        total = 0
        with Path(destino).open("wb") as out:
            while True:
                bloco = resp.read(65536)
                if not bloco:
                    break
                total += len(bloco)
                if total > limite_bytes:
                    raise RuntimeError(f"Download de {url} excedeu o limite de {limite_bytes} bytes.")
                out.write(bloco)
        if total == 0:
            raise RuntimeError(f"Download vazio para {url}.")


def _sha256_esperado(conteudo: str, asset: str) -> str:
    for linha in str(conteudo or "").splitlines():
        partes = linha.strip().split()
        if len(partes) >= 2 and partes[1].lstrip("*") == asset:
            digest = partes[0].strip().lower()
            if re.fullmatch(r"[0-9a-f]{64}", digest):
                return digest
    return ""


def _sha256_arquivo(caminho: Path) -> str:
    h = hashlib.sha256()
    with Path(caminho).open("rb") as arq:
        for bloco in iter(lambda: arq.read(1024 * 1024), b""):
            h.update(bloco)
    return h.hexdigest()


def _nome_base_seguro(nome: str) -> str | None:
    bruto = str(nome or "").replace("\\", "/")
    if not bruto or bruto.startswith("/") or re.match(r"^[A-Za-z]:", bruto):
        return None
    partes = [p for p in bruto.split("/") if p not in ("", ".")]
    if not partes or any(p == ".." for p in partes):
        return None
    base = partes[-1]
    if base.startswith(".") or "\x00" in base or len(base) > 120:
        return None
    baixo = base.lower()
    if baixo in _EXECUTAVEIS:
        return base
    if baixo.endswith((".dll", ".dylib")):
        return base
    if baixo.endswith(".so") or re.search(r"\.so(?:\.\d+)+$", baixo):
        return base
    return None


def _gravar_limitado(entrada, destino: Path, tamanho_membro: int, total: list[int]) -> None:
    if tamanho_membro > MAX_ARQUIVO_BYTES:
        raise RuntimeError(f"Arquivo interno grande demais: {destino.name}")
    escrito = 0
    with destino.open("wb") as out:
        while True:
            bloco = entrada.read(65536)
            if not bloco:
                break
            escrito += len(bloco)
            total[0] += len(bloco)
            if escrito > MAX_ARQUIVO_BYTES or total[0] > MAX_EXTRAIDO_BYTES:
                raise RuntimeError("Conteúdo extraído excede o limite permitido.")
            out.write(bloco)


def _extrair_arquivos(arquivo: Path, pasta_saida: Path, asset: str) -> dict[str, Path]:
    pasta_saida.mkdir(parents=True, exist_ok=True)
    extraidos: dict[str, Path] = {}
    total = [0]

    if asset.lower().endswith(".zip"):
        with zipfile.ZipFile(arquivo) as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                if info.flag_bits & 0x1:
                    raise RuntimeError("Pacote ZIP criptografado não é suportado.")
                base = _nome_base_seguro(info.filename)
                if not base:
                    continue
                if base in extraidos:
                    raise RuntimeError(f"Arquivo duplicado no pacote: {base}")
                destino = pasta_saida / base
                with zf.open(info) as entrada:
                    _gravar_limitado(entrada, destino, int(info.file_size), total)
                extraidos[base] = destino
    else:
        with tarfile.open(arquivo, "r:gz") as tf:
            for membro in tf.getmembers():
                if not membro.isfile():
                    continue
                base = _nome_base_seguro(membro.name)
                if not base:
                    continue
                if base in extraidos:
                    raise RuntimeError(f"Arquivo duplicado no pacote: {base}")
                entrada = tf.extractfile(membro)
                if entrada is None:
                    continue
                destino = pasta_saida / base
                with entrada:
                    _gravar_limitado(entrada, destino, int(membro.size), total)
                extraidos[base] = destino

    principal = next((nome for nome in ("obscura", "obscura.exe") if nome in extraidos), "")
    if not principal:
        raise RuntimeError("O pacote do Obscura não contém o executável principal.")
    return extraidos


def _instalar_arquivos(extraidos: dict[str, Path], destino: Path) -> None:
    destino.mkdir(parents=True, exist_ok=True)
    for nome, origem in extraidos.items():
        alvo = destino / nome
        temporario = destino / f".{nome}.tmp"
        try:
            shutil.copyfile(origem, temporario)
            if os.name != "nt":
                os.chmod(temporario, 0o755 if nome.lower() in _EXECUTAVEIS else 0o644)
            os.replace(temporario, alvo)
        except Exception:
            try:
                temporario.unlink(missing_ok=True)
            except Exception:
                pass
            raise


def _verificar_executavel(caminho: Path) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            [str(caminho), "--version"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except Exception as exc:
        return False, str(exc)
    saida = re.sub(r"\s+", " ", (proc.stdout or proc.stderr or "").strip())[:160]
    if proc.returncode != 0:
        return False, saida or f"código de saída {proc.returncode}"
    return True, saida or "obscura pronto"


def _binario_local_existente(pasta: Path) -> Path | None:
    for nome in ("obscura.exe", "obscura") if os.name == "nt" else ("obscura",):
        candidato = pasta / nome
        try:
            if candidato.is_file() and (os.name == "nt" or os.access(candidato, os.X_OK)):
                return candidato
        except OSError:
            continue
    return None


def instalar_obscura(
    root: Path,
    *,
    sistema: str | None = None,
    maquina: str | None = None,
    usar_path: bool = True,
) -> tuple[bool, str]:
    """Baixa o Obscura oficial (com SHA-256), extrai e instala em dados/ferramentas/obscura."""
    pasta = pasta_destino(root)
    existente = _binario_local_existente(pasta)
    if existente is not None:
        ok_ver, versao = _verificar_executavel(existente)
        if ok_ver:
            return True, f"Navegador Obscura já instalado em {existente} ({versao})."

    if usar_path:
        no_path = shutil.which("obscura")
        if no_path:
            return True, f"Navegador Obscura já disponível no PATH em {no_path}."

    asset = detectar_asset(sistema, maquina)
    if not asset:
        sis = sistema or platform.system()
        maq = maquina or platform.machine()
        return False, f"Obscura não possui binário oficial para {sis}/{maq}."

    try:
        with tempfile.TemporaryDirectory(prefix="alfred_obscura_") as td:
            tmp = Path(td)
            pacote = tmp / asset
            conteudo_sums = _baixar_texto(f"{RELEASE_BASE}/SHA256SUMS")
            esperado = _sha256_esperado(conteudo_sums, asset)
            if not esperado:
                return False, f"SHA256SUMS oficial não contém o arquivo {asset}."
            _baixar_arquivo(f"{RELEASE_BASE}/{asset}", pacote, MAX_ARQUIVO_BYTES)
            obtido = _sha256_arquivo(pacote)
            if obtido != esperado:
                return False, f"Falha de integridade SHA-256 no pacote {asset}."
            extraidos = _extrair_arquivos(pacote, tmp / "extraido", asset)
            _instalar_arquivos(extraidos, pasta)
    except Exception as exc:
        return False, f"Falha ao instalar o navegador Obscura: {exc}"

    principal = _binario_local_existente(pasta)
    if principal is None:
        return False, "Obscura foi extraído, mas o executável principal não foi encontrado."
    ok_ver, versao = _verificar_executavel(principal)
    if not ok_ver:
        return False, f"Obscura baixado, mas não executou: {versao}"
    return True, f"Navegador Obscura instalado em {principal} ({versao})."
