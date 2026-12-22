from __future__ import annotations

import argparse
import subprocess
from pathlib import Path


def run(cmd: list[str], cwd: Path | None = None) -> None:
    print("+", " ".join(cmd))
    subprocess.run(cmd, cwd=cwd, check=True)


def resolve_overlay(root: Path) -> Path:
    candidates = [root / "v11_overlay", root]
    for candidate in candidates:
        if (candidate / "systemd/alfred-agent.service").exists() and (candidate / "desktop/alfred.desktop.in").exists():
            return candidate
    raise SystemExit(
        "Overlay v11 não encontrado. Esperado em: "
        + ", ".join(str(p) for p in candidates)
    )


def find_python(root: Path) -> Path:
    candidates = [root / ".venv/bin/python", root / "venv/bin/python"]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    raise SystemExit(
        "Venv ausente. Procurei por: "
        + ", ".join(str(p) for p in candidates)
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="Instala/atualiza o A.L.F.R.E.D. v11 no Linux Mint")
    ap.add_argument("--root", required=True)
    ap.add_argument("--download-wakeword", action="store_true")
    args = ap.parse_args()

    root = Path(args.root).expanduser().resolve()
    overlay = resolve_overlay(root)
    python = find_python(root)

    print(f"[ALFRED] raiz: {root}")
    print(f"[ALFRED] overlay: {overlay}")
    print(f"[ALFRED] python: {python}")

    service_dir = Path.home() / ".config/systemd/user"
    apps_dir = Path.home() / ".local/share/applications"
    autostart_dir = Path.home() / ".config/autostart"
    bin_dir = Path.home() / ".local/bin"
    for d in (service_dir, apps_dir, autostart_dir, bin_dir):
        d.mkdir(parents=True, exist_ok=True)

    unit = (overlay / "systemd/alfred-agent.service").read_text(encoding="utf-8")
    unit = unit.replace("%h/Documentos/Alfred", str(root))
    unit = unit.replace(
        f"Environment=ALFRED_WAKEWORD_MODEL={root}/dados/voz/wakeword/alfred.tflite",
        f"Environment=ALFRED_WAKEWORD_MODEL={root}/dados/voz/wakeword/alfred.tflite",
    )
    (service_dir / "alfred-agent.service").write_text(unit, encoding="utf-8")

    desktop = (overlay / "desktop/alfred.desktop.in").read_text(encoding="utf-8").replace("@ROOT@", str(root))
    if "recursos/avatar_alfred.png" not in desktop and (root / "recursos/avatar_alfred.png").exists():
        desktop = desktop.replace(f"Icon={root}/desktop/alfred.svg", f"Icon={root}/recursos/avatar_alfred.png")
    (apps_dir / "alfred.desktop").write_text(desktop, encoding="utf-8")
    (apps_dir / "alfred.desktop").chmod(0o755)
    desktop_shortcut = Path.home() / "Desktop" / "Alfred.desktop"
    desktop_shortcut.parent.mkdir(parents=True, exist_ok=True)
    desktop_shortcut.write_text(desktop, encoding="utf-8")
    desktop_shortcut.chmod(0o755)
    try:
        subprocess.run(["gio", "set", str(desktop_shortcut), "metadata::trusted", "true"], check=False)
    except Exception:
        pass
    setup = (overlay / "desktop/alfred-setup.desktop.in").read_text(encoding="utf-8").replace("@ROOT@", str(root))
    (apps_dir / "alfred-setup.desktop").write_text(setup, encoding="utf-8")

    ctl = bin_dir / "alfredctl"
    ctl.write_text(
        f"#!/usr/bin/env bash\ncd {str(root)!r}\nexec {python} -m app.alfredctl \"$@\"\n",
        encoding="utf-8",
    )
    ctl.chmod(0o755)

    autostart = autostart_dir / "alfred-agent.desktop"
    autostart.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=ALFRED Agent\n"
        "Exec=systemctl --user start alfred-agent.service\n"
        "X-GNOME-Autostart-enabled=true\n"
        "NoDisplay=true\n",
        encoding="utf-8",
    )

    gui_autostart = autostart_dir / "alfred-gui.desktop"
    gui_autostart.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=ALFRED // NETRUNNER OS\n"
        "Comment=Inicia o assistente ALFRED com a sessão gráfica\n"
        f"Exec={root}/desktop/alfred-autostart.sh\n"
        f"Icon={root}/recursos/avatar_alfred.png\n"
        "Terminal=false\n"
        "X-GNOME-Autostart-enabled=true\n"
        "X-GNOME-Autostart-Delay=4\n"
        "StartupNotify=false\n",
        encoding="utf-8",
    )

    run(["systemctl", "--user", "daemon-reload"])
    run(["systemctl", "--user", "enable", "--now", "alfred-agent.service"])

    if args.download_wakeword:
        wake_installer = overlay / "scripts/instalar_wakeword_python312.py"
        downloader = overlay / "scripts/baixar_wakeword_alfred.py"
        if not wake_installer.exists():
            raise SystemExit(f"Instalador do wake-word ausente: {wake_installer}")
        if not downloader.exists():
            raise SystemExit(f"Downloader do wake-word ausente: {downloader}")
        run([str(python), str(wake_installer), "--root", str(root)])
        run([str(python), str(downloader), "--root", str(root)])
        run(["systemctl", "--user", "restart", "alfred-agent.service"])

    print("ALFRED v11 instalado/atualizado.")
    print("O agente residente inicia com a sessão do usuário.")
    print("Abra 'ALFRED // NETRUNNER OS' pelo menu do Linux Mint.")
    print("A configuração do wake-word pode ser aberta por 'ALFRED — Configuração inicial'.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
