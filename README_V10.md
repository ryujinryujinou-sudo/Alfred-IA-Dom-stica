# NETRUNNER OS v10 — Linux Desktop Agent

Esta atualização transforma o ALFRED em um agente desktop residente para Linux Mint, sem executar o runtime inteiro como root.

## Objetivos
- daemon `systemd --user` em segundo plano;
- CLI local `alfredctl` para chamar, falar, abrir apps e consultar status;
- launcher `.desktop` para iniciar a interface gráfica sob demanda;
- abertura segura de aplicativos via `.desktop`/allowlist;
- modo desempenho/jogo automático por detecção de processos;
- unload de modelos Ollama durante jogos;
- leitura opcional de Gmail via OAuth 2.0 e escopo somente leitura;
- roteador determinístico para comandos cotidianos de voz/texto;
- integração com as ferramentas e governança existentes;
- execução administrativa somente sob demanda através do mecanismo existente.

## Aplicação
Na raiz do projeto:

```bash
python v10_overlay/scripts/aplicar_upgrade_v10.py --root "$PWD"
```

Depois:

```bash
python v10_overlay/scripts/instalar_alfred_linux.py --root "$PWD"
```

O instalador não usa sudo para o daemon. Ele instala uma unidade de usuário em `~/.config/systemd/user/` e um launcher em `~/.local/share/applications/`.

## Serviço

```bash
systemctl --user status alfred-agent.service
systemctl --user restart alfred-agent.service
```

A GUI continua separada do daemon: o backend fica residente e a interface pesada só abre quando você clicar no aplicativo.

O serviço usa `Nice=10`, `CPUWeight=15` e `IOWeight=10`. Durante jogos, o gerenciador pode reduzir ainda mais o peso e descarregar modelos Ollama.

## Chamadas rápidas

```bash
alfredctl status
alfredctl say "Olá, Alfred"
alfredctl listen
alfredctl open firefox
alfredctl gaming on
alfredctl gaming off
```

## Wake word
O daemon suporta um modelo customizado do openWakeWord por meio de `ALFRED_WAKEWORD_MODEL`. Sem um modelo customizado de “Alfred”, o daemon não fica transcrevendo continuamente o ambiente: o caminho padrão é acionamento manual/hotkey (`alfredctl listen`).
Para habilitar o listener acústico: instale `requirements-v10-wakeword.txt` e aponte `ALFRED_WAKEWORD_MODEL` para o `.tflite`/`.onnx` treinado para “Alfred”. O listener trabalha em frames de 80 ms e não carrega Whisper em background.

## Gmail
A leitura é somente leitura e usa OAuth 2.0. Coloque o OAuth client JSON do Google em:

`dados/email/google_client_secret.json`

Depois execute:

```bash
python scripts/configurar_email_gmail.py
```

O token é armazenado localmente em `dados/email/token.json` e não deve ser versionado.

## Política de administrador
O serviço não é root. A ferramenta `executar_acao_administrativa` continua submetida à governança existente. A v10 adiciona apenas um status/roteador seguro; não cria um sudoers amplo.


## v11.1 — correção Python 3.12
O instalador do wake-word não depende mais de `tflite-runtime`; usa `ai-edge-litert` com a árvore upstream atual do openWakeWord e mantém ONNX Runtime disponível.
