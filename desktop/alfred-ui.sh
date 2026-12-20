#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
"${ROOT}/.venv/bin/python" -m app.alfredctl status >/dev/null 2>&1 || systemctl --user start alfred-agent.service || true
cd "${ROOT}"
exec "${ROOT}/.venv/bin/python" alfred.py
