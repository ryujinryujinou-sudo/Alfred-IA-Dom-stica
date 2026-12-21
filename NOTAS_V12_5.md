# A.L.F.R.E.D. // NETRUNNER OS — v12.5 Capability Routing Hotfix

Aplicado em: 20261220_230924

## Objetivo

Hotfix exclusivamente funcional antes do trabalho de front-end. Nenhum componente visual, layout, cor, tipografia ou fluxo de interface foi redesenhado.

## Correções

- Pesquisa web e notícias são atendidas antes do orquestrador/LLM.
- Horário local usa a ferramenta local, sem depender do LLM ou da internet.
- `alfredctl wake` volta a abrir o Voice Link pelo callback de wake-word, em vez de entrar diretamente no `listen_once`.
- O processo da Voice UI mantém a sessão independente do terminal e recebe variáveis de ambiente mínimas para X11/DBus quando ausentes.
- stdout/stderr do Voice Link deixam de ser descartados e passam a `dados/runtime/logs/voice_link_ui.log`.
- A pesquisa retorna resultados reais mesmo quando a síntese do modelo não é necessária; não entra no caminho lento do orquestrador.
- Falhas de capacidade são devolvidas como erro explícito em vez de cair em resposta genérica.

## Voz

O VAD continua encerrando o turno quando detecta silêncio sustentado, com limite máximo configurável (`ALFRED_VOICE_MAX_TURN_S`, padrão 15s). O hotfix não mantém o microfone aberto por 15s após o usuário parar de falar; os 15s permanecem como janela máxima de captura, preservando a resposta rápida.

## Backups

- /home/sashacurse/Documentos/Alfred/backups/NETRUNNER_OS_V12_5/20261220_230924/app/alfred_daemon.py
- /home/sashacurse/Documentos/Alfred/backups/NETRUNNER_OS_V12_5/20261220_230924/alfred.py

## Validação

Após aplicar, validar com:

```bash
python -m compileall -q alfred.py app nucleo servicos tests
python -m pytest -q tests/test_capability_router_v124.py 2>/dev/null || true
systemctl --user daemon-reload
systemctl --user restart alfred-agent.service
~/.local/bin/alfredctl status
```

Testes funcionais prioritários:

```bash
time ~/.local/bin/alfredctl say "Que horas são?"
time ~/.local/bin/alfredctl say "Pesquise na internet as principais novidades sobre inteligência artificial"
~/.local/bin/alfredctl voice
tail -n 80 dados/runtime/logs/voice_link_ui.log
loginctl show-user "$USER" -p Linger
```
