"""Voice Link dedicado — abre somente o chat de voz, sem o Terminal Neural.

Reaproveita os métodos de voz já estabilizados do AlfredApp sobre um root Tk
oculto, de modo que o wake-word não instancie a janela principal do ALFRED.
"""
from __future__ import annotations

import os
import sys
import threading
import tkinter as tk
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _caminho in (ROOT, ROOT / "nucleo", ROOT / "servicos", ROOT / "interface", ROOT / "servidor"):
    if str(_caminho) not in sys.path:
        sys.path.insert(0, str(_caminho))

import caminhos_alfred  # noqa: F401,E402
import alfred  # noqa: E402
from tema_netrunner import aplicar_icone_janela  # noqa: E402


class VoiceOnlyApp(tk.Tk):
    _FEEDBACK_VOZ = alfred.AlfredApp._FEEDBACK_VOZ
    _classificar_feedback_voz = classmethod(alfred.AlfredApp._classificar_feedback_voz.__func__)
    _registrar_metrica_voz = alfred.AlfredApp._registrar_metrica_voz
    _falar_resposta_voz = alfred.AlfredApp._falar_resposta_voz
    _abrir_voice_call = alfred.AlfredApp._abrir_voice_call
    _set_voice_status = alfred.AlfredApp._set_voice_status
    _append_voice_transcript = alfred.AlfredApp._append_voice_transcript
    _loop_voice_call = alfred.AlfredApp._loop_voice_call
    _encerrar_voice_call = alfred.AlfredApp._encerrar_voice_call
    _voice_flag_path = staticmethod(alfred.AlfredApp._voice_flag_path)
    _marcar_voice_flag = alfred.AlfredApp._marcar_voice_flag

    def __init__(self):
        super().__init__(className="AlfredApp")
        self.withdraw()
        self.title("ALFRED // NETRUNNER VOICE LINK")
        aplicar_icone_janela(self)
        self._voice_call_window = None
        self._voice_call_stop = None
        self._voice_call_thread = None
        self._voice_engine = None
        self._voice_engine_prewarm = None
        self._voice_overlay = None
        self._voice_call_started_at = 0.0
        self._lock_chat = threading.Lock()
        self.usuario_atual = None
        uid_ativo = ""
        try:
            from personalidade import definir_usuario_ativo, sincronizar_perfil_usuario
            from sessao_desktop_alfred import usuario_da_sessao_atual

            usuario = usuario_da_sessao_atual() or {}
            if usuario.get("id"):
                self.usuario_atual = dict(usuario)
                uid_ativo = str(usuario.get("id") or "")
                definir_usuario_ativo(uid_ativo)
                sincronizar_perfil_usuario(uid_ativo, str(usuario.get("display_name") or ""))
            else:
                definir_usuario_ativo(None)
        except Exception:
            pass
        self.historico = [alfred._montar_system_prompt_com_personalidade(uid_ativo or None)]
        self.runtime = alfred.AlfredRuntime()
        self.runtime.start()
        self.orquestrador = alfred.OrquestradorMultitarefaAlfred(runtime=self.runtime)
        alfred._INSTANCIA_APP = self
        self.protocol("WM_DELETE_WINDOW", self._encerrar_voice_call)
        self._preparar_voice_call()

    def _append_chat(self, *_args, **_kwargs):
        pass

    def destroy(self):
        try:
            self._marcar_voice_flag(False)
        except Exception:
            pass
        if getattr(alfred, "_INSTANCIA_APP", None) is self:
            alfred._INSTANCIA_APP = None
        try:
            self.runtime.stop("voice_shutdown")
        except Exception:
            pass
        super().destroy()

    def _preparar_voice_call(self):
        from ferramentas_alfred import preparar_voice_call_sessao

        status = preparar_voice_call_sessao(canal="desktop_voice_call", idioma="pt-BR", rapido=True)
        requisitos = {
            "microfone": bool(status.get("microfone")),
            "vad": bool(status.get("vad")),
            "stt": bool(status.get("stt")),
            "tts": bool(status.get("tts")),
        }
        if not all(requisitos.values()):
            pendentes = ", ".join(nome for nome, pronto in requisitos.items() if not pronto)
            print(f"[ALFRED VOICE] Pipeline de voz incompleto: {pendentes}")
            self.after(1200, self.destroy)
            return
        self._abrir_voice_call(status)


def _instalar_encerramento_limpo(app: VoiceOnlyApp) -> None:
    import signal

    def _encerrar(_sig, _frame):
        try:
            app.after(0, app._encerrar_voice_call)
        except Exception:
            try:
                app._marcar_voice_flag(False)
            except Exception:
                pass

    for sinal in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sinal, _encerrar)
        except Exception:
            pass


def main() -> int:
    os.environ.setdefault("ALFRED_VOICE_ONLY", "1")
    try:
        from personalidade import saudacao_usuario

        saudacao = saudacao_usuario(usar_sessao_desktop=True)
    except Exception:
        saudacao = "Olá"
    if "criador" in os.environ.get("ALFRED_VOICE_GREETING", "").lower():
        os.environ["ALFRED_VOICE_GREETING"] = saudacao
    os.environ.setdefault("ALFRED_VOICE_GREETING", saudacao)
    app = VoiceOnlyApp()
    _instalar_encerramento_limpo(app)
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
