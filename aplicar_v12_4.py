#!/usr/bin/env python3
"""Instalador transacional do NETRUNNER OS v12.4 funcional."""
from __future__ import annotations

import argparse
import compileall
import shutil
import sys
from datetime import datetime
from pathlib import Path

BUNDLE_ROOT = Path(__file__).resolve().parent
PAYLOAD = BUNDLE_ROOT / "payload"
FILES = (
    "alfred.py",
    "app/alfred_daemon.py",
    "app/alfred_socket.py",
    "nucleo/ferramentas_alfred.py",
    "nucleo/latencia_alfred.py",
    "nucleo/multitarefa_alfred_2.py",
    "nucleo/roteador_capacidades.py",
    "nucleo/seguranca_alfred.py",
    "nucleo/tool_registry.py",
    "servicos/idioma_alfred.py",
    "servicos/voz_alfred.py",
    "tests/test_capability_router_v124.py",
)
REQUIRED_EXISTING = (
    "alfred.py",
    "app/alfred_daemon.py",
    "app/alfred_socket.py",
    "nucleo/multitarefa_alfred_2.py",
    "servicos/voz_alfred.py",
)


def safe_target(root: Path, rel: str) -> Path:
    target = (root / rel).resolve()
    try:
        target.relative_to(root.resolve())
    except ValueError as exc:
        raise RuntimeError(f"Caminho fora da raiz do projeto: {rel}") from exc
    return target


def check_payload() -> list[Path]:
    missing = [rel for rel in FILES if not (PAYLOAD / rel).is_file()]
    if missing:
        raise RuntimeError("Payload incompleto: " + ", ".join(missing))
    py_files = [PAYLOAD / rel for rel in FILES if rel.endswith(".py")]
    for path in py_files:
        source = path.read_text(encoding="utf-8")
        compile(source, str(path), "exec")
    return py_files


def main() -> int:
    parser = argparse.ArgumentParser(description="Aplica NETRUNNER OS v12.4 sem alterar o design da UI.")
    parser.add_argument("--root", required=True, help="Raiz do projeto Alfred, por exemplo ~/Documentos/Alfred")
    parser.add_argument("--dry-run", action="store_true", help="Valida destinos e payload sem gravar arquivos")
    args = parser.parse_args()

    root = Path(args.root).expanduser().resolve()
    if not root.is_dir():
        print(f"[ERRO] Raiz do projeto não encontrada: {root}", file=sys.stderr)
        return 2

    try:
        check_payload()
        missing_core = [rel for rel in REQUIRED_EXISTING if not safe_target(root, rel).is_file()]
        if missing_core:
            raise RuntimeError(
                "A pasta indicada não parece ser a raiz desta instalação. Arquivos ausentes: "
                + ", ".join(missing_core)
            )

        targets = [(rel, safe_target(root, rel), PAYLOAD / rel) for rel in FILES]
        print("ALFRED // NETRUNNER OS v12.4 — atualização funcional")
        print(f"Raiz: {root}")
        print(f"Arquivos no pacote: {len(targets)}")
        print("Validação de sintaxe do payload: OK")
        for rel, target, _ in targets:
            state = "substituir" if target.exists() else "adicionar"
            print(f"  [{state}] {rel}")
        if args.dry_run:
            print("\n[DRY-RUN] Nenhum arquivo foi alterado.")
            return 0

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_root = root / "backups" / "NETRUNNER_OS_V12_4" / stamp
        written: list[tuple[Path, Path | None]] = []
        try:
            for rel, target, source in targets:
                target.parent.mkdir(parents=True, exist_ok=True)
                old_backup = None
                if target.exists():
                    old_backup = backup_root / rel
                    old_backup.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(target, old_backup)
                temp_target = target.with_name(target.name + ".v12_4_tmp")
                shutil.copy2(source, temp_target)
                temp_target.replace(target)
                written.append((target, old_backup))

            # Confirma sintaxe dos arquivos Python já no destino, sem gravar bytecode.
            for rel, target, _ in targets:
                if rel.endswith(".py"):
                    compile(target.read_text(encoding="utf-8"), str(target), "exec")
        except Exception:
            for target, old_backup in reversed(written):
                if old_backup and old_backup.exists():
                    shutil.copy2(old_backup, target)
                else:
                    target.unlink(missing_ok=True)
            raise

        print("\n[OK] Atualização aplicada e sintaxe validada.")
        print(f"[BACKUP] {backup_root}")
        print("[INFO] O serviço não foi reiniciado automaticamente.")
        print("[PRÓXIMO] Execute os testes descritos em README.md e reinicie alfred-agent.service se passarem.")
        return 0
    except Exception as exc:
        print(f"[ERRO] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
