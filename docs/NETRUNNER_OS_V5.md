# NETRUNNER OS v5 — A.L.F.R.E.D.

## Objetivo desta versão

A versão 5 transforma o ALFRED de um assistente local com várias ferramentas em um runtime mais seguro e orientado a missões, pesquisa, memória e voz.

## 1. Missões e deadlines

Pedidos de estudo/pesquisa que contenham prazos naturais, como `em 2 horas`, `dentro de 30 minutos` ou `até 18:30`, podem ser convertidos automaticamente em missões.

O prazo é um **limite de execução**, não apenas um lembrete.

Cada missão mantém:

- prompt original;
- tipo;
- prioridade;
- deadline ISO;
- início;
- última execução;
- número de tentativas;
- progresso;
- resultado parcial/final;
- erro mais recente;
- status.

Estados principais: `pendente`, `em_andamento`, `concluido`, `cancelado`, `expirado`.

## 2. Web Intelligence

A camada de internet foi separada e reforçada:

- DDGS para metabusca;
- fallback de backends;
- deduplicação;
- leitura paralela de até três fontes;
- Trafilatura para extração de conteúdo principal e metadados;
- limite de tamanho de resposta;
- cache com TTL;
- bloqueio de destinos locais/privados e URLs com credenciais;
- validação também após redirecionamentos.

Novas ferramentas: `ler_pagina_web`, `extrair_texto_html` e `pesquisar_noticias_web`.

## 3. Segurança

### API

- loopback por padrão;
- token obrigatório quando exposto fora de localhost;
- CORS explícito;
- tokens não são aceitos em query string;
- health remoto protegido.

### Ferramentas

Ferramentas têm níveis de risco. Execução de código e ações administrativas são críticas.

### Elevação

A ferramenta administrativa usa o mecanismo nativo do sistema:

- Windows: UAC;
- Linux: pkexec ou sudo.

Não existe bypass de UAC, sudo ou credenciais.

### Escrita de arquivos

`criar_arquivo` não pode escrever fora da raiz do projeto.

## 4. Voz

Pipeline local:

`WebRTC VAD → faster-whisper → Ollama → Piper TTS`.

O modo padrão é otimizado para latência (`tiny` + CPU/int8). A arquitetura permite trocar o modelo STT por `base`/`small` ou usar GPU NVIDIA quando disponível.

## 5. Testes

A suíte existente foi preservada e ampliada na preparação da v5. A validação local desta entrega passou em **6 testes** e a parte JavaScript da PWA foi validada com `node --check`.

## 6. Limitações conhecidas

- o executor de código ainda não é um sandbox forte; ele continua sujeito às permissões do processo;
- a elevação administrativa é deliberada e exige intenção explícita para ferramentas críticas;
- páginas que exigem JavaScript para renderizar conteúdo podem precisar de um navegador/headless browser em uma etapa futura;
- modelos de voz não são incluídos no ZIP para evitar um pacote gigante; há instalador automatizado.
