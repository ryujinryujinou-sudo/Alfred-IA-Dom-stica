# Relatório v11 — A.L.F.R.E.D. Resident & Wake Word

## Resultado

A v11 transforma o ALFRED em um aplicativo residente no Linux Mint e fecha o caminho para uso hands-free.

### Mudanças

1. `WakeWordListener` agora mantém apenas um stream de microfone por vez e fecha o stream antes de iniciar a captura do Voice Link. Isso evita a disputa entre o listener e o STT.
2. O listener usa como caminho padrão `dados/voz/wakeword/alfred.tflite`.
3. Foi criado downloader automático com dois fallbacks comunitários para o wake-word Alfred.
4. Foi criado comando `alfredctl wake on|off|status`.
5. O daemon v11 expõe estado da wake-word e adiciona `WAKE_TRIGGERED`.
6. O desktop entry ganhou ações de voz, status e modo jogo.
7. O launcher gráfico inicia o serviço antes de abrir a interface.
8. O instalador v11 registra o serviço `systemd --user`, o app no menu e o utilitário `alfredctl`.
9. Foi criada uma entrada gráfica de configuração inicial do wake-word.
10. A prioridade e os limites do serviço continuam baixos e a pausa durante jogos permanece ativa.

## Arquitetura

```text
Linux Mint
  |
  +-- systemd --user
  |      |
  |      +-- ALFRED daemon
  |             +-- PerformanceManager
  |             +-- WakeWordListener
  |             +-- Unix socket
  |             +-- Fast Router
  |             +-- Voice Core
  |             +-- Agent Runtime
  |
  +-- Menu / Desktop
         +-- ALFRED
         +-- Configuração inicial
```

## Wake-word

A base openWakeWord opera localmente e aceita modelos customizados. A documentação oficial informa que os frames recomendados são de 80 ms a 16 kHz e que modelos customizados podem ser treinados via notebook/processo automatizado. A v11 não declara o modelo comunitário como modelo oficial ou personalizado do usuário.


## v11.1 — correção Python 3.12
O instalador do wake-word não depende mais de `tflite-runtime`; usa `ai-edge-litert` com a árvore upstream atual do openWakeWord e mantém ONNX Runtime disponível.
