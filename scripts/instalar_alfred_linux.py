from __future__ import annotations

import argparse
import os
import shutil
import subprocess
from pathlib import Path


def run(cmd: list[str], cwd: Path | None = None) -> None:
    print("+", " ".join(cmd))
    subprocess.run(cmd, cwd=cwd, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Instala o ALFRED como app/serviço de usuário no Linux Mint")
    parser.add_argument("--root", required=True)
    args = parser.parse_args()
    root = Path(args.root).expanduser().resolve()
    if not (root / ".venv" / "bin" / "python").exists():
        raise SystemExit(f"Ambiente virtual não encontrado em {root / '.venv'}")

    service_dir = Path.home() / ".config" / "systemd" / "user"
    apps_dir = Path.home() / ".local" / "share" / "applications"
    service_dir.mkdir(parents=True, exist_ok=True)
    apps_dir.mkdir(parents=True, exist_ok=True)

    source_unit = root / "v10_overlay" / "systemd" / "alfred-agent.service"
    unit = source_unit.read_text(encoding="utf-8").replace("%h/Documentos/Alfred", str(root))
    unit = unit.replace(f"EnvironmentFile=-{Path.home()}/Documentos/Alfred/.env", f"EnvironmentFile=-{root}/.env")
    (service_dir / "alfred-agent.service").write_text(unit, encoding="utf-8")

    desktop = (root / "v10_overlay" / "desktop" / "alfred.desktop.in").read_text(encoding="utf-8").replace("@ROOT@", str(root))
    (apps_dir / "alfred.desktop").write_text(desktop, encoding="utf-8")

    ctl_target = Path.home() / ".local" / "bin" / "alfredctl"
    ctl_target.parent.mkdir(parents=True, exist_ok=True)
    source_ctl = root / "v10_overlay" / "scripts" / "alfredctl"
    ctl_target.write_text(source_ctl.read_text(encoding="utf-8").replace('${ROOT}/..', '${ROOT}/..'), encoding="utf-8")
    # O launcher usa o root do próprio script, então criamos um wrapper simples para o projeto.
    ctl_target.write_text(f"#!/usr/bin/env bash\nexec {root / '.venv' / 'bin' / 'python'} -m app.alfredctl \"$@\"\n", encoding="utf-8")
    ctl_target.chmod(0o755)

    autostart = Path.home() / ".config" / "autostart"
    autostart.mkdir(parents=True, exist_ok=True)
    auto = autostart / "alfred-agent.desktop"
    auto.write_text(
        "[Desktop Entry]\nType=Application\nName=ALFRED Agent\nExec=systemctl --user start alfred-agent.service\nX-GNOME-Autostart-enabled=true\nNoDisplay=true\n",
        encoding="utf-8",
    )

    run(["systemctl", "--user", "daemon-reload"])
    run(["systemctl", "--user", "enable", "--now", "alfred-agent.service"])

    print("\nALFRED instalado como serviço de usuário.")
    print(f"Launcher GUI: {apps_dir / 'alfred.desktop'}")
    print(f"CLI: {ctl_target}")
    print("Nota: o daemon não é root; ações privilegiadas continuam passando pela governança/pkexec.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
