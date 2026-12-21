# ALFRED v11 — Resident & Wake Word

## Objetivo

Rodar o A.L.F.R.E.D. como aplicativo residente no Linux Mint, sem VS Code e sem terminal no uso diário.

## Fluxo

```text
Login do Linux Mint
  -> systemd --user
  -> alfred-agent.service
  -> listener acústico leve
  -> "Alfred" / "Olá, Alfred"
  -> Voice Link
  -> faster-whisper
  -> fast path / Agent Runtime
  -> Piper
```

## Wake-word

A v11 usa openWakeWord. O projeto oficial processa áudio PCM 16 kHz em frames de 80 ms e aceita modelos customizados. Os modelos oficiais pré-treinados do openWakeWord não incluem "Alfred"; por isso a v11 instala, quando possível, um modelo comunitário de Alfred como bootstrap e permite trocá-lo depois por um modelo próprio. O repositório comunitário da fwartner lista um modelo `en/alfred/alfred.tflite`.

## Importante

A v11 não roda como root. Ações administrativas continuam passando pela camada de governança/elevação existente.

## Desempenho

- Não carrega Whisper/TTS durante ocioso.
- O wake-word usa um modelo pequeno e frames de 80 ms.
- O daemon usa Nice 10 e limites baixos de CPU/I/O.
- Ao detectar jogo, o PerformanceManager descarrega modelos Ollama e pausa o Voice Link.
- O usuário pode desligar o wake-word com `ALFRED_WAKEWORD_ENABLED=0`.

## Instalação

1. Aplicar o overlay v11.
2. Executar `scripts/instalar_alfred_linux_v11.py --root /caminho/Alfred`.
3. Abrir pelo menu do Linux Mint, não por terminal.
4. Abrir `ALFRED — Configuração inicial` uma vez para instalar o wake-word.
5. Reiniciar a sessão se necessário.

## Diagnóstico

```bash
alfredctl status
alfredctl wake status
systemctl --user status alfred-agent.service
journalctl --user -u alfred-agent.service -f
```


## v11.1 — correção Python 3.12
O instalador do wake-word não depende mais de `tflite-runtime`; usa `ai-edge-litert` com a árvore upstream atual do openWakeWord e mantém ONNX Runtime disponível.
