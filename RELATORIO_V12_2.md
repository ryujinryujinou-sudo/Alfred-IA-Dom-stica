# Relatório v12.2 — Correção de inicialização dos tensores do wake-word

1. O reparador agora redimensiona o tensor de entrada do `melspectrogram.tflite` para `[1, 1280]` com `strict=True` antes de alocar os tensores, reproduzindo a sequência usada pelo openWakeWord.
2. O `embedding_model.tflite` mantém a alocação direta, pois usa a forma fixa publicada.
3. O reparador imprime os caminhos reais de `sys.executable`, `openwakeword` e `ai_edge_litert`, ajudando a diagnosticar ambientes duplicados.
4. O novo aplicador identifica o Python declarado em `ExecStart` do serviço systemd e usa esse interpretador para reparar os assets.
5. Após validação, atualiza o drop-in e reinicia o serviço. O `oom_reaper` não é incluído na lista de processos de jogo.

A correção foi validada por compilação Python e testes unitários da sequência de redimensionamento. O teste real de inferência depende do LiteRT e dos dispositivos de áudio do Linux Mint do usuário.
