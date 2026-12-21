from __future__ import annotations

import argparse
import json
import sys

from app.alfred_socket import send_request


def _print(result):
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))


def main() -> int:
    parser = argparse.ArgumentParser(prog="alfredctl", description="Controle local do ALFRED desktop")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    p_say = sub.add_parser("say")
    p_say.add_argument("text", nargs="+")
    sub.add_parser("listen")
    sub.add_parser("voice")  # NETRUNNER OS v12.3 :: voice-ui command
    p_wake = sub.add_parser("wake")
    p_wake.add_argument("mode", choices=["on", "off", "status"])
    sub.add_parser("gui")
    p_open = sub.add_parser("open")
    p_open.add_argument("name", nargs="+")
    p_apps = sub.add_parser("apps")
    p_apps.add_argument("--filter", default="")
    p_game = sub.add_parser("gaming")
    p_game.add_argument("mode", choices=["on", "off"])
    sub.add_parser("stop")
    args = parser.parse_args()
    try:
        if args.cmd == "status":
            result = send_request("status")
        elif args.cmd == "say":
            result = send_request("say", text=" ".join(args.text))
        elif args.cmd == "listen":
            result = send_request("listen")
        elif args.cmd == "voice":
            result = send_request("voice_ui")
        elif args.cmd == "wake":
            if args.mode == "status":
                result = send_request("status")
                result = {"ok": result.get("ok", False), "wakeword": result.get("wakeword", {})}
            else:
                result = send_request("wake", enabled=args.mode == "on")
        elif args.cmd == "gui":
            from app.alfred_launcher import open_gui
            return open_gui()
        elif args.cmd == "open":
            result = send_request("open", name=" ".join(args.name))
        elif args.cmd == "apps":
            result = send_request("list_apps", filter=args.filter)
        elif args.cmd == "gaming":
            result = send_request("gaming", enabled=args.mode == "on")
        else:
            result = send_request("stop")
        _print(result)
        return 0 if result.get("ok", False) else 1
    except Exception as exc:
        print(f"ALFRED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
