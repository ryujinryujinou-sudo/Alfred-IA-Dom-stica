# NETRUNNER OS v12 — Português Brasileiro

A v12 adapta o A.L.F.R.E.D. para pt-BR em quatro camadas: STT, TTS, roteamento de comandos e personalidade.

## O que muda

- idioma do STT fixado por padrão em `pt`
- prompt operacional explicitamente pt-BR
- normalização conservadora de erros de STT comuns em português
- aliases brasileiros para abrir/abrir aplicativo, pesquisar, ler e-mails, modo jogo etc.
- Piper `pt_BR-faber-medium` como voz padrão
- variáveis de ambiente de locale para o serviço residente
- preparação para um wake-word acústico realmente brasileiro

## Wake-word
O openWakeWord oficial ainda distribui modelos pré-treinados somente em inglês. Portanto a v12 não declara que o detector genérico virou pt-BR: ela mantém “Alfred” como gatilho de baixa dependência e prepara o treino de “Olá, Alfred” em `dados/voz/wakeword/treino_ptbr`.

## Instalação

```bash
cd /home/sashacurse/Documentos/Alfred
python v12_overlay/scripts/aplicar_upgrade_v12.py --root /home/sashacurse/Documentos/Alfred
python v12_overlay/scripts/configurar_portugues_brasileiro.py --root /home/sashacurse/Documentos/Alfred
python -m pytest -q v12_overlay/tests/test_v12_ptbr.py
systemctl --user daemon-reload
systemctl --user restart alfred-agent.service
```
