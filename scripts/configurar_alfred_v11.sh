#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${ROOT}/.venv/bin/python"

msg(){
  if command -v zenity >/dev/null 2>&1; then zenity --info --title="ALFRED" --text="$1" || true; else notify-send "ALFRED" "$1" 2>/dev/null || true; fi
}
err(){
  if command -v zenity >/dev/null 2>&1; then zenity --error --title="ALFRED" --text="$1" || true; else notify-send "ALFRED - erro" "$1" 2>/dev/null || true; fi
}

if [[ ! -x "$PY" ]]; then
  err "Ambiente Python do ALFRED não foi encontrado em ${ROOT}/.venv"
  exit 1
fi

# Backend compatível com Python 3.12; não usa tflite-runtime.
"$PY" "${ROOT}/v11_overlay/scripts/instalar_wakeword_python312.py" --root "$ROOT" || {
  err "Não foi possível instalar o suporte ao wake-word no Python moderno."
  exit 1
}

"$PY" "${ROOT}/v11_overlay/scripts/baixar_wakeword_alfred.py" --root "$ROOT" --quiet || {
  err "Não consegui baixar o modelo wake-word. Verifique sua conexão e tente novamente."
  exit 1
}

systemctl --user daemon-reload || true
systemctl --user enable --now alfred-agent.service || true

msg "ALFRED está configurado para iniciar automaticamente. Diga 'Alfred' ou 'Olá, Alfred' para ativá-lo."
