cat << 'EOF' > abrir_manager_ui.sh
#!/usr/bin/env bash
cd "$(dirname "$0")"
source .venv/bin/activate
python3 interface/manager_ui.py
EOF