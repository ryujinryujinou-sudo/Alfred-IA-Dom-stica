# NETRUNNER OS — Hotfix EventBus / AlfredEvent

## Problema corrigido
`runtime_alfred.py` importa `AlfredEvent`, mas o `event_bus.py` instalado expunha somente `EventBus`.

## Aplicação
Substitua manualmente:

`nucleo/event_bus.py`

pelo arquivo deste pacote.

Depois execute, na raiz do projeto:

```bash
python scripts/verificar_eventbus_hotfix.py
```

Se retornar `OK`, teste o ALFRED normalmente.

## Compatibilidade
O hotfix mantém a API moderna `EventBus` e adiciona `AlfredEvent` como objeto compatível com acesso por atributos e por dicionário. `publish()` aceita tanto `str` quanto `AlfredEvent`/`dict`.
