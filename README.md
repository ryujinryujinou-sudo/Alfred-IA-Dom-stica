# ALFRED — NETRUNNER OS v12.8

Assistente local-first para Linux Mint com voz, texto, pesquisa, documentos, agenda, monitores e ferramentas de desenvolvimento. Toda a evolução foi aplicada sobre a infraestrutura existente e a identidade visual NETRUNNER já estabilizada, sem alterações estéticas arbitrárias.

Versão canônica: `12.8.0` (`v12.8`), registrada em `VERSION` e refletida no servidor (`/health`), daemon, site/PWA, GUI e metadados desktop/systemd.

## Arquitetura residente

- `systemd --user alfred-agent.service` inicia `app/alfred_daemon.py`.
- O daemon mantém socket Unix, estado do sistema, rotinas em segundo plano de agenda e monitores e o listener de wake-word.
- A GUI, o Terminal Neural e o Voice Link são iniciados sob demanda pelo launcher (`app/alfred_launcher.py`).
- O roteamento determinístico v9 (`nucleo/roteador_v9_alfred.py`) atende comandos locais antes de recorrer ao modelo, reduzindo latência em máquinas modestas.

## Evolução aplicada (Fases 0 a 6)

- Governança e registro de ferramentas: `nucleo/tool_registry.py`, `nucleo/seguranca_alfred.py`, `nucleo/agente_contratos.py` e `nucleo/registro_ferramentas_alfred.py`, com níveis de risco, autonomia, aprovação explícita, retry limitado, verificação de resultado e auditoria.
- Runtime de agentes e orquestração: `nucleo/agent_runtime.py` e `nucleo/multitarefa_alfred_2.py`, com planejamento, seleção de ferramentas relevantes e eventos no event bus.
- Memória unificada: `nucleo/memoria_2.py` e `nucleo/memoria_unificada.py`, com deduplicação, validade, esquecimento, documentos e migração do legado.
- Pesquisa profunda: `servicos/pesquisa_profunda_alfred.py`, com fontes, validação, contradições, sessões continuáveis e relatório PDF.
- Agenda e monitores: `nucleo/agenda_alfred.py` e `nucleo/monitoramento_alfred.py`, com lembretes, recorrência, rotinas, tópicos monitorados e rotinas em segundo plano.
- Documentos e desktop: `servicos/documentos_alfred.py`, `servicos/acoes_desktop_alfred.py` e `servicos/tela_alfred.py`, com DOCX, XLSX, PDF, Markdown, captura anotada, área de transferência e contexto de tela.
- Code Studio: `servicos/codigo_studio_alfred.py`, com status e diff git, diagnóstico de projeto, testes com allowlist e terminal integrado com bloqueio de comandos destrutivos, operadores de shell e leitura de segredos.
- Chat de programação do Code Studio: `servicos/agente_programacao_alfred.py`, `nucleo/indice_projeto_alfred.py` e `interface/programacao_alfred.py` (somente o Alfred Chat em tela cheia, sem explorer/editor/console), com contexto indexado do projeto, ações em lote validadas, diffs NETRUNNER, checkpoints reversíveis, loop editar→testar→corrigir, cancelamento cooperativo e bloqueio de caminhos sensíveis e segredos. O chat também executa comandos no terminal e diagnóstico do PC, registra a timeline de atividades em tempo real e anima frases como "Alfred está pensando".
- Agilidade e precisão do Code Chat: pedidos explícitos de criar pasta/projeto em áreas permitidas fora da raiz atual (ex.: `~/Documentos/teste`) preparam e ativam a nova pasta como raiz da sessão; projetos vazios usam contexto mínimo sem indexação/diagnóstico completo; o formato JSON não é duplicado no prompt; a detecção de testes evita varredura completa; respostas JSON inválidas têm correção automática limitada; o streaming emite o status "Alfred está digitando código".
- Correção de pedidos pasta+projeto no Alfred Code: ao ativar a pasta pedida como raiz, a etapa repetida de criação é neutralizada no prompt enviado ao modelo, `mkdir` redundante e caminhos que repetem o nome da raiz são bloqueados/normalizados, e pedidos de programação exigem ações reais de arquivo — o agente não aceita mais texto de sucesso quando nenhum arquivo foi criado, refazendo a rodada com correção e marcando falha ao esgotar tentativas. O orçamento de geração foi ampliado (`num_predict` 3072) e o prompt/índice cobrem várias linguagens (Python, JavaScript/TypeScript, HTML/CSS, Shell, SQL, Rust, Go, C/C++, Java, C#, PHP, Ruby, Kotlin, Swift, Lua, Dart e outras), com detecção da linguagem pedida.
- Anexos no Code Chat: o botão `ANEXAR` aceita imagens, GIFs, vídeos, `.py`, textos e outros arquivos. Textos/código entram no prompt com limite de contexto e bloqueio de arquivos sensíveis (`.env`, chaves, credenciais); mídias/binários são copiados sem sobrescrita para `anexos/` no projeto ativo, com aviso explícito de que o modelo local de código não interpreta conteúdo visual/áudio.
- Diagnóstico do PC: `servicos/diagnostico_pc_alfred.py`, com RAM, swap, CPU, discos físicos, partições montadas e espaço livre; disponível no Alfred Chat, no Terminal Neural, no Voice Link e nos roteadores determinísticos, preservando o diagnóstico interno do ALFRED.
- Observabilidade, avaliação e desempenho: `nucleo/observabilidade_alfred.py`, `nucleo/avaliacao_alfred.py`, `nucleo/budgets_alfred.py` e `nucleo/diagnostico_alfred.py`, com redação de dados sensíveis, benchmark, perfis de desempenho e avaliação golden PT-BR (`dados/avaliacoes/golden_ptbr.jsonl`).
- Voz e Voice Link: `servicos/voz_alfred.py`, `servicos/voice_session.py`, `interface/voice_overlay_alfred.py` e `interface/voz_sprites_alfred.py`, com barge-in, pré-carregamento de TTS, janela de acompanhamento, prewarm e sprites durante a fala.
- Wake-word dedicado: `app/alfred_voice_ui.py` abre somente o Voice Link (sem o Terminal Neural) e fala "Olá, <nome de exibição>" ao ouvir a wake-word, usando o perfil ativo e o fallback neutro "Olá" sem sessão; o overlay foi reduzido mantendo o layout NETRUNNER e reposicionado no canto superior direito em 360x248 px, com todo o conteúdo interno escalado proporcionalmente. O listener exige confirmação em múltiplos frames (com limiar forte alternativo), cooldown de UI e deduplicação de abertura.
- Triggers residentes de voz: `servicos/trigger_terminal_alfred.py` valida confiança acústica (duração, no_speech, logprob e temperatura), exige correspondência estrita, confirma o comando em uma segunda passada com prompt neutro para evitar falsos positivos por alucinação e aplica cooldown/guarda de processo no daemon e launcher. "Abrir Terminal" abre o Terminal Neural; "Abrir Servidor" abre o Manager do Servidor e liga o servidor local. O servidor não é iniciado automaticamente pelo Alfred residente, pela GUI ou pelo Terminal Neural; só sobe por esses triggers ou pelo uso manual do Manager/CLI. O Manager inicia o servidor em `0.0.0.0` com token de exatamente três palavras aleatórias gerado em `dados/runtime/.alfred_api_token` (`0600`, ex.: `aviao-baunilha-macaco`) e exibe a URL LAN/Tailscale e o token somente no Manager do Servidor para configurar no celular via `CFG`; na tela `CFG` o botão `VALIDAR` confere o token no servidor antes de salvar e aceita variações de maiúsculas, acentos, espaços e prefixo `TOKEN:`.
- Estudo autônomo: `servicos/curiosidade_alfred.py` sorteia um tema de interesse, impede sobreposição e expõe início/duração; o botão "ESTUDAR AGORA" em `alfred.py` vira um timer inativo durante o estudo e é restaurado ao concluir.
- Status de atividade no site/PWA: `web/index.html` exibe a linha animada com frases como "Alfred está pensando" e "Alfred está pesquisando" durante chat, atalhos e voz, consultando `nucleo/status_alfred.py` via `/api/atividade` e mantendo fallback local.
- Plataforma de usuários e login: `nucleo/usuarios_alfred.py`, `nucleo/personalidade.py`, `servidor/server_alfred.py` e `web/index.html` oferecem tela de login, sessão persistente, perfis públicos para troca rápida, página de perfil (nome de exibição, foto e descrição/orientações para o Alfred) e gestão de usuários pelo administrador. A conta de administrador é provisionada apenas no armazenamento local ignorado (`dados/runtime/usuarios/`), com senha em hash PBKDF2 e login omitido das APIs e listagens públicas; o bootstrap opcional usa `ALFRED_ADMIN_USER`, `ALFRED_ADMIN_PASSWORD` e `ALFRED_ADMIN_NAME`. Cada usuário tem personalidade adaptativa, registros, anotações, pensamentos e fatos isolados, além de token individual de três palavras aleatórias do vocabulário do servidor, aceito em `x-token`/`x-alfred-token` e regenerável apenas pela API; o token não é exibido no perfil do usuário. O administrador pode criar/remover usuários comuns e alternar para o perfil deles com retorno à conta administrativa. O token exibido ao operador fica restrito ao Manager do Servidor.
- Acesso administrativo de arquivos: por padrão (`ALFRED_ACESSO_ADMIN=1`) o Alfred pode criar/editar projetos em qualquer pasta local não sensível (toda a pasta pessoal, `/tmp`, `/var/tmp`, volumes em `/media`, `/mnt`, `/run/media`, `/opt`, `/srv` e demais áreas de dados), mantendo bloqueados `.env`, chaves, credenciais, diretórios sensíveis (`.ssh`, `.gnupg`, `.config`, `.local` etc.) e diretórios do sistema (`/etc`, `/usr`, `/boot`, `/proc`, `/sys`, `/dev`, `/var/lib`, `/var/log`, `/var/cache`). `ALFRED_ACESSO_ADMIN=0` restaura o modo restrito anterior.
- Sessões persistentes e múltiplas contas: as sessões são gravadas em `dados/runtime/usuarios/sessoes.json` (`0600`, TTL de 365 dias) e sobrevivem ao reinício do servidor; o navegador/PWA mantém `alfred_session` e `alfred_contas`, então o login só é pedido na primeira vez. O modal `CONTAS` permite guardar duas ou mais contas logadas e alternar entre elas sem senha; `SAIR` invalida apenas a sessão atual, mantém a conta salva no dispositivo e exige senha na próxima entrada. A aba PERFIL ganhou `// CONTA E SEGURANÇA` para alterar nome de usuário e senha (exigindo a senha atual e invalidando outras sessões) e para excluir a própria conta (bloqueada para o administrador). Após a exclusão, a conta e seus dados locais são removidos e a tela de login abre `CRIAR NOVA CONTA`; fora do computador local o cadastro exige o token do servidor. A conta administrativa continua protegida e seu nome de usuário nunca é exposto em payloads, perfis ou no armazenamento do navegador.
- Login, perfil e contas no Terminal Neural desktop: `nucleo/sessao_desktop_alfred.py` e `interface/perfil_contas_alfred.py` exibem uma tela de login NETRUNNER na primeira abertura da GUI (ou quando não há sessão ativa), antes de iniciar serviços, voz e chat. As sessões desktop ficam em `dados/runtime/usuarios/sessoes_desktop.json` (`0600`, TTL de 365 dias), então o login permanece salvo entre aberturas. A sidebar ganhou card de perfil com avatar, nome, login e botões `PERFIL`/`SAIR`, além da aba `10 // PERFIL & CONTAS` com edição de nome de exibição, foto, bio/diretriz para o Alfred, alteração de usuário e senha (exigindo senha atual), exclusão da própria conta (bloqueada para admin e removendo os dados locais), lista de contas do dispositivo com troca sem senha (`TROCAR`), entrada com senha (`SENHA`), adicionar conta, sair mantendo a conta salva e configuração de notificação no PC; o token de acesso remoto não aparece no perfil (somente no Manager do Servidor). A tela de login permite criar nova conta local, selecionar contas salvas e preencher perfis públicos sem expor o login administrativo. O contexto do operador logado é usado na personalidade, no histórico, nas anotações/pensamentos e na memória exibida, com isolamento entre contas.
- Layout responsivo do Terminal Neural: a janela se adapta ao tamanho da tela (ex.: 1024x768) e fica centralizada; a sidebar foi compactada mantendo os 10 módulos visíveis; cabeçalhos e barras de Prazos, Multitarefa, Patches e Database foram reorganizados em duas linhas/colunas flexíveis; a Arena Xadrez cabe inteira na área útil; e a aba Perfil & Contas usa coluna única com rolagem vertical, sem cortes horizontais e sem exibir token.
- Percepção de tela por voz: gatilhos explícitos para "Olhe isso" e "verifique esse texto na minha tela" em `servicos/tela_alfred.py` e `nucleo/roteador_desktop_alfred.py`.
- Identidade do app: ícone da janela e dos atalhos usa o avatar oficial (`recursos/avatar_alfred.png`, `recursos/alfred.ico`), com `StartupWMClass=AlfredApp`; o Manager do Servidor e o site/PWA também usam o avatar como ícone.
- Resiliência operacional: `nucleo/armazenamento_alfred.py`, backup/restauração com rotação e trava entre processos, módulos canônicos sem duplicação, watchdog com recuperação controlada no daemon e cancelamento cooperativo/streaming no modelo local.

## CLI local

Use o Python do ambiente virtual do projeto:

```bash
.venv/bin/python app/alfredctl.py doctor
.venv/bin/python app/alfredctl.py benchmark
.venv/bin/python app/alfredctl.py eval
.venv/bin/python app/alfredctl.py profile status
.venv/bin/python app/alfredctl.py profile economico
.venv/bin/python app/alfredctl.py memory status
.venv/bin/python app/alfredctl.py memory lembrar "prefiro respostas curtas"
.venv/bin/python app/alfredctl.py memory buscar respostas
.venv/bin/python app/alfredctl.py research deep "computação quântica"
.venv/bin/python app/alfredctl.py research sessions
.venv/bin/python app/alfredctl.py monitor add "robótica" --intervalo-min 60
.venv/bin/python app/alfredctl.py agenda list
.venv/bin/python app/alfredctl.py backup --manter 5
.venv/bin/python app/alfredctl.py restore --listar
.venv/bin/python app/alfredctl.py restore
```

Esses comandos usam o daemon quando disponível e recorrem à execução local quando ele está offline.

## Backup e watchdog

`alfredctl backup` gera um arquivo `.tar.gz` com manifesto e cópia consistente dos bancos SQLite em `backups/dados/`, excluindo `voz/`, logs, cache, temporários e travas. A rotação mantém cinco backups por padrão (`--manter N` para ajustar). `alfredctl restore [arquivo]` restaura o backup mais recente ou um arquivo específico, cria um backup de segurança `alfred_pre_restore_*` antes de substituir os dados e remove sidecars SQLite antigos (`-wal`, `-shm`, `-journal`).

O daemon executa um watchdog periódico (`ALFRED_WATCHDOG_INTERVAL_S`, padrão 5s) que verifica performance, agenda/monitores em background, wake-word e o socket residente. Componentes com falha são reiniciados com cooldown para o wake-word; se o socket ficar inacessível, o daemon solicita um reinício controlado ao systemd. O `alfredctl doctor` consulta o socket canônico e reporta `daemon_socket`, `daemon_status` e `daemon_watchdog` com o detalhe das verificações.

## Perfis e voz

Perfis de desempenho: `economico`, `padrao` e `turbo`. Variáveis úteis de voz:

- `ALFRED_BARGE_IN=0|1` — interrupção durante a fala; desligado por padrão para evitar que o alto-falante interrompa a própria voz (ative com fones de ouvido).
- `ALFRED_TTS_PREFETCH=0|1` — controla o pré-carregamento de TTS.
- `ALFRED_VOICE_PREWARM=0|1` — controla o prewarm do sintetizador.
- `ALFRED_FOLLOWUP_WINDOW_S` — janela de acompanhamento após a resposta.
- `ALFRED_VOICE_MAX_TURN_S` e `ALFRED_VOICE_END_SILENCE_MS` — limites do turno de voz.
- `ALFRED_STT_MODEL` e `ALFRED_STT_LANGUAGE` — modelo e idioma de transcrição.
- `ALFRED_PIPER_MODEL` — modelo Piper de voz; por padrão usa `pt_BR-cadu-medium.onnx` (timbre grave) e cai para `pt_BR-faber-medium.onnx` se o primeiro não existir.
- `ALFRED_TTS_LENGTH_SCALE`, `ALFRED_TTS_PITCH_FACTOR`, `ALFRED_TTS_BASS_DB` e `ALFRED_TTS_PRESENCE_DB` — ajustam cadência, tom e corpo da voz (perfil padrão mais grave e pausado, inspirado em narração cinematográfica).

## Dados e legado

Os dados ficam em `dados/` (memória, agenda, monitores, perfil, auditoria, observabilidade, avaliações e relatórios). Diretórios legados como `payload/`, `backups/` e `.backups_alfred/` foram preservados sem remoção ou movimentação.

## Validação

```bash
.venv/bin/python -m pytest tests -q
```

A suíte cobre as evoluções v19/v20 (resiliência, backup, watchdog, streaming/cancelamento e smoke residente), o chat de programação do Code Studio (agente, índice, edição→testes→correção, reversão e UI), o timer de estudo autônomo, o trigger de voz do servidor, o acesso LAN/Tailscale com token por palavras normalizado e validado no CFG, os ícones do avatar no Manager/site/PWA, o status de atividade animado no site/PWA, a plataforma de usuários (sessões persistentes, múltiplas contas com troca, sair, excluir, cadastro local/remoto protegido e mudança de usuário/senha), a tela de login/perfil/contas do Terminal Neural desktop, a consistência dos rótulos de versão v12 e as regressões de voz, tela, pesquisa e terminal. Estado atual: 289 testes passando.
