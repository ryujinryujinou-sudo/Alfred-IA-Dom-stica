# NETRUNNER OS v12.3 — Wake Word → Voice Call UI

> Atualização posterior: o wake-word agora inicia diretamente `app/alfred_voice_ui.py`, abrindo apenas o Voice Link sem o Terminal Neural, sem notificação de "Estou ouvindo" e com saudação falada personalizada pelo nome de exibição do usuário ativo (fallback "Olá" sem sessão). O overlay foi redimensionado e os gatilhos de tela foram ampliados.

## Objetivo

Corrigir a última lacuna do modo residente:

`"Olá, Alfred" → wake-word → abrir automaticamente o Voice Call desktop`

O daemon residente não executa STT/TTS diretamente nesse caminho. Ele lança o `app/alfred_launcher.py` com um modo especial de inicialização, e a interface existente abre `_preparar_voice_call()` automaticamente. Isso mantém o microfone do detector separado do Voice Link e preserva a UI cyberpunk já existente.

## Alterações

- `app/alfred_daemon.py`
  - adiciona `voice_ui_active`/PID ao status;
  - adiciona `_on_wake_word()`;
  - o wake-word passa a abrir a UI, em vez de chamar `listen_once()` diretamente;
  - pausa o listener enquanto a UI de voz estiver ativa;
  - executa o launcher usando o `.venv` usado pelo serviço;
  - aguarda o processo da UI e libera o listener quando a chamada termina;
  - nova ação de socket: `voice_ui`.

- `alfred.py`
  - aceita `ALFRED_AUTO_VOICE_CALL=1`;
  - agenda a abertura automática do Voice Call;
  - usa `ALFRED_VOICE_START_DELAY_MS` para dar tempo ao detector de liberar o microfone;
  - `ALFRED_VOICE_ONLY=1` minimiza a janela principal e encerra a aplicação quando a chamada termina.

- `app/alfredctl.py`
  - novo comando `alfredctl voice` para testar a ponte manualmente sem depender da wake-word.

## Aplicação

Extraia os arquivos diretamente na raiz do projeto:

`/home/sashacurse/Documentos/Alfred`

Depois:

```bash
cd /home/sashacurse/Documentos/Alfred
source venv/bin/activate
python scripts/aplicar_hotfix_wake_ui_v12_3.py --root /home/sashacurse/Documentos/Alfred
```

Em seguida:

```bash
systemctl --user daemon-reload
systemctl --user restart alfred-agent.service
```

## Teste sem acordar por voz

Use:

```bash
~/.local/bin/alfredctl voice
```

A interface Voice Call deve abrir automaticamente.

Se isso funcionar, teste:

```text
Olá, Alfred
```

## Diagnóstico

```bash
~/.local/bin/alfredctl status
```

Enquanto a interface estiver aberta, o status deverá mostrar:

```text
voice_ui_active: true
```

Quando a chamada for encerrada, o wake-word deverá voltar para:

```text
state: LISTENING
running: true
```

## Backup

O instalador cria um backup em `.backups_alfred/` antes de modificar `app/alfred_daemon.py`, `alfred.py` e `app/alfredctl.py`.
