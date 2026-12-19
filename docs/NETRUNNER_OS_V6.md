# NETRUNNER OS v6 // Agent Runtime Foundation

Esta atualização evolui a base v5 sem substituir o pipeline existente. O foco é transformar o runtime em uma arquitetura de agente local, observável e governada.

## Entregas

- Voice Link reforçado: Piper usa `wave.Wave_write`; STT possui diagnóstico detalhado, `base` por padrão, prompt/hotwords, normalização pt-BR e síntese por blocos.
- Event Bus: eventos locais em memória + JSONL para auditoria.
- Tool Registry: catálogo formal com risco `safe`, `caution` e `critical`.
- Governança: ações críticas continuam exigindo aprovação explícita.
- Memória contextual 2.0: memórias tipadas por escopo, tags, importância e busca contextual local.
- Observabilidade: métricas de STT/TTS/runtime e snapshot do sistema.
- Wake Word: camada sem dependência obrigatória, com gate semântico sobre o STT e modo opcional `ALFRED_VOICE_WAKE_REQUIRED=1`. Um detector acústico dedicado ainda pode ser plugado pela mesma interface.
- Agent Runtime: estados, eventos, memória, plano de intenção e capacidades unificadas.
- Domótica: adaptador Home Assistant opcional, offline por padrão e com mutações bloqueadas sem confirmação.

## Aplicação

1. Extraia o ZIP sobre uma cópia do projeto.
2. Substitua `servicos/voz_alfred.py` pelo arquivo enviado.
3. Copie os novos módulos de `nucleo/` e `servicos/`.
4. Execute `python scripts/aplicar_upgrade_v6.py` na raiz do projeto para integrar `alfred.py`, `nucleo/ferramentas_alfred.py`, `servidor/server_alfred.py` e `README.md`, com backup automático.
5. Execute `python scripts/verificar_upgrade_v6.py`.
6. Para um teste manual de áudio, abra o Voice Call e valide microfone, STT, TTS e interrupção da chamada.

## Configurações novas

- `ALFRED_STT_MODEL=base`
- `ALFRED_STT_BEAM_SIZE=5`
- `ALFRED_STT_INITIAL_PROMPT="Olá, Alfred."`
- `ALFRED_STT_HOTWORDS="Alfred, A.L.F.R.E.D."`
- `ALFRED_VOICE_WAKE_REQUIRED=0`
- `ALFRED_HA_URL=`
- `ALFRED_HA_TOKEN=`
- `ALFRED_HA_ALLOW_ACTIONS=0`

## Regra de segurança

Nenhuma ação crítica passa a ser automática. A arquitetura nova torna a permissão explícita e auditável; o usuário continua no controle das operações destrutivas ou administrativas.
