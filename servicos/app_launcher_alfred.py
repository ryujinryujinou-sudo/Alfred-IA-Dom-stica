"""Lançador de aplicativos e URLs multiplataforma (Linux, macOS e Windows)."""
from __future__ import annotations

import configparser
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

_APP_DIRS = [
    Path.home() / ".local" / "share" / "applications",
    Path("/usr/local/share/applications"),
    Path("/usr/share/applications"),
]

_ALIASES = {
    "navegador": ["firefox", "google-chrome", "chromium", "brave", "microsoft-edge", "Google Chrome", "Safari", "Microsoft Edge", "Mozilla Firefox"],
    "chrome": ["google-chrome", "google-chrome-stable", "chromium", "brave", "Google Chrome"],
    "google chrome": ["google-chrome", "google-chrome-stable", "Google Chrome"],
    "chromium": ["chromium", "chromium-browser"],
    "firefox": ["firefox", "firefox-esr", "Firefox", "Mozilla Firefox"],
    "edge": ["microsoft-edge", "Microsoft Edge"],
    "safari": ["Safari"],
    "terminal": ["gnome-terminal", "mate-terminal", "xfce4-terminal", "konsole", "x-terminal-emulator", "tilix", "Terminal", "iTerm", "Windows Terminal", "wt", "PowerShell", "Command Prompt"],
    "arquivos": ["nemo", "nautilus", "thunar", "dolphin", "Finder", "File Explorer", "explorer"],
    "gerenciador de arquivos": ["nemo", "nautilus", "thunar", "Finder", "File Explorer"],
    "editor": ["code", "codium", "xed", "geany", "kate", "Visual Studio Code", "Notepad", "gedit"],
    "vscode": ["code", "codium", "Visual Studio Code"],
    "calculadora": ["gnome-calculator", "qalculate-gtk", "kcalc", "galculator", "mate-calc", "Calculator"],
    "configuracoes": ["cinnamon-settings", "gnome-control-center", "mate-control-center", "xfce4-settings-manager", "System Settings", "System Preferences", "Settings"],
    "monitor": ["gnome-system-monitor", "mate-system-monitor", "ksysguard", "plasma-systemmonitor", "Activity Monitor", "Task Manager"],
    "musica": ["spotify", "rhythmbox", "vlc", "audacious", "lollypop", "Spotify", "Music"],
    "video": ["vlc", "mpv", "totem", "celluloid", "QuickTime Player", "IINA", "VLC media player"],
    "videos": ["vlc", "mpv", "totem", "celluloid", "QuickTime Player", "IINA"],
    "gravador de tela": ["obs", "obs-studio", "kazam", "simplescreenrecorder", "OBS Studio"],
    "discord": ["discord", "Discord"],
    "steam": ["steam", "Steam"],
    "spotify": ["spotify", "Spotify"],
    "obs": ["obs", "obs-studio", "OBS Studio"],
    "whatsapp": ["whatsapp", "whatsapp-desktop", "WhatsApp"],
    "telegram": ["telegram", "telegram-desktop", "Telegram"],
    "libreoffice": ["libreoffice", "libreoffice-writer", "libreoffice-calc", "LibreOffice"],
    "notas": ["Notes", "gedit", "gnome-text-editor", "Notepad"],
}


def _sistema_operacional() -> str:
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def _registrar_rotina(tipo: str, valor: str) -> None:
    try:
        try:
            from personalidade import usuario_ativo
            from rotina_alfred import registrar_uso_app, registrar_uso_site
        except Exception:
            from nucleo.personalidade import usuario_ativo
            from nucleo.rotina_alfred import registrar_uso_app, registrar_uso_site
        uid = usuario_ativo()
        if not uid:
            return
        if tipo == "site":
            registrar_uso_site(valor, uid)
        else:
            registrar_uso_app(valor, uid)
    except Exception:
        pass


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


def _macos_entries() -> list[dict[str, Any]]:
    raizes = [Path("/Applications"), Path("/System/Applications"), Path.home() / "Applications"]
    out: list[dict[str, Any]] = []
    vistos: set[str] = set()
    for raiz in raizes:
        if not raiz.exists():
            continue
        try:
            itens = sorted(raiz.glob("*.app"))
        except Exception:
            continue
        for path in itens:
            nome = path.stem
            if nome in vistos:
                continue
            vistos.add(nome)
            out.append({
                "file": str(path),
                "desktop_id": path.name,
                "name": nome,
                "exec": f"open '{path}'",
                "terminal": False,
                "nodisplay": False,
            })
    return out


def _windows_entries() -> list[dict[str, Any]]:
    raizes: list[Path] = []
    programdata = os.environ.get("ProgramData")
    appdata = os.environ.get("APPDATA")
    if programdata:
        raizes.append(Path(programdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    if appdata:
        raizes.append(Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    out: list[dict[str, Any]] = []
    vistos: set[str] = set()
    for raiz in raizes:
        if not raiz.exists():
            continue
        try:
            itens = sorted(raiz.rglob("*.lnk"))
        except Exception:
            continue
        for path in itens:
            nome = path.stem
            chave = nome.casefold()
            if chave in vistos:
                continue
            vistos.add(chave)
            out.append({
                "file": str(path),
                "desktop_id": path.name,
                "name": nome,
                "exec": str(path),
                "terminal": False,
                "nodisplay": False,
            })
    return out


def _entries_sistema() -> list[dict[str, Any]]:
    so = _sistema_operacional()
    if so == "macos":
        return _macos_entries()
    if so == "windows":
        return _windows_entries()
    return _desktop_entries()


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
    entries = _entries_sistema()
    if filtro:
        entries = [e for e in entries if _score(e, filtro) > 0]
    return [
        {"nome": str(e["name"]), "desktop": str(e["desktop_id"]), "exec": str(e["exec"])}
        for e in entries[:100]
    ]


def _resolve_alias(nome: str) -> list[str]:
    chave = nome.casefold().strip()
    return _ALIASES.get(chave, [chave])


def _abrir_por_caminho(candidato: str) -> dict[str, Any]:
    proc = subprocess.Popen([candidato], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {"ok": True, "modo": "PATH", "aplicativo": candidato, "pid": proc.pid}


def _abrir_entry(entry: dict[str, Any], q: str) -> dict[str, Any]:
    so = _sistema_operacional()
    if so == "macos":
        try:
            proc = subprocess.Popen(["open", entry["file"]], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return {"ok": True, "modo": "app", "nome": entry["name"], "desktop": entry["file"], "pid": proc.pid}
        except Exception as exc:
            return {"ok": False, "erro": f"Falha ao abrir '{entry['name']}': {exc}"}
    if so == "windows":
        try:
            if hasattr(os, "startfile"):
                os.startfile(entry["file"])  # type: ignore[attr-defined]
                return {"ok": True, "modo": "startfile", "nome": entry["name"], "desktop": entry["file"], "pid": 0}
            proc = subprocess.Popen(["cmd", "/c", "start", "", entry["file"]], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return {"ok": True, "modo": "cmd-start", "nome": entry["name"], "desktop": entry["file"], "pid": proc.pid}
        except Exception as exc:
            return {"ok": False, "erro": f"Falha ao abrir '{entry['name']}': {exc}"}
    desktop = entry["file"]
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


def abrir_aplicativo(nome: str) -> dict[str, Any]:
    q = (nome or "").strip()
    if not q:
        return {"ok": False, "erro": "Informe o aplicativo."}
    entries = _entries_sistema()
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
                try:
                    res = _abrir_por_caminho(candidato)
                except Exception as exc:
                    return {"ok": False, "erro": f"Falha ao abrir '{candidato}': {exc}"}
                _registrar_rotina("app", res.get("aplicativo") or candidato)
                return res
        return {"ok": False, "erro": f"Aplicativo '{q}' não foi encontrado no menu do sistema."}
    entry = sorted(candidatos, key=lambda item: item[0], reverse=True)[0][1]
    res = _abrir_entry(entry, q)
    if res.get("ok"):
        _registrar_rotina("app", res.get("nome") or entry.get("name") or q)
    return res


def abrir_url(url: str) -> dict[str, Any]:
    alvo = (url or "").strip()
    if not re.match(r"^https?://", alvo, re.I):
        return {"ok": False, "erro": "Somente URLs http/https são permitidas."}
    so = _sistema_operacional()
    try:
        if so == "windows":
            if hasattr(os, "startfile"):
                os.startfile(alvo)  # type: ignore[attr-defined]
                res = {"ok": True, "pid": 0, "url": alvo}
            else:
                proc = subprocess.Popen(["cmd", "/c", "start", "", alvo], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                res = {"ok": True, "pid": proc.pid, "url": alvo}
        elif so == "macos":
            proc = subprocess.Popen(["open", alvo], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            res = {"ok": True, "pid": proc.pid, "url": alvo}
        else:
            proc = subprocess.Popen(["xdg-open", alvo], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            res = {"ok": True, "pid": proc.pid, "url": alvo}
    except Exception as exc:
        return {"ok": False, "erro": f"Falha ao abrir URL: {exc}"}
    _registrar_rotina("site", alvo)
    return res
