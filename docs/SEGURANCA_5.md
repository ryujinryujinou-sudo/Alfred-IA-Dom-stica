# Segurança v12.8

## Rede

O servidor principal iniciado diretamente (`server_alfred.py`) e o servidor de controle continuam usando `127.0.0.1` por padrão.

O Manager do Servidor inicia o servidor em `0.0.0.0` para permitir acesso pela LAN e pelo Tailscale. Nesse modo o servidor exige token: o controlador gera automaticamente um token de exatamente três palavras aleatórias do vocabulário do servidor (ASCII, minúsculas, separadas por hífen, ex.: `aviao-baunilha-macaco`), persiste em `dados/runtime/.alfred_api_token` com permissão `0600` (ou usa `ALFRED_API_TOKEN` se definido) e o exibe somente no Manager do Servidor para configurar no celular pelo botão `CFG`; o perfil do usuário não exibe token. O botão `VALIDAR` no site testa o token contra o servidor antes de salvar; os dois lados normalizam acentos, maiúsculas, espaços, sublinhados e prefixo `TOKEN:` para evitar falha de colagem/digitação.

Para sobrescrever a configuração:

1. definir `ALFRED_HOST` para o endereço desejado (o padrão do Manager é `0.0.0.0`);
2. definir `ALFRED_API_TOKEN` com exatamente três palavras do vocabulário do servidor (ou deixar o controlador gerar o token);
3. configurar `ALFRED_CORS_ORIGINS` apenas com origens necessárias.

Não existe token padrão embutido no código ou na PWA; os ícones do site/PWA são públicos e não expõem dados.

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
