# NETRUNNER OS v9.0 — Web Intelligence + Activity Status

## Aplicação

```bash
python scripts/aplicar_upgrade_v9.py --root "/home/sashacurse/Documentos/Alfred"
```

Depois:

```bash
python -m pytest -q tests/test_v9_web_intelligence.py tests/test_v9_overlay_patcher.py
python alfred.py
```

## O que esta atualização corrige

- pedidos como `estude sobre`, `pesquise na internet`, `investigue` e `esses assuntos` passam pelo pipeline web real;
- referências a listas anteriores do chat são resolvidas automaticamente;
- pesquisa de múltiplos tópicos ocorre em paralelo;
- fontes principais são lidas em paralelo e mantidas com URL;
- o aprendizado é registrado no armazenamento de pensamentos de pesquisa existente;
- novas ferramentas: `pesquisar_web_inteligente` e `estudar_assuntos_web`;
- indicador de atividade: pensando / estruturando / pesquisando / usando ferramentas / concluído;
- backups dos arquivos alterados ficam em `.backups_alfred/v9`.

## Dependências

Nenhuma dependência nova obrigatória. A v9 reutiliza `ddgs` e `trafilatura`, que já constam no `requirements.txt` atual do repositório.

## Observação importante

O `main` público do GitHub ainda não contém as camadas v7/v8 que você está executando localmente. Por isso o pacote é um overlay incremental: ele adiciona os componentes web/estado e altera apenas pontos específicos do runtime e da interface, preservando as correções locais que já funcionaram.
