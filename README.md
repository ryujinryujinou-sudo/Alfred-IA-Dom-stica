# NETRUNNER OS v11.3 — Wake-word installer hotfix

Corrige o instalador v11/v11.1 para instalações em que o overlay foi extraído diretamente na raiz do projeto em vez de `v11_overlay/`.

Também corrige a busca pelo ambiente virtual (`.venv` ou `venv`) e pelo arquivo de dependências do wake-word.

## Aplicação

Extraia este ZIP sobre `/home/sashacurse/Documentos/Alfred`.

Depois:

```bash
cd /home/sashacurse/Documentos/Alfred
source venv/bin/activate
python scripts/instalar_alfred_linux_v11.py --root "/home/sashacurse/Documentos/Alfred" --download-wakeword
```

O instalador agora aceita tanto:

- `root/v11_overlay/...`
- `root/...`

Para Python 3.12, usa `ai-edge-litert` + ONNX Runtime conforme a configuração do v11.1.
