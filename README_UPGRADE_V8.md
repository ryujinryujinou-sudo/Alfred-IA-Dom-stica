# NETRUNNER OS v8 — Voice Core 2.0

Esta entrega aplica a próxima etapa do plano de ação.

## 1. Voz por turnos

O ALFRED detecta o início da fala, mantém um pequeno pre-roll e encerra o turno quando detecta silêncio sustentado. O limite de 15 s é um teto de segurança, não um atraso de 15 s depois que você para.

Padrão:

- `ALFRED_VOICE_MAX_TURNO=15`
- `ALFRED_VOICE_SILENCIO_MS=700`
- `ALFRED_VAD_AGRESSIVIDADE=2`
- `ALFRED_VAD_RMS_THRESHOLD=0`
- `ALFRED_VAD_RUIDO_FATOR=2.2`

## 2. Redução da latência

Mensagens curtas e conversacionais são processadas pelo fast path, sem atravessar o caminho de missões/orquestração.

Padrão:

- modelo rápido: `qwen2.5:3b`;
- fallback para o modelo principal;
- contexto rápido: 768;
- saída rápida: 96 tokens;
- keep-alive rápido: 15 minutos;
- pré-aquecimento: habilitado por padrão em background.

Instalação opcional do modelo rápido:

```bash
ollama pull qwen2.5:3b
```

## 3. Voice Link

- timeout de processamento por voz: 30 s;
- TTS em blocos de ~180 caracteres;
- STT/TTS continuam pré-carregados;
- barge-in continua ativo;
- EventBus v2 continua aplicado.

## 4. Ferramentas novas

- `diagnostico_latencia`
- `preaquecer_modelo`

## 5. Aplicação

```bash
python scripts/aplicar_upgrade_v8.py --root "/caminho/do/Alfred"
python -m pytest -q tests/test_v8_latency.py tests/test_v8_voice_turn.py
```
