# NETRUNNER OS v10 — Relatório

## Objetivo
Transformar o ALFRED em um aplicativo residente no Linux Mint, com serviço de usuário, chamada sob demanda, abertura de aplicativos, leitura opcional de Gmail, acesso administrativo por demanda e controle agressivo de consumo durante jogos.

## Alterações

1. `app/alfred_daemon.py`
   - daemon local por socket Unix;
   - estados IDLE/LISTENING/TRANSCRIBING/PROCESSING/SPEAKING/ERROR;
   - roteamento determinístico para comandos comuns;
   - fast path LLM para conversas curtas;
   - caminho complexo delegado ao Agent Runtime existente;
   - voz carregada somente quando usada;
   - wake-word acústico opcional via openWakeWord quando um modelo customizado de “Alfred” estiver instalado.

2. `app/alfredctl.py`
   - `status`, `say`, `listen`, `open`, `apps`, `gaming`, `stop`.

3. `servicos/app_launcher_alfred.py`
   - enumera aplicações `.desktop`;
   - abre por integração do desktop (`gio launch`);
   - aliases para navegador, terminal, arquivos, editor, Steam, Discord, Spotify;
   - sem shell arbitrário para o caminho normal.

4. `servicos/perfil_desempenho_alfred.py`
   - detecta processos de jogos;
   - reduz prioridade do serviço;
   - descarrega modelos Ollama com `keep_alive=0`;
   - monitora RAM e atua preventivamente.

5. `servicos/email_alfred.py`
   - Gmail API;
   - OAuth 2.0;
   - escopo somente leitura;
   - consulta de inbox e metadados;
   - corpo opcional por API para futura expansão.

6. `nucleo/roteador_desktop_alfred.py`
   - comandos frequentes não passam pelo LLM;
   - abre aplicativos;
   - lê e-mails;
   - modo jogo;
   - status do sistema.

7. `systemd/alfred-agent.service`
   - serviço de usuário;
   - baixa prioridade;
   - limites de memória;
   - restart automático.

8. `.desktop` e launcher
   - ALFRED aparece como aplicativo do Linux Mint;
   - UI abre sob demanda;
   - backend fica residente.

9. segurança
   - novas ferramentas recebem níveis de risco;
   - admin continua separado e sob aprovação.

## O que deliberadamente não foi feito

- não rodar o daemon como root;
- não manter Whisper carregado o tempo todo;
- não fazer STT contínuo sem wake-word/hotkey;
- não conceder sudoers amplo;
- não armazenar senha de e-mail;
- não adicionar uma GUI de bandeja pesada que ficaria ocupando memória.

## Próximos passos

- wake-word acústico customizado “Alfred” calibrado para o ambiente real;
- integração real de notificações do sistema;
- foco/controle de janelas;
- Gmail: leitura de corpo, threads e resumo seguro;
- suporte Outlook/IMAP OAuth;
- scheduler de rotinas;
- modo jogo por janela fullscreen além de processos;
- métricas reais de CPU/RAM/VRAM;
- painel de performance;
- controle por PolicyKit com ações explicitamente autorizadas.
