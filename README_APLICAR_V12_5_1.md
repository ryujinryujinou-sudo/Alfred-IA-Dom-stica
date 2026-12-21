# NETRUNNER OS v12.5.1 — correção do daemon

O v12.5.1 corrige exclusivamente o `ModuleNotFoundError: No module named 'roteador_capacidades'` causado pelo modo como `app/alfred_daemon.py` é executado como script.

Aplicação:

```bash
cd ~/Documentos/Alfred
source venv/bin/activate
mkdir -p scripts
# copie este aplicador para scripts/aplicar_hotfix_v12_5_1.py
python scripts/aplicar_hotfix_v12_5_1.py --root "$PWD" --dry-run
python scripts/aplicar_hotfix_v12_5_1.py --root "$PWD"
python -m py_compile app/alfred_daemon.py
systemctl --user daemon-reload
systemctl --user restart alfred-agent.service
sleep 3
systemctl --user status alfred-agent.service --no-pager -l
~/.local/bin/alfredctl status
```

Depois, testar:

```bash
time ~/.local/bin/alfredctl say "Que horas são?"
time ~/.local/bin/alfredctl say "Pesquise na internet as principais novidades sobre inteligência artificial"
~/.local/bin/alfredctl voice
sleep 2
tail -n 80 dados/runtime/logs/voice_link_ui.log
```

Nenhuma alteração de front-end/UI.
