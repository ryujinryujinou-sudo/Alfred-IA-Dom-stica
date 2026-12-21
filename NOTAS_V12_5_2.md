# A.L.F.R.E.D. // NETRUNNER OS — v12.5.2

Aplicado em: 20261220_232145

## Correções

- Compatibilidade da API `resolver_capacidade()` no roteador de capacidades.
- Import explícito de `datetime` no daemon, usado pelo log persistente do Voice Link.
- Nenhuma alteração de front-end/UI.

## Sintomas corrigidos

- `cannot import name 'resolver_capacidade' from 'nucleo.roteador_capacidades'`
- `NameError: name 'datetime' is not defined` ao abrir o Voice Link.

## Backups

- /home/sashacurse/Documentos/Alfred/backups/NETRUNNER_OS_V12_5_2/20261220_232145/nucleo/roteador_capacidades.py
- /home/sashacurse/Documentos/Alfred/backups/NETRUNNER_OS_V12_5_2/20261220_232145/app/alfred_daemon.py
