# ALFRED — NETRUNNER OS v13.0

Assistente pessoal local-first para **Linux (outras distribuições), Windows e macOS**, com voz, texto, anexos, vídeo, pesquisa, rotina, calendário, automação e programação assistida. A identidade visual **NETRUNNER** permanece como tema padrão.

Versão canônica: `13.0.0` (`v13.0`), registrada em `VERSION` e refletida no servidor (`/health`), daemon residente, Terminal Neural, HUD web/PWA, metadados desktop e serviço systemd.

## Requisitos mínimos

- **16 GB de RAM** (mínimo obrigatório; os modelos locais rodam em CPU).
- Processador com 4 núcleos (recomendado 6 ou mais).
- **10 GB de espaço livre em disco** (idealmente 20 GB para modelos e dados).
- Python 3.10 ou superior (recomendado Python 3.12).
- Microfone funcional para wakeword e Voice Link.
- Ollama instalado com `qwen2.5-coder:7b` (e `moondream` para análise de visão, opcional).
- Opcionais: `ffmpeg` (extração de quadros de vídeo), Tesseract (OCR local), Tailscale (acesso pelo celular).
- Sistemas suportados: distribuições Linux com systemd (recomendado Linux Mint/Ubuntu), Windows 10/11 e macOS 12+.

O instalador verifica esses itens e bloqueia apenas quando RAM, disco ou Python estão abaixo do mínimo; use `--ignorar-requisitos` somente se quiser tentar mesmo assim.

## Instalação universal

O instalador cria o ambiente virtual `.venv`, instala todas as dependências de `requirements.txt`, tenta baixar o modelo de wakeword, cria os atalhos/serviço do sistema operacional e exibe o tutorial. Ele foi dividido em módulos pequenos em `scripts/instalador_alfred/` (requisitos, dependências, integração e tutorial).

```bash
# Linux e macOS
python3 scripts/instalar_alfred.py

# Windows (Prompt de Comando ou PowerShell)
py -3 scripts\instalar_alfred.py
```

Opções úteis:

```bash
python3 scripts/instalar_alfred.py --tutorial              # mostra requisitos e tutorial de wakeword
python3 scripts/instalar_alfred.py --sem-autostart         # cria integrações sem ativar autostart
python3 scripts/instalar_alfred.py --sem-integracao        # só instala dependências
python3 scripts/instalar_alfred.py --ignorar-requisitos    # ignora bloqueios de RAM/disco/Python
```

Depois de instalar, baixe os modelos locais do Ollama:

```bash
ollama pull qwen2.5-coder:7b
ollama pull moondream
```

### Abrir o ALFRED

```bash
# Linux/macOS
./iniciar_alfred.sh
./abrir_manager_ui.sh

# Windows
iniciar_alfred.cmd
abrir_manager.cmd
```

O instalador também registra o agente residente: usuário do systemd no Linux (`~/.config/systemd/user/alfred-agent.service`), LaunchAgent no macOS (`~/Library/LaunchAgents/com.alfred.agent.plist`) e atalhos `.cmd`/Start Menu no Windows.

## Como a wakeword funciona

1. O agente residente (`alfred_daemon`) mantém o listener de wakeword em segundo plano.
2. O áudio do microfone é analisado localmente pelo openWakeWord (modelo `alfred.tflite`/ONNX); nada é enviado para a nuvem.
3. Ao detectar a wakeword ("Alfred" ou "Olá, Alfred"), o residente abre **somente o Voice Link**, uma janela compacta com status, nível de áudio e botão de encerrar.
4. O ALFRED cumprimenta com voz usando o nome de exibição do perfil ativo e mantém o canal até você fechar.
5. **A wakeword e o Voice Link não iniciam o servidor web.** O servidor sobe apenas pelo Manager do Servidor, por um wakeword configurado para abrir o servidor ou por comando manual (`./scripts/alfredctl server`).
6. Comandos de voz comuns: "Abrir terminal" abre o Terminal Neural; "Olhe isso" analisa a tela; "Abrir servidor" abre o Manager do Servidor.
7. O listener usa confirmação em vários frames e cooldown para reduzir falsos positivos.

## ALFRED no celular com Tailscale

1. Instale o Tailscale no PC e no celular e entre na mesma tailnet.
2. Inicie o servidor local no PC pelo Manager do Servidor (ou comando manual).
3. No celular, abra no navegador o endereço do PC na tailnet exibido no Manager.
4. Informe o token do servidor, exibido **somente no Manager do Servidor**.
5. Nunca exponha a porta do servidor na internet aberta nem em rede pública.

## Configurações, temas e tour

A antiga aba Perfil & Contas foi substituída por **CONFIGURAÇÕES**, com abas:

- **PERFIL**: nome de exibição, bio, avatar, login, troca de senha e exclusão da conta.
- **CONTAS**: troca ou adição de contas locais e encerramento de sessão.
- **TEMAS**: paletas do NETRUNNER OS (`netrunner` como padrão, além de `abissal`, `matrix`, `ambar` e `violeta`). Novos temas podem ser registrados por `tema_netrunner.registrar_tema`. A troca é salva e aplicada em toda a interface após reiniciar o ALFRED.
- **SISTEMA**: notificações, rotina, calendário/fontes ICS, análise de vídeo, Voice Link, servidor e Tailscale.

O tour de boas-vindas tem 10 passos, no Terminal Neural e no HUD web, apresentando Terminal Neural, Voice Link/wakeword, Configurações, Temas, anexos/vídeos/links, rotina/calendário, tela/pesquisa/estudo, Code Studio, terminal/diagnóstico/memória e servidor/Manager/celular via Tailscale.

## Ferramentas do ALFRED

- **Terminal Neural**: conversa, comandos e botão **ANEXAR**, que aceita vários arquivos de qualquer tipo ou uma pasta inteira.
- **Anexos e vídeos**: interpretação de textos, documentos, imagens, áudios e vídeos (quadros extraídos com OpenCV, PyAV ou ffmpeg e analisados pelo modelo de visão local). Arquivos sensíveis como `.env`, chaves e credenciais são bloqueados.
- **Links**: leitura e abertura segura de links, mantendo a validação contra SSRF em `servicos/internet_alfred.py`.
- **Rotina**: aprende apenas nomes de aplicativos e domínios de sites usados com frequência, gera resumo por período do dia e alimenta o contexto do assistente. Nunca guarda telas, senhas ou mensagens.
- **Calendário**: eventos locais (hoje, amanhã, semana, mês, próximos), importação/exportação ICS e sincronização de fontes ICS configuradas com acesso seguro (limite de 5 MB).
- **Voice Link**: voz local com wakeword, transcrição e fala; não inicia o servidor.
- **Code Studio, pesquisa web, estudo, OCR/tela sob demanda, terminal, diagnóstico, prazos, memória SQLite/FTS5, emoções e personalidade**: preservados e adaptados para os três sistemas operacionais.

## Segurança e privacidade

- Operação **local-first**: dados, memória, contas e histórico ficam no SQLite/arquivos locais do usuário.
- Senhas são armazenadas apenas como hash; a conta administrativa local é protegida e não aparece em listagens públicas.
- Tokens e credenciais nunca são gravados em arquivos versionados, logs, README ou perfis; o token do servidor aparece somente no Manager do Servidor.
- A captura de tela ocorre apenas sob demanda, sem monitoramento contínuo.
- Operações sensíveis exigem confirmação e ficam registradas nos logs.
- A validação SSRF de acesso a links e ICS permanece ativa e não deve ser contornada.

Termos de Uso e Política de Privacidade ficam disponíveis no aplicativo pelo módulo `nucleo/termos_alfred.py`, na interface web e nos documentos `docs/TERMOS_DE_USO.md` e `docs/POLITICA_DE_PRIVACIDADE.md`.

## Desenvolvimento e testes

```bash
# suíte completa (Linux com display virtual/real)
DISPLAY=:0 .venv/bin/python -m pytest -q tests
```

O código prioriza módulos pequenos e desacoplados, com responsabilidades únicas, para facilitar manutenção e reduzir regressões. Arquivos de runtime em `dados/`, `.venv`, credenciais e caches não são versionados.
