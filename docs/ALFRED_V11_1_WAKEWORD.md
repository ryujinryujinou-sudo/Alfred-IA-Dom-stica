# A.L.F.R.E.D. v11.1 — Wake-word no Python 3.12

A v11.1 corrige o problema de `tflite-runtime` incompatível com CPython 3.12. O pacote PyPI 0.6.0 ainda declara essa dependência no Linux, enquanto a árvore upstream atual usa `ai-edge-litert` para o backend TFLite. A v11.1 usa a árvore upstream atual e mantém `onnxruntime` disponível.

## Instalação

```bash
python v11_overlay/scripts/instalar_wakeword_python312.py --root /home/sashacurse/Documentos/Alfred
python v11_overlay/scripts/baixar_wakeword_alfred.py --root /home/sashacurse/Documentos/Alfred
systemctl --user daemon-reload
systemctl --user enable --now alfred-agent.service
```

## Diagnóstico

```bash
python v11_overlay/scripts/verificar_wakeword_v11_1.py --root /home/sashacurse/Documentos/Alfred
```

## Uso normal

Depois da primeira configuração, o serviço inicia com sua sessão do Linux Mint. Você pode abrir `ALFRED // NETRUNNER OS` pelo menu do sistema sem VS Code e sem terminal. O wake-word fica em segundo plano; Whisper/LLM não ficam carregados continuamente.
