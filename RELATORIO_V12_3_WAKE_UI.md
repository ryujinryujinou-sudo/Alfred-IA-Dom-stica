# Relatório v12.3 — Wake Word → Voice Call UI

## Diagnóstico

O detector acústico já estava funcionando:

- modelo Alfred carregado;
- LiteRT validado;
- microfone aberto;
- estado `LISTENING`;
- detecção gerando a notificação `Estou ouvindo…`.

A falha restante era de integração entre processos. O `app/alfred_daemon.py` recebia a wake-word e chamava `listen_once()`, que executava o Voice Core diretamente no daemon. Esse caminho não possui uma instância do `AlfredApp` e, portanto, não tinha como chamar `_abrir_voice_call()` da interface desktop.

A arquitetura da UI pública confirma que `_abrir_voice_call()` cria o `CTkToplevel` do Voice Call e inicia o loop de voz. O `AlfredApp` é a própria janela desktop. citeturn659745view0turn659745view1

## Solução

A v12.3 cria uma ponte explícita:

```text
wake-word
  ↓
daemon residente
  ↓
_on_wake_word()
  ↓
app/alfred_launcher.py
  ↓
ALFRED_AUTO_VOICE_CALL=1
  ↓
AlfredApp._preparar_voice_call()
  ↓
Voice Call UI
```

O detector permanece leve e não mantém Whisper/Piper ativos no idle. O Voice Call é carregado somente quando o usuário chama o ALFRED.

Também existe um atraso configurável (`ALFRED_VOICE_START_DELAY_MS`, padrão 450 ms) para dar tempo ao stream do wake-word de ser liberado antes que o Voice Call abra o seu próprio stream.

## Compatibilidade

Não substituí `alfred.py` inteiro, `alfred_daemon.py` inteiro ou o Voice Core inteiro. O pacote usa um patcher que modifica apenas os pontos necessários na instalação local e cria backup antes da alteração.

## Testes

- patcher compilado com Python 3.12;
- daemon patchado sem erro de sintaxe;
- UI patchada sem erro de sintaxe;
- alfredctl patchado sem erro de sintaxe;
- ação `voice_ui` adicionada ao socket;
- teste manual da estrutura da ponte executado em cópias isoladas dos módulos.
