# Voice Core 2.0 — Latência e detecção de turno

## Turn detector

O ALFRED agora procura primeiro o início real da fala, usa um pequeno pré-roll para não cortar a primeira palavra, confirma o onset com múltiplos frames e termina o turno após silêncio sustentado.

O padrão é:

- limite total do turno: `15s`;
- silêncio para encerrar: `700ms`;
- calibração de ruído: `240ms`;
- pre-roll: `240ms`;
- início confirmado após 2 frames de fala;
- `min_fala_ms=180`.

Os 15 segundos não são uma espera após o usuário terminar. São um limite máximo de segurança para impedir que o microfone fique preso ouvindo ambiente.

## Ajuste fino

- `ALFRED_VOICE_MAX_TURNO=15`
- `ALFRED_VOICE_SILENCIO_MS=700`
- `ALFRED_VAD_AGRESSIVIDADE=2`
- `ALFRED_VAD_RMS_THRESHOLD=0` (auto)
- `ALFRED_VAD_RUIDO_FATOR=2.2`
- `ALFRED_VAD_PRE_ROLL_MS=240`

## Conversação rápida

Mensagens simples com até 120 caracteres/24 palavras e sem marcadores de tarefa entram no `fast path` direto do Ollama.

Parâmetros padrão:

- modelo rápido: `qwen2.5:3b`;
- fallback: `ALFRED_MODELO_TEXTO`;
- `num_ctx=768`;
- `num_predict=96`;
- `keep_alive=15m`.

O modelo rápido é opcional. Para obter a melhor redução de latência, instale-o no Ollama:

```bash
ollama pull qwen2.5:3b
```

## Pré-aquecimento

`ALFRED_PREWARM_OLLAMA=1` mantém o primeiro pedido após a inicialização mais previsível. Desative com `ALFRED_PREWARM_OLLAMA=0` em máquinas com pouca RAM.
