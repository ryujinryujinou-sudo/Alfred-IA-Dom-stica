from __future__ import annotations

import argparse
import ast
import re
import shutil
from datetime import datetime
from pathlib import Path


MARK = "# NETRUNNER_V10_DESKTOP_AGENT"


def backup(path: Path, root: Path) -> None:
    backup_dir = root / ".backups_alfred" / (datetime.now().strftime("%Y%m%d_%H%M%S") + "_v10")
    backup_dir.mkdir(parents=True, exist_ok=True)
    rel = path.relative_to(root)
    dest = backup_dir / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, dest)


def patch_tools(root: Path) -> None:
    path = root / "nucleo" / "ferramentas_alfred.py"
    if not path.exists():
        raise SystemExit(f"Arquivo ausente: {path}")
    text = path.read_text(encoding="utf-8")
    if "# NETRUNNER_V10_DESKTOP_AGENT" in text:
        return
    backup(path, root)
    block = '''\n# NETRUNNER_V10_DESKTOP_AGENT\ndef status_desktop_alfred() -> dict[str, object]:\n    from servicos.perfil_desempenho_alfred import PerformanceManager\n    return PerformanceManager().snapshot()\n\ndef abrir_aplicativo( nome: str) -> dict[str, object]:\n    from servicos.app_launcher_alfred import abrir_aplicativo as _abrir\n    return _abrir(nome)\n\ndef listar_aplicativos(filtro: str = "") -> list[dict[str, str]]:\n    from servicos.app_launcher_alfred import listar_aplicativos as _listar\n    return _listar(filtro)\n\ndef ler_emails(restricao: str = "in:inbox", limite: int = 5) -> dict[str, object]:\n    from servicos.email_alfred import ler_emails as _ler\n    return _ler(query=restricao, limite=limite, incluir_corpo=False)\n\ndef status_email_alfred() -> dict[str, object]:\n    from servicos.email_alfred import status_email\n    return status_email()\n\ndef modo_jogo_alfred(ativo: bool = True) -> dict[str, object]:\n    from servicos.perfil_desempenho_alfred import PerformanceManager\n    manager = PerformanceManager()\n    manager.set_gaming(bool(ativo), "manual")\n    return manager.snapshot()\n'''
    anchor = "LISTA_FERRAMENTAS: list[str] = list(MAPA_FERRAMENTAS.keys())"
    if anchor not in text:
        raise SystemExit("Estrutura MAPA_FERRAMENTAS incompatível. Nenhuma alteração foi aplicada.")
    text = text.replace("MAPA_FERRAMENTAS: Dict[str, Callable[..., Any]] = {", block + "\nMAPA_FERRAMENTAS: Dict[str, Callable[..., Any]] = {")
    old = '    "status_elevacao_sistema": status_elevacao_sistema,\n}'
    new = '    "status_elevacao_sistema": status_elevacao_sistema,\n    "status_desktop_alfred": status_desktop_alfred,\n    "abrir_aplicativo": abrir_aplicativo,\n    "listar_aplicativos": listar_aplicativos,\n    "ler_emails": ler_emails,\n    "status_email_alfred": status_email_alfred,\n    "modo_jogo_alfred": modo_jogo_alfred,\n}'
    if old not in text:
        raise SystemExit("MAPA_FERRAMENTAS não bate com o contrato esperado; faça backup e aplique manualmente se necessário.")
    text = text.replace(old, new)
    path.write_text(text, encoding="utf-8")


def patch_security(root: Path) -> None:
    path = root / "nucleo" / "seguranca_alfred.py"
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8")
    if "# NETRUNNER_V10_DESKTOP_AGENT" in text:
        return
    backup(path, root)
    anchor = '    "status_elevacao_sistema": NivelRisco.BAIXO,\n'
    inject = anchor + '    "status_desktop_alfred": NivelRisco.SEGURO,\n    "abrir_aplicativo": NivelRisco.BAIXO,\n    "listar_aplicativos": NivelRisco.SEGURO,\n    "ler_emails": NivelRisco.BAIXO,\n    "status_email_alfred": NivelRisco.SEGURO,\n    "modo_jogo_alfred": NivelRisco.MEDIO,\n'
    if anchor in text:
        text = text.replace(anchor, inject)
        text += "\n" + MARK + "\n"
        path.write_text(text, encoding="utf-8")


def patch_env(root: Path) -> None:
    path = root / ".env.example"
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8")
    if "ALFRED_GAME_PROCESSES" in text:
        return
    backup(path, root)
    additions = '''\n# NETRUNNER OS v10 — Desktop Agent\nALFRED_DAEMON_VOICE=1\nALFRED_FAST_MODEL=qwen2.5:3b\nALFRED_FAST_CTX=768\nALFRED_FAST_PREDICT=96\nALFRED_FAST_KEEP_ALIVE=10m\nALFRED_GAME_PROCESSES=steam,steamwebhelper,lutris,heroic,gamescope,wine,wine64,proton\nALFRED_PERF_POLL_SECONDS=3\nALFRED_RAM_CONSTRAINT_PERCENT=92\nALFRED_CPU_WEIGHT_NORMAL=15\nALFRED_IO_WEIGHT_NORMAL=10\nALFRED_WAKEWORD_MODEL=\nALFRED_WAKEWORD_THRESHOLD=0.5\n''' 
    path.write_text(text.rstrip() + "\n" + additions, encoding="utf-8")


def write_overlay(root: Path) -> None:
    import os
    overlay = Path(__file__).resolve().parents[1]
    for rel in ["app/alfred_socket.py", "app/alfred_daemon.py", "app/alfredctl.py", "servicos/app_launcher_alfred.py", "servicos/perfil_desempenho_alfred.py", "servicos/email_alfred.py", "nucleo/roteador_desktop_alfred.py"]:
        src = overlay / rel
        dst = root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    (root / "app" / "__init__.py").touch(exist_ok=True)
    shutil.copy2(overlay / "scripts" / "alfredctl", root / "scripts" / "alfredctl")
    shutil.copy2(overlay / "scripts" / "configurar_email_gmail.py", root / "scripts" / "configurar_email_gmail.py")
    (root / "scripts" / "alfredctl").chmod(0o755)


def validate(root: Path) -> None:
    for rel in [
        "app/alfred_daemon.py",
        "app/alfredctl.py",
        "servicos/app_launcher_alfred.py",
        "servicos/perfil_desempenho_alfred.py",
        "servicos/email_alfred.py",
        "nucleo/roteador_desktop_alfred.py",
        "nucleo/ferramentas_alfred.py",
        "nucleo/seguranca_alfred.py",
    ]:
        path = root / rel
        if path.exists():
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def main() -> int:
    parser = argparse.ArgumentParser(description="Aplica NETRUNNER OS v10 Desktop Agent")
    parser.add_argument("--root", required=True)
    args = parser.parse_args()
    root = Path(args.root).expanduser().resolve()
    write_overlay(root)
    patch_tools(root)
    patch_security(root)
    patch_env(root)
    validate(root)
    print("NETRUNNER OS v10 aplicado com sucesso.")
    print("Backup criado em .backups_alfred/ antes dos arquivos existentes serem alterados.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
