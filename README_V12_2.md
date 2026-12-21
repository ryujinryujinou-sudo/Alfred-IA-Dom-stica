# NETRUNNER OS v12.2 — Wake Word Tensor Initialization Fix

Este hotfix corrige o script de validação dos modelos auxiliares do openWakeWord.

## Causa

O modelo `melspectrogram.tflite` possui entrada dinâmica. O openWakeWord redimensiona a entrada para `[1, 1280]` antes de chamar `allocate_tensors()`. O reparador anterior pulava o redimensionamento e chamava `allocate_tensors()` diretamente, o que podia disparar erro de preparação/reshape do XNNPACK.

## Aplicação (arquivos diretamente na raiz)

Extraia o ZIP sobre `/home/sashacurse/Documentos/Alfred`, mesclando `scripts/`.

Depois execute:

```bash
cd /home/sashacurse/Documentos/Alfred
source venv/bin/activate
python scripts/aplicar_hotfix_wakeword_v12_2.py --root /home/sashacurse/Documentos/Alfred
```

O instalador identifica o interpretador configurado em `alfred-agent.service` e usa esse mesmo ambiente, evitando misturar `venv` e `.venv`.

## Depois

```bash
~/.local/bin/alfredctl status
journalctl --user -u alfred-agent.service -n 80 --no-pager -o cat
```

Verifique em `wakeword`: `ready=true`, `running=true`, `microphone_open=true`, `error=""`. `microphone_open` pode ficar falso quando o listener estiver pausado por jogo ou durante uma sessão de voz.

Este pacote não altera o modelo acústico `alfred.tflite` e não reinstala o Python nem o LiteRT.
