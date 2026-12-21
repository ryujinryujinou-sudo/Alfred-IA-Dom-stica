# A.L.F.R.E.D. // NETRUNNER OS v12
## Adaptação para Português Brasileiro

## 1. Objetivo

A v12 não se limita a traduzir textos. Ela trata pt-BR como uma camada operacional do agente: reconhecimento de fala, normalização, interpretação, prompt, TTS e serviço residente.

## 2. STT

O faster-whisper já estava com `language=pt`; nesta versão o padrão do serviço passa a declarar explicitamente `ALFRED_STT_LANGUAGE=pt` e amplia o prompt/hotwords para o vocabulário operacional brasileiro. O beam padrão cai de 5 para 3 para preservar latência em CPU.

## 3. Comandos de voz

Criada `servicos/idioma_alfred.py` com normalização conservadora: “abra”, “abre”, “abri” -> “abrir”; “leia meus emails” -> “ler meus e-mails”; “procure” -> “pesquisar”; “modo gamer” -> “modo jogo”; e remoção opcional de wake phrase.

## 4. Personalidade

O prompt de sistema passa a instruir o LLM a responder em português brasileiro, preservar identificadores técnicos e evitar português europeu.

## 5. TTS

O serviço residente passa a declarar `pt_BR-faber-medium.onnx` como voz padrão. Piper possui vozes pt_BR, incluindo Faber, Cadu, Jeff e outras.

## 6. Wake-word

O openWakeWord oficial continua tendo modelos pré-treinados apenas em inglês. A v12, portanto, não mascara esse limite. Foi criado um kit de preparação para um modelo customizado “Olá, Alfred”/“Alfred”, com negativos em português e estrutura de treino.

## 7. Arquitetura

```
voz pt-BR
   ↓
normalização pt-BR
   ↓
intenção
   ↓
fast path / tools / agent runtime
   ↓
prompt pt-BR
   ↓
Piper pt_BR
```

## 8. Validação

A camada nova é coberta por testes unitários de locale, normalização, roteamento operacional e serviço.
