# NETRUNNER OS v8 — ChangeLog

- turn detector com começo/fim de fala e silêncio sustentado;
- limite de 15 s por turno para evitar escuta indefinida;
- calibração de ruído e gate RMS adaptativo;
- pré-roll e debounce de onset para evitar corte da primeira palavra;
- TTS em blocos menores para reduzir time-to-first-audio;
- fast path de conversa curta para evitar passar por todo o orquestrador;
- keep-alive específico para conversa rápida no Ollama;
- timeout do Voice Link reduzido para 30 s;
- ferramenta `diagnostico_latencia`;
- ferramenta `preaquecer_modelo`;
- preservação do EventBus v2 compatível com `AlfredEvent` e `EventBus(logger)`;
- testes focados em classificação de fast path e parâmetros do turno.
