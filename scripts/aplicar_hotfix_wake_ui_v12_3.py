from __future__ import annotations

import argparse
import re
import shutil
from datetime import datetime
from pathlib import Path


DAEMON_MARKER = "# NETRUNNER OS v12.3 :: wake-word -> desktop voice UI"
MAIN_MARKER = "# NETRUNNER OS v12.3 :: auto voice UI"

DAEMON_HELPER = r'''
    # NETRUNNER OS v12.3 :: wake-word -> desktop voice UI
    def _on_wake_word(self) -> None:
        """Wake-word callback: hand the voice session to the desktop UI process.

        The resident daemon intentionally does not run STT/TTS itself here.
        It launches the existing Cyberpunk-style Voice Call UI so the daemon
        remains lightweight and the UI owns the microphone after the wake
        listener releases its stream.
        """
        if self.performance.state.gaming:
            _notify("ALFRED", "Voice Link pausado durante modo jogo.")
            return
        with self._voice_ui_lock:
            if self._voice_ui_active:
                _notify("ALFRED", "Voice Link já está aberto.")
                return
            self._voice_ui_active = True
            self.state = "WAKE_TRIGGERED"
            _notify("ALFRED", "Estou ouvindo…")
            env = os.environ.copy()
            env["ALFRED_AUTO_VOICE_CALL"] = "1"
            env["ALFRED_VOICE_ONLY"] = "1"
            env.setdefault("ALFRED_VOICE_START_DELAY_MS", "450")
            env.setdefault("ALFRED_WAKEWORD_UI", "1")
            python_ui = ROOT / ".venv" / "bin" / "python"
            if not python_ui.exists():
                python_ui = Path(sys.executable)
            launcher = ROOT / "app" / "alfred_launcher.py"
            if not launcher.exists():
                self._voice_ui_active = False
                self.state = "ERROR"
                self.last_error = f"Launcher de GUI não encontrado: {launcher}"
                _notify("ALFRED", "Não encontrei o launcher da interface de voz.")
                return
            try:
                process = subprocess.Popen(
                    [str(python_ui), str(launcher)],
                    cwd=str(ROOT),
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
            except Exception as exc:
                self._voice_ui_active = False
                self.state = "ERROR"
                self.last_error = f"Falha ao abrir Voice Link: {exc}"
                _notify("ALFRED", f"Falha ao abrir Voice Link: {exc}")
                return
            self._voice_ui_pid = process.pid
            self.state = "VOICE_UI"

            def _watch_ui() -> None:
                try:
                    return_code = process.wait()
                except Exception as exc:
                    return_code = -1
                    self.last_error = f"Falha aguardando Voice Link: {exc}"
                with self._voice_ui_lock:
                    self._voice_ui_active = False
                    self._voice_ui_pid = None
                    self.state = "IDLE" if return_code == 0 else "ERROR"
                    if return_code != 0 and not self.last_error:
                        self.last_error = f"Voice Link encerrou com código {return_code}."

            threading.Thread(target=_watch_ui, daemon=True, name="AlfredVoiceUIWatcher").start()
'''.strip("\n")

STATUS_PATCH = '''            "voice_ui_active": self._voice_ui_active,\n            "voice_ui_pid": self._voice_ui_pid,\n'''

DISPATCH_PATCH = '''        if action == "voice_ui":\n            self._on_wake_word()\n            return {"ok": True, "voice_ui_active": self._voice_ui_active, "voice_ui_pid": self._voice_ui_pid}\n'''

MAIN_BLOCK = '''        app = AlfredApp()\n        if os.environ.get("ALFRED_AUTO_VOICE_CALL") == "1":\n            def _auto_voice_call() -> None:\n                try:\n                    app._preparar_voice_call()\n                    if os.environ.get("ALFRED_VOICE_ONLY") == "1":\n                        try:\n                            app.after(100, app.iconify)\n                        except Exception:\n                            pass\n                except Exception as exc:\n                    print(f"[ALFRED] Falha ao abrir Voice Call automático: {exc}")\n            delay_ms = max(100, int(os.environ.get("ALFRED_VOICE_START_DELAY_MS", "450")))\n            app.after(delay_ms, _auto_voice_call)\n        app.mainloop()'''

VOICE_ONLY_CLOSE = '''        if os.environ.get("ALFRED_VOICE_ONLY") == "1":\n            try:\n                self.after(120, self.destroy)\n            except Exception:\n                pass\n'''


def backup(path: Path, backup_root: Path) -> None:
    target = backup_root / path.relative_to(path.parents[0])
    # Preserve the project-relative layout explicitly.
    target = backup_root / path.name
    shutil.copy2(path, target)


def patch_daemon(path: Path) -> bool:
    text = path.read_text(encoding="utf-8")
    if DAEMON_MARKER in text:
        return False

    needle = "        self._voice_lock = threading.Lock()\n"
    if needle not in text:
        raise RuntimeError("Não encontrei self._voice_lock no app/alfred_daemon.py")
    text = text.replace(
        needle,
        needle + "        self._voice_ui_lock = threading.Lock()\n        self._voice_ui_active = False\n        self._voice_ui_pid: int | None = None\n",
        1,
    )

    old_pause = '''                paused=lambda: self.performance.state.gaming or self.state in {\n                    "LISTENING", "TRANSCRIBING", "PROCESSING", "SPEAKING", "WAKE_TRIGGERED"\n                },'''
    new_pause = '''                paused=lambda: self.performance.state.gaming or self._voice_ui_active or self.state in {\n                    "LISTENING", "TRANSCRIBING", "PROCESSING", "SPEAKING", "WAKE_TRIGGERED", "VOICE_UI"\n                },'''
    if old_pause not in text:
        raise RuntimeError("Não encontrei o callback paused esperado no daemon.")
    text = text.replace(old_pause, new_pause, 1)

    old_start = "            self.wake_listener.start(self.listen_once)\n"
    if old_start not in text:
        raise RuntimeError("Não encontrei a inicialização do WakeWordListener esperada.")
    text = text.replace(old_start, "            self.wake_listener.start(self._on_wake_word)\n", 1)

    marker = "    def _get_voice(self):\n"
    if marker not in text:
        raise RuntimeError("Não encontrei _get_voice() no daemon.")
    text = text.replace(marker, DAEMON_HELPER + "\n\n" + marker, 1)

    status_anchor = '            "voice_loaded": self.voice is not None,\n'
    if status_anchor not in text:
        raise RuntimeError("Não encontrei o campo voice_loaded no status().")
    text = text.replace(status_anchor, status_anchor + STATUS_PATCH, 1)

    dispatch_anchor = '        if action == "stop":\n'
    if dispatch_anchor not in text:
        raise RuntimeError("Não encontrei a ação stop no dispatch().")
    text = text.replace(dispatch_anchor, DISPATCH_PATCH + dispatch_anchor, 1)

    path.write_text(text, encoding="utf-8")
    return True


def patch_main_ui(path: Path) -> bool:
    text = path.read_text(encoding="utf-8")
    changed = False

    # Insert auto voice boot into the existing __main__ block.
    if MAIN_MARKER not in text:
        m = re.search(
            r'(?m)^(?P<indent>\s*)app = AlfredApp\(\)\n(?P=indent)app\.mainloop\(\)\s*$',
            text,
        )
        if not m:
            raise RuntimeError("Não encontrei o bloco final app = AlfredApp(); app.mainloop() em alfred.py")
        replacement = m.group(0).replace(
            f"{m.group('indent')}app = AlfredApp()\n{m.group('indent')}app.mainloop()",
            MAIN_BLOCK,
        )
        replacement = "".join(["        ", MAIN_MARKER, "\n"] + replacement.splitlines(True)) if not replacement.startswith("        ") else replacement
        # The regex indent is part of replacement; normalize with a direct formatted block.
        indent = m.group('indent')
        block = (
            f"{indent}app = AlfredApp()\n"
            f"{indent}{MAIN_MARKER}\n"
            f"{indent}if os.environ.get(\"ALFRED_AUTO_VOICE_CALL\") == \"1\":\n"
            f"{indent}    def _auto_voice_call() -> None:\n"
            f"{indent}        try:\n"
            f"{indent}            app._preparar_voice_call()\n"
            f"{indent}            if os.environ.get(\"ALFRED_VOICE_ONLY\") == \"1\":\n"
            f"{indent}                try:\n"
            f"{indent}                    app.after(100, app.iconify)\n"
            f"{indent}                except Exception:\n"
            f"{indent}                    pass\n"
            f"{indent}        except Exception as exc:\n"
            f"{indent}            print(f\"[ALFRED] Falha ao abrir Voice Call automático: {{exc}}\")\n"
            f"{indent}    delay_ms = max(100, int(os.environ.get(\"ALFRED_VOICE_START_DELAY_MS\", \"450\")))\n"
            f"{indent}    app.after(delay_ms, _auto_voice_call)\n"
            f"{indent}app.mainloop()"
        )
        text = text[:m.start()] + block + text[m.end():]
        changed = True

    # Ensure voice-only instances terminate when the overlay is closed.
    if "if os.environ.get(\"ALFRED_VOICE_ONLY\") == \"1\":\n            try:\n                self.after(120, self.destroy)" not in text:
        method_marker = "    def _encerrar_voice_call(self):\n"
        if method_marker not in text:
            raise RuntimeError("Não encontrei _encerrar_voice_call() em alfred.py")
        # Insert near the end of the method, immediately before the next def.
        start = text.index(method_marker)
        next_def = text.find("\n    def ", start + len(method_marker))
        if next_def == -1:
            raise RuntimeError("Não consegui delimitar _encerrar_voice_call().")
        method = text[start:next_def]
        if "ALFRED_VOICE_ONLY" not in method:
            method = method.rstrip() + "\n" + VOICE_ONLY_CLOSE
            text = text[:start] + method + text[next_def:]
            changed = True

    path.write_text(text, encoding="utf-8")
    return changed


def patch_alfredctl(path: Path) -> bool:
    text = path.read_text(encoding="utf-8")
    marker = '# NETRUNNER OS v12.3 :: voice-ui command'
    if marker in text:
        return False
    needle = '    sub.add_parser("listen")\n'
    if needle not in text:
        raise RuntimeError("Não encontrei o subcomando listen em app/alfredctl.py")
    text = text.replace(needle, needle + '    sub.add_parser("voice")  # NETRUNNER OS v12.3 :: voice-ui command\n', 1)
    needle2 = '        elif args.cmd == "listen":\n            result = send_request("listen")\n'
    if needle2 not in text:
        raise RuntimeError("Não encontrei o branch listen em app/alfredctl.py")
    text = text.replace(needle2, needle2 + '        elif args.cmd == "voice":\n            result = send_request("voice_ui")\n', 1)
    path.write_text(text, encoding="utf-8")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description="Integra wake-word residente com o Voice Call desktop do ALFRED.")
    ap.add_argument("--root", required=True)
    args = ap.parse_args()
    root = Path(args.root).expanduser().resolve()
    daemon = root / "app" / "alfred_daemon.py"
    main_ui = root / "alfred.py"
    ctl = root / "app" / "alfredctl.py"
    if not daemon.exists():
        raise SystemExit(f"Arquivo não encontrado: {daemon}")
    if not main_ui.exists():
        raise SystemExit(f"Arquivo não encontrado: {main_ui}")
    if not ctl.exists():
        raise SystemExit(f"Arquivo não encontrado: {ctl}")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_root = root / ".backups_alfred" / f"v12_3_wake_ui_{stamp}"
    backup_root.mkdir(parents=True, exist_ok=True)
    shutil.copy2(daemon, backup_root / "alfred_daemon.py")
    shutil.copy2(main_ui, backup_root / "alfred.py")
    shutil.copy2(ctl, backup_root / "alfredctl.py")

    daemon_changed = patch_daemon(daemon)
    ui_changed = patch_main_ui(main_ui)
    ctl_changed = patch_alfredctl(ctl)
    print(f"[OK] daemon alterado: {daemon_changed}")
    print(f"[OK] UI alterada: {ui_changed}")
    print(f"[OK] alfredctl alterado: {ctl_changed}")
    print(f"[OK] backup: {backup_root}")
    print("[PRÓXIMO] systemctl --user daemon-reload")
    print("[PRÓXIMO] systemctl --user restart alfred-agent.service")
    print("[PRÓXIMO] ~/.local/bin/alfredctl status")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
