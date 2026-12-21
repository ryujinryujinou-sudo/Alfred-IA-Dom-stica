# NETRUNNER OS v12.5.2 — hotfix de integração

Corrige exclusivamente dois erros funcionais encontrados após o v12.5.1:

- compatibilidade da função `resolver_capacidade()` no roteador;
- `datetime` ausente no daemon, usado pelo log persistente do Voice Link.

Nenhuma alteração de front-end/UI.

## Aplicação

```bash
cd ~/Documentos/Alfred
source venv/bin/activate
systemctl --user stop alfred-agent.service
mkdir -p scripts
# coloque aplicar_hotfix_v12_5_2.py em scripts/
python scripts/aplicar_hotfix_v12_5_2.py --root "$PWD" --dry-run
python scripts/aplicar_hotfix_v12_5_2.py --root "$PWD"
python -m py_compile app/alfred_daemon.py nucleo/roteador_capacidades.py
systemctl --user daemon-reload
systemctl --user restart alfred-agent.service
sleep 3
systemctl --user status alfred-agent.service --no-pager -l
```

## Testes

```bash
~/.local/bin/alfredctl status
time ~/.local/bin/alfredctl say "Que horas são?"
time ~/.local/bin/alfredctl say "Pesquise na internet as principais novidades sobre inteligência artificial"
~/.local/bin/alfredctl voice
sleep 3
tail -n 100 dados/runtime/logs/voice_link_ui.log
systemctl --user status alfred-agent.service --no-pager -l
```
