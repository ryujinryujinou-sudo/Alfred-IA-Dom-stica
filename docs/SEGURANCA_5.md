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

## Arquivos e Code Studio

O modo administrativo de arquivos (`ALFRED_ACESSO_ADMIN=1`, padrão) permite ao Alfred criar e editar projetos em qualquer pasta local não sensível, incluindo a pasta pessoal, áreas temporárias e volumes montados. Continuam bloqueados por política: `.env`, chaves e credenciais, diretórios sensíveis (`.ssh`, `.gnupg`, `.config`, `.local`, `.password-store` etc.), diretórios do sistema (`/etc`, `/usr`, `/bin`, `/boot`, `/proc`, `/sys`, `/dev`, `/lib`, `/var/lib`, `/var/log`, `/var/cache`) e comandos destrutivos/operadores de shell no terminal. Defina `ALFRED_ACESSO_ADMIN=0` para voltar ao conjunto restrito de raízes de escrita.

No Code Chat, pedidos de criar pasta+projeto ativam a pasta como raiz e bloqueiam a criação duplicada da mesma pasta; pedidos de programação exigem ações reais de arquivo e não aceitam resposta apenas textual ou `mkdir` como sucesso. O agente suporta várias linguagens e valida sintaxe conforme a ferramenta local disponível (Python, JSON, JavaScript/TypeScript via Node e shell via bash, entre outras extensões indexadas).

## Limitação atual

A execução de Python/Node ainda acontece como processo filho do usuário e **não constitui sandbox de segurança**. O próximo passo é implementar um executor isolado com diretório de trabalho restrito, limites de recursos e política de subprocessos.
