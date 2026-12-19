# NETRUNNER OS v7 — EventBus Hotfix v2

Corrige o segundo conflito de compatibilidade do EventBus:

- `runtime_alfred.py` chama `EventBus(self.logger)`;
- a implementação anterior tratava o primeiro argumento como `caminho`;
- isso fazia `Path(Logger)` lançar `TypeError`.

A correção torna o primeiro argumento compatível com o logger legado e mantém a
compatibilidade com `EventBus(Path)`. Também aceita a forma explícita
`EventBus(logger, caminho, max_memoria)`.

## Aplicação

Substitua:

`nucleo/event_bus.py`

pelo arquivo deste pacote.

Depois execute:

`python scripts/verificar_eventbus_hotfix_v2.py`

E então:

`python alfred.py`
