# A.L.F.R.E.D. // NETRUNNER OS — v12.4 Funcional

Esta atualização é exclusivamente funcional. Não contém redesign, mudanças de identidade visual, alterações de layout, cores, tipografia, animações ou reformulação de componentes visuais.

## O que muda

### Voz / Voice Link
- O Voice Link passa a respeitar `ALFRED_VOICE_MAX_TURN_S` (com compatibilidade com `ALFRED_VOICE_MAX_TURNO`) e `ALFRED_VOICE_END_SILENCE_MS` (compatível com `ALFRED_VOICE_SILENCIO_MS`).
- O padrão de captura é limitado a 15 segundos por turno; a captura termina antes quando o VAD identifica silêncio sustentado. **Não há espera fixa de 15 segundos depois que a pessoa para de falar.** Isso evita manter o microfone aberto capturando sons ambientes.
- Ajustado o pré-roll do VAD para não duplicar o frame que confirma o início da fala.
- Normalização PT-BR remove a wake phrase antes de encaminhar o comando ao roteador.
- `ALFRED_VOICE_CHAT_TIMEOUT_S` configura o tempo limite da resposta do chat de voz (padrão 60s; limitado entre 10 e 180s).
- O beam size padrão do STT passa a 3 para reduzir latência, mantendo compatibilidade com a variável de ambiente.

### Pesquisa real na internet
- Pedidos de pesquisa e novidades são identificados deterministicamente antes de cair no chat genérico.
- A rota usa as ferramentas já existentes `pesquisar_e_aprofundar` e `pesquisar_noticias_web`, baseadas no serviço web existente (`ddgs`).
- Os resultados são sintetizados pelo modelo local, com instrução para não inventar datas, fatos ou URLs e preservar as fontes; se a síntese falhar, os resultados brutos são preservados.
- O resultado da pesquisa informa falhas da ferramenta em vez de responder que o ALFRED não tem essa capacidade.

### Horário local
- Adicionada a ferramenta registrada `obter_horario_atual`.
- Perguntas como “Que horas são?”, “Qual é o horário atual?” e “Me diga a hora” são encaminhadas para `tempo_alfred.obter_data_hora_local()` sem depender do LLM ou de conexão à internet.
- Consultas a fusos de outras cidades não são respondidas incorretamente usando o relógio local.

### Registro e roteamento de ferramentas
- `ToolRegistry.ollama_tools()` gera os schemas das funções a partir das assinaturas Python.
- `ToolRegistry.call()` aceita os nomes de autorização `aprovado` e `approved`, além do parâmetro de autonomia usado pelo orquestrador.
- O roteador de capacidades trata horário, pesquisa web e notícias antes da conversa genérica.
- Mantida a governança de risco: ferramentas críticas continuam exigindo aprovação explícita.
- O socket local usa timeout padrão de 60s para permitir respostas de pesquisa/síntese mais longas.

## Variáveis de ambiente relevantes

| Variável | Padrão | Significado |
|---|---:|---|
| `ALFRED_VOICE_MAX_TURN_S` | `15` | Limite máximo de captura para um turno de fala, não uma pausa após a fala. |
| `ALFRED_VOICE_END_SILENCE_MS` | `650` | Silêncio sustentado necessário para terminar a captura; uma configuração já existente do systemd, como `700`, prevalece. |
| `ALFRED_VOICE_MIN_SPEECH_MS` | `180` | Duração mínima de fala válida. |
| `ALFRED_VOICE_CHAT_TIMEOUT_S` | `60` | Timeout para processamento da resposta por voz. |
| `ALFRED_SOCKET_TIMEOUT` | `60` | Timeout padrão do cliente IPC local. |
| `ALFRED_PESQUISA_MODELO_RESUMO` | modelo de texto atual | Modelo local usado para sintetizar resultados da web. |

## Testes

Foram validados:

- `python -m compileall -q alfred.py app nucleo servicos tests`
- `python -m pytest -q tests/test_tool_registry_v5.py tests/test_v9_web_intelligence.py tests/test_v8_voice_turn.py tests/test_v8_latency.py tests/test_capability_router_v124.py tests/test_v12_ptbr.py` — 23 aprovados.
- `python -m pytest -q --ignore=tests/test_runtime.py --ignore=tests/test_v11_1_wakeword.py --ignore=tests/test_v11_resident.py` — 61 aprovados.

Limitações do snapshot: a execução integral da suíte não foi declarada porque alguns testes dependem de arquivos que não vieram no ZIP de origem (`scripts/configurar_alfred_v11.sh` e `desktop/alfred.desktop.in`) e um teste de runtime sofre colisão de import quando executado isoladamente pela configuração de caminhos dos testes. Isso não foi alterado nesta atualização.

## Escopo intocado

Nenhuma alteração de design/front-end foi feita. Em `alfred.py`, as mudanças estão restritas ao processamento interno do Voice Link; a estrutura visual e os componentes da interface foram preservados.
