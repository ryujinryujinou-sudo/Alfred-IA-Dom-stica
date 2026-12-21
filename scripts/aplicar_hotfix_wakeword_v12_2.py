from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path


def service_python(root: Path) -> Path:
    try:
        raw = subprocess.check_output(
            ["systemctl", "--user", "show", "alfred-agent.service", "-p", "ExecStart", "--value"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        match = re.search(r"(?:path=)?([^ ;{}]+/python(?:3(?:\.\d+)?)?)", raw)
        if match:
            candidate = Path(match.group(1)).expanduser()
            if candidate.is_file() and candidate.resolve().is_relative_to(root.resolve()):
                return candidate
    except Exception:
        pass
    for candidate in (root / ".venv/bin/python", root / "venv/bin/python"):
        if candidate.is_file():
            return candidate
    raise SystemExit("Não encontrei o Python do serviço. Verifique ExecStart do alfred-agent.service.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Aplica a correção v12.2 do reparador de wake-word.")
    parser.add_argument("--root", required=True)
    args = parser.parse_args()
    root = Path(args.root).expanduser().resolve()
    if not root.is_dir():
        raise SystemExit(f"Diretório do ALFRED não encontrado: {root}")

    repair = root / "scripts/reparar_wakeword_assets.py"
    if not repair.is_file():
        raise SystemExit(f"Arquivo ausente: {repair}. Extraia o ZIP v12.2 na raiz do projeto.")

    python = service_python(root)
    print(f"[ALFRED] raiz: {root}")
    print(f"[ALFRED] Python do serviço: {python}")
    print("[ALFRED] reparando/validando assets com a preparação correta dos tensores...")
    subprocess.run([str(python), str(repair), "--root", str(root), "--framework", "tflite"], check=True)

    dropin_dir = Path.home() / ".config/systemd/user/alfred-agent.service.d"
    dropin_dir.mkdir(parents=True, exist_ok=True)
    dropin = dropin_dir / "40-wakeword-stability.conf"
    dropin_text = "\n".join([
        "[Service]",
        "Environment=ALFRED_DAEMON_VOICE=1",
        "Environment=ALFRED_WAKEWORD_ENABLED=1",
        f"Environment=ALFRED_WAKEWORD_MODEL={root}/dados/voz/wakeword/alfred.tflite",
        "Environment=ALFRED_WAKEWORD_FRAMEWORK=tflite",
        "Environment=ALFRED_WAKEWORD_THRESHOLD=0.52",
        "Environment=ALFRED_WAKEWORD_COOLDOWN=2.0",
        "Environment=ALFRED_GAME_PROCESSES=gamescope,wine,wine64,proton,proton-preloader,wine-preloader",
        "Environment=ALFRED_GAME_LAUNCHERS=steam,steamwebhelper,lutris,heroic",
        "",
    ])
    dropin.write_text(dropin_text, encoding="utf-8")
    print(f"[OK] configuração systemd: {dropin}")
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "--user", "restart", "alfred-agent.service"], check=True)
    print("[OK] serviço reiniciado com o reparo concluído.")
    print("[PRÓXIMO] ~/.local/bin/alfredctl status")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
