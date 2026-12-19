# NETRUNNER OS v5 — manutenção arquitetural

Esta rodada permanece na **v5**. Não houve adição de uma nova ferramenta funcional voltada ao usuário; o trabalho reforça a infraestrutura interna que sustenta as ferramentas existentes.

## 1. Tool Registry

`nucleo/tool_registry.py` passa a ser a fonte de verdade para catálogo, descrição, risco e JSON Schema das ferramentas. O catálogo é convertido para o formato de function tools do Ollama, permitindo tool-calling multi-turn com schemas explícitos.

## 2. Agent loop

O orquestrador pode executar até quatro rodadas de tool-calling antes de sintetizar a resposta. Cada retorno de ferramenta é devolvido ao modelo com `role=tool` e `tool_name`.

## 3. Sandbox

`nucleo/sandbox_alfred.py` introduz uma camada hardened para execução de código. Em Unix com limites disponíveis, CPU/memória/tamanho de arquivo/processos são restringidos. Em Linux, bubblewrap pode ser habilitado com `ALFRED_SANDBOX_BWRAP=1` para namespace de rede isolado e workspace separado.

Importante: sem bubblewrap ou outro mecanismo de isolamento do SO, a camada não é um sandbox inviolável.

## 4. Observabilidade

`nucleo/observabilidade_alfred.py` registra eventos do runtime em JSONL com redaction básica de segredos, rotação simples e métricas de contagem. O endpoint `/api/observabilidade` expõe um snapshot autenticado para o operador.

## 5. Missões

O scheduler passa a priorizar deadline absoluto e, em seguida, prioridade declarada, preservando progresso entre etapas. O prompt de missão recebe instruções explícitas para respeitar o deadline e registrar o que ainda falta.

## 6. Compatibilidade

A versão exposta continua `5.0.0`. Esta rodada é tratada como manutenção/fortalecimento da mesma versão.

## Validação

- 15 testes automatizados aprovados
- módulos Python compilados
- tool registry validado
- sandbox local validado
- PWA/servidor permanecem com endpoints existentes
