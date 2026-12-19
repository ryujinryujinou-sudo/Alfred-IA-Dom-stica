# RELATÓRIO DE EVOLUÇÃO — A.L.F.R.E.D. // NETRUNNER OS v7

## Resumo executivo

A v7 representa o segundo grande salto arquitetural do NETRUNNER OS. A v6 estabeleceu a fundação de agente local; a v7 transforma essa fundação em um runtime conversacional contínuo, com interrupção de fala, camada de wake-word acústico opcional, automações orientadas por eventos e memória operacional mais inteligente.

O objetivo desta etapa foi reduzir a distância entre “um chatbot com Voice Call” e “um agente doméstico que permanece em uma conversa, reage a eventos e executa pequenas rotinas com segurança”.

## 1. Voice Link: de turno isolado para sessão

Antes, o Voice Link executava o ciclo captura → transcrição → resposta → TTS de forma sequencial. Isso funcionava, mas a experiência ainda era próxima de um push-to-talk silencioso.

A v7 adiciona `servicos/voice_session.py`, que transforma a camada de voz em uma sessão explícita.

Estados operacionais usados pelo runtime:

- VOICE_BOOT
- VOICE_READY
- LISTENING
- TRANSCRIBING
- PROCESSING
- SPEAKING
- BARGE_IN

Isso deixa a comunicação preparada para uma futura UI visualizada como uma chamada real.

## 2. Barge-in

O ALFRED agora pode detectar fala do usuário enquanto o Piper ainda está reproduzindo a resposta.

O monitor de microfone opera em paralelo ao playback e usa WebRTC VAD combinado com um limiar RMS. Quando a fala é confirmada por um número mínimo de frames, a reprodução é interrompida e o runtime retorna para LISTENING.

O evento emitido é `VoiceBargeIn`.

Isso permite a experiência:

ALFRED fala → usuário começa a falar → ALFRED para → usuário continua → ALFRED processa a nova intenção.

A v7 não finge ter cancelamento de eco acústico. Como a entrada e a saída podem estar no mesmo dispositivo, um limiar muito baixo pode capturar o próprio alto-falante. Por isso o limiar é configurável em `ALFRED_BARGEIN_RMS`.

## 3. Wake-word acústico

Foi criada uma camada acústica opcional em `servicos/wakeword_alfred.py`.

Quando `openwakeword` e um modelo compatível são configurados, o áudio da sessão pode ser analisado antes da transcrição completa.

Configuração:

```text
ALFRED_WAKEWORD_MODEL=/caminho/modelo.tflite
ALFRED_WAKEWORD_THRESHOLD=0.55
ALFRED_VOICE_WAKE_REQUIRED=1
```

Sem modelo acústico, o sistema continua utilizando o fallback semântico sobre o resultado do faster-whisper.

Isso é deliberado. Os modelos pré-treinados oficiais do openWakeWord não incluem “Alfred”, portanto não declaramos uma wake-word customizada pronta quando ela não existe.

A arquitetura está pronta para receber um modelo customizado de “Alfred” sem modificar o Agent Runtime.

## 4. Automações orientadas por eventos

Foi criado `nucleo/automacao_eventos.py`.

As regras são persistentes em:

```text
dados/automacoes_alfred.json
```

Uma regra possui:

- evento de origem;
- ferramenta de destino;
- parâmetros;
- habilitação;
- contador de execuções;
- limite opcional de execuções.

Exemplo conceitual:

```text
quando -> MissionCompleted
executar -> publicar_evento_netrunner
```

O motor escuta o Event Bus e pode disparar ferramentas automaticamente.

## 5. Governança de automações

A autonomia foi restringida de forma explícita.

Automação automática aceita apenas ferramentas `SAFE`.

Ferramentas `CAUTION` e `CRITICAL` não entram no caminho autônomo.

Isso evita o cenário em que uma regra criada pelo usuário possa transformar um evento inocente em uma ação administrativa, destrutiva ou doméstica crítica sem aprovação.

## 6. Memória operacional v7

Foi criado `nucleo/memoria_agente.py`.

A memória utiliza a base da Memória 2.0, mas acrescenta uma camada operacional que considera:

- relevância lexical;
- importância declarada;
- recência;
- escopo semântico.

Também existem atalhos específicos para:

- preferências;
- memória de projeto;
- recuperação contextual inteligente.

Isso prepara o sistema para uma futura memória vetorial sem obrigar o projeto a instalar um banco vetorial agora.

## 7. Agent Runtime v7

`nucleo/agent_runtime.py` foi evoluído para registrar e carregar ferramentas v5, v6 e v7.

O bootstrap também inicia o motor de automação.

O runtime agora expõe no status:

- ferramentas disponíveis;
- memória do agente;
- automações ativas;
- Event Bus;
- estado do sistema.

O planejamento passou a reconhecer também intenções orientadas por eventos.

## 8. Novas ferramentas

Foram adicionadas nove ferramentas v7:

- `diagnostico_wakeword`
- `listar_automacoes`
- `status_automacoes`
- `criar_automacao_evento`
- `ativar_automacao`
- `pausar_automacao`
- `lembrar_preferencia`
- `lembrar_projeto`
- `recuperar_memoria_inteligente`

Também foi adicionada `resumo_observabilidade`.

Por haver novas ferramentas, esta etapa passa corretamente para a versão v7 segundo a política de versionamento do projeto.

## 9. Observabilidade

A observabilidade recebeu um resumo estatístico de métricas.

O runtime pode consolidar:

- quantidade de amostras;
- média;
- mediana;
- máximo;
- por operação.

Isso é especialmente importante para o Voice Link, porque permite medir a diferença entre:

STT;
TTS;
processamento do agente;
resposta total;

em vez de depender apenas da sensação de lentidão percebida pelo usuário.

## 10. APIs v7

Foram adicionados:

```text
GET /api/v7/status
GET /api/v7/wakeword
GET /api/v7/automacoes
```

A política de autenticação existente do servidor é reutilizada.

## 11. Instalador mais seguro

A v7 substitui o modelo ambíguo do overlay por um comando explícito:

```bash
python scripts/aplicar_upgrade_v7.py --root "C:/caminho/A.L.F.R.E.D"
```

Antes de alterar cada arquivo existente, o script cria uma cópia em `.backups_alfred/`.

Isso também permite manter o ZIP de atualização fora da pasta do projeto.

## 12. Dependências

Nenhuma dependência obrigatória nova foi adicionada.

O wake-word acústico é opcional:

```text
openwakeword==0.6.0
```

Isso mantém o núcleo do projeto compatível com a instalação atual mesmo quando o usuário não deseja instalar reconhecimento acústico adicional.

## 13. Validação

Validações realizadas:

```text
4/4 testes do runtime v7: PASS
compileall: OK
py_compile do integrador: OK
integração simulada do alfred.py: OK
integração simulada do server_alfred.py: OK
backup automático: OK
```

A validação estrutural não substitui o teste no hardware real. Microfone, alto-falante, driver de áudio, latência local do Whisper, Piper e Ollama precisam ser validados no computador que executará o A.L.F.R.E.D.

## 14. Limitações conscientes

### Wake-word

Sem um modelo acústico customizado para “Alfred”, o detector acústico não pode reconhecer essa palavra de forma confiável. O sistema não mascara essa limitação: usa o fallback semântico.

### Barge-in

Ainda não existe AEC dedicado. O sistema reduz falsos positivos com VAD + RMS, mas um microfone aberto próximo a alto-falantes pode precisar de ajuste.

### Planejamento

O planner continua sendo heurístico. A próxima geração deve transformar o planner em uma arquitetura com plano estruturado, dependências entre etapas, execução parcial e recovery.

## 15. Próximo estágio recomendado

Depois de validar esta v7 no computador real, o próximo salto natural é:

1. treinar/instalar um wake-word “Alfred” dedicado;
2. adicionar AEC + noise suppression;
3. streaming real de STT;
4. TTS streaming com Piper `synthesize()`;
5. planner multi-etapas persistente;
6. Task Manager com retry e recovery;
7. Event Bus com scheduler temporal;
8. visão computacional integrada ao Agent Runtime;
9. controle Home Assistant por intenção contextual;
10. auditoria e rollback de ações domésticas.

## Resultado arquitetural

A evolução pode ser resumida como:

```text
v5 = runtime local com ferramentas + voz
v6 = runtime de agente + memória + eventos + governança
v7 = agente conversacional contínuo + automações + barge-in + wake-word acústico opcional
v8+ = agente multimodal persistente + planejamento de longo prazo + casa inteligente contextual
```

O objetivo permanece o mesmo: transformar o NETRUNNER OS de uma aplicação que responde em um agente local que entende contexto, conversa, reage a eventos, utiliza ferramentas e age com autonomia controlada.
