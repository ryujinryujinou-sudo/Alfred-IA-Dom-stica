"""Armazenamento consistente do ALFRED: travas entre processos e backup restaurável."""
from __future__ import annotations

import fcntl
import json
import os
import shutil
import sqlite3
import sys
import tarfile
import tempfile
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any, Iterator

BASE = Path(__file__).resolve().parent.parent
DADOS = BASE / "dados"
BACKUPS_DADOS = BASE / "backups" / "dados"

_NOME_LOCK = ".alfred.lock"
_ESTADOS_LOCK: dict[str, dict[str, Any]] = {}
_GUARD_ESTADOS = threading.Lock()

_DIRS_EXCLUIDOS = {"voz", "logs", "cache", "__pycache__", ".git", "tmp"}
_SUFIXOS_EXCLUIDOS = (".lock", ".tmp", ".log", "-wal", "-shm", "-journal")
_ARQUIVOS_EXCLUIDOS = {".doctor_", ".alfred_live_pc.json"}
_SUFIXOS_SQLITE = {".db", ".sqlite", ".sqlite3"}


def _dados_padrao() -> Path:
    env = os.environ.get("ALFRED_DADOS_DIR", "").strip()
    return Path(env) if env else Path(DADOS)


def _backup_dir_padrao() -> Path:
    env = os.environ.get("ALFRED_BACKUP_DIR", "").strip()
    return Path(env) if env else Path(BACKUPS_DADOS)


def _caminho_lock(alvo: str | Path | None = None) -> Path:
    p = Path(alvo) if alvo is not None else _dados_padrao()
    p = p.expanduser()
    eh_arquivo = bool(p.suffix) or (p.exists() and p.is_file())
    pasta = p.parent if eh_arquivo else p
    try:
        pasta = pasta.resolve()
    except Exception:
        pass
    for ancestral in (pasta, *pasta.parents):
        if ancestral.name == "dados":
            return ancestral / _NOME_LOCK
    return pasta / _NOME_LOCK


def _estado_lock(lock_path: Path) -> dict[str, Any]:
    chave = str(lock_path)
    with _GUARD_ESTADOS:
        estado = _ESTADOS_LOCK.get(chave)
        if estado is None:
            estado = {"rlock": threading.RLock(), "fd": None, "depth": 0, "pid": os.getpid()}
            _ESTADOS_LOCK[chave] = estado
        return estado


def _adquirir_flock(fd: int, lock_path: Path, timeout: float) -> None:
    limite = max(0.05, float(timeout))
    prazo = time.monotonic() + limite
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if time.monotonic() >= prazo:
                raise TimeoutError(f"armazenamento ocupado por outro processo: {lock_path}")
            time.sleep(0.03)


@contextmanager
def trava_armazenamento(alvo: str | Path | None = None, timeout: float | None = None) -> Iterator[dict[str, Any]]:
    """Trava reentrante por thread e exclusiva entre processos para um diretório de dados."""
    lock_path = _caminho_lock(alvo)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    limite = float(os.environ.get("ALFRED_LOCK_TIMEOUT_S", "15") if timeout is None else timeout)
    estado = _estado_lock(lock_path)
    rlock: threading.RLock = estado["rlock"]
    if not rlock.acquire(timeout=limite):
        raise TimeoutError(f"armazenamento ocupado neste processo: {lock_path}")
    try:
        if estado["depth"] == 0:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
            try:
                _adquirir_flock(fd, lock_path, limite)
                os.ftruncate(fd, 0)
                os.write(fd, f"pid={os.getpid()} ts={time.time():.6f}\n".encode("utf-8"))
            except Exception:
                os.close(fd)
                raise
            estado["fd"] = fd
        estado["depth"] += 1
        yield {"lock_path": str(lock_path), "depth": estado["depth"], "pid": os.getpid()}
    finally:
        estado["depth"] -= 1
        if estado["depth"] <= 0:
            estado["depth"] = 0
            fd = estado.get("fd")
            estado["fd"] = None
            if fd is not None:
                try:
                    fcntl.flock(fd, fcntl.LOCK_UN)
                except Exception:
                    pass
                try:
                    os.close(fd)
                except Exception:
                    pass
        rlock.release()


def _excluir_caminho(rel: Path) -> bool:
    if any(parte in _DIRS_EXCLUIDOS for parte in rel.parts[:-1]):
        return True
    nome = rel.name
    if nome in _ARQUIVOS_EXCLUIDOS or nome.startswith(".doctor_"):
        return True
    baixo = nome.lower()
    return any(baixo.endswith(sufixo) for sufixo in _SUFIXOS_EXCLUIDOS) or nome == _NOME_LOCK


def _copiar_sqlite(origem: Path, destino: Path) -> bool:
    try:
        destino.parent.mkdir(parents=True, exist_ok=True)
        src = sqlite3.connect(str(origem))
        try:
            dst = sqlite3.connect(str(destino))
            try:
                src.backup(dst)
            finally:
                dst.close()
        finally:
            src.close()
        return True
    except Exception:
        return False


def _criar_arquivo_backup(origem: Path, destino: Path, rotulo: str, prefixo_arquivo: str) -> dict[str, Any]:
    destino.mkdir(parents=True, exist_ok=True)
    agora = datetime.now()
    selo = agora.strftime("%Y%m%d-%H%M%S-%f")
    nome = f"{prefixo_arquivo}_{selo}.tar.gz"
    caminho_final = destino / nome
    temp_arquivo = destino / f".{nome}.tmp-{os.getpid()}"
    itens: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="alfred_backup_") as tmpdir:
        tmp_root = Path(tmpdir)
        with tarfile.open(temp_arquivo, "w:gz") as tar:
            for base, dirs, arquivos in os.walk(origem):
                dirs[:] = sorted(d for d in dirs if d not in _DIRS_EXCLUIDOS and d != "__pycache__")
                for nome_arq in sorted(arquivos):
                    caminho = Path(base) / nome_arq
                    try:
                        rel = caminho.relative_to(origem)
                    except ValueError:
                        continue
                    if _excluir_caminho(rel) or not caminho.is_file():
                        continue
                    origem_tar = caminho
                    if caminho.suffix.lower() in _SUFIXOS_SQLITE:
                        copia_db = tmp_root / rel
                        if _copiar_sqlite(caminho, copia_db):
                            origem_tar = copia_db
                    try:
                        info = tar.gettarinfo(str(origem_tar), arcname=rel.as_posix())
                        with origem_tar.open("rb") as fh:
                            tar.addfile(info, fh)
                        itens.append({"caminho": rel.as_posix(), "bytes": int(caminho.stat().st_size)})
                    except Exception:
                        continue
            manifest = {
                "formato": "alfred-dados-v1",
                "rotulo": rotulo,
                "criado_em": agora.isoformat(timespec="microseconds"),
                "origem": str(origem),
                "arquivos": itens,
                "total_arquivos": len(itens),
            }
            bruto = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
            info_manifest = tarfile.TarInfo("manifest.json")
            info_manifest.size = len(bruto)
            info_manifest.mtime = int(agora.timestamp())
            import io
            tar.addfile(info_manifest, io.BytesIO(bruto))
    os.chmod(temp_arquivo, 0o600)
    temp_arquivo.replace(caminho_final)
    return {
        "arquivo": str(caminho_final),
        "nome": nome,
        "rotulo": rotulo,
        "criado_em": agora.isoformat(timespec="seconds"),
        "total_arquivos": len(itens),
        "bytes": caminho_final.stat().st_size,
    }


def _rotacionar(destino: Path, padrao: str, manter: int) -> list[str]:
    manter = max(1, int(manter))
    arquivos = sorted(destino.glob(padrao), key=lambda p: (p.name, p.stat().st_mtime))
    removidos: list[str] = []
    excedente = len(arquivos) - manter
    for antigo in arquivos[:max(0, excedente)]:
        try:
            antigo.unlink()
            removidos.append(str(antigo))
        except Exception:
            continue
    return removidos


def criar_backup(base_dados: str | Path | None = None, destino_dir: str | Path | None = None,
                 manter: int | None = None, rotulo: str = "dados") -> dict[str, Any]:
    origem = Path(base_dados) if base_dados is not None else _dados_padrao()
    destino = Path(destino_dir) if destino_dir else _backup_dir_padrao()
    try:
        if not origem.exists() or not origem.is_dir():
            return {"ok": False, "erro": f"diretório de dados não encontrado: {origem}"}
        if manter is None:
            manter = int(os.environ.get("ALFRED_BACKUP_KEEP", "5"))
        with trava_armazenamento(origem):
            res = _criar_arquivo_backup(origem, destino, rotulo, "alfred_dados")
        removidos = _rotacionar(destino, "alfred_dados_*.tar.gz", manter)
        backups = listar_backups(destino)
        return {
            "ok": True,
            **res,
            "manter": max(1, int(manter)),
            "removidos": removidos,
            "total_backups": len(backups),
        }
    except Exception as exc:
        return {"ok": False, "erro": str(exc)}


def listar_backups(destino_dir: str | Path | None = None) -> list[dict[str, Any]]:
    destino = Path(destino_dir) if destino_dir else _backup_dir_padrao()
    if not destino.exists():
        return []
    itens: list[dict[str, Any]] = []
    for arq in destino.glob("alfred_*.tar.gz"):
        if not arq.is_file():
            continue
        nome = arq.name
        tipo = "pre_restore" if "pre_restore" in nome else "dados"
        try:
            st = arq.stat()
        except OSError:
            continue
        itens.append({
            "nome": nome,
            "caminho": str(arq),
            "tipo": tipo,
            "tamanho_bytes": int(st.st_size),
            "modificado_em": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
        })
    itens.sort(key=lambda x: x["nome"], reverse=True)
    return itens


def _validar_membros_tar(tar: tarfile.TarFile) -> tuple[bool, list[tarfile.TarInfo] | str]:
    membros: list[tarfile.TarInfo] = []
    for membro in tar.getmembers():
        if membro.issym() or membro.islnk() or not (membro.isfile() or membro.isdir()):
            return False, f"tipo de entrada não permitido no backup: {membro.name}"
        puro = PurePosixPath(membro.name)
        if puro.is_absolute() or any(parte in {"..", ""} for parte in puro.parts):
            return False, f"caminho inseguro no backup: {membro.name}"
        membros.append(membro)
    return True, membros


def _resolver_arquivo_backup(arquivo: str | Path | None, destino: Path) -> Path | None:
    if arquivo is None or str(arquivo).strip() == "":
        backups = [b for b in listar_backups(destino) if b["tipo"] == "dados"]
        return Path(backups[0]["caminho"]) if backups else None
    p = Path(arquivo).expanduser()
    if p.exists():
        return p
    candidato = destino / str(arquivo)
    return candidato if candidato.exists() else None


def restaurar_backup(arquivo: str | Path | None = None, base_dados: str | Path | None = None,
                     destino_dir: str | Path | None = None, criar_seguranca: bool = True) -> dict[str, Any]:
    origem_dados = Path(base_dados) if base_dados is not None else _dados_padrao()
    destino = Path(destino_dir) if destino_dir else _backup_dir_padrao()
    try:
        caminho = _resolver_arquivo_backup(arquivo, destino)
        if caminho is None or not caminho.is_file():
            return {"ok": False, "erro": f"backup não encontrado: {arquivo or '(mais recente)'}"}
        backup_seguranca: dict[str, Any] | None = None
        restaurados: list[str] = []
        total_bytes = 0
        with trava_armazenamento(origem_dados):
            with tarfile.open(caminho, "r:gz") as tar:
                valido, membros = _validar_membros_tar(tar)
                if not valido:
                    return {"ok": False, "erro": str(membros)}
                nomes = {m.name for m in membros}
                if "manifest.json" in nomes:
                    try:
                        manifesto = json.loads(tar.extractfile("manifest.json").read().decode("utf-8"))  # type: ignore[union-attr]
                    except Exception as exc:
                        return {"ok": False, "erro": f"manifesto inválido: {exc}"}
                else:
                    manifesto = None
                if criar_seguranca and origem_dados.exists() and any(
                    p.is_file() and not _excluir_caminho(p.relative_to(origem_dados))
                    for p in origem_dados.rglob("*")
                ):
                    backup_seguranca = _criar_arquivo_backup(origem_dados, destino, "pre_restore", "alfred_pre_restore")
                origem_dados.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(prefix="alfred_restore_") as tmpdir:
                    tmp_root = Path(tmpdir)
                    for membro in membros:
                        if membro.name == "manifest.json" or membro.isdir():
                            continue
                        rel = PurePosixPath(membro.name)
                        alvo_tmp = tmp_root.joinpath(*rel.parts)
                        alvo_tmp.parent.mkdir(parents=True, exist_ok=True)
                        fonte = tar.extractfile(membro)
                        if fonte is None:
                            continue
                        with fonte, alvo_tmp.open("wb") as fh:
                            shutil.copyfileobj(fonte, fh)
                        alvo = origem_dados.joinpath(*rel.parts)
                        alvo.parent.mkdir(parents=True, exist_ok=True)
                        temporario = alvo.with_name(f".{alvo.name}.restore-{os.getpid()}.tmp")
                        shutil.copy2(alvo_tmp, temporario)
                        if rel.suffix.lower() in _SUFIXOS_SQLITE:
                            for sufixo in ("-wal", "-shm", "-journal"):
                                try:
                                    alvo.with_name(alvo.name + sufixo).unlink(missing_ok=True)
                                except Exception:
                                    pass
                        temporario.replace(alvo)
                        restaurados.append(rel.as_posix())
                        total_bytes += alvo.stat().st_size
        if backup_seguranca is not None:
            _rotacionar(destino, "alfred_pre_restore_*.tar.gz", int(os.environ.get("ALFRED_RESTORE_KEEP", "3")))
        return {
            "ok": True,
            "arquivo": str(caminho),
            "restaurados": restaurados,
            "total_arquivos": len(restaurados),
            "bytes": total_bytes,
            "backup_seguranca": backup_seguranca["arquivo"] if backup_seguranca else None,
            "manifesto": manifesto,
        }
    except Exception as exc:
        return {"ok": False, "erro": str(exc)}


_ALIAS_PRONTO = sys.modules.get(__name__)
if _ALIAS_PRONTO is not None:
    sys.modules.setdefault("armazenamento_alfred", _ALIAS_PRONTO)
    sys.modules.setdefault("nucleo.armazenamento_alfred", _ALIAS_PRONTO)
