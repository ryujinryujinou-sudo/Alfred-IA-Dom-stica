# A.L.F.R.E.D. — Sistema de voz v12.8

## Pipeline

`microfone → WebRTC VAD → faster-whisper → ALFRED/Ollama → Piper TTS → alto-falante`

A configuração padrão prioriza baixa latência: `faster-whisper` com modelo `tiny`, CPU/int8. Para maior precisão, use `ALFRED_STT_MODEL=base` ou `small`.

## Instalação

No ambiente virtual do projeto:

```bash
python scripts/instalar_voz.py
```

O instalador instala:

- `faster-whisper` — reconhecimento de fala local;
- `av==18.1.1` — versão compatível do PyAV para `faster-whisper==1.2.1`;
- `webrtcvad-wheels` — detecção rápida de fala/silêncio;
- `sounddevice` — captura do microfone;
- `piper-tts` — síntese de voz local;
- `numpy` — buffers de áudio;
- voz brasileira Piper `pt_BR-cadu-medium` (timbre grave e cadência calma; a `pt_BR-faber-medium` continua como fallback automático se instalada).

O modelo Whisper é baixado automaticamente no primeiro uso.

## FFmpeg

O `faster-whisper` usa PyAV e não exige FFmpeg do sistema para a decodificação básica. O FFmpeg continua recomendado para outras tarefas multimídia do NETRUNNER OS.

## PWA

A aba Terminal possui o botão `🎙 VOZ`. O navegador solicita acesso ao microfone, envia um pequeno áudio ao `/api/voice/chat`, o ALFRED transcreve, responde e devolve o áudio sintetizado.

## Segurança

- o endpoint de voz exige o mesmo token da API;
- uploads são limitados a 8 MB;
- comandos administrativos continuam sujeitos à política de ferramentas;
- a elevação usa UAC/pkexec/sudo, nunca bypass de credenciais.


## Voice Call desktop

O botão `🎙 VOZ` do Terminal Neural abre uma janela dedicada de chamada. O ciclo é:

`microfone → VAD → faster-whisper → ALFRED/Tool Registry → Piper → alto-falante → microfone`

A chamada usa turnos automáticos: o VAD detecta quando você terminou de falar, o áudio é transcrito e o texto segue o mesmo fluxo do Terminal Neural. Isso significa que comandos por voz podem acionar as mesmas ferramentas e políticas do restante do ALFRED, incluindo bloqueios de segurança para ações críticas.

O primeiro uso carrega os modelos em memória para reduzir a latência dos turnos seguintes. A janela também mostra o estado de MIC, VAD, STT e TTS.

### Quando aparecer `PENDENTE`

Na própria janela `VOICE SETUP`, use `⚡ INSTALAR / REPARAR VOZ`. O instalador executa:

```bash
python scripts/instalar_voz.py
```

O projeto não usa mais `SpeechRecognition`, `whisper`, `pyttsx3` ou `edge-tts` para esta chamada. A pilha oficial do v12.8 é `faster-whisper`, `webrtcvad-wheels`, `sounddevice` e `piper-tts`.


### Compatibilidade PyAV / faster-whisper

`faster-whisper==1.2.1` ainda chama `av.open(..., metadata_errors="ignore")`. O PyAV 19 removeu esse argumento. Por isso o NETRUNNER OS v12.8 fixa `av==18.1.1`. Em um ambiente que já tenha PyAV 19, execute `python scripts/instalar_voz.py` para reparar a instalação e reinicie o ALFRED.
