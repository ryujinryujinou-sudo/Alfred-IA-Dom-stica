"""Aplica o overlay v6 sobre a instalação local do NETRUNNER OS.

Uso:
    python scripts/aplicar_upgrade_v6.py

O script cria backups dos dois arquivos de integração antes de alterá-los.
"""
from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKUP = ROOT / ".backups_alfred"


def backup(path: Path) -> Path:
    BACKUP.mkdir(exist_ok=True)
    destino = BACKUP / f"{path.name}.v6_{datetime.now():%Y%m%d_%H%M%S}.bak"
    shutil.copy2(path, destino)
    return destino


def append_once(path: Path, marker: str, payload: str) -> None:
    texto = path.read_text(encoding="utf-8")
    if marker in texto:
        return
    path.write_text(texto.rstrip() + "\n\n" + payload.strip() + "\n", encoding="utf-8")


def patch_ferramentas() -> None:
    path = ROOT / "nucleo" / "ferramentas_alfred.py"
    if not path.exists():
        raise FileNotFoundError(path)
    if "MAPA_FERRAMENTAS_V6" in path.read_text(encoding="utf-8"):
        return
    backup(path)
    payload = '''# NETRUNNER OS v6 :: Tool Registry / Event Bus / Memory 2.0\ntry:\n    from v6_tools import MAPA_FERRAMENTAS_V6\n    MAPA_FERRAMENTAS.update(MAPA_FERRAMENTAS_V6)\n    LISTA_FERRAMENTAS[:] = list(MAPA_FERRAMENTAS.keys())\nexcept Exception:\n    pass'''
    append_once(path, "MAPA_FERRAMENTAS_V6", payload)


def patch_alfred_voice() -> None:
    path = ROOT / "alfred.py"
    if not path.exists():
        raise FileNotFoundError(path)
    texto = path.read_text(encoding="utf-8")
    if "NETRUNNER OS v6 :: Voice Runtime" in texto:
        return
    inicio = texto.find("    def _loop_voice_call(self, janela):")
    fim = texto.find("    def _encerrar_voice_call(self):", inicio)
    if inicio < 0 or fim < 0:
        print("AVISO: bloco _loop_voice_call não encontrado em alfred.py; integração do Voice Link foi pulada.")
        print("       Isso pode ocorrer em uma base anterior. Os módulos v6 continuam disponíveis e o Voice Link atual pode ser integrado manualmente pelo bloco documentado.")
        return
    backup(path)
    novo = '''    # NETRUNNER OS v6 :: Voice Runtime
    def _loop_voice_call(self, janela):\n        from agent_runtime import get_agent_runtime\n        from wakeword_alfred import WakeWordController\n        runtime = get_agent_runtime()\n        engine = None\n        wake = WakeWordController()\n        exigir_wake = os.environ.get("ALFRED_VOICE_WAKE_REQUIRED", "0") == "1"\n        try:\n            from voz_alfred import AlfredVoice\n            engine = AlfredVoice()\n            self._voice_engine = engine\n            runtime.state("VOICE_BOOT", canal="desktop_voice_call")\n            self._set_voice_status("DIAGNOSTICANDO VOZ...", CP_YELLOW)\n            diag = engine.diagnosticar(carregar_modelos=False)\n            if not all(diag.get(k) for k in ("microfone", "vad", "stt", "tts")):\n                detalhes = diag.get("stt_erro") or diag.get("tts_erro") or diag.get("microfone_erro") or "componentes pendentes"\n                raise RuntimeError(f"Pipeline de voz incompleto: {detalhes}")\n            self._set_voice_status("CARREGANDO STT + TTS...", CP_YELLOW)\n            engine.precarregar()\n            runtime.state("VOICE_READY", modelo=engine.model_name)\n            self._set_voice_status("CANAL ABERTO // FALE", CP_GREEN)\n            self._append_voice_transcript("ALFRED", "Canal de voz estabelecido. Estou ouvindo.")\n            while self._voice_call_stop is not None and not self._voice_call_stop.is_set():\n                runtime.state("LISTENING")\n                self._set_voice_status("OUVINDO...", CP_GREEN)\n                audio_in = engine.gravar_ate_silencio(\n                    max_segundos=float(os.environ.get("ALFRED_VOICE_MAX_TURNO", "14")),\n                    inicio_silencio_ms=int(os.environ.get("ALFRED_VOICE_SILENCIO_MS", "850")),\n                    sample_rate=16000,\n                )\n                if self._voice_call_stop.is_set():\n                    break\n                if not audio_in or len(audio_in) <= 44:\n                    continue\n                runtime.state("TRANSCRIBING")\n                self._set_voice_status("TRANSCRIBINDO...", CP_CYAN)\n                stt = engine.transcrever_audio(audio_in, suffix=".wav")\n                texto = str(stt.get("texto") or "").strip()\n                raw = str(stt.get("texto_bruto") or texto).strip()\n                if not texto:\n                    self._set_voice_status("NÃO ENTENDI // TENTE NOVAMENTE", CP_YELLOW)\n                    continue\n                match = wake.aceitar(texto, exigir_wake=exigir_wake)\n                if exigir_wake and not match.detected:\n                    self._append_voice_transcript("VOCÊ", raw)\n                    self._set_voice_status('AGUARDANDO "ALFRED"...', CP_YELLOW)\n                    runtime.events.publish("WakeWordRejected", origem="voice", texto=raw, score=match.score)\n                    continue\n                comando = match.command.strip() if exigir_wake and match.command.strip() else texto\n                self._append_voice_transcript("VOCÊ", texto if comando == texto else f"{texto}  →  {comando}")\n                runtime.receive(comando, origem="voice")\n                if self._voice_call_stop.is_set():\n                    break\n                runtime.state("PROCESSING", comando=comando)\n                self._set_voice_status("ALFRED PROCESSANDO...", CP_YELLOW)\n                t0 = time.perf_counter()\n                resposta = responder_alfred(comando, timeout_segundos=90.0)\n                runtime.events.publish("ResponseGenerated", origem="voice", duracao_s=round(time.perf_counter() - t0, 3))\n                resposta = str(resposta or "").strip() or "Não encontrei uma resposta para esse comando."\n                runtime.complete(resposta, origem="voice")\n                self._append_voice_transcript("ALFRED", resposta)\n                if self._voice_call_stop.is_set():\n                    break\n                runtime.state("SPEAKING")\n                self._set_voice_status("ALFRED FALANDO...", CP_MAGENTA)\n                for bloco in engine.dividir_texto_tts(resposta):\n                    if self._voice_call_stop.is_set():\n                        break\n                    audio_out = engine.sintetizar(bloco)\n                    engine.reproduzir_audio(audio_out)\n                runtime.state("LISTENING")\n                self._set_voice_status("OUVINDO...", CP_GREEN)\n        except Exception as exc:\n            try:\n                runtime.events.publish("VoiceLinkError", origem="voice", erro=str(exc))\n            except Exception:\n                pass\n            self._append_voice_transcript("ALFRED", f"Falha no canal de voz: {exc}")\n            self._set_voice_status("VOICE LINK COM FALHA", CP_MAGENTA)\n        finally:\n            try:\n                if engine is not None:\n                    engine.parar_reproducao()\n            except Exception:\n                pass\n'''
    texto = texto[:inicio] + novo + texto[fim:]
    path.write_text(texto, encoding="utf-8")



def patch_server() -> None:
    path = ROOT / "servidor" / "server_alfred.py"
    if not path.exists():
        print("AVISO: servidor/server_alfred.py não encontrado; endpoints v6 não foram adicionados.")
        return
    texto = path.read_text(encoding="utf-8")
    if "NETRUNNER OS v6 :: API" in texto:
        return
    backup(path)
    texto = texto.replace(
        'app = FastAPI(title="A.L.F.R.E.D. // Assistant Runtime", version="5.0.0")',
        'app = FastAPI(title="A.L.F.R.E.D. // Assistant Runtime", version="6.0.0")',
        1,
    )
    payload = """

# NETRUNNER OS v6 :: API
@app.get("/api/v6/status")
def api_v6_status(
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
):
    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token)
    from agent_runtime import get_agent_runtime
    return {"ok": True, "version": "6.0.0", **get_agent_runtime().status()}


@app.get("/api/v6/voz")
def api_v6_voz(
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
):
    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token)
    from voz_alfred import AlfredVoice
    return {"ok": True, **AlfredVoice().diagnosticar(carregar_modelos=False)}


@app.get("/api/v6/eventos")
def api_v6_eventos(
    limite: int = Query(default=50, ge=1, le=500),
    evento: str | None = Query(default=None),
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
):
    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token)
    from event_bus import get_event_bus
    bus = get_event_bus()
    return {"ok": True, "eventos": bus.recent(limite, evento=evento), "snapshot": bus.snapshot()}
"""
    texto += payload
    path.write_text(texto.rstrip() + "\n", encoding="utf-8")


def patch_readme() -> None:
    path = ROOT / "README.md"
    if not path.exists():
        print("AVISO: README.md não encontrado; seção de v6 não foi adicionada.")
        return
    texto = path.read_text(encoding="utf-8")
    marker = "<!-- NETRUNNER OS v6 -->"
    if marker in texto:
        return
    backup(path)
    payload = """

<!-- NETRUNNER OS v6 -->
## NETRUNNER OS v6 — Agent Runtime Foundation

A v6 adiciona uma fundação de agente local ao runtime existente: Voice Link reforçado, Event Bus persistente, Tool Registry com níveis de risco, Memória contextual 2.0, observabilidade, wake-word sem dependência obrigatória, Agent Runtime e adaptador Home Assistant opt-in.

A instalação não adiciona dependências obrigatórias novas. O pipeline de voz continua usando WebRTC VAD + faster-whisper + PyAV 18.1.1 + Piper local. Para integrar os pontos de entrada atuais, execute `python scripts/aplicar_upgrade_v6.py` e depois valide com `python scripts/verificar_upgrade_v6.py`.
"""
    path.write_text(texto.rstrip() + payload + "\n", encoding="utf-8")

def main() -> None:
    patch_ferramentas()
    patch_alfred_voice()
    patch_server()
    patch_readme()
    print("NETRUNNER OS v6 aplicado: Tool Registry + Event Bus + Memória 2.0 + Voice Runtime + API de observabilidade v6.")
    print("Backups criados em .backups_alfred/")


if __name__ == "__main__":
    main()
