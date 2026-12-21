from __future__ import annotations

import argparse
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

FILES = (
    "app/alfred_wake_listener.py",
    "servicos/perfil_desempenho_alfred.py",
    "scripts/reparar_wakeword_assets.py",
)


def choose_python(root: Path) -> Path:
    for p in (root / ".venv/bin/python", root / "venv/bin/python"):
        if p.exists():
            return p
    raise SystemExit("Venv não encontrado: esperado .venv/bin/python ou venv/bin/python.")


def same_file(source: Path, target: Path) -> bool:
    """Return True when source and target resolve to the same file/inode."""
    try:
        if source.resolve() == target.resolve():
            return True
        return source.exists() and target.exists() and os.path.samefile(source, target)
    except OSError:
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Aplica o hotfix v12.1 do wake-word no ALFRED.")
    parser.add_argument("--root", required=True)
    parser.add_argument(
        "--skip-download",
        action="store_true",
        help="Não baixar/validar os modelos auxiliares nesta execução.",
    )
    args = parser.parse_args()
    root = Path(args.root).expanduser().resolve()
    if not root.is_dir():
        raise SystemExit(f"Raiz do ALFRED não existe ou não é diretório: {root}")

    # Root edition: after extraction, this script and the payload are already
    # in the project tree. In that case source == target and copying is wrong.
    # Keep support for a separately extracted package directory as well.
    package_root = Path(__file__).resolve().parents[1]
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = root / ".backups_alfred" / f"wakeword_v12_1_{timestamp}"
    copied = 0
    already_in_place = 0

    for rel in FILES:
        source = package_root / rel
        target = root / rel
        if not source.is_file():
            raise SystemExit(f"Arquivo do hotfix ausente: {source}")
        target.parent.mkdir(parents=True, exist_ok=True)

        if same_file(source, target):
            already_in_place += 1
            print(f"[OK] já está na raiz, sem cópia: {target}")
            continue

        if target.exists():
            backup_target = backup / rel
            backup_target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup_target)
        shutil.copy2(source, target)
        copied += 1
        print(f"[OK] atualizado: {target}")

    dropin_dir = Path.home() / ".config/systemd/user/alfred-agent.service.d"
    dropin_dir.mkdir(parents=True, exist_ok=True)
    dropin = dropin_dir / "40-wakeword-stability.conf"
    dropin_text = f"""[Service]
Environment=ALFRED_DAEMON_VOICE=1
Environment=ALFRED_WAKEWORD_ENABLED=1
Environment=ALFRED_WAKEWORD_MODEL={root}/dados/voz/wakeword/alfred.tflite
Environment=ALFRED_WAKEWORD_FRAMEWORK=tflite
Environment=ALFRED_WAKEWORD_THRESHOLD=0.52
Environment=ALFRED_WAKEWORD_COOLDOWN=2.0
Environment=ALFRED_GAME_PROCESSES=gamescope,wine,wine64,proton,proton-preloader,wine-preloader
Environment=ALFRED_GAME_LAUNCHERS=steam,steamwebhelper,lutris,heroic
"""
    dropin.write_text(dropin_text, encoding="utf-8")
    print(f"[OK] drop-in systemd: {dropin}")

    py = choose_python(root)
    if not args.skip_download:
        assets_script = root / "scripts/reparar_wakeword_assets.py"
        if not assets_script.is_file():
            raise SystemExit(f"Script de reparo dos modelos auxiliares não encontrado: {assets_script}")
        subprocess.run(
            [str(py), str(assets_script), "--root", str(root), "--framework", "tflite"],
            check=True,
        )

    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "--user", "restart", "alfred-agent.service"], check=True)
    print("[OK] serviço residente recarregado e reiniciado.")
    print(f"[INFO] arquivos já presentes: {already_in_place}; arquivos copiados: {copied}")
    print("[INFO] consulte: ~/.local/bin/alfredctl status")
    print(f"[BACKUP] {backup if backup.exists() else 'nenhum arquivo anterior precisou de backup'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
