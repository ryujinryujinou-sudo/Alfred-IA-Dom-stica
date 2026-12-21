# A.L.F.R.E.D. // NETRUNNER OS — v12.5.1

Aplicado em: 20261220_231618

## Correção

Correção do caminho de importação do roteador de capacidades no daemon residente.
O daemon é executado como `app/alfred_daemon.py`; por isso o diretório raiz do projeto agora é inserido explicitamente no `sys.path` antes de importar `nucleo.roteador_capacidades`.

## Sintoma corrigido

`ModuleNotFoundError: No module named 'roteador_capacidades'`

## Escopo

Somente correção funcional de importação. Nenhuma alteração de front-end/UI.

## Backup

- /home/sashacurse/Documentos/Alfred/backups/NETRUNNER_OS_V12_5_1/20261220_231618/app/alfred_daemon.py
