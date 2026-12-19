# A.L.F.R.E.D. — IA Doméstica Autônoma

Runtime local de assistente/agent com memória, ferramentas, multitarefa, pesquisa e autoevolução.

## Requisitos

- Python 3.10+
- Ollama
- modelo `qwen2.5-coder:7b`
- dependências em `requirements.txt`

Instalação:

```bash
python -m venv .venv
# Linux/macOS
source .venv/bin/activate
# Windows
# .venv\\Scripts\\activate
python -m pip install -r requirements.txt
ollama pull qwen2.5-coder:7b
```

## Segurança de rede

O servidor agora escuta em `127.0.0.1` por padrão. Para expor o ALFRED na LAN, defina explicitamente `ALFRED_HOST` e um `ALFRED_API_TOKEN` forte.

Não coloque tokens reais no repositório. Use `.env`/variáveis de ambiente.

## Autonomia

`ALFRED_AUTONOMIA` controla a política das ferramentas:

- `0`: somente leitura/ações seguras
- `1`: baixo risco
- `2`: escrita controlada (padrão)
- `3`: ações de sistema; ainda assim ferramentas críticas exigem aprovação explícita

A camada `nucleo/seguranca_alfred.py` centraliza essa política.

## Arquitetura nova

- `nucleo/runtime_alfred.py`: ciclo de vida do runtime
- `nucleo/event_bus.py`: eventos internos
- `nucleo/seguranca_alfred.py`: classificação e autorização de ferramentas

Esses módulos foram adicionados sem remover os componentes existentes, permitindo migração incremental.

## Testes

```bash
pytest -q
```

## NETRUNNER OS v5 — atualização desta entrega

Esta versão adiciona:

- sistema de missões com deadlines reais e interpretação de prazos em prompts;
- execução incremental de missões de estudo/pesquisa;
- melhoria da busca e extração web com SSRF hardening e Trafilatura;
- ferramentas dedicadas de leitura de página, extração HTML e notícias;
- governança de ações administrativas com UAC/pkexec/sudo;
- pipeline local de voz com WebRTC VAD, faster-whisper e Piper;
- endpoint `/api/voice/chat` para conversa de voz via PWA;
- Voice Call desktop dedicado com STT/TTS local, VAD, transcrição e execução de comandos por voz;
- controles de cancelamento/conclusão de missões;
- documentação em `docs/NETRUNNER_OS_V5.md` e `docs/INSTALACAO_VOZ.md`.

### Instalação da voz

```bash
python scripts/instalar_voz.py
```

Veja `docs/INSTALACAO_VOZ.md` para configuração de latência e modelos.


## Correção do Voice Call
O pipeline de STT usa `faster-whisper==1.2.1` com `av==18.1.1`, evitando a incompatibilidade `metadata_errors` do PyAV 19.
