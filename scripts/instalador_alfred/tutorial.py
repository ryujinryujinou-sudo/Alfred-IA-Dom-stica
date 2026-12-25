"""Tutorial de wakeword e requisitos mínimos exibido pelo instalador e pelo README."""
from __future__ import annotations

REQUISITOS_MINIMOS = """Requisitos mínimos para o ALFRED funcionar bem:
- 16 GB de RAM (mínimo obrigatório; modelos locais consomem bastante memória).
- Processador com 4 núcleos (recomendado 6 ou mais; o modelo roda em CPU).
- 10 GB de espaço livre em disco para Python, dependências e modelos (idealmente 20 GB).
- Python 3.10 ou superior (recomendado Python 3.12).
- Microfone funcional para wakeword e Voice Link.
- Ollama instalado com os modelos locais (ex.: qwen2.5-coder:7b; moondream para visão).
- Opcionais: ffmpeg para vídeos, Tesseract para OCR, Tailscale para acesso pelo celular.
- O instalador baixa também o navegador headless Obscura (agente web para páginas com JavaScript/SPA) em dados/ferramentas/obscura; use --sem-obscura para pular o download.
- Sistema: qualquer distribuição Linux com systemd (recomendado Linux Mint/Ubuntu), Windows 10/11 ou macOS 12+."""

TUTORIAL_WAKEWORD = """Como a wakeword funciona:
1. O agente residente (alfred_daemon) mantém o listener de wakeword em segundo plano.
2. O áudio do microfone é analisado localmente pelo openWakeWord (modelo alfred.tflite/onnx); nada é enviado para a nuvem.
3. Ao detectar a wakeword ("Alfred" ou "Olá, Alfred"), o residente abre somente o Voice Link: uma janela compacta com status, nível de áudio e botão de encerrar.
4. O ALFRED cumprimenta com voz usando o nome de exibição do perfil ativo e mantém o canal até você fechar.
5. A wakeword e o Voice Link NÃO iniciam o servidor web. O servidor sobe apenas pelo Manager do Servidor, por um wakeword configurado para abrir o servidor ou por comando manual (alfredctl server).
6. Comandos de voz comuns: "Abrir terminal" abre o Terminal Neural; "Olhe isso" analisa a tela; "Abrir servidor" abre o Manager do Servidor.
7. O listener aceita confirmação em vários frames e cooldown para evitar falsos positivos. Use um microfone estável e fale a wakeword de forma clara.

Celular via Tailscale:
- Instale o Tailscale no PC e no celular e entre na mesma tailnet.
- Inicie o servidor no PC pelo Manager do Servidor (ou comando manual).
- No celular, abra o endereço do PC na tailnet exibido no Manager e informe o token mostrado somente no Manager.
- Nunca exponha a porta do servidor na internet aberta.

Navegador Obscura para agentes:
- O Obscura renderiza JavaScript/V8 sem Chromium e é usado pelas ferramentas de navegação para páginas dinâmicas (SPAs).
- Todas as URLs passam pela validação SSRF do ALFRED e o Obscura roda sem permissão de rede privada.
- Se o binário já existir no PATH ou em ALFRED_OBSCURA_BIN, o instalador reaproveita; senão baixa o pacote oficial com verificação SHA-256."""


def texto_tutorial() -> str:
    return REQUISITOS_MINIMOS + "\n\n" + TUTORIAL_WAKEWORD


def mostrar_tutorial() -> None:
    print("\n" + texto_tutorial() + "\n")
