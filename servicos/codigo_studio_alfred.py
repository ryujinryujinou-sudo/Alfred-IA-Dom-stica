"""Backend do Code Studio: testes, git e terminal integrado com governança."""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

_COMANDOS_TESTE_PERMITIDOS = {
    "pytest", "python", "python3", "npm", "pnpm", "yarn", "cargo", "go", "node", "vitest", "jest",
}
_PADROES_DESTRUTIVOS = (
    r"\brm\s+-[a-z]*r[a-z]*f\b", r"\brm\s+-[a-z]*f[a-z]*r\b", r"\bmkfs\b", r"\bdd\s+if=",
    r"\bshutdown\b", r"\breboot\b", r"\bpoweroff\b", r"\bchmod\s+-R\s+777\s+/\b",
    r":\(\)\s*\{", r"\bcurl\b.*\|\s*(?:ba)?sh\b", r"\bwget\b.*\|\s*(?:ba)?sh\b",
    r"\bchpasswd\b", r"\bpasswd\b", r"\bfdisk\b", r"\bparted\b", r">\s*/dev/sd", r"\bsudo\b",
)
_METACARACTERES = re.compile(r"[;&|`$><\n\r]")
_PADROES_SENSIVEIS = (
    r"(?:^|[\\/\s'\"])[.]env(?:[.][a-z0-9_-]+)?(?:$|[\\/\s'\"])",
    r"(?:^|[\\/\s'\"])(?:[.]ssh|[.]gnupg|[.]aws|[.]azure|[.]kube)(?:[\\/\s'\"]|$)",
    r"(?:^|[\\/\s'\"])(?:id_rsa|id_dsa|id_ecdsa|id_ed25519|credentials[.]json|token[.]json|secrets[.]json|private[.]key|[.]netrc|[.]npmrc|[.]pypirc)(?:$|[\\/\s'\"])",
    r"(?:^|[\\/\s'\"])[.]?(?:pem|key|p12|pfx)[.]?|(?:^|[\\/\s'\"])(?:/etc/shadow|/etc/gshadow|/proc/[^\s]*/environ)(?:$|[\\/\s'\"])",
    r"\b(?:printenv|os[.]environ|process[.]env|socket[.]gethostname)\b",
)
_COMANDOS_BLOQUEADOS_AMBIENTE = {"printenv", "env", "export", "set", "declare", "compgen", "complete"}


def _validar_diretorio(caminho: str | Path) -> tuple[bool, Path | str]:
    p = Path(caminho or ".").expanduser()
    try:
        real = p.resolve()
    except Exception as exc:
        return False, f"diretório inválido: {exc}"
    if not real.exists() or not real.is_dir():
        return False, f"diretório não encontrado: {real}"
    return True, real


def _executar(args: list[str], cwd: Path, timeout: int = 60, env: dict[str, str] | None = None) -> dict[str, Any]:
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            args, cwd=str(cwd), capture_output=True, text=True, timeout=timeout,
            env=env or os.environ.copy(),
        )
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": (proc.stdout or "")[-12000:],
            "stderr": (proc.stderr or "")[-8000:],
            "duracao_s": round(time.perf_counter() - t0, 3),
            "comando": " ".join(shlex.quote(a) for a in args),
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "returncode": -1, "stdout": "", "stderr": f"tempo limite de {timeout}s excedido", "duracao_s": round(time.perf_counter() - t0, 3), "comando": " ".join(shlex.quote(a) for a in args)}
    except FileNotFoundError as exc:
        return {"ok": False, "returncode": -127, "stdout": "", "stderr": str(exc), "duracao_s": round(time.perf_counter() - t0, 3), "comando": " ".join(shlex.quote(a) for a in args)}
    except Exception as exc:
        return {"ok": False, "returncode": -1, "stdout": "", "stderr": str(exc), "duracao_s": round(time.perf_counter() - t0, 3), "comando": " ".join(shlex.quote(a) for a in args)}


def git_status(caminho: str | Path) -> dict[str, Any]:
    ok, real = _validar_diretorio(caminho)
    if not ok:
        return {"ok": False, "erro": str(real)}
    if not shutil.which("git") or not (Path(real) / ".git").exists() and not _git_top(Path(real)):
        return {"ok": False, "erro": "diretório não é um repositório git"}
    branch = _executar(["git", "rev-parse", "--abbrev-ref", "HEAD"], Path(real), timeout=10)
    status = _executar(["git", "status", "--porcelain=v1", "-b"], Path(real), timeout=10)
    if not status["ok"]:
        return {"ok": False, "erro": status["stderr"] or "falha ao consultar git"}
    linhas = [l for l in status["stdout"].splitlines() if l.strip()]
    arquivos = []
    for l in linhas:
        if l.startswith("##"):
            continue
        arquivos.append({"status": l[:2].strip() or "?", "caminho": l[3:].strip()})
    return {
        "ok": True, "caminho": str(real),
        "branch": (branch["stdout"].strip() if branch["ok"] else ""),
        "cabeçalho": linhas[0] if linhas and linhas[0].startswith("##") else "",
        "arquivos": arquivos, "total_alteracoes": len(arquivos),
        "limpo": len(arquivos) == 0,
    }


def _git_top(real: Path) -> bool:
    try:
        r = subprocess.run(["git", "-C", str(real), "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=5)
        return r.returncode == 0
    except Exception:
        return False


def git_diff(caminho: str | Path, arquivo: str | None = None, staged: bool = False, max_chars: int = 12000) -> dict[str, Any]:
    ok, real = _validar_diretorio(caminho)
    if not ok:
        return {"ok": False, "erro": str(real)}
    if not _git_top(Path(real)):
        return {"ok": False, "erro": "diretório não é um repositório git"}
    args = ["git", "diff", "--no-color"]
    if staged:
        args.append("--cached")
    if arquivo:
        rel = str(arquivo).replace("\\", "/")
        if rel.startswith("/") or ".." in Path(rel).parts:
            return {"ok": False, "erro": "arquivo deve ser um caminho relativo dentro do repositório"}
        args.extend(["--", rel])
    res = _executar(args, Path(real), timeout=15)
    if not res["ok"]:
        return {"ok": False, "erro": res["stderr"] or "falha no git diff"}
    diff = res["stdout"]
    truncado = len(diff) > max_chars
    return {"ok": True, "diff": diff[:max_chars], "truncado": truncado, "bytes": len(res["stdout"]), "staged": bool(staged), "arquivos_alterados": _contar_arquivos_diff(diff)}


def _contar_arquivos_diff(diff: str) -> int:
    return len(re.findall(r"^diff --git ", diff, flags=re.M))


def diagnosticar_projeto(caminho: str | Path) -> dict[str, Any]:
    ok, real = _validar_diretorio(caminho)
    if not ok:
        return {"ok": False, "erro": str(real)}
    raiz = Path(real)
    contagem: dict[str, int] = {}
    testes: list[str] = []
    ignorar = {"venv", ".venv", "node_modules", "__pycache__", ".git", "backups", ".backups_alfred", "payload"}
    for base, dirs, arquivos in os.walk(raiz):
        dirs[:] = [d for d in dirs if d not in ignorar and not d.startswith(".")]
        for nome in arquivos:
            ext = Path(nome).suffix.lower()
            if ext:
                contagem[ext] = contagem.get(ext, 0) + 1
            if (nome.startswith("test_") or nome.endswith("_test.py")) and ext == ".py":
                if len(testes) < 200:
                    testes.append(str((Path(base) / nome).relative_to(raiz)))
    git = git_status(raiz)
    return {
        "ok": True, "caminho": str(raiz),
        "linguagens": dict(sorted(contagem.items(), key=lambda kv: kv[1], reverse=True)[:10]),
        "arquivos_teste": sorted(testes), "total_testes": len(testes),
        "git": git if git.get("ok") else {"ok": False, "erro": git.get("erro")},
        "gerenciadores": [n for n in ("pyproject.toml", "requirements.txt", "package.json", "Cargo.toml", "go.mod") if (raiz / n).exists()],
    }


def detectar_comando_testes(caminho: str | Path) -> dict[str, Any]:
    """Detecta a suíte de testes real do projeto (pytest/unittest ou script npm)."""
    ok, real = _validar_diretorio(caminho)
    if not ok:
        return {"ok": False, "erro": str(real), "tem_testes": False, "comando": None, "runner": ""}
    raiz = Path(real)
    pacote = raiz / "package.json"
    if pacote.exists():
        try:
            dados = json.loads(pacote.read_text(encoding="utf-8"))
            script = str((dados.get("scripts") or {}).get("test") or "").strip()
            if script and "no test specified" not in script.lower():
                return {"ok": True, "tem_testes": True, "comando": "npm test", "runner": "npm"}
        except Exception:
            pass
    total_py = 0
    ignorar = {"venv", ".venv", "node_modules", "__pycache__", ".git", "backups", ".backups_alfred", "payload"}
    for base, dirs, arquivos in os.walk(raiz):
        dirs[:] = [d for d in dirs if d not in ignorar and not d.startswith(".")]
        for nome in arquivos:
            if Path(nome).suffix.lower() == ".py" and (nome.startswith("test_") or nome.endswith("_test.py")):
                total_py += 1
                if total_py >= 200:
                    break
        if total_py >= 200:
            break
    if total_py > 0:
        tem_cfg_pytest = any(
            (raiz / nome).exists() for nome in ("tests", "pytest.ini", "pyproject.toml", "setup.cfg")
        )
        return {
            "ok": True,
            "tem_testes": True,
            "comando": None,
            "runner": "pytest" if tem_cfg_pytest else "unittest",
            "arquivos_teste": total_py,
        }
    return {"ok": True, "tem_testes": False, "comando": None, "runner": "", "arquivos_teste": 0}


def _validar_comando_teste(comando: str | None, raiz: Path) -> tuple[bool, list[str] | str]:
    if not comando:
        if (raiz / "tests").exists() or (raiz / "pytest.ini").exists() or (raiz / "pyproject.toml").exists():
            return True, [sys.executable, "-m", "pytest", "-q"]
        return True, [sys.executable, "-m", "unittest", "discover", "-v"]
    texto = str(comando).strip()
    if not texto:
        return False, "comando vazio"
    if _METACARACTERES.search(texto):
        return False, "metacaracteres de shell não são permitidos"
    try:
        partes = shlex.split(texto)
    except ValueError as exc:
        return False, f"comando inválido: {exc}"
    binario = Path(partes[0]).name if partes else ""
    if not partes or binario not in _COMANDOS_TESTE_PERMITIDOS:
        return False, f"comando de teste não permitido: {partes[0] if partes else ''}"
    if binario in {"python", "python3"}:
        if len(partes) < 3 or partes[1] != "-m" or partes[2] not in {"pytest", "unittest"}:
            return False, "python só é permitido com -m pytest/unittest"
    return True, partes


def executar_testes(caminho: str | Path, comando: str | None = None, timeout: int = 120) -> dict[str, Any]:
    ok, real = _validar_diretorio(caminho)
    if not ok:
        return {"ok": False, "erro": str(real), "saida": ""}
    raiz = Path(real)
    permitido, resultado = _validar_comando_teste(comando, raiz)
    if not permitido:
        return {"ok": False, "erro": str(resultado), "saida": ""}
    args = resultado if isinstance(resultado, list) else []
    env = os.environ.copy()
    env.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    res = _executar(args, raiz, timeout=max(5, min(600, int(timeout))), env=env)
    res["saida"] = (res.get("stdout", "") + "\n" + res.get("stderr", "")).strip()[-6000:]
    res["resumo"] = _resumir_saida_testes(res["saida"], res["returncode"])
    return res


def _resumir_saida_testes(saida: str, returncode: int) -> str:
    linhas = [l.strip() for l in str(saida or "").splitlines() if l.strip()]
    for linha in reversed(linhas):
        if any(p in linha.lower() for p in ("passed", "failed", "error", "ok", "tests run", "falhou")):
            return linha[:220]
    return "Testes passaram." if returncode == 0 else f"Testes falharam (código {returncode})."


def _validar_comando_terminal_seguro(real: Path, comando: str, aprovado: bool = True) -> tuple[bool, list[str], str, bool]:
    """Valida o comando contra a política do terminal integrado.

    Retorna (ok, partes, mensagem, bloqueado).
    """
    if not aprovado:
        return False, [], "AÇÃO BLOQUEADA: executar comando no terminal do Code Studio exige aprovação explícita.", True
    texto = str(comando or "").strip()
    if not texto:
        return False, [], "ERRO: comando vazio.", False
    baixo = texto.lower()
    for padrao in _PADROES_DESTRUTIVOS:
        if re.search(padrao, baixo):
            return False, [], "AÇÃO BLOQUEADA PELA POLÍTICA DE SEGURANÇA: comando destrutivo detectado.", True
    if _METACARACTERES.search(texto):
        return False, [], "ERRO: operadores de shell não são permitidos no terminal integrado.", False
    try:
        partes = shlex.split(texto)
    except ValueError as exc:
        return False, [], f"ERRO: comando inválido: {exc}", False
    if not partes:
        return False, [], "ERRO: comando vazio.", False
    if partes[0] == "python" and not shutil.which("python"):
        alternativo = shutil.which("python3") or (sys.executable if Path(sys.executable).exists() else "")
        if alternativo:
            partes[0] = alternativo
    executavel = Path(partes[0]).name.lower()
    if executavel in _COMANDOS_BLOQUEADOS_AMBIENTE:
        return False, [], "AÇÃO BLOQUEADA PELA POLÍTICA DE SEGURANÇA: leitura de ambiente/segredos não é permitida no terminal integrado.", True
    for padrao in _PADROES_SENSIVEIS:
        if re.search(padrao, baixo):
            return False, [], "AÇÃO BLOQUEADA PELA POLÍTICA DE SEGURANÇA: acesso a caminho ou informação sensível detectado.", True
    if not shutil.which(partes[0]) and not (real / partes[0]).exists():
        return False, [], f"ERRO: comando não encontrado: {partes[0]}", False
    return True, partes, "", False


def executar_comando_terminal_detalhado(
    caminho: str | Path,
    comando: str,
    timeout: int = 60,
    aprovado: bool = False,
) -> dict[str, Any]:
    """Executa um comando no projeto e devolve resultado estruturado e auditável."""
    def _falha(mensagem: str, *, bloqueado: bool = False, partes: list[str] | None = None) -> dict[str, Any]:
        return {
            "ok": False,
            "bloqueado": bloqueado,
            "returncode": None,
            "stdout": "",
            "stderr": "",
            "saida": "",
            "duracao_s": 0.0,
            "comando": " ".join(shlex.quote(a) for a in (partes or [])) or str(comando or "").strip(),
            "erro": mensagem,
            "mensagem": mensagem,
        }

    if not aprovado:
        return _falha("AÇÃO BLOQUEADA: executar comando no terminal do Code Studio exige aprovação explícita.", bloqueado=True)
    ok, real = _validar_diretorio(caminho)
    if not ok:
        return _falha(f"ERRO: {real}")
    permitido, partes, mensagem, bloqueado = _validar_comando_terminal_seguro(Path(real), comando, aprovado=True)
    if not permitido:
        return _falha(mensagem, bloqueado=bloqueado, partes=partes)
    res = _executar(partes, Path(real), timeout=max(1, min(300, int(timeout))))
    saida = (res.get("stdout", "") + ("\n" + res.get("stderr", "") if res.get("stderr") else "")).strip()
    cabecalho = f"$ {res['comando']}\n[rc={res['returncode']} em {res['duracao_s']:.2f}s]"
    texto_saida = saida[-8000:] if saida else "(sem saída)"
    return {
        "ok": bool(res.get("ok")),
        "bloqueado": False,
        "returncode": int(res.get("returncode", -1)),
        "stdout": str(res.get("stdout", "")),
        "stderr": str(res.get("stderr", "")),
        "saida": texto_saida,
        "duracao_s": float(res.get("duracao_s", 0.0)),
        "comando": str(res.get("comando") or " ".join(shlex.quote(a) for a in partes)),
        "erro": "" if res.get("ok") else (str(res.get("stderr") or "").strip() or f"comando finalizou com código {res.get('returncode')}"),
        "mensagem": f"{cabecalho}\n{texto_saida}",
    }


def executar_comando_terminal(caminho: str | Path, comando: str, timeout: int = 60, aprovado: bool = False) -> str:
    detalhado = executar_comando_terminal_detalhado(caminho, comando, timeout=timeout, aprovado=aprovado)
    return str(detalhado.get("mensagem") or detalhado.get("erro") or "ERRO: falha ao executar comando.")
