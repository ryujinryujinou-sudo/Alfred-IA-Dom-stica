# A.L.F.R.E.D. — Arquitetura v12.8

## Objetivo

A versão 12.8 mantém a transição do ALFRED de um conjunto de módulos acoplados para um runtime de agente local com eventos, governança e evolução incremental.

## Camadas

```text
GUI / PWA / API
       |
       v
+-----------------------+
| AlfredRuntime         |
| ciclo de vida         |
| EventBus              |
+-----------+-----------+
            |
      +-----+-----+
      |           |
      v           v
 TaskManager   Tool Governance
      |           |
      +-----+-----+
            |
            v
      Serviços / Memória / LLM
```

## Novos componentes

### `nucleo/runtime_alfred.py`
Ponto de composição para estado do processo, ciclo de vida e publicação de eventos.

### `nucleo/event_bus.py`
Barramento thread-safe para desacoplar tarefas, telemetria, memória, notificações e futuras automações domésticas.

Eventos iniciais:

- `SystemStarted`
- `SystemStopped`
- `UserMessageReceived`
- `TaskCreated`
- `TaskCompleted`
- `TaskFailed`
- `ToolCalled`
- `ToolBlocked`
- `ToolFailed`

### `nucleo/seguranca_alfred.py`
Classifica ferramentas por risco e decide se uma ação pode ser executada no contexto atual.

Ferramentas críticas não são autorizadas por autonomia automática. A execução explícita de uma tarefa iniciada pelo usuário pode passar `aprovado=True`.

## Próxima etapa

A próxima evolução deve migrar memória e telemetria para contratos de serviço, sem alterar os dados existentes, e depois introduzir um `ToolRegistry` formal com schemas de argumentos e resultados.
