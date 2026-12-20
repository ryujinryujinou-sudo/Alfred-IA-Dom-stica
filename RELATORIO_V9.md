# A.L.F.R.E.D. // NETRUNNER OS v9.0
## Web Intelligence + Activity Status

### Problema investigado

A camada web do projeto já existia: `pesquisar_e_aprofundar`, `ler_pagina_web`, `pesquisar_noticias_web` e `realizar_estudo_autonomo` estavam registradas no mapa de ferramentas. A infraestrutura também já possuía `ddgs`, `trafilatura`, cache de 15 minutos, leitura paralela e proteção SSRF.

O problema da conversa observada era outro: `classificar_intencao()` já reconhecia `"estude sobre"`, `"internet"`, `"investigue"` e outras intenções de pesquisa, mas `submeter_chat()` decidia o uso de ferramentas por `precisa_ferramentas()`, cuja lista de palavras não continha todos esses gatilhos. Assim, a solicitação podia cair no caminho de chat rápido e o modelo responder que não tinha navegação, mesmo existindo ferramentas web reais.

### Mudanças

1. **Roteamento explícito de pesquisa**
   - pedidos classificados como `pesquisa` entram diretamente no pipeline web;
   - o ALFRED não depende do modelo descobrir sozinho que deve pesquisar;
   - `estude esses assuntos` consegue resolver referências ao conteúdo da mensagem anterior.

2. **Pesquisa multi-tópico**
   - extrai listas numeradas e tópicos referenciados pelo histórico;
   - pesquisa vários tópicos em paralelo;
   - lê as principais fontes em paralelo;
   - limita quantidade de fontes e tópicos por configuração;
   - preserva URLs para rastreabilidade.

3. **Síntese orientada a evidências**
   - usa Ollama para resumir o conteúdo coletado quando disponível;
   - não instrui o modelo a inventar fatos fora das fontes;
   - registra o resumo no armazenamento de pensamentos de pesquisa existente.

4. **Novas ferramentas**
   - `pesquisar_web_inteligente`
   - `estudar_assuntos_web`

5. **Indicador de atividade**
   - `ALFRED está pensando…`
   - `ALFRED está estruturando…`
   - `ALFRED está pesquisando na internet…`
   - `ALFRED está usando ferramentas…`
   - `ALFRED está analisando o código…`
   - `ALFRED está pronto.`

   Na interface desktop, o indicador aparece no cabeçalho do chat quando o ponto de integração existente estiver presente. Há fallback para mostrar o status no próprio histórico sem expor o marcador técnico.

6. **Governança de latência**
   - pesquisa é executada no pool de pesquisa e não bloqueia a UI;
   - o estado da tarefa continua aparecendo no centro multitarefa;
   - a resposta final só chega depois da coleta/síntese.

### Configuração

Variáveis opcionais:

```text
ALFRED_PESQUISA_MAX_TOPICOS=10
ALFRED_PESQUISA_FONTES=4
ALFRED_PESQUISA_LEITURAS=2
ALFRED_PESQUISA_WORKERS=5
ALFRED_MODELO_ESTUDO=qwen2.5:3b
ALFRED_ESTUDO_KEEP_ALIVE=10m
```

### Aplicação

```bash
python scripts/aplicar_upgrade_v9.py --root "/home/sashacurse/Documentos/Alfred"
python -m pytest -q tests/test_v9_web_intelligence.py
python alfred.py
```

O script de aplicação cria backups em `.backups_alfred/v9` e não substitui o projeto inteiro.

### Mensagem de teste recomendada

Depois de iniciar o ALFRED:

> Escolha uma lista de tópicos de sua escolha e comece a estudar para experimentarmos suas novas capacidades de navegação na internet.

Depois:

> Estude sobre esses assuntos com pesquisa na internet para aprimorar seus conhecimentos e experimente suas capacidades de navegação.

O segundo pedido deve resolver a referência aos tópicos da resposta anterior, pesquisar os assuntos e mostrar estados de atividade enquanto a pesquisa acontece.
