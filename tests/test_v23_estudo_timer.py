from __future__ import annotations

import threading
import time


def test_motor_estudo_manual_escolhe_tema_aleatorio_e_mede_tempo(monkeypatch):
    import curiosidade_alfred as cu

    iniciou = threading.Event()
    liberar = threading.Event()
    notas = []
    pensamentos = []
    chamadas_update = []

    monkeypatch.setattr(cu, "_voice_link_ativo", lambda: False)
    monkeypatch.setattr(cu.random, "choice", lambda seq: seq[0])
    monkeypatch.setattr(cu, "registrar_pensamento_pesquisa", lambda *a, **k: pensamentos.append(a))

    def _estudar(tema):
        iniciou.set()
        liberar.wait(2.0)
        return f"Resumo sobre {tema}"

    monkeypatch.setattr(cu, "realizar_estudo_autonomo", _estudar)
    monkeypatch.setattr(cu, "criar_anotacao_pessoal", lambda **kwargs: notas.append(kwargs))
    monkeypatch.setattr(cu, "carregar_sugestoes_atualizacao", lambda: [])

    motor = cu.MotorCuriosidadeAlfred(on_update=lambda: chamadas_update.append(motor.obter_estado_estudo()))
    motor._ultimo_ts_sugestao = time.time()
    assert motor.disparar_agora() is True
    assert motor.disparar_agora() is False
    assert iniciou.wait(2.0)

    ativo = motor.obter_estado_estudo()
    assert ativo["ativo"] is True
    assert ativo["tema"] == cu.TEMAS_BASE[0]
    assert ativo["origem"] == "manual"
    assert ativo["status"] == "estudando"
    assert ativo["inicio_mono"] > 0
    assert chamadas_update and chamadas_update[0]["ativo"] is True

    time.sleep(0.06)
    liberar.set()
    prazo = time.time() + 2.0
    while motor.obter_estado_estudo()["ativo"] and time.time() < prazo:
        time.sleep(0.01)

    final = motor.obter_estado_estudo()
    assert final["ativo"] is False
    assert final["status"] == "concluido"
    assert final["duracao_s"] >= 0.05
    assert "Resumo sobre" in final["resultado"]
    assert notas and notas[0]["titulo"] == f"Estudo: {cu.TEMAS_BASE[0]}"
    assert pensamentos
    assert chamadas_update[-1]["ativo"] is False


def test_motor_estudo_parar_encerra_loop(monkeypatch):
    import curiosidade_alfred as cu

    monkeypatch.setattr(cu, "_voice_link_ativo", lambda: False)
    motor = cu.MotorCuriosidadeAlfred(intervalo_segundos=999)
    motor.iniciar()
    inicio = time.monotonic()
    motor.parar()
    assert (time.monotonic() - inicio) < 1.5
    assert motor._thread is not None and not motor._thread.is_alive()


def test_botao_estudar_agora_vira_timer_inativo_e_restaura():
    import alfred

    class FakeWidget:
        def __init__(self):
            self.opts = {}
            self.mapped = False

        def configure(self, **kwargs):
            self.opts.update(kwargs)

        def winfo_ismapped(self):
            return self.mapped

        def pack(self, **kwargs):
            self.mapped = True
            self.pack_opts = kwargs

        def pack_forget(self):
            self.mapped = False

    class FakeMotor:
        def __init__(self, estado):
            self.estado = estado
            self.disparado = False

        def disparar_agora(self):
            self.disparado = True
            return True

        def obter_estado_estudo(self):
            return dict(self.estado)

    estado = {
        "ativo": True,
        "tema": "compiladores, interpretadores e analise AST",
        "origem": "manual",
        "status": "estudando",
        "inicio_mono": time.monotonic() - 65.2,
        "duracao_s": 65.2,
    }
    app = object.__new__(alfred.AlfredApp)
    app.btn_estudar_agora = FakeWidget()
    app.lbl_estudo_tema = FakeWidget()
    app._estudo_timer_after = None
    agendados = []
    app.after = lambda ms, fn: agendados.append((ms, fn)) or f"timer-{len(agendados)}"
    app.after_cancel = lambda aid: None
    app.motor = FakeMotor(estado)

    alfred.AlfredApp._forcar_estudo(app)
    assert app.motor.disparado is True
    assert app.btn_estudar_agora.opts["state"] == "disabled"
    assert "// ESTUDANDO 01:05" in app.btn_estudar_agora.opts["text"]
    assert app.lbl_estudo_tema.mapped is True
    assert "compiladores" in app.lbl_estudo_tema.opts["text"]
    assert agendados and agendados[-1][0] == 250

    estado["ativo"] = False
    estado["status"] = "concluido"
    estado["duracao_s"] = 66.0
    app._estudo_timer_after = None
    agendados[-1][1]()
    assert app.btn_estudar_agora.opts["state"] == "normal"
    assert app.btn_estudar_agora.opts["text"] == ">> ESTUDAR AGORA"
    assert app.lbl_estudo_tema.mapped is False

    assert alfred.AlfredApp._formatar_timer_estudo(65) == "01:05"
    assert alfred.AlfredApp._formatar_timer_estudo(3661) == "01:01:01"
