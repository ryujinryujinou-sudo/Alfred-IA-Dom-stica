#!/usr/bin/env python3
from __future__ import annotations

import argparse
import ast
import shutil
from datetime import datetime
from pathlib import Path

MARKER = "# NETRUNNER OS v12.5.2 :: capability-router-api-fix"

def backup(path: Path, root: Path, backup_root: Path) -> Path:
    rel = path.relative_to(root)
    dest = backup_root / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, dest)
    return dest


def patch_router(root: Path) -> tuple[bool, str]:
    path = root / "nucleo" / "roteador_capacidades.py"
    if not path.exists():
        raise RuntimeError(f"Roteador não encontrado: {path}")
    text = path.read_text(encoding="utf-8")
    if MARKER in text:
        return False, str(path)
    if "def resolver_capacidade(" in text:
        # API already exists; just stamp the hotfix marker before it.
        needle = "def resolver_capacidade("
        text = text.replace(needle, MARKER + "\n" + needle, 1)
    else:
        marker = "\n\n# NETRUNNER OS v12.5.2 :: compatibility alias\ndef resolver_capacidade(texto: str) -> str | None:\n    \"\"\"Compatibilidade para consumidores que esperam resolver_capacidade().\"\"\"\n    return classificar_capacidade(texto)\n"
        anchor = "\n\n__all__ ="
        if anchor in text:
            text = text.replace(anchor, marker + anchor, 1)
        else:
            text = text.rstrip() + marker + "\n"
    # Preserve explicit export list if present.
    if "__all__" in text and '"resolver_capacidade"' not in text:
        text = text.replace('"classificar_capacidade", "executar_capacidade"', '"classificar_capacidade", "resolver_capacidade", "executar_capacidade"', 1)
    path.write_text(text, encoding="utf-8")
    return True, str(path)


def patch_daemon(root: Path) -> tuple[bool, str]:
    path = root / "app" / "alfred_daemon.py"
    if not path.exists():
        raise RuntimeError(f"Daemon não encontrado: {path}")
    text = path.read_text(encoding="utf-8")
    changed = False
    if MARKER not in text:
        # datetime is required by the persistent Voice Link log introduced in v12.5.
        if "from datetime import datetime" not in text:
            lines = text.splitlines(keepends=True)
            insert_at = 0
            while insert_at < len(lines) and (lines[insert_at].startswith("#!") or lines[insert_at].startswith("#") or not lines[insert_at].strip()):
                insert_at += 1
            # Prefer placing after future imports/import section.
            future_end = insert_at
            while future_end < len(lines) and (lines[future_end].startswith("from __future__") or not lines[future_end].strip()):
                future_end += 1
            insert_at = future_end
            lines.insert(insert_at, "from datetime import datetime\n")
            text = "".join(lines)
            changed = True
        # Stamp marker immediately after the first future/import block.
        if MARKER not in text:
            needle = "from datetime import datetime\n"
            if needle in text:
                text = text.replace(needle, needle + MARKER + "\n", 1)
            else:
                text = MARKER + "\n" + text
            changed = True
    path.write_text(text, encoding="utf-8")
    return changed, str(path)


def patch_notes(root: Path, stamp: str, backups: list[str]) -> Path:
    path = root / "NOTAS_V12_5_2.md"
    path.write_text(f'''# A.L.F.R.E.D. // NETRUNNER OS — v12.5.2\n\nAplicado em: {stamp}\n\n## Correções\n\n- Compatibilidade da API `resolver_capacidade()` no roteador de capacidades.\n- Import explícito de `datetime` no daemon, usado pelo log persistente do Voice Link.\n- Nenhuma alteração de front-end/UI.\n\n## Sintomas corrigidos\n\n- `cannot import name 'resolver_capacidade' from 'nucleo.roteador_capacidades'`\n- `NameError: name 'datetime' is not defined` ao abrir o Voice Link.\n\n## Backups\n\n{chr(10).join('- ' + x for x in backups) if backups else '- Nenhum backup novo.'}\n''', encoding="utf-8")
    return path


def main() -> int:
    ap = argparse.ArgumentParser(description="Aplica o hotfix funcional NETRUNNER OS v12.5.2")
    ap.add_argument("--root", default=".")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    router = root / "nucleo" / "roteador_capacidades.py"
    daemon = root / "app" / "alfred_daemon.py"
    for p in (router, daemon):
        if not p.exists():
            raise SystemExit(f"[ERRO] arquivo obrigatório não encontrado: {p}")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_root = root / "backups" / "NETRUNNER_OS_V12_5_2" / stamp
    if args.dry_run:
        rt = router.read_text(encoding="utf-8")
        dt = daemon.read_text(encoding="utf-8")
        print("[DRY-RUN] NETRUNNER OS v12.5.2")
        print(f"[DRY-RUN] router: {'PATCH' if ('def resolver_capacidade(' not in rt or MARKER not in rt) else 'OK'}")
        print(f"[DRY-RUN] daemon: {'PATCH' if ('from datetime import datetime' not in dt or MARKER not in dt) else 'OK'}")
        print("[DRY-RUN] nenhum arquivo alterado")
        return 0

    originals = {router: router.read_text(encoding="utf-8"), daemon: daemon.read_text(encoding="utf-8")}
    backup_paths = [str(backup(p, root, backup_root)) for p in (router, daemon)]
    try:
        router_changed, _ = patch_router(root)
        daemon_changed, _ = patch_daemon(root)
        for p in (router, daemon):
            ast.parse(p.read_text(encoding="utf-8"))
    except Exception:
        for p, original in originals.items():
            p.write_text(original, encoding="utf-8")
        shutil.rmtree(backup_root, ignore_errors=True)
        raise
    notes = patch_notes(root, stamp, backup_paths)
    print("[OK] NETRUNNER OS v12.5.2 aplicado")
    print(f"[OK] router alterado: {router_changed}")
    print(f"[OK] daemon alterado: {daemon_changed}")
    print(f"[OK] backup: {backup_root}")
    print(f"[OK] notas: {notes}")
    print("[PRÓXIMO] python -m py_compile app/alfred_daemon.py nucleo/roteador_capacidades.py")
    print("[PRÓXIMO] systemctl --user daemon-reload")
    print("[PRÓXIMO] systemctl --user restart alfred-agent.service")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
