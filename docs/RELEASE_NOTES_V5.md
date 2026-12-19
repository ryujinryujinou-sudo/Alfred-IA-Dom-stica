# NETRUNNER OS v5 — Release Notes

## Implementado nesta rodada

### Segurança
- API loopback por padrão e autenticação obrigatória fora de localhost.
- CORS explícito.
- Remoção do token em query string.
- Health remoto protegido.
- Escrita de arquivos limitada à raiz do projeto.
- Ferramentas críticas sob aprovação explícita.
- Elevação administrativa via mecanismos nativos do sistema operacional.
- Proteção SSRF na leitura web.
- Limites de upload de áudio.
- Sanitização de conteúdo dinâmico na PWA.

### Missões
- Interpretação de deadlines em prompts.
- Missões persistentes no SQLite.
- Progresso, tentativas, erros e resultados.
- Expiração real quando o limite é atingido.
- Cancelamento e conclusão manual pela PWA.
- Execução incremental para estudo/pesquisa.

### Internet
- DDGS atualizado.
- Trafilatura para extração de conteúdo principal e metadados.
- Fallback de extração HTML.
- Busca paralela de fontes.
- Cache e deduplicação.

### Voz
- WebRTC VAD.
- faster-whisper.
- Piper TTS.
- Captura de microfone via PWA.
- `/api/voice/chat`.
- Instalador automatizado.
- Voz pt-BR Faber.

### Qualidade
- 11 testes aprovados.
- JavaScript da PWA validado.
- Compilação Python validada.


### Correção do Voice Call desktop — manutenção v5.0
- O botão `🎙 VOZ` agora abre uma interface dedicada de chamada com estética NETRUNNER/cyberpunk.
- STT/TTS deixam de reportar dependências legadas (`SpeechRecognition/whisper`, `pyttsx3/edge-tts`).
- A chamada usa `WebRTC VAD → faster-whisper → ALFRED/Tool Registry → Piper → sounddevice`.
- Turnos automáticos: fala → detecção de silêncio → transcrição → execução → resposta falada.
- Pré-carregamento de STT/TTS reduz a latência do primeiro turno.
- Janela integrada de instalação/reparo da pilha de voz.
- Captura recebeu pre-roll e tempo mínimo de fala para reduzir cortes no começo das palavras.

## Limitações deliberadas

O executor de código ainda não é um sandbox de segurança. A próxima etapa deve adicionar isolamento de processos, limites de recursos e filesystem/network policy antes de autonomia elevada.

### Correção Voice Call — PyAV / faster-whisper
- Corrigida a incompatibilidade entre `faster-whisper==1.2.1` e PyAV 19+ (`metadata_errors`).
- Dependência de voz fixada em `av==18.1.1`.
- `scripts/instalar_voz.py` passa a reinstalar a versão compatível.
- Diagnóstico do Voice Call marca STT como indisponível quando PyAV é incompatível.
