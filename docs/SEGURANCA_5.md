# Segurança 5.0

## Rede

O servidor principal e o servidor de controle agora usam `127.0.0.1` por padrão.

Para acesso LAN/remoto:

1. definir `ALFRED_HOST`/`ALFRED_CTRL_HOST` para o endereço desejado;
2. definir `ALFRED_API_TOKEN` ou `ALFRED_CTRL_TOKEN` com pelo menos 24 caracteres;
3. configurar `ALFRED_CORS_ORIGINS` apenas com origens necessárias.

Não existe mais token padrão embutido no código ou na PWA.

## Ferramentas

Níveis:

- `SEGURO`
- `BAIXO`
- `MEDIO`
- `ALTO`
- `CRITICO`

`executar_codigo_universal` é tratado como crítico.

## Limitação atual

A execução de Python/Node ainda acontece como processo filho do usuário e **não constitui sandbox de segurança**. O próximo passo é implementar um executor isolado com diretório de trabalho restrito, limites de recursos e política de subprocessos.
