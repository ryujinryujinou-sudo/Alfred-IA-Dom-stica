from __future__ import annotations

import configparser
import os
import re
import shlex
import subprocess
import shutil
from pathlib import Path
from typing import Any

_APP_DIRS = [
    Path.home() / ".local" / "share" / "applications",
    Path("/usr/local/share/applications"),
    Path("/usr/share/applications"),
]

_ALIASES = {
    "navegador": ["firefox", "google-chrome", "chromium", "brave", "microsoft-edge"],
    "chrome": ["google-chrome", "google-chrome-stable", "chromium", "brave"],
    "google chrome": ["google-chrome", "google-chrome-stable"],
    "chromium": ["chromium", "chromium-browser"],
    "firefox": ["firefox", "firefox-esr"],
    "terminal": ["gnome-terminal", "mate-terminal", "xfce4-terminal", "konsole", "x-terminal-emulator", "tilix"],
    "arquivos": ["nemo", "nautilus", "thunar", "dolphin"],
    "gerenciador de arquivos": ["nemo", "nautilus", "thunar"],
    "editor": ["code", "codium", "xed", "geany", "kate"],
    "vscode": ["code", "codium"],
    "calculadora": ["gnome-calculator", "qalculate-gtk", "kcalc", "galculator", "mate-calc"],
    "configuracoes": ["cinnamon-settings", "gnome-control-center", "mate-control-center", "xfce4-settings-manager"],
    "monitor": ["gnome-system-monitor", "mate-system-monitor", "ksysguard", "plasma-systemmonitor"],
    "musica": ["spotify", "rhythmbox", "vlc", "audacious", "lollypop"],
    "video": ["vlc", "mpv", "totem", "celluloid"],
    "videos": ["vlc", "mpv", "totem", "celluloid"],
    "gravador de tela": ["obs", "obs-studio", "kazam", "simplescreenrecorder"],
    "discord": ["discord"],
    "steam": ["steam"],
    "spotify": ["spotify"],
    "obs": ["obs", "obs-studio"],
    "whatsapp": ["whatsapp", "whatsapp-desktop"],
    "telegram": ["telegram", "telegram-desktop"],
    "libreoffice": ["libreoffice", "libreoffice-writer", "libreoffice-calc"],
}


def _desktop_entries() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for root in _APP_DIRS:
        if not root.exists():
            continue
        for path in sorted(root.glob("*.desktop")):
            if path.name in seen:
                continue
            seen.add(path.name)
            parser = configparser.ConfigParser(interpolation=None)
            try:
                parser.read(path, encoding="utf-8")
                sec = parser["Desktop Entry"]
            except Exception:
                continue
            if sec.get("Type", "Application") != "Application" or sec.getboolean("NoDisplay", fallback=False):
                continue
            out.append({
                "file": str(path),
                "desktop_id": path.name,
                "name": sec.get("Name", fallback=path.stem),
                "exec": sec.get("Exec", fallback=""),
                "terminal": sec.getboolean("Terminal", fallback=False),
                "nodisplay": sec.getboolean("NoDisplay", fallback=False),
            })
    return out


def _score(entry: dict[str, Any], query: str) -> int:
    q = query.casefold().strip()
    fields = [entry["name"].casefold(), Path(entry["desktop_id"]).stem.casefold(), entry.get("exec", "").casefold()]
    if q in fields[0]:
        return 100
    if q == fields[1]:
        return 95
    if q in fields[1]:
        return 85
    if any(q == token for token in re.split(r"[^a-z0-9.+-]+", fields[2])):
        return 80
    if q in fields[2]:
        return 65
    return 0


def listar_aplicativos(filtro: str = "") -> list[dict[str, str]]:
    entries = _desktop_entries()
    if filtro:
        entries = [e for e in entries if _score(e, filtro) > 0]
    return [
        {"nome": str(e["name"]), "desktop": str(e["desktop_id"]), "exec": str(e["exec"])}
        for e in entries[:100]
    ]


def _resolve_alias(nome: str) -> list[str]:
    chave = nome.casefold().strip()
    return _ALIASES.get(chave, [chave])


def abrir_aplicativo(nome: str) -> dict[str, Any]:
    q = (nome or "").strip()
    if not q:
        return {"ok": False, "erro": "Informe o aplicativo."}
    entries = _desktop_entries()
    candidatos: list[tuple[int, dict[str, Any]]] = []
    for entry in entries:
        score = _score(entry, q)
        if score:
            candidatos.append((score, entry))
        for alias in _resolve_alias(q):
            score_alias = _score(entry, alias)
            if score_alias:
                candidatos.append((score_alias + 3, entry))
    if not candidatos:
        # Último recurso seguro: comando único existente no PATH, sem shell.
        nomes = _resolve_alias(q)
        for candidato in nomes:
            if Path(candidato).name == candidato and shutil.which(candidato):
                proc = subprocess.Popen([candidato], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return {"ok": True, "modo": "PATH", "aplicativo": candidato, "pid": proc.pid}
        return {"ok": False, "erro": f"Aplicativo '{q}' não foi encontrado no menu do sistema."}
    entry = sorted(candidatos, key=lambda item: item[0], reverse=True)[0][1]
    desktop = entry["file"]
    # gio launch respeita melhor a integração desktop do que executar Exec manualmente.
    try:
        proc = subprocess.Popen(["gio", "launch", desktop], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"ok": True, "modo": "desktop", "nome": entry["name"], "desktop": desktop, "pid": proc.pid}
    except FileNotFoundError:
        exec_line = str(entry.get("exec", "")).strip()
        if not exec_line:
            return {"ok": False, "erro": f"O arquivo desktop de '{q}' não possui Exec."}
        args = shlex.split(exec_line)
        args = [a for a in args if not a.startswith("%")]
        proc = subprocess.Popen(args, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"ok": True, "modo": "exec", "nome": entry["name"], "pid": proc.pid}
    except Exception as exc:
        return {"ok": False, "erro": f"Falha ao abrir '{entry['name']}': {exc}"}


def abrir_url(url: str) -> dict[str, Any]:
    alvo = (url or "").strip()
    if not re.match(r"^https?://", alvo, re.I):
        return {"ok": False, "erro": "Somente URLs http/https são permitidas."}
    proc = subprocess.Popen(["xdg-open", alvo], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {"ok": True, "pid": proc.pid, "url": alvo}
