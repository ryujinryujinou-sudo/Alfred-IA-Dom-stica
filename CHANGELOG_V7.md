# CHANGELOG — NETRUNNER OS v7

## v7.0 — Conversational Agent Runtime

### Voz
- Criado `VoiceSession` para capturar turnos e controlar a conversa.
- Adicionado barge-in durante playback do Piper.
- Adicionado detector acústico opcional via openWakeWord.
- Preservado fallback semântico de wake-word.
- Adicionados parâmetros de limiar de barge-in e wake-word.

### Agente
- Runtime agora carrega ferramentas v5, v6 e v7.
- Memória operacional combina texto, importância e recência.
- Planejamento reconhece intenções orientadas por eventos.

### Automações
- Novo Event Automation Engine persistente.
- Apenas ferramentas SAFE podem ser executadas automaticamente.
- Ações CAUTION/CRITICAL continuam fora do caminho autônomo.

### API
- `/api/v7/status`
- `/api/v7/wakeword`
- `/api/v7/automacoes`

### Instalação
- `aplicar_upgrade_v7.py` recebe `--root` explicitamente.
- Backups são criados antes de alterar arquivos existentes.

### Dependência opcional
- `openwakeword==0.6.0` em `requirements-v7-optional.txt`.
