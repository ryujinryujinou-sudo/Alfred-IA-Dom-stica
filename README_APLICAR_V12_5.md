# NETRUNNER OS v12.5 — Capability Routing Hotfix

Este hotfix é exclusivamente funcional. Ele deve ser aplicado sobre o estado local v12.4 já funcional do projeto.

## Aplicação

No projeto:

```bash
cd ~/Documentos/Alfred
source venv/bin/activate
python scripts/aplicar_hotfix_v12_5.py --root "$PWD" --dry-run
python scripts/aplicar_hotfix_v12_5.py --root "$PWD"
python -m compileall -q alfred.py app nucleo servicos tests
systemctl --user daemon-reload
systemctl --user restart alfred-agent.service
```

## Verificação

```bash
~/.local/bin/alfredctl status
time ~/.local/bin/alfredctl say "Que horas são?"
time ~/.local/bin/alfredctl say "Pesquise na internet as principais novidades sobre inteligência artificial"
~/.local/bin/alfredctl voice
sleep 2
tail -n 80 dados/runtime/logs/voice_link_ui.log
loginctl show-user "$USER" -p Linger
```

Esperado:
- horário responde sem passar pelo Ollama;
- pesquisa retorna resultados reais sem ficar presa ao orquestrador;
- Voice Link mantém o processo independente do terminal e grava erros em log;
- `alfredctl wake` continua usando o callback que abre a Voice UI;
- interface visual permanece sem alterações.
