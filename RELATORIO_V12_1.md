# Relatório técnico — NETRUNNER OS v12.1 Wake-word Stability Fix

## Correções

- Adicionado reparador dos dois modelos de recursos do openWakeWord: `melspectrogram.tflite` e `embedding_model.tflite`, usando os URLs de release oficiais definidos pelo projeto upstream.
- O reparador verifica o identificador `TFL3`, inicializa ambos os modelos no LiteRT, carrega o modelo `alfred.tflite` no openWakeWord e executa uma predição de aquecimento.
- `WakeWordListener` agora relata separadamente modelo pronto, microfone aberto, recursos internos, estado e erro.
- O listener passa a registrar transições e falhas no journal do systemd.
- O callback `on_wake()` ocorre somente depois de sair do contexto `RawInputStream`, evitando disputa pelo microfone com o Voice Core.
- Falhas de abertura do microfone são registradas e o listener tenta recuperar o stream/modelo.
- Detecção de jogos agora usa comparação exata de nomes; `oom_reaper` não é mais confundido com `reaper`.
- Drop-in systemd `40-wakeword-stability.conf` define caminho do modelo, modo de voz, backend LiteRT e lista de processos de jogos sem nomes genéricos perigosos.

## Validação local do pacote

- `py_compile`: módulos e scripts compilados.
- Testes unitários: falso positivo `oom_reaper`, detecção exata de `gamescope`, status do listener e verificação de callback fora do stream.
- O teste real de dispositivo de áudio e inferência do modelo precisa ocorrer no Linux Mint do usuário.
