# NETRUNNER OS v12.1 — correção do instalador para extração na raiz

Este hotfix corrige `SameFileError` quando o ZIP ROOT EDITION foi extraído diretamente em `~/Documentos/Alfred`.

## Aplicação

1. Extraia este ZIP diretamente em `/home/sashacurse/Documentos/Alfred`, mesclando a pasta `scripts/` e substituindo o arquivo quando solicitado.
2. No terminal:

```bash
cd /home/sashacurse/Documentos/Alfred
source venv/bin/activate
python scripts/aplicar_hotfix_wakeword_v12_1.py --root /home/sashacurse/Documentos/Alfred
```

O instalador reconhece quando os arquivos do hotfix já estão no destino e não tenta copiá-los para eles mesmos. Depois, cria o drop-in do systemd, repara/valida os modelos auxiliares e reinicia o serviço.

Se quiser testar sem baixar novamente os modelos auxiliares:

```bash
python scripts/aplicar_hotfix_wakeword_v12_1.py --root /home/sashacurse/Documentos/Alfred --skip-download
```

Use `--skip-download` apenas se `melspectrogram.tflite` e `embedding_model.tflite` já estiverem instalados.
