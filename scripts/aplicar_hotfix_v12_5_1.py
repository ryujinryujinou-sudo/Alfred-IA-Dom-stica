#!/usr/bin/env python3
from __future__ import annotations

import argparse
import ast
import shutil
from datetime import datetime
from pathlib import Path

MARKER = "# NETRUNNER OS v12.5.1 :: daemon-import-fix"
OLD_IMPORT = "from roteador_capacidades import executar_capacidade"
NEW_BLOCK = '''# NETRUNNER OS v12.5.1 :: daemon-import-fix\n# app/alfred_daemon.py é executado como script; garantir que a raiz do projeto\n# esteja no sys.path para importar o roteador localizado em nucleo/.\nfrom pathlib import Path as _AlfredPath\n_ALFRED_ROOT = _AlfredPath(__file__).resolve().parents[1]\nif str(_ALFRED_ROOT) not in sys.path:\n    sys.path.insert(0, str(_ALFRED_ROOT))\nfrom nucleo.roteador_capacidades import executar_capacidade'''


def backup(path: Path, root: Path, backup_root: Path) -> Path:
    rel = path.relative_to(root)
    dest = backup_root / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, dest)
    return dest


def patch_daemon(root: Path) -> tuple[bool, str]:
    path = root / "app" / "alfred_daemon.py"
    text = path.read_text(encoding="utf-8")
    if MARKER in text:
        return False, str(path)
    if OLD_IMPORT not in text:
        if "from nucleo.roteador_capacidades import executar_capacidade" in text:
            # Já está corrigido, mas pode não ter o bootstrap de raiz.
            if "_ALFRED_ROOT =" in text:
                return False, str(path)
            needle = "from nucleo.roteador_capacidades import executar_capacidade"
            text = text.replace(needle, NEW_BLOCK, 1)
        else:
            raise RuntimeError(f"Import esperado não encontrado em {path}")
    else:
        text = text.replace(OLD_IMPORT, NEW_BLOCK, 1)
    path.write_text(text, encoding="utf-8")
    return True, str(path)


def patch_notes(root: Path, stamp: str, backup_path: str) -> Path:
    path = root / "NOTAS_V12_5_1.md"
    path.write_text(f'''# A.L.F.R.E.D. // NETRUNNER OS — v12.5.1\n\nAplicado em: {stamp}\n\n## Correção\n\nCorreção do caminho de importação do roteador de capacidades no daemon residente.\nO daemon é executado como `app/alfred_daemon.py`; por isso o diretório raiz do projeto agora é inserido explicitamente no `sys.path` antes de importar `nucleo.roteador_capacidades`.\n\n## Sintoma corrigido\n\n`ModuleNotFoundError: No module named 'roteador_capacidades'`\n\n## Escopo\n\nSomente correção funcional de importação. Nenhuma alteração de front-end/UI.\n\n## Backup\n\n- {backup_path if backup_path else 'nenhum backup novo'}\n''', encoding="utf-8")
    return path


def main() -> int:
    ap = argparse.ArgumentParser(description="Corrige o import do router do daemon NETRUNNER OS v12.5.1")
    ap.add_argument("--root", default=".")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    daemon = root / "app" / "alfred_daemon.py"
    if not daemon.exists():
        raise SystemExit(f"[ERRO] arquivo não encontrado: {daemon}")

    if args.dry_run:
        text = daemon.read_text(encoding="utf-8")
        print("[DRY-RUN] NETRUNNER OS v12.5.1")
        needs = OLD_IMPORT in text or ("from nucleo.roteador_capacidades import executar_capacidade" in text and MARKER not in text)
        print(f"[DRY-RUN] daemon: {'PATCH' if needs else 'OK'}")
        print("[DRY-RUN] nenhum arquivo alterado")
        return 0

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_root = root / "backups" / "NETRUNNER_OS_V12_5_1" / stamp
    backup_path = backup(daemon, root, backup_root)
    original = daemon.read_text(encoding="utf-8")
    try:
        changed, _ = patch_daemon(root)
        ast.parse(daemon.read_text(encoding="utf-8"))
    except Exception:
        daemon.write_text(original, encoding="utf-8")
        shutil.rmtree(backup_root, ignore_errors=True)
        raise

    notes = patch_notes(root, stamp, str(backup_path))
    print("[OK] NETRUNNER OS v12.5.1 aplicado")
    print(f"[OK] daemon alterado: {changed}")
    print(f"[OK] backup: {backup_path}")
    print(f"[OK] notas: {notes}")
    print("[PRÓXIMO] python -m py_compile app/alfred_daemon.py")
    print("[PRÓXIMO] systemctl --user daemon-reload")
    print("[PRÓXIMO] systemctl --user restart alfred-agent.service")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
