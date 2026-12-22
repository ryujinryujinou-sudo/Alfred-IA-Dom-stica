#!/usr/bin/env bash
set -euo pipefail
sleep "${ALFRED_AUTOSTART_DELAY:-4}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
exec "${ROOT}/desktop/alfred-launch.sh"
