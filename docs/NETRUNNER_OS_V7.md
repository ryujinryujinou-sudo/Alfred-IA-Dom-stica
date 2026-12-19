# NETRUNNER OS v7 — Conversational Agent Runtime

## O salto

A v6 criou a fundação de agente. A v7 transforma essa fundação em uma sessão conversacional contínua e orientada por eventos.

### Voice Link
- Barge-in durante TTS: o usuário pode começar a falar e interromper a voz do ALFRED.
- Captura contínua por turnos com WebRTC VAD.
- Wake-word acústico opcional por openWakeWord com modelo local configurado em `ALFRED_WAKEWORD_MODEL`.
- Fallback semântico preservado quando não houver modelo acústico.
- Estado explícito de sessão e eventos de interrupção.

### Automação por eventos
- Regras persistentes em `dados/automacoes_alfred.json`.
- Somente ferramentas `SAFE` podem ser executadas automaticamente.
- Ferramentas `CAUTION` e `CRITICAL` ficam fora do caminho autônomo.
- Cada execução publica `AutomationExecuted` ou `AutomationFailed`.

### Memória do agente
- Camada operacional sobre Memória 2.0.
- Ranking que mistura relevância textual, importância e recência.
- Separação explícita entre preferências e memórias de projeto.

## Configuração do wake-word acústico

O openWakeWord possui modelos pré-treinados para algumas frases, mas não possui um modelo pronto para a palavra "Alfred". Para usar este projeto com `ALFRED` como wake-word acústico, disponibilize um modelo customizado compatível e defina:

```bash
ALFRED_WAKEWORD_MODEL=/caminho/para/modelo.tflite
ALFRED_WAKEWORD_THRESHOLD=0.55
ALFRED_VOICE_WAKE_REQUIRED=1
```

Sem isso, a camada semântica permanece ativa.

## Barge-in

A interrupção utiliza um monitor de microfone paralelo ao playback. O limiar pode ser ajustado por:

```bash
ALFRED_BARGEIN_RMS=900
```

Como não existe cancelamento de eco acústico nesta etapa, valores muito baixos podem capturar o próprio alto-falante. A próxima evolução pode adicionar AEC/NS e processamento dedicado de áudio.
