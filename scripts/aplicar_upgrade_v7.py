"""Aplica o overlay NETRUNNER OS v7 a uma instalação local.

Uso:
  python scripts/aplicar_upgrade_v7.py --root "C:/caminho/A.L.F.R.E.D"

O script copia módulos, cria backups e injeta a camada Voice Runtime v7 e
as novas ferramentas no servidor/GUI existentes.
"""
from __future__ import annotations

import argparse
import shutil
from datetime import datetime
from pathlib import Path

OVERLAY = Path(__file__).resolve().parent.parent


def parse_args():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, help="Pasta raiz do projeto A.L.F.R.E.D.")
    return ap.parse_args()


def backup(path: Path) -> None:
    if not path.exists():
        return
    pasta = path.parent / ".backups_alfred"
    pasta.mkdir(exist_ok=True)
    destino = pasta / f"{path.name}.v7_{datetime.now():%Y%m%d_%H%M%S}.bak"
    shutil.copy2(path, destino)


def copy_module(root: Path, rel: str) -> None:
    src = OVERLAY / rel
    dst = root / rel
    if dst.exists():
        backup(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def patch_tools(root: Path) -> None:
    path = root / "nucleo" / "ferramentas_alfred.py"
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8")
    if "MAPA_FERRAMENTAS_V7" in text:
        return
    backup(path)
    payload = '''\n# NETRUNNER OS v7 :: Conversational Agent Runtime\ntry:\n    from v7_tools import MAPA_FERRAMENTAS_V7\n    MAPA_FERRAMENTAS.update(MAPA_FERRAMENTAS_V7)\n    LISTA_FERRAMENTAS[:] = list(MAPA_FERRAMENTAS.keys())\nexcept Exception:\n    pass\n'''
    path.write_text(text.rstrip() + payload, encoding="utf-8")



def patch_alfred_voice(root: Path) -> None:
    path = root / 'alfred.py'
    if not path.exists():
        return
    text = path.read_text(encoding='utf-8')
    inicio = text.find('    def _loop_voice_call(self, janela):')
    fim = text.find('    def _encerrar_voice_call(self):', inicio)
    if inicio < 0 or fim < 0:
        print('AVISO: _loop_voice_call não encontrado; Voice Link v7 precisa ser integrado manualmente.')
        return
    bloco = text[inicio:fim]
    if 'NETRUNNER OS v7 :: Conversational Voice' in bloco:
        return
    backup(path)
    novo = """    # NETRUNNER OS v7 :: Conversational Voice
    def _loop_voice_call(self, janela):
        from agent_runtime import get_agent_runtime
        from voice_session import VoiceSession
        from wakeword_alfred import WakeWordController

        runtime = get_agent_runtime()
        engine = None
        session = None
        wake = WakeWordController()
        exigir_wake = os.environ.get('ALFRED_VOICE_WAKE_REQUIRED', '0') == '1'
        try:
            from voz_alfred import AlfredVoice
            engine = AlfredVoice()
            session = VoiceSession(engine, self._voice_call_stop, sample_rate=16000)
            self._voice_engine = engine
            runtime.state('VOICE_BOOT', canal='desktop_voice_call', version='7.0')
            self._set_voice_status('DIAGNOSTICANDO VOZ...', CP_YELLOW)
            diag = engine.diagnosticar(carregar_modelos=False)
            if not all(diag.get(k) for k in ('microfone', 'vad', 'stt', 'tts')):
                detalhes = diag.get('stt_erro') or diag.get('tts_erro') or diag.get('microfone_erro') or 'componentes pendentes'
                raise RuntimeError(f'Pipeline de voz incompleto: {detalhes}')
            self._set_voice_status('CARREGANDO STT + TTS...', CP_YELLOW)
            engine.precarregar()
            runtime.state('VOICE_READY', modelo=engine.model_name, wakeword=wake.status())
            self._set_voice_status('CANAL ABERTO // FALE', CP_GREEN)
            self._append_voice_transcript('ALFRED', 'Canal de voz estabelecido. Estou ouvindo.')

            while self._voice_call_stop is not None and not self._voice_call_stop.is_set():
                runtime.state('LISTENING')
                self._set_voice_status('OUVINDO...', CP_GREEN)
                audio_in = session.wait_for_wake_or_speech(
                    wake_controller=wake,
                    require_wake=exigir_wake,
                    max_segundos=float(os.environ.get('ALFRED_VOICE_MAX_TURNO', '14')),
                    inicio_silencio_ms=int(os.environ.get('ALFRED_VOICE_SILENCIO_MS', '850')),
                )
                if self._voice_call_stop.is_set():
                    break
                if not audio_in or len(audio_in) <= 44:
                    continue

                runtime.state('TRANSCRIBING')
                self._set_voice_status('TRANSCRIBINDO...', CP_CYAN)
                stt = engine.transcrever_audio(audio_in, suffix='.wav')
                texto = str(stt.get('texto') or '').strip()
                raw = str(stt.get('texto_bruto') or texto).strip()
                if not texto:
                    self._set_voice_status('NÃO ENTENDI // TENTE NOVAMENTE', CP_YELLOW)
                    continue

                match = wake.aceitar(texto, exigir_wake=exigir_wake)
                if exigir_wake and not match.detected:
                    self._append_voice_transcript('VOCÊ', raw)
                    self._set_voice_status('AGUARDANDO \"ALFRED\"...', CP_YELLOW)
                    runtime.events.publish('WakeWordRejected', origem='voice', texto=raw, score=match.score, source=match.source)
                    continue

                comando = match.command.strip() if exigir_wake and match.command.strip() else texto
                self._append_voice_transcript('VOCÊ', texto if comando == texto else f'{texto}  →  {comando}')
                runtime.receive(comando, origem='voice')
                if self._voice_call_stop.is_set():
                    break

                runtime.state('PROCESSING', comando=comando)
                self._set_voice_status('ALFRED PROCESSANDO...', CP_YELLOW)
                t0 = time.perf_counter()
                resposta = responder_alfred(comando, timeout_segundos=90.0)
                runtime.events.publish('ResponseGenerated', origem='voice', duracao_s=round(time.perf_counter() - t0, 3))
                resposta = str(resposta or '').strip() or 'Não encontrei uma resposta para esse comando.'
                runtime.complete(resposta, origem='voice')
                self._append_voice_transcript('ALFRED', resposta)
                if self._voice_call_stop.is_set():
                    break

                runtime.state('SPEAKING')
                self._set_voice_status('ALFRED FALANDO... // DIGA ALGO PARA INTERROMPER', CP_MAGENTA)
                interrompido = session.speak_blocks(
                    resposta,
                    on_interrupt=lambda: runtime.events.publish('VoiceBargeIn', origem='voice'),
                )
                if interrompido and not self._voice_call_stop.is_set():
                    runtime.state('BARGE_IN')
                    self._set_voice_status('INTERROMPIDO // OUVINDO...', CP_CYAN)
                else:
                    runtime.state('LISTENING')
                    self._set_voice_status('OUVINDO...', CP_GREEN)
        except Exception as exc:
            try:
                runtime.events.publish('VoiceLinkError', origem='voice', erro=str(exc))
            except Exception:
                pass
            self._append_voice_transcript('ALFRED', f'Falha no canal de voz: {exc}')
            self._set_voice_status('VOICE LINK COM FALHA', CP_MAGENTA)
        finally:
            try:
                if engine is not None:
                    engine.parar_reproducao()
            except Exception:
                pass
"""
    path.write_text(text[:inicio] + novo + text[fim:], encoding='utf-8')

def patch_server(root: Path) -> None:
    path = root / "servidor" / "server_alfred.py"
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8")
    if "NETRUNNER OS v7 :: API" in text:
        return
    backup(path)
    payload = '''\n\n# NETRUNNER OS v7 :: API\n@app.get("/api/v7/status")\ndef api_v7_status(\n    x_token: str | None = Header(default=None),\n    x_alfred_token: str | None = Header(default=None),\n):\n    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token)\n    from agent_runtime import get_agent_runtime\n    return {"ok": True, "version": "7.0", **get_agent_runtime().status()}\n\n\n@app.get("/api/v7/wakeword")\ndef api_v7_wakeword(\n    x_token: str | None = Header(default=None),\n    x_alfred_token: str | None = Header(default=None),\n):\n    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token)\n    from wakeword_alfred import WakeWordController\n    return {"ok": True, **WakeWordController().status()}\n\n\n@app.get("/api/v7/automacoes")\ndef api_v7_automacoes(\n    x_token: str | None = Header(default=None),\n    x_alfred_token: str | None = Header(default=None),\n):\n    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token)\n    from automacao_eventos import get_automation_engine\n    return {"ok": True, **get_automation_engine().status(), "rules": get_automation_engine().list_rules()}\n'''
    path.write_text(text.rstrip() + payload, encoding="utf-8")


def patch_readme(root: Path) -> None:
    path = root / "README.md"
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8")
    if "NETRUNNER OS v7" in text:
        return
    backup(path)
    payload = '''\n\n<!-- NETRUNNER OS v7 -->\n## NETRUNNER OS v7 — Conversational Agent Runtime\n\nA v7 transforma o Voice Link em uma sessão conversacional com barge-in, wake-word acústico opcional via openWakeWord, automações orientadas por eventos, memória operacional melhorada e novas APIs de diagnóstico. A integração acústica exige um modelo compatível configurado em `ALFRED_WAKEWORD_MODEL`; sem isso, o fallback semântico continua ativo.\n'''
    path.write_text(text.rstrip() + payload, encoding="utf-8")


def main() -> int:
    args = parse_args()
    root = Path(args.root).expanduser().resolve()
    if not (root / "alfred.py").exists():
        raise SystemExit(f"Raiz inválida: {root} (alfred.py não encontrado)")
    for rel in (
        "servicos/voz_alfred.py",
        "servicos/wakeword_alfred.py",
        "servicos/voice_session.py",
        "nucleo/event_bus.py",
        "nucleo/tool_registry.py",
        "nucleo/agent_runtime.py",
        "nucleo/automacao_eventos.py",
        "nucleo/memoria_agente.py",
        "nucleo/v6_tools.py",
        "nucleo/v7_tools.py",
        "servicos/observabilidade_alfred.py",
    ):
        copy_module(root, rel)
    patch_tools(root)
    patch_alfred_voice(root)
    patch_server(root)
    patch_readme(root)
    print(f"NETRUNNER OS v7 aplicado em {root}")
    print("Backups: .backups_alfred/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
