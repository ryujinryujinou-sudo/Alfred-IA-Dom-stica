"""Aplica o overlay NETRUNNER OS v8 a uma instalação local."""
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
    destino = pasta / f"{path.name}.v8_{datetime.now():%Y%m%d_%H%M%S}.bak"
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
    if "MAPA_FERRAMENTAS_V8" in text:
        return
    backup(path)
    payload = """

# NETRUNNER OS v8 :: latency tools
try:
    from v8_tools import MAPA_FERRAMENTAS_V8
    MAPA_FERRAMENTAS.update(MAPA_FERRAMENTAS_V8)
    LISTA_FERRAMENTAS[:] = list(MAPA_FERRAMENTAS.keys())
except Exception:
    pass
"""
    path.write_text(text.rstrip() + payload, encoding="utf-8")


def patch_alfred_voice(root: Path) -> None:
    path = root / "alfred.py"
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8")
    inicio = text.find("    def _loop_voice_call(self, janela):")
    fim = text.find("    def _encerrar_voice_call(self):", inicio)
    if inicio < 0 or fim < 0:
        print("AVISO: _loop_voice_call não encontrado; Voice Link v8 precisa ser integrado manualmente.")
        return
    bloco = text[inicio:fim]
    if "NETRUNNER OS v8 :: Conversational Voice" in bloco:
        return
    backup(path)
    novo = r'''    # NETRUNNER OS v8 :: Conversational Voice
    def _loop_voice_call(self, janela):
        from agent_runtime import get_agent_runtime
        from voice_session import VoiceSession
        from wakeword_alfred import WakeWordController

        runtime = get_agent_runtime()
        engine = None
        session = None
        wake = WakeWordController()
        exigir_wake = os.environ.get("ALFRED_VOICE_WAKE_REQUIRED", "0") == "1"
        try:
            from voz_alfred import AlfredVoice
            engine = AlfredVoice()
            session = VoiceSession(engine, self._voice_call_stop, sample_rate=16000)
            self._voice_engine = engine
            runtime.state("VOICE_BOOT", canal="desktop_voice_call", version="8.0")
            self._set_voice_status("DIAGNOSTICANDO VOZ...", CP_YELLOW)
            diag = engine.diagnosticar(carregar_modelos=False)
            if not all(diag.get(k) for k in ("microfone", "vad", "stt", "tts")):
                detalhes = diag.get("stt_erro") or diag.get("tts_erro") or diag.get("microfone_erro") or "componentes pendentes"
                raise RuntimeError(f"Pipeline de voz incompleto: {detalhes}")
            self._set_voice_status("CARREGANDO STT + TTS...", CP_YELLOW)
            engine.precarregar()
            runtime.state("VOICE_READY", modelo=engine.model_name, wakeword=wake.status())
            self._set_voice_status("CANAL ABERTO // FALE", CP_GREEN)
            self._append_voice_transcript("ALFRED", "Canal de voz estabelecido. Estou ouvindo.")

            while self._voice_call_stop is not None and not self._voice_call_stop.is_set():
                runtime.state("LISTENING")
                self._set_voice_status("OUVINDO...", CP_GREEN)
                audio_in = session.wait_for_wake_or_speech(
                    wake_controller=wake,
                    require_wake=exigir_wake,
                    max_segundos=float(os.environ.get("ALFRED_VOICE_MAX_TURNO", "15")),
                    inicio_silencio_ms=int(os.environ.get("ALFRED_VOICE_SILENCIO_MS", "700")),
                )
                if self._voice_call_stop.is_set():
                    break
                if not audio_in or len(audio_in) <= 44:
                    continue

                runtime.state("TRANSCRIBING")
                self._set_voice_status("TRANSCRIBINDO...", CP_CYAN)
                stt = engine.transcrever_audio(audio_in, suffix=".wav")
                texto = str(stt.get("texto") or "").strip()
                raw = str(stt.get("texto_bruto") or texto).strip()
                if not texto:
                    self._set_voice_status("NÃO ENTENDI // TENTE NOVAMENTE", CP_YELLOW)
                    continue

                match = wake.aceitar(texto, exigir_wake=exigir_wake)
                if exigir_wake and not match.detected:
                    self._append_voice_transcript("VOCÊ", raw)
                    self._set_voice_status('AGUARDANDO "ALFRED"...', CP_YELLOW)
                    runtime.events.publish("WakeWordRejected", origem="voice", texto=raw, score=match.score, source=match.source)
                    continue

                comando = match.command.strip() if exigir_wake and match.command.strip() else texto
                self._append_voice_transcript("VOCÊ", texto if comando == texto else f"{texto}  →  {comando}")
                runtime.receive(comando, origem="voice")
                if self._voice_call_stop.is_set():
                    break

                runtime.state("PROCESSING", comando=comando)
                self._set_voice_status("ALFRED PROCESSANDO...", CP_YELLOW)
                t0 = time.perf_counter()
                resposta = responder_alfred(
                    comando,
                    timeout_segundos=float(os.environ.get("ALFRED_VOICE_TIMEOUT", "30")),
                )
                runtime.events.publish("ResponseGenerated", origem="voice", duracao_s=round(time.perf_counter() - t0, 3))
                resposta = str(resposta or "").strip() or "Não encontrei uma resposta para esse comando."
                runtime.complete(resposta, origem="voice")
                self._append_voice_transcript("ALFRED", resposta)
                if self._voice_call_stop.is_set():
                    break

                runtime.state("SPEAKING")
                self._set_voice_status("ALFRED FALANDO... // DIGA ALGO PARA INTERROMPER", CP_MAGENTA)
                interrompido = session.speak_blocks(
                    resposta,
                    on_interrupt=lambda: runtime.events.publish("VoiceBargeIn", origem="voice"),
                )
                if interrompido and not self._voice_call_stop.is_set():
                    runtime.state("BARGE_IN")
                    self._set_voice_status("INTERROMPIDO // OUVINDO...", CP_CYAN)
                else:
                    runtime.state("LISTENING")
                    self._set_voice_status("OUVINDO...", CP_GREEN)
        except Exception as exc:
            try:
                runtime.events.publish("VoiceLinkError", origem="voice", erro=str(exc))
            except Exception:
                pass
            self._append_voice_transcript("ALFRED", f"Falha no canal de voz: {exc}")
            self._set_voice_status("VOICE LINK COM FALHA", CP_MAGENTA)
        finally:
            try:
                if engine is not None:
                    engine.parar_reproducao()
            except Exception:
                pass
'''
    path.write_text(text[:inicio] + novo + text[fim:], encoding="utf-8")


def patch_alfred_latency(root: Path) -> None:
    import re
    path = root / "alfred.py"
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8")
    mudou = False

    if "responder_rapido(texto" not in text:
        pattern = re.compile(
            r'(?m)^(?P<indent>\s*)hist_snapshot = _sanitizar_historico\(_INSTANCIA_APP\.historico\)\s*\n'
            r'(?P<indent2>\s*)_INSTANCIA_APP\.historico = hist_snapshot \+ \[\{\"role\": \"user\", \"content\": texto\}\]\s*\n'
        )

        def repl(match: re.Match[str]) -> str:
            ind = match.group("indent")
            ind2 = match.group("indent2")
            return (
                f"{ind}hist_snapshot = _sanitizar_historico(_INSTANCIA_APP.historico)\n\n"
                f"{ind}# NETRUNNER OS v8 :: fast path para conversa curta.\n"
                f"{ind}try:\n"
                f"{ind}    from latencia_alfred import responder_rapido\n"
                f"{ind}    rapido = responder_rapido(texto, historico=hist_snapshot)\n"
                f"{ind}except Exception:\n"
                f"{ind}    rapido = None\n"
                f"{ind}if rapido and rapido[0]:\n"
                f"{ind}    resposta_rapida, duracao_rapida = rapido\n"
                f"{ind}    _INSTANCIA_APP.historico = hist_snapshot + [{{\"role\": \"user\", \"content\": texto}}, {{\"role\": \"assistant\", \"content\": resposta_rapida}}]\n"
                f"{ind}    try:\n"
                f"{ind}        registrar_log(f\"Fast path concluído em {{duracao_rapida:.3f}}s\", \"INFO\")\n"
                f"{ind}        _INSTANCIA_APP.after(0, _INSTANCIA_APP._append_chat, f\"ALFRED > {{resposta_rapida}}\\n\\n\")\n"
                f"{ind}    except Exception:\n"
                f"{ind}        pass\n"
                f"{ind}    return resposta_rapida\n\n"
                f"{ind2}_INSTANCIA_APP.historico = hist_snapshot + [{{\"role\": \"user\", \"content\": texto}}]\n"
            )

        novo_texto, count = pattern.subn(repl, text, count=1)
        if count:
            text = novo_texto
            mudou = True

    # Pre-warm dentro do método _boot_servicos_background do desktop.
    if "ALFRED_PREWARM_OLLAMA" not in text:
        pattern2 = re.compile(r'(?m)^(?P<indent>\s*)def _bg\(\):\s*\n')
        def repl2(match: re.Match[str]) -> str:
            ind = match.group("indent")
            return (
                f"{ind}def _bg():\n"
                f"{ind}    if os.environ.get(\"ALFRED_PREWARM_OLLAMA\", \"1\") == \"1\":\n"
                f"{ind}        try:\n"
                f"{ind}            from latencia_alfred import preaquecer_modelo\n"
                f"{ind}            preaquecer_modelo()\n"
                f"{ind}        except Exception:\n"
                f"{ind}            pass\n"
            )
        novo_texto, count = pattern2.subn(repl2, text, count=1)
        if count:
            text = novo_texto
            mudou = True

    if mudou:
        backup(path)
        path.write_text(text, encoding="utf-8")


def patch_server(root: Path) -> None:
    path = root / "servidor" / "server_alfred.py"
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8")
    if "NETRUNNER OS v8 :: API" not in text:
        backup(path)
        payload = '''\n\n# NETRUNNER OS v8 :: API\n@app.get("/api/v8/status")\ndef api_v8_status(\n    x_token: str | None = Header(default=None),\n    x_alfred_token: str | None = Header(default=None),\n):\n    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token)\n    from agent_runtime import get_agent_runtime\n    return {"ok": True, "version": "8.0", **get_agent_runtime().status()}\n\n\n@app.get("/api/v8/wakeword")\ndef api_v8_wakeword(\n    x_token: str | None = Header(default=None),\n    x_alfred_token: str | None = Header(default=None),\n):\n    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token)\n    from wakeword_alfred import WakeWordController\n    return {"ok": True, **WakeWordController().status()}\n\n\n@app.get("/api/v8/automacoes")\ndef api_v8_automacoes(\n    x_token: str | None = Header(default=None),\n    x_alfred_token: str | None = Header(default=None),\n):\n    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token)\n    from automacao_eventos import get_automation_engine\n    return {"ok": True, **get_automation_engine().status(), "rules": get_automation_engine().list_rules()}\n\n\n@app.get("/api/v8/latencia")\ndef api_v8_latencia(\n    x_token: str | None = Header(default=None),\n    x_alfred_token: str | None = Header(default=None),\n):\n    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token)\n    from latencia_alfred import diagnostico_latencia\n    return {"ok": True, **diagnostico_latencia()}\n'''
        path.write_text(text.rstrip() + payload, encoding="utf-8")


def patch_readme(root: Path) -> None:
    path = root / "README.md"
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8")
    if "NETRUNNER OS v8" in text:
        return
    backup(path)
    payload = '''\n\n<!-- NETRUNNER OS v8 -->\n## NETRUNNER OS v8 — Voice Core 2.0\n\nA v8 introduz detecção de turnos de fala com limite de 15 s, encerramento após silêncio sustentado, filtro RMS adaptativo, fast path para conversas simples, pré-aquecimento opcional do Ollama e diagnóstico de latência.\n'''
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
        "servicos/observabilidade_alfred.py",
        "nucleo/event_bus.py",
        "nucleo/tool_registry.py",
        "nucleo/agent_runtime.py",
        "nucleo/automacao_eventos.py",
        "nucleo/memoria_agente.py",
        "nucleo/memoria_2.py",
        "nucleo/v6_tools.py",
        "nucleo/v7_tools.py",
        "nucleo/v8_tools.py",
        "nucleo/latencia_alfred.py",
    ):
        copy_module(root, rel)

    patch_tools(root)
    patch_alfred_voice(root)
    patch_alfred_latency(root)
    patch_server(root)
    patch_readme(root)
    print(f"NETRUNNER OS v8 aplicado em {root}")
    print("Backups: .backups_alfred/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
