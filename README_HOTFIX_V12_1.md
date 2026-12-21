# NETRUNNER OS v12.1 — Wake-word Stability Fix

Este pacote foi organizado para extração DIRETAMENTE na raiz do projeto ALFRED.
Não existe pasta `v12_1_overlay/`.

## Estrutura do ZIP

```text
Alfred/
├── app/alfred_wake_listener.py
├── servicos/perfil_desempenho_alfred.py
├── scripts/aplicar_hotfix_wakeword_v12_1.py
├── scripts/reparar_wakeword_assets.py
├── tests/test_v12_1_wakeword.py
├── README_HOTFIX_V12_1.md
└── RELATORIO_V12_1.md
```

## Aplicação

Extraia o conteúdo deste ZIP diretamente em `/home/sashacurse/Documentos/Alfred`, mesclando as pastas `app`, `servicos`, `scripts` e `tests` com as existentes.

Depois, execute:

```bash
cd /home/sashacurse/Documentos/Alfred
source venv/bin/activate
python scripts/aplicar_hotfix_wakeword_v12_1.py --root /home/sashacurse/Documentos/Alfred
```

O instalador:

1. cria backup dos arquivos existentes em `.backups_alfred/`;
2. instala os dois módulos corrigidos;
3. configura o drop-in systemd do wake-word;
4. baixa e valida os modelos auxiliares necessários ao openWakeWord;
5. valida o modelo `dados/voz/wakeword/alfred.tflite`;
6. recarrega e reinicia `alfred-agent.service`.

Se os recursos auxiliares já estiverem disponíveis e quiser evitar novo download:

```bash
python scripts/aplicar_hotfix_wakeword_v12_1.py --root /home/sashacurse/Documentos/Alfred --skip-download
```

## Verificação

```bash
~/.local/bin/alfredctl status
journalctl --user -u alfred-agent.service -n 80 --no-pager -o cat
```

Esperado no bloco `wakeword`: `ready=true`, `running=true`, `error=""`; `microphone_open=true` enquanto o listener estiver no estado `LISTENING`.

## Segurança e rollback

Os arquivos substituídos são copiados para `.backups_alfred/wakeword_v12_1_<timestamp>/`. Para reverter, copie os arquivos desse backup de volta aos caminhos originais e reinicie `alfred-agent.service`.

A precisão da frase brasileira “Olá, Alfred” depende da qualidade e do idioma do modelo acústico configurado; este hotfix corrige a infraestrutura de carregamento/captura, não treina um modelo PT-BR novo.
