"""Testes de resiliência v20: armazenamento, watchdog, cancelamento e smoke residente."""
from __future__ import annotations

import json
import os
import socket
import sqlite3
import subprocess
import sys
import tarfile
import threading
import time
import types
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "nucleo", ROOT / "servicos", ROOT / "interface"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))


@pytest.fixture(autouse=True)
def _ambiente_limpo(monkeypatch):
    snapshot = {k: v for k, v in os.environ.items() if k.startswith("ALFRED_")}
    for chave in list(os.environ):
        if chave.startswith("ALFRED_"):
            monkeypatch.delenv(chave, raising=False)
    yield
    for chave in [k for k in os.environ if k.startswith("ALFRED_")]:
        os.environ.pop(chave, None)
    os.environ.update(snapshot)


def _env_pythonpath(*pastas: Path) -> str:
    existente = os.environ.get("PYTHONPATH", "")
    partes = [str(p) for p in pastas]
    if existente:
        partes.append(existente)
    return os.pathsep.join(partes)


def _enviar_socket(path: Path, payload: dict, timeout: float = 5.0) -> dict:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        sock.connect(str(path))
        sock.sendall((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"))
        buf = bytearray()
        while b"\n" not in buf:
            bloco = sock.recv(65536)
            if not bloco:
                break
            buf.extend(bloco)
    return json.loads(bytes(buf).split(b"\n", 1)[0].decode("utf-8"))


def _isolar_agenda(monkeypatch, tmp_path):
    import agenda_alfred
    monkeypatch.setattr(agenda_alfred, "AGENDA_ARQUIVO", tmp_path / "dados" / "agenda_alfred.json")


def _isolar_monitores(monkeypatch, tmp_path):
    import monitoramento_alfred
    monkeypatch.setattr(monitoramento_alfred, "MONITORES_ARQUIVO", tmp_path / "dados" / "monitores_alfred.json")


def _isolar_perfil(monkeypatch, tmp_path):
    import budgets_alfred
    chaves = {"ALFRED_PERFIL"}
    for valores in budgets_alfred.PERFIS.values():
        chaves |= set(valores)
    for chave in chaves:
        monkeypatch.setenv(chave, os.environ.get(chave, ""))
    monkeypatch.setattr(budgets_alfred, "ARQUIVO_PERFIL", tmp_path / "dados" / "runtime" / "perfil_desempenho.json")
    monkeypatch.setattr(budgets_alfred, "_PERFIL_CARREGADO", None)


# --------------------------------------------------------------------------- #
# Unificação de módulos
# --------------------------------------------------------------------------- #
def test_modulos_canonicos_tem_identidade_unica_em_ambas_ordens():
    import observabilidade_alfred as obs_flat
    import nucleo.observabilidade_alfred as obs_pkg
    import roteador_v9_alfred as rv9_flat
    import nucleo.roteador_v9_alfred as rv9_pkg

    assert obs_flat is obs_pkg
    assert rv9_flat is rv9_pkg

    codigo = (
        "import json, sys\n"
        "import observabilidade_alfred as a\n"
        "import nucleo.observabilidade_alfred as b\n"
        "import roteador_v9_alfred as c\n"
        "import nucleo.roteador_v9_alfred as d\n"
        "import pathlib\n"
        "print(json.dumps({'obs': a is b, 'rv9': c is d, 'obs_file': str(pathlib.Path(a.__file__).resolve())}))\n"
    )
    ordens = (
        [ROOT, ROOT / "servicos", ROOT / "nucleo"],
        [ROOT, ROOT / "nucleo", ROOT / "servicos"],
    )
    for pastas in ordens:
        env = dict(os.environ)
        env["PYTHONPATH"] = _env_pythonpath(*pastas)
        saida = subprocess.run(
            [sys.executable, "-c", codigo],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
            check=True,
        )
        dados = json.loads(saida.stdout.strip().splitlines()[-1])
        assert dados["obs"] is True and dados["rv9"] is True
        assert Path(dados["obs_file"]) == (ROOT / "nucleo" / "observabilidade_alfred.py").resolve()

    daemon_src = (ROOT / "app" / "alfred_daemon.py").read_text(encoding="utf-8")
    assert "from roteador_v9_alfred import processar_comando_v9" in daemon_src
    assert "nucleo.roteador_v9_alfred" not in daemon_src
    assert "nucleo.observabilidade_alfred" not in daemon_src


# --------------------------------------------------------------------------- #
# Locks e armazenamento concorrente
# --------------------------------------------------------------------------- #
def test_trava_armazenamento_reentrante_e_caminho_canonico(tmp_path):
    from armazenamento_alfred import trava_armazenamento

    dados = tmp_path / "dados"
    alvo = dados / "runtime" / "agenda.json"
    lock = dados / ".alfred.lock"
    with trava_armazenamento(alvo) as e1:
        assert e1["depth"] == 1 and Path(e1["lock_path"]) == lock
        with trava_armazenamento(alvo) as e2:
            assert e2["depth"] == 2 and Path(e2["lock_path"]) == lock
        assert lock.exists()
    with trava_armazenamento(dados) as e3:
        assert e3["depth"] == 1 and Path(e3["lock_path"]) == lock


def test_trava_armazenamento_bloqueia_entre_processos_com_timeout(tmp_path):
    from armazenamento_alfred import trava_armazenamento

    dados = tmp_path / "dados"
    dados.mkdir()
    script = (
        "import sys, time\n"
        "from armazenamento_alfred import trava_armazenamento\n"
        f"with trava_armazenamento({str(dados)!r}):\n"
        "    print('LOCKED', flush=True)\n"
        "    time.sleep(1.2)\n"
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = _env_pythonpath(ROOT / "nucleo", ROOT)
    proc = subprocess.Popen(
        [sys.executable, "-c", script],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert proc.stdout is not None
        assert proc.stdout.readline().strip() == "LOCKED"
        inicio = time.monotonic()
        with pytest.raises(TimeoutError):
            with trava_armazenamento(dados, timeout=0.25):
                pass
        assert time.monotonic() - inicio >= 0.2
    finally:
        proc.wait(timeout=8)
    with trava_armazenamento(dados, timeout=1.5):
        pass


def test_agenda_monitores_e_perfil_persistem_sob_concorrencia(monkeypatch, tmp_path):
    import agenda_alfred
    import budgets_alfred
    import monitoramento_alfred

    _isolar_agenda(monkeypatch, tmp_path)
    _isolar_monitores(monkeypatch, tmp_path)
    _isolar_perfil(monkeypatch, tmp_path)
    lock = tmp_path / "dados" / ".alfred.lock"

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(lambda i: agenda_alfred.adicionar_lembrete(f"lembrete {i}", time.time() + 600), range(12)))
        list(pool.map(lambda i: monitoramento_alfred.adicionar_monitor(f"tema {i}", intervalo_min=30), range(6)))
    agenda = agenda_alfred.listar_agenda()
    assert agenda["total_lembretes"] == 12
    assert len(monitoramento_alfred.listar_monitores()) == 6
    assert lock.exists()

    resultado = budgets_alfred.aplicar_perfil("turbo")
    assert resultado["ok"] is True
    budgets_alfred._PERFIL_CARREGADO = None
    assert budgets_alfred._perfil_salvo().get("perfil") == "turbo"
    assert (tmp_path / "dados" / "runtime" / "perfil_desempenho.json").exists()


# --------------------------------------------------------------------------- #
# Backup, restauração e CLI
# --------------------------------------------------------------------------- #
def _preparar_dados_backup(base: Path) -> Path:
    base.mkdir(parents=True)
    (base / "agenda.json").write_text(json.dumps({"lembretes": ["teste"]}), encoding="utf-8")
    (base / "runtime").mkdir()
    (base / "runtime" / "perfil.json").write_text('{"perfil": "turbo"}', encoding="utf-8")
    (base / "voz").mkdir()
    (base / "voz" / "amostra.wav").write_bytes(b"audio")
    (base / "logs").mkdir()
    (base / "logs" / "app.log").write_text("log", encoding="utf-8")
    (base / "cache").mkdir()
    (base / "cache" / "x.json").write_text("{}", encoding="utf-8")
    (base / "tmp").mkdir()
    (base / "tmp" / "parcial.bin").write_text("tmp", encoding="utf-8")
    (base / "rascunho.tmp").write_text("temporario", encoding="utf-8")
    (base / "agenda.json.bak").write_text("nao excluido", encoding="utf-8")
    (base / ".alfred.lock").write_text("lock", encoding="utf-8")
    (base / ".doctor_teste").write_text("doctor", encoding="utf-8")
    db = base / "memoria.db"
    conn = sqlite3.connect(str(db))
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE itens (id INTEGER PRIMARY KEY, texto TEXT)")
        conn.execute("INSERT INTO itens (texto) VALUES ('conteudo sqlite')")
        conn.commit()
    finally:
        conn.close()
    (base / "memoria.db-wal").write_bytes(b"wal")
    (base / "memoria.db-shm").write_bytes(b"shm")
    return db


def test_backup_exclui_transitorios_copia_sqlite_e_rotaciona(tmp_path):
    import armazenamento_alfred as arm

    dados = tmp_path / "dados"
    backups = tmp_path / "backups"
    db = _preparar_dados_backup(dados)

    primeiro = arm.criar_backup(dados, backups, manter=2)
    assert primeiro["ok"] is True
    assert primeiro["total_arquivos"] >= 4
    caminho = Path(primeiro["arquivo"])
    assert caminho.exists() and caminho.name.startswith("alfred_dados_")
    assert oct(caminho.stat().st_mode & 0o777) == "0o600"
    with tarfile.open(caminho, "r:gz") as tar:
        nomes = set(tar.getnames())
        assert "manifest.json" in nomes
        assert {"agenda.json", "runtime/perfil.json", "memoria.db", "agenda.json.bak"} <= nomes
        assert not any(n.startswith(("voz/", "logs/", "cache/", "tmp/")) for n in nomes)
        assert "rascunho.tmp" not in nomes
        assert ".alfred.lock" not in nomes
        assert "memoria.db-wal" not in nomes and "memoria.db-shm" not in nomes
        manifesto = json.loads(tar.extractfile("manifest.json").read().decode("utf-8"))
        assert manifesto["formato"] == "alfred-dados-v1"
        assert manifesto["total_arquivos"] == len(manifesto["arquivos"])
        assert not any(item["caminho"].startswith(".doctor_") for item in manifesto["arquivos"])
        extraido = tmp_path / "extraido.db"
        extraido.write_bytes(tar.extractfile("memoria.db").read())
    conn = sqlite3.connect(str(extraido))
    try:
        assert conn.execute("SELECT texto FROM itens").fetchone()[0] == "conteudo sqlite"
    finally:
        conn.close()

    for _ in range(2):
        assert arm.criar_backup(dados, backups, manter=2)["ok"] is True
    listados = arm.listar_backups(backups)
    assert len([b for b in listados if b["tipo"] == "dados"]) == 2
    assert primeiro["arquivo"] not in {b["caminho"] for b in listados}
    assert db.exists()


def test_restauracao_cria_backup_seguranca_restaura_sqlite_e_remove_sidecars(tmp_path):
    import armazenamento_alfred as arm

    dados = tmp_path / "dados"
    backups = tmp_path / "backups"
    _preparar_dados_backup(dados)
    criado = arm.criar_backup(dados, backups, manter=3)
    assert criado["ok"] is True

    (dados / "agenda.json").write_text('{"lembretes": ["alterado"]}', encoding="utf-8")
    (dados / "novo.txt").write_text("arquivo posterior", encoding="utf-8")
    db = dados / "memoria.db"
    conn = sqlite3.connect(str(db))
    try:
        conn.execute("DELETE FROM itens")
        conn.commit()
    finally:
        conn.close()
    (dados / "memoria.db-wal").write_bytes(b"wal antigo")
    (dados / "memoria.db-shm").write_bytes(b"shm antigo")

    res = arm.restaurar_backup(criado["nome"], base_dados=dados, destino_dir=backups)
    assert res["ok"] is True
    assert res["total_arquivos"] == len(res["restaurados"])
    assert "agenda.json" in res["restaurados"] and "memoria.db" in res["restaurados"]
    assert json.loads((dados / "agenda.json").read_text(encoding="utf-8")) == {"lembretes": ["teste"]}
    assert not (dados / "memoria.db-wal").exists()
    assert not (dados / "memoria.db-shm").exists()
    conn = sqlite3.connect(str(db))
    try:
        assert conn.execute("SELECT texto FROM itens").fetchone()[0] == "conteudo sqlite"
    finally:
        conn.close()
    assert res["backup_seguranca"] and Path(res["backup_seguranca"]).exists()
    assert Path(res["backup_seguranca"]).name.startswith("alfred_pre_restore_")
    assert res["manifesto"]["formato"] == "alfred-dados-v1"
    pre = [b for b in arm.listar_backups(backups) if b["tipo"] == "pre_restore"]
    assert len(pre) == 1
    assert (dados / "novo.txt").exists()


def test_restauracao_rejeita_caminho_inseguro(tmp_path):
    import armazenamento_alfred as arm

    dados = tmp_path / "dados"
    dados.mkdir()
    backups = tmp_path / "backups"
    backups.mkdir()
    malicioso = backups / "alfred_dados_malicioso.tar.gz"
    with tarfile.open(malicioso, "w:gz") as tar:
        info = tarfile.TarInfo("../fora.txt")
        conteudo = b"invasao"
        info.size = len(conteudo)
        import io
        tar.addfile(info, io.BytesIO(conteudo))

    res = arm.restaurar_backup(malicioso, base_dados=dados, destino_dir=backups)
    assert res["ok"] is False
    assert "caminho inseguro" in res["erro"]
    assert not (tmp_path / "fora.txt").exists()
    assert not (dados.parent / "fora.txt").exists()


def test_cli_backup_restore_listar_em_subprocesso_isolado(tmp_path):
    dados = tmp_path / "dados"
    _preparar_dados_backup(dados)
    backups = tmp_path / "backups"
    env = dict(os.environ)
    for chave in list(env):
        if chave.startswith("ALFRED_"):
            env.pop(chave, None)
    env["ALFRED_DADOS_DIR"] = str(dados)
    env["ALFRED_BACKUP_DIR"] = str(backups)
    env["PYTHONPATH"] = _env_pythonpath(ROOT, ROOT / "nucleo", ROOT / "servicos")

    def executar(*args: str) -> dict:
        proc = subprocess.run(
            [sys.executable, "-m", "app.alfredctl", *args],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        return json.loads(proc.stdout)

    criado = executar("backup", "--manter", "2")
    assert criado["ok"] is True and criado["manter"] == 2
    assert Path(criado["arquivo"]).exists()
    listado = executar("restore", "--listar")
    assert listado["ok"] is True and len(listado["backups"]) == 1

    (dados / "agenda.json").write_text('{"lembretes": ["mudou"]}', encoding="utf-8")
    restaurado = executar("restore")
    assert restaurado["ok"] is True
    assert json.loads((dados / "agenda.json").read_text(encoding="utf-8")) == {"lembretes": ["teste"]}
    assert restaurado["backup_seguranca"]


# --------------------------------------------------------------------------- #
# Watchdog e diagnóstico
# --------------------------------------------------------------------------- #
class _PerfFake:
    def __init__(self, com_thread: bool = False):
        self.state = SimpleNamespace(gaming=False)
        self.started = 0
        self.stopped = False
        if com_thread:
            self._alive = False
            self._thread = SimpleNamespace(is_alive=lambda: self._alive)

    def start(self):
        self.started += 1
        if hasattr(self, "_alive"):
            self._alive = True

    def snapshot(self):
        return {"gaming": self.state.gaming, "cpu_percent": 1.0, "ram_percent": 2.0}

    def stop(self):
        self.stopped = True


class _ManagerFake:
    def __init__(self, ativo: bool = False):
        self.ativo = ativo
        self.started = 0
        self.stopped = False

    def start(self):
        self.started += 1
        self.ativo = True

    def stop(self):
        self.stopped = True
        self.ativo = False

    def status(self):
        return {"ativo": self.ativo, "intervalo_s": 15}


class _WakeFake:
    def __init__(self):
        self.running = False
        self.enabled = True
        self.state = "MODEL_READY"
        self.model_exists = True
        self.started = 0

    def status(self):
        return {
            "running": self.running,
            "enabled": self.enabled,
            "state": self.state,
            "model_exists": self.model_exists,
        }

    def start(self, *_args, **_kwargs):
        self.started += 1
        self.running = True

    def stop(self):
        self.running = False


def _daemon_watchdog(perf: _PerfFake | None = None):
    import app.alfred_daemon as mod

    d = object.__new__(mod.AlfredDaemon)
    d.running = True
    d.started_at = time.time()
    d.state = "IDLE"
    d.last_error = ""
    d.last_command = ""
    d.last_response = ""
    d._servindo = False
    d._watchdog_interval_s = 5.0
    d._watchdog_stop = threading.Event()
    d._watchdog_thread = None
    d._watchdog_restarts = 0
    d._watchdog_restart_requests = 0
    d._watchdog_checks = 0
    d._watchdog_last_check = 0.0
    d._watchdog_last_error = ""
    d._watchdog_last_wake_restart_at = 0.0
    d.performance = perf or _PerfFake()
    d.voice = None
    d.wake_listener = None
    d.wake_state = "DISABLED"
    d._voice_lock = threading.Lock()
    d._voice_ui_lock = threading.Lock()
    d._voice_ui_active = False
    d._voice_ui_pid = None
    d._terminal_ui_lock = threading.Lock()
    d._terminal_ui_pid = None
    d._lazy_voice = False
    d._agenda_bg = None
    d._monitores_bg = None
    d._bg_started = False
    return d


def test_watchdog_recupera_performance_managers_e_respeita_cooldown_wakeword(monkeypatch, tmp_path):
    import app.alfred_daemon as mod

    monkeypatch.setattr(mod, "socket_path", lambda: tmp_path / "fora_do_loop.sock")
    monkeypatch.setenv("ALFRED_DAEMON_PERF", "1")
    monkeypatch.setenv("ALFRED_DAEMON_BG_JOBS", "1")
    monkeypatch.setenv("ALFRED_WAKEWORD_ENABLED", "1")

    d = _daemon_watchdog(_PerfFake(com_thread=True))
    d._bg_started = True
    d._agenda_bg = _ManagerFake(ativo=False)
    d._monitores_bg = _ManagerFake(ativo=False)
    d._lazy_voice = True
    d.wake_listener = _WakeFake()

    res = d.verificar_saude(recuperar=True)
    assert set(res["recuperacoes"]) >= {"performance", "agenda_background", "monitores_background", "wakeword"}
    assert d.performance.started == 1
    assert d._agenda_bg.started == 1 and d._monitores_bg.started == 1
    assert d.wake_listener.started == 1
    assert res["reinicios"] == 4
    assert res["componentes"]["performance"]["ok"] is True
    assert res["componentes"]["agenda_background"]["ok"] is True
    assert res["componentes"]["wakeword"]["ok"] is True
    assert res["componentes"]["socket"]["ok"] is True
    assert res["componentes"]["socket"]["ativo"] is False

    d.wake_listener.running = False
    res2 = d.verificar_saude(recuperar=True)
    assert "wakeword" not in res2["recuperacoes"]
    assert d.wake_listener.started == 1
    assert d.verificar_saude(recuperar=False)["ok"] is False
    assert res2["verificacoes"] == 2
    st = d.watchdog_status()
    assert st["componentes"]["wakeword"]["ok"] is False
    assert st["verificacoes"] == 3


def test_watchdog_solicita_reinicio_controlado_quando_socket_falha(monkeypatch, tmp_path):
    import app.alfred_daemon as mod

    monkeypatch.setenv("ALFRED_DAEMON_PERF", "1")
    d = _daemon_watchdog()
    d._servindo = True
    d.running = True
    monkeypatch.setattr(mod, "socket_path", lambda: tmp_path / "socket_ausente.sock")

    res = d.verificar_saude(recuperar=True)
    assert res["ok"] is False
    assert res["componentes"]["socket"]["ok"] is False
    assert "reinicio_controlado_solicitado" in res["recuperacoes"]
    assert res["reinicios_solicitados"] == 1
    assert d.running is False
    assert "socket" in res["ultimo_erro"]


def test_watchdog_thread_executa_ciclos_e_para_limpo(monkeypatch, tmp_path):
    import app.alfred_daemon as mod

    monkeypatch.setattr(mod, "socket_path", lambda: tmp_path / "x.sock")
    d = _daemon_watchdog()
    d._watchdog_interval_s = 0.2
    d._start_watchdog()
    try:
        assert d._watchdog_thread is not None
        limite = time.monotonic() + 2.5
        while d._watchdog_checks < 1 and time.monotonic() < limite:
            time.sleep(0.05)
        assert d.watchdog_status()["ativo"] is True
        assert d._watchdog_checks >= 1
    finally:
        d._parar_watchdog()
    assert d._watchdog_thread is None


def test_diagnostico_daemon_socket_ausente_e_watchdog_ausente(monkeypatch, tmp_path):
    import diagnostico_alfred as diag

    monkeypatch.setattr(diag, "_socket_daemon_path", lambda: tmp_path / "nao_existe.sock")
    checks = diag._verificar_daemon(tmp_path)
    assert checks[0]["nome"] == "daemon_socket" and checks[0]["ok"] is False

    sock_path = tmp_path / "run" / "alfred" / "alfred.sock"
    sock_path.parent.mkdir(parents=True)
    servidor = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    servidor.bind(str(sock_path))
    servidor.listen(1)
    servidor.settimeout(3.0)

    def atender():
        try:
            conn, _ = servidor.accept()
            with conn:
                conn.recv(4096)
                conn.sendall((json.dumps({"ok": True, "agente": "ALFRED", "estado": "IDLE", "versao": "v20-resilience"}) + "\n").encode("utf-8"))
        except Exception:
            pass

    t = threading.Thread(target=atender, daemon=True)
    t.start()
    try:
        monkeypatch.setattr(diag, "_socket_daemon_path", lambda: sock_path)
        checks = diag._verificar_daemon(tmp_path)
        por_nome = {c["nome"]: c for c in checks}
        assert por_nome["daemon_socket"]["ok"] is True
        assert por_nome["daemon_status"]["ok"] is True
        assert por_nome["daemon_watchdog"]["ok"] is False
        assert "sem informações de watchdog" in por_nome["daemon_watchdog"]["detalhe"]
    finally:
        servidor.close()
        t.join(timeout=2)


# --------------------------------------------------------------------------- #
# Streaming e cancelamento cooperativo
# --------------------------------------------------------------------------- #
class _RuntimeFake:
    started = True

    def __init__(self):
        self.eventos: list[tuple[str, dict]] = []

    def start(self):
        return None

    def publish(self, nome: str, **payload):
        self.eventos.append((nome, payload))
        return payload


class _StreamFake:
    def __init__(self, chunks: list[str], espera: float = 0.0):
        self.chunks = list(chunks)
        self.espera = espera
        self.indice = 0
        self.closed = False

    def __iter__(self):
        return self

    def __next__(self):
        if self.indice >= len(self.chunks):
            raise StopIteration
        if self.espera:
            time.sleep(self.espera)
        chunk = self.chunks[self.indice]
        self.indice += 1
        return {"message": {"content": chunk}}

    def close(self):
        self.closed = True


def _criar_orquestrador_stream(monkeypatch, stream_factory):
    import multitarefa_alfred_2 as mt
    import latencia_alfred

    runtime = _RuntimeFake()
    monkeypatch.setattr(mt, "montar_prompt_sistema", lambda modo_rapido=True: {"role": "system", "content": "sistema"})
    monkeypatch.setattr(mt, "precisa_ferramentas", lambda texto: False)
    monkeypatch.setattr(latencia_alfred, "responder_rapido", lambda *a, **k: None)
    monkeypatch.setattr(mt.ollama, "chat", lambda **kwargs: stream_factory())
    orq = mt.OrquestradorMultitarefaAlfred(runtime=runtime)
    return orq, runtime


def _encerrar_orquestrador(orq):
    for pool in (orq._pool_chat, orq._pool_code, orq._pool_pesquisa):
        pool.shutdown(wait=True, cancel_futures=True)


def test_streaming_cancela_pelo_usuario_fecha_gerador_e_publica_task_cancelled(monkeypatch):
    streams: list[_StreamFake] = []

    def fabricar():
        s = _StreamFake(["A", "B", "C", "D"])
        streams.append(s)
        return s

    orq, runtime = _criar_orquestrador_stream(monkeypatch, fabricar)
    done = threading.Event()
    chunks: list[str] = []
    resultados: list[tuple] = []
    id_pronto = threading.Event()
    id_box = {}

    def on_chunk(chunk):
        chunks.append(chunk)
        if len(chunks) == 1:
            assert id_pronto.wait(2.0)
            orq.cancelar_tarefa(id_box["id"])

    def on_done(texto, duracao, sucesso):
        resultados.append((texto, duracao, sucesso))
        done.set()

    try:
        tarefa_id = orq.submeter_chat("conte uma historia", [], on_chunk=on_chunk, on_done=on_done, origem="teste")
        id_box["id"] = tarefa_id
        id_pronto.set()
        assert done.wait(5.0)
        tarefa = orq.obter_tarefa(tarefa_id)
        assert tarefa["status"] == "cancelada"
        assert tarefa["resultado"] == "A"
        assert chunks == ["A"]
        assert len(resultados) == 1 and resultados[0][0] == "A" and resultados[0][2] is False
        assert streams and streams[0].closed is True
        nomes = [e[0] for e in runtime.eventos]
        assert "FirstToken" in nomes
        assert "TaskCancelled" in nomes
        assert "TaskCompleted" not in nomes
        assert orq.cancelar_tarefa("INEXISTENTE") is False
    finally:
        _encerrar_orquestrador(orq)


def test_streaming_cancela_por_callable_externo(monkeypatch):
    streams: list[_StreamFake] = []
    orq, runtime = _criar_orquestrador_stream(monkeypatch, lambda: streams.append(_StreamFake(["Oi ", "tudo ", "bem"])) or streams[-1])
    done = threading.Event()
    primeiro = threading.Event()
    liberar = threading.Event()
    bandeira = {"cancelar": False}
    chunks: list[str] = []
    resultados: list[tuple] = []

    def on_chunk(chunk):
        chunks.append(chunk)
        if len(chunks) == 1:
            primeiro.set()
            assert liberar.wait(2.0)

    def on_done(texto, duracao, sucesso):
        resultados.append((texto, duracao, sucesso))
        done.set()

    try:
        tarefa_id = orq.submeter_chat(
            "conte uma historia",
            [],
            on_chunk=on_chunk,
            on_done=on_done,
            origem="voz",
            cancelar=lambda: bandeira["cancelar"],
        )
        assert primeiro.wait(3.0)
        bandeira["cancelar"] = True
        liberar.set()
        assert done.wait(5.0)
        tarefa = orq.obter_tarefa(tarefa_id)
        assert tarefa["status"] == "cancelada"
        assert chunks == ["Oi "]
        assert resultados == [("Oi ", resultados[0][1], False)]
        assert streams[0].closed is True
        assert any(e[0] == "TaskCancelled" for e in runtime.eventos)
    finally:
        _encerrar_orquestrador(orq)


def test_streaming_callback_com_excecao_nao_quebra_resposta(monkeypatch):
    streams: list[_StreamFake] = []
    orq, runtime = _criar_orquestrador_stream(
        monkeypatch,
        lambda: streams.append(_StreamFake(["Olá", ", ", "mundo"])) or streams[-1],
    )
    done = threading.Event()
    resultados: list[tuple] = []
    chamadas = []

    def on_chunk(chunk):
        chamadas.append(chunk)
        raise RuntimeError("callback com defeito")

    def on_done(texto, duracao, sucesso):
        resultados.append((texto, duracao, sucesso))
        done.set()

    try:
        tarefa_id = orq.submeter_chat("oi", [], on_chunk=on_chunk, on_done=on_done, origem="teste")
        assert done.wait(5.0)
        assert chamadas == ["Olá", ", ", "mundo"]
        assert resultados[0][0] == "Olá, mundo" and resultados[0][2] is True
        assert orq.obter_tarefa(tarefa_id)["status"] == "concluida"
        assert any(e[0] == "TaskCompleted" for e in runtime.eventos)
        assert streams[0].closed is True
    finally:
        _encerrar_orquestrador(orq)


def test_responder_alfred_propaga_chunk_e_cancelamento_sem_fallback(monkeypatch):
    import alfred
    import roteador_desktop_alfred as rda
    import roteador_v9_alfred as rv9

    monkeypatch.setattr(alfred, "_INSTANCIA_APP", None)
    monkeypatch.setattr(rda, "interpretar_comando_rapido", lambda texto: None)
    monkeypatch.setitem(
        sys.modules,
        "tela_alfred",
        types.SimpleNamespace(precisa_contexto_tela=lambda *a, **k: False, responder_sobre_tela=lambda *a, **k: ""),
    )
    monkeypatch.setattr(rv9, "processar_comando_v9", lambda texto, origem="desktop": {"handled": False})
    monkeypatch.setattr(alfred, "executar_capacidade", lambda texto, origem="gui": {"handled": False})
    monkeypatch.setattr(alfred, "criar_missao_a_partir_do_prompt", lambda texto: None)
    monkeypatch.setattr(alfred, "registrar_interacao_personalidade", lambda texto: None)
    monkeypatch.setattr(alfred, "_montar_system_prompt_com_personalidade", lambda: {"role": "system", "content": "sistema"})
    monkeypatch.setattr(
        alfred,
        "_resposta_ollama_direta",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("não podia chamar fallback após cancelamento")),
    )

    class OrqFake:
        def __init__(self):
            self.cancel_event = threading.Event()
            self.cancelado_id = None
            self.params = None

        def submeter_chat(self, mensagem, historico, on_chunk=None, on_done=None, origem="HUD", cancelar=None):
            self.params = {"mensagem": mensagem, "origem": origem, "cancelar": cancelar, "on_chunk": on_chunk is not None}
            tarefa_id = "TAREFA1"

            def executar():
                if on_chunk:
                    on_chunk("parcial ")
                self.cancel_event.wait(3.0)
                if on_done:
                    on_done("parcial ", 0.01, False)

            threading.Thread(target=executar, daemon=True).start()
            return tarefa_id

        def cancelar_tarefa(self, tarefa_id):
            self.cancelado_id = tarefa_id
            self.cancel_event.set()
            return True

    orq = OrqFake()
    monkeypatch.setattr(alfred, "OrquestradorMultitarefaAlfred", lambda: orq)
    flag = {"cancelar": False}
    chunks: list[str] = []

    def on_chunk(chunk):
        chunks.append(chunk)
        flag["cancelar"] = True

    resposta = alfred.responder_alfred(
        "conte uma historia",
        timeout_segundos=5.0,
        origem="voice",
        on_chunk=on_chunk,
        cancelar=lambda: flag["cancelar"],
    )
    assert resposta == "parcial"
    assert chunks == ["parcial "]
    assert orq.cancelado_id == "TAREFA1"
    assert orq.params is not None and orq.params["on_chunk"] is True and orq.params["origem"] == "PWA Remoto"


# --------------------------------------------------------------------------- #
# Fluxo residente e launcher em ambiente isolado
# --------------------------------------------------------------------------- #
def test_smoke_residente_daemon_socket_cli_diagnostico_e_launcher(monkeypatch, tmp_path):
    import app.alfred_launcher as launcher
    import diagnostico_alfred as diag

    run_dir = tmp_path / "run"
    dados = tmp_path / "dados"
    backups = tmp_path / "backups"
    dados.mkdir()
    (dados / "agenda_alfred.json").write_text(json.dumps({"lembretes": [], "rotinas": []}), encoding="utf-8")
    (dados / "runtime").mkdir()
    (dados / "runtime" / "perfil_desempenho.json").write_text('{"perfil": "padrao"}', encoding="utf-8")
    sock_path = run_dir / "alfred" / "alfred.sock"

    wrapper = tmp_path / "smoke_daemon.py"
    wrapper.write_text(
        "import sys\n"
        f"sys.path.insert(0, {str(ROOT)!r})\n"
        "import diagnostico_alfred\n"
        "diagnostico_alfred.rotacionar_logs = lambda *a, **k: []\n"
        "import app.alfred_daemon as daemon\n"
        "daemon.main()\n",
        encoding="utf-8",
    )
    env = dict(os.environ)
    for chave in list(env):
        if chave.startswith("ALFRED_"):
            env.pop(chave, None)
    env.update({
        "XDG_RUNTIME_DIR": str(run_dir),
        "ALFRED_AGENDA_FILE": str(dados / "agenda_alfred.json"),
        "ALFRED_MONITORES_FILE": str(dados / "monitores_alfred.json"),
        "ALFRED_MEMORIA_DB": str(dados / "memoria.db"),
        "ALFRED_PERFIL_FILE": str(dados / "runtime" / "perfil_desempenho.json"),
        "ALFRED_METRICAS_FILE": str(dados / "metricas.jsonl"),
        "ALFRED_DAEMON_VOICE": "0",
        "ALFRED_WAKEWORD_ENABLED": "0",
        "ALFRED_DAEMON_BG_JOBS": "0",
        "ALFRED_DAEMON_PERF": "0",
        "ALFRED_WATCHDOG_INTERVAL_S": "1",
        "PYTHONPATH": _env_pythonpath(ROOT, ROOT / "nucleo", ROOT / "servicos"),
    })
    proc = subprocess.Popen(
        [sys.executable, str(wrapper)],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        limite = time.monotonic() + 12.0
        while not sock_path.exists() and time.monotonic() < limite:
            if proc.poll() is not None:
                saida = proc.stdout.read() if proc.stdout else ""
                pytest.fail(f"daemon encerrou antes de abrir o socket: {saida}")
            time.sleep(0.05)
        assert sock_path.exists(), "socket do daemon não apareceu"

        status = _enviar_socket(sock_path, {"action": "status"})
        assert status["ok"] is True and status["agente"] == "ALFRED"
        assert status["versao"] == "v20-resilience"
        assert status["watchdog"]["ativo"] is True
        assert status["watchdog"]["componentes"]["socket"]["ok"] is True
        assert status["watchdog"]["servindo"] is True

        add = _enviar_socket(
            sock_path,
            {"action": "agenda", "operacao": "add", "texto": "revisar estudo", "quando": "2030-01-02T10:00:00"},
        )
        assert add["ok"] is True and "revisar estudo" in add["resultado"]
        lista = _enviar_socket(sock_path, {"action": "agenda", "operacao": "list"})
        assert lista["ok"] is True and "revisar estudo" in lista["resultado"]

        lembrar = _enviar_socket(
            sock_path,
            {"action": "memory", "operacao": "lembrar", "conteudo": "prefiro café sem açúcar", "escopo": "long_term"},
        )
        assert lembrar["ok"] is True and "Memória salva" in lembrar["resultado"]
        buscar = _enviar_socket(sock_path, {"action": "memory", "operacao": "buscar", "consulta": "café"})
        assert buscar["ok"] is True and "café" in buscar["resultado"]

        monkeypatch.setenv("XDG_RUNTIME_DIR", str(run_dir))
        checks = diag._verificar_daemon(dados)
        por_nome = {c["nome"]: c for c in checks}
        assert por_nome["daemon_socket"]["ok"] is True
        assert por_nome["daemon_status"]["ok"] is True
        assert por_nome["daemon_watchdog"]["ok"] is True
        assert "v20-resilience" in por_nome["daemon_status"]["detalhe"]
        assert "ativo=True" in por_nome["daemon_watchdog"]["detalhe"]

        backups.mkdir(parents=True)
        cli_env = dict(env)
        cli_env["ALFRED_DADOS_DIR"] = str(dados)
        cli_env["ALFRED_BACKUP_DIR"] = str(backups)
        backup = subprocess.run(
            [sys.executable, "-m", "app.alfredctl", "backup", "--manter", "2"],
            cwd=str(ROOT),
            env=cli_env,
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        backup_json = json.loads(backup.stdout)
        assert backup_json["ok"] is True and Path(backup_json["arquivo"]).exists()
        rest_list = subprocess.run(
            [sys.executable, "-m", "app.alfredctl", "restore", "--listar"],
            cwd=str(ROOT),
            env=cli_env,
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        assert json.loads(rest_list.stdout)["ok"] is True

        parar = _enviar_socket(sock_path, {"action": "stop"})
        assert parar["ok"] is True and parar.get("stopping") is True
        saida_proc, _ = proc.communicate(timeout=15)
        assert proc.returncode == 0
        assert "Traceback" not in (saida_proc or "")
        assert not sock_path.exists()
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)

    # Smoke do launcher sem abrir GUI nem chamar systemd real.
    monkeypatch.setattr(launcher, "ROOT", tmp_path)
    monkeypatch.setattr(launcher, "VENV", tmp_path / "python_fake")
    monkeypatch.setattr(launcher, "start_service", lambda: None)
    monkeypatch.setattr(launcher, "_ativar_janela_existente", lambda: False)
    capturado = {}

    class ProcFake:
        pid = 8765

    def popen_fake(args, **kwargs):
        capturado["args"] = args
        capturado["kwargs"] = kwargs
        return ProcFake()

    monkeypatch.setattr(launcher.subprocess, "Popen", popen_fake)
    monkeypatch.setenv("ALFRED_AUTO_VOICE_CALL", "1")
    monkeypatch.setenv("ALFRED_VOICE_ONLY", "1")
    res_launcher = launcher.open_terminal()
    assert res_launcher["ok"] is True and res_launcher["pid"] == 8765
    assert capturado["kwargs"]["env"]["ALFRED_TERMINAL_LAUNCH"] == "1"
    assert "ALFRED_AUTO_VOICE_CALL" not in capturado["kwargs"]["env"]
    assert "ALFRED_VOICE_ONLY" not in capturado["kwargs"]["env"]
    assert (tmp_path / "dados" / "runtime" / "logs" / "alfred_terminal.log").exists()
