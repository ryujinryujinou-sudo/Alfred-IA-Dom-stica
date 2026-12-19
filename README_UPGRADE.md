# A.L.F.R.E.D. // NETRUNNER OS v7

## Conversational Agent Runtime

A v7 é o próximo salto do NETRUNNER OS depois da fundação de agente v6.

### Entram nesta atualização

1. VoiceSession contínua.
2. Barge-in durante TTS.
3. Wake-word acústico opcional via openWakeWord.
4. Fallback semântico preservado.
5. Motor de automações orientadas por eventos.
6. Governança que impede automações automáticas de executar ferramentas acima de SAFE.
7. Memória operacional v7 com recência + importância + relevância.
8. Novas ferramentas e endpoints de diagnóstico.
9. Instalador por `--root`, evitando ambiguidades do overlay v6.
10. Testes específicos do novo runtime.

## Aplicação

1. Extraia o ZIP.
2. Mantenha a pasta `NETRUNNER_OS_v7_upgrade` fora ou dentro do projeto.
3. Execute:

```bash
python scripts/aplicar_upgrade_v7.py --root "C:/caminho/A.L.F.R.E.D"
```

4. Valide a instalação com:

```bash
python scripts/verificar_upgrade_v7.py
```

## Wake-word acústico

A dependência é opcional. Para habilitar:

```bash
pip install -r requirements-v7-optional.txt
```

Depois forneça um modelo acústico compatível em `ALFRED_WAKEWORD_MODEL`.

Os modelos oficiais pré-treinados do openWakeWord não incluem "Alfred"; portanto, o projeto não finge fornecer uma wake-word customizada pronta. Sem modelo customizado, use o fallback semântico.
