# ALFRED como aplicativo residente no Linux Mint

## Arquitetura

```text
Cinnamon / desktop
   |
   +--> ALFRED .desktop -> alfred.py (UI sob demanda)
   |
   +--> systemd --user -> alfred-agent.service
                              |
                              +--> daemon Unix socket
                              +--> roteador rápido
                              +--> app launcher
                              +--> voice on-demand
                              +--> performance manager
                              +--> email OAuth
                              +--> ferramentas/agent runtime
```

## Princípio de segurança

O daemon não roda como root. Isso mantém a superfície de ataque menor e reduz o impacto de falhas. Ações administrativas continuam passando pela camada existente de governança e elevação por demanda.

## Performance / jogos

O daemon é deliberadamente leve:
- não carrega Whisper na inicialização;
- não carrega Piper na inicialização;
- só carrega STT/TTS quando a voz é invocada;
- roda com prioridade `Nice=10` e pesos de CPU/I/O baixos;
- verifica processos de jogo a cada poucos segundos;
- ao detectar jogo, descarrega os modelos Ollama e reduz ainda mais o peso do serviço;
- memória alta também aciona descarregamento preventivo.

O Ollama suporta `keep_alive=0` para descarregar imediatamente um modelo, por isso a transição para modo de jogo pode liberar VRAM/RAM sem encerrar o serviço Ollama. 

## Voz

O modo residente não faz STT contínuo. Para preservar privacidade e performance, a gravação é iniciada apenas por chamada explícita (`alfredctl listen`) ou por wake-word acústico customizado, quando `ALFRED_WAKEWORD_MODEL` estiver configurado.

Para o wake-word “Alfred”, o projeto espera um modelo customizado do openWakeWord. O framework aceita modelos customizados e opera com áudio PCM 16 kHz; os modelos pretreinados disponíveis não devem ser tratados como se fossem o modelo “Alfred”.

## Gmail

A leitura usa Gmail API com OAuth 2.0 e somente `gmail.readonly`. O ALFRED não recebe a senha da conta e a implementação não inclui envio, exclusão ou alteração de mensagens.
