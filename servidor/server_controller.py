import json
import os
import re
import secrets
import socket
import subprocess
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path
import psutil

# Este arquivo mora em servidor/: garante a raiz do projeto no sys.path para achar caminhos_alfred.
_RAIZ_PROJETO = Path(__file__).resolve().parent.parent
if str(_RAIZ_PROJETO) not in sys.path:
    sys.path.insert(0, str(_RAIZ_PROJETO))

import caminhos_alfred  # noqa: E402

PASTA_BASE = caminhos_alfred.PASTA_BASE
PASTA_SERVIDOR = caminhos_alfred.PASTA_SERVIDOR
PID_FILE = caminhos_alfred.PID_FILE
LOG_FILE = caminhos_alfred.LOG_SERVIDOR
STATE_FILE = caminhos_alfred.STATE_FILE
TOKEN_FILE = caminhos_alfred.PASTA_RUNTIME / ".alfred_api_token"

PALAVRAS_TOKEN = (
    "abacaxi", "abelha", "acucar", "agulha", "alface", "almofada", "amora", "anel", "areia", "arvore",
    "aviao", "azul", "baleia", "banana", "barco", "batata", "baunilha", "bicicleta", "biscoito", "bola",
    "borboleta", "brisa", "cabeca", "cadeira", "cafe", "caixa", "camelo", "caneca", "caneta", "capivara",
    "caracol", "castelo", "cavalo", "ceu", "chave", "chuva", "cidade", "coelho", "colher", "cometa",
    "computador", "coracao", "coruja", "cristal", "dado", "deserto", "diamante", "dicionario", "duna", "elefante",
    "enigma", "escada", "estrela", "fada", "farol", "feijao", "festa", "fita", "flecha", "flor",
    "foguete", "fogueira", "fonte", "formiga", "fruta", "futebol", "gafanhoto", "galho", "gato", "gelo",
    "girafa", "girassol", "gota", "grama", "guitarra", "hamster", "helice", "horta", "ilha", "ima",
    "inverno", "jacare", "janela", "jardim", "jasmim", "jipe", "joaninha", "jogo", "lago", "lamparina",
    "lapis", "leao", "leite", "lenda", "livro", "lua", "luva", "macaco", "madeira", "mala",
    "manteiga", "mapa", "martelo", "melancia", "mesa", "moeda", "moinho", "montanha", "morango", "motor",
    "muralha", "musica", "nuvem", "oceano", "oculos", "ouro", "ovelha", "paisagem", "pao", "papel",
    "paraquedas", "parque", "pato", "pedra", "peixe", "pente", "pera", "pipa", "planeta", "planta",
    "pluma", "ponte", "porta", "praia", "prato", "quadro", "queijo", "raio", "raposa", "relampago",
    "relogio", "rio", "roda", "rosa", "sabao", "sacola", "semente", "serra", "sino", "sol",
    "sonho", "sopa", "tapete", "teclado", "telhado", "tempestade", "tinta", "toalha", "tomate", "torre",
    "treno", "trigo", "tucano", "uva", "vaca", "vagalume", "vaso", "veludo", "vento", "viagem",
    "violao", "vulcao", "xadrez", "zebra", "canela", "chocolate", "amendoim", "azeitona", "pipoca", "bolacha",
)
_PALAVRAS_TOKEN_SET = frozenset(PALAVRAS_TOKEN)

DEFAULT_HOST = os.environ.get("ALFRED_HOST", "0.0.0.0").strip() or "0.0.0.0"
DEFAULT_PORT = int(os.environ.get("ALFRED_PORT", "8000"))


def _is_loopback_host(host: str) -> bool:
    alvo = (host or "").strip().lower()
    return alvo in {"127.0.0.1", "localhost", "::1"} or alvo.startswith("127.")


def normalizar_token(valor: str) -> str:
    base = unicodedata.normalize("NFKD", str(valor or ""))
    base = "".join(ch for ch in base if not unicodedata.combining(ch)).lower().strip()
    base = re.sub(r"^token(?:\s*[:=]\s*|\s+)", "", base)
    return re.sub(r"[^a-z0-9]+", "-", base).strip("-")


def _token_parece_palavras(token: str) -> bool:
    partes = normalizar_token(token).split("-")
    return len(partes) == 3 and all(parte in _PALAVRAS_TOKEN_SET for parte in partes)


def _gerar_token_palavras() -> str:
    rng = secrets.SystemRandom()
    return "-".join(rng.sample(PALAVRAS_TOKEN, 3))


def obter_api_token(criar: bool = True) -> str:
    """Retorna o token do servidor em formato de palavras simples e persistente."""
    token_env = os.environ.get("ALFRED_API_TOKEN", "").strip()
    if token_env:
        return token_env
    try:
        if TOKEN_FILE.exists():
            salvo = TOKEN_FILE.read_text(encoding="utf-8").strip()
            if _token_parece_palavras(salvo):
                try:
                    os.chmod(TOKEN_FILE, 0o600)
                except OSError:
                    pass
                return normalizar_token(salvo)
    except Exception:
        pass
    if not criar:
        return ""
    token = _gerar_token_palavras()
    try:
        TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        TOKEN_FILE.write_text(token, encoding="utf-8")
        os.chmod(TOKEN_FILE, 0o600)
    except Exception as exc:
        raise RuntimeError(f"Não foi possível persistir o token do servidor: {exc}") from exc
    return token


def preparar_ambiente_servidor(host: str, port: int, base_env: dict | None = None) -> tuple[dict, str | None]:
    env = dict(os.environ if base_env is None else base_env)
    token = (env.get("ALFRED_API_TOKEN") or "").strip()
    if not _is_loopback_host(host):
        if token and not _token_parece_palavras(token):
            return {}, "ALFRED_API_TOKEN deve conter exatamente 3 palavras aleatórias do vocabulário do servidor para acesso remoto."
        if not token:
            try:
                token = obter_api_token(criar=True)
            except Exception as exc:
                return {}, str(exc)
    if token:
        token = normalizar_token(token)
    env["ALFRED_HOST"] = host
    env["ALFRED_PORT"] = str(port)
    if token:
        env["ALFRED_API_TOKEN"] = token
    env["PYTHONOPTIMIZE"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    return env, None


def _listeners_atendem_host(listeners: list[dict], host: str) -> bool:
    if not listeners:
        return False
    ips = {str(item.get("ip") or "") for item in listeners}
    if _is_loopback_host(host):
        return any(_is_loopback_host(ip) or ip in {"0.0.0.0", "::"} for ip in ips)
    if host in {"0.0.0.0", "::", ""}:
        return any(ip in {"0.0.0.0", "::", ""} for ip in ips)
    return any(ip in {host, "0.0.0.0", "::"} for ip in ips)


def _listeners_expostos(listeners: list[dict]) -> bool:
    return any(not _is_loopback_host(str(item.get("ip") or "")) for item in listeners)


def _resolve_server_script() -> str:
    env_script = os.environ.get("ALFRED_SERVER_SCRIPT", "").strip()
    if env_script and (PASTA_SERVIDOR / env_script).exists():
        return env_script
    candidates = [
        "server_alfred_5.py",
        "server_alfred_4.py",
        "server_alfred_3.py",
        "server_alfred_2.py",
        "server_alfred.py",
    ]
    for c in candidates:
        if (PASTA_SERVIDOR / c).exists():
            return c
    return env_script or "server_alfred.py"


SERVER_SCRIPT = _resolve_server_script()


def _pythonw_path() -> Path:
    if os.name == "nt":
        for base in (PASTA_BASE / ".venv", PASTA_BASE / "venv"):
            venv_pythonw = base / "Scripts" / "pythonw.exe"
            if venv_pythonw.exists():
                return venv_pythonw
        exe_path = Path(sys.executable)
        if exe_path.name.lower() == "python.exe":
            cand = exe_path.with_name("pythonw.exe")
            if cand.exists():
                return cand
        return exe_path
    for base in (PASTA_BASE / ".venv", PASTA_BASE / "venv"):
        venv_python = base / "bin" / "python"
        if venv_python.exists():
            return venv_python
    return Path(sys.executable)


def _load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"last_action": None, "last_action_at": None, "restarts": 0}


def _save_state(state: dict) -> None:
    try:
        STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def _read_pid() -> int | None:
    if not PID_FILE.exists():
        return None
    try:
        raw = PID_FILE.read_text(encoding="utf-8").strip()
        return int(raw) if raw.isdigit() else None
    except Exception:
        return None


def _write_pid(pid: int) -> None:
    PID_FILE.write_text(str(pid), encoding="utf-8")


def _clear_pid() -> None:
    if PID_FILE.exists():
        try:
            PID_FILE.unlink()
        except Exception:
            pass


def _process_alive(pid: int | None) -> bool:
    if not pid or pid <= 0:
        return False
    try:
        p = psutil.Process(pid)
        return p.is_running() and p.status() != psutil.STATUS_ZOMBIE
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return False


def _port_listeners(port: int) -> list[dict]:
    listeners = []
    try:
        for conn in psutil.net_connections(kind="tcp"):
            if conn.laddr and conn.laddr.port == port and conn.status == psutil.CONN_LISTEN:
                proc_name = "desconhecido"
                if conn.pid:
                    try:
                        proc_name = psutil.Process(conn.pid).name()
                    except Exception:
                        pass
                listeners.append({
                    "pid": conn.pid,
                    "process": proc_name,
                    "ip": conn.laddr.ip,
                    "port": conn.laddr.port,
                })
    except Exception:
        pass
    return listeners


def _tcp_check(host: str, port: int, timeout: float = 0.8) -> bool:
    target = "127.0.0.1" if host in ("0.0.0.0", "", "::") else host
    try:
        with socket.create_connection((target, port), timeout=timeout):
            return True
    except OSError:
        return False


def _get_lan_ip() -> str | None:
    try:
        for iface, addrs in psutil.net_if_addrs().items():
            if iface.startswith(("lo", "docker", "br-", "veth", "virbr")):
                continue
            for addr in addrs:
                if addr.family == socket.AF_INET and addr.address and not addr.address.startswith("127."):
                    if iface.startswith(("wl", "en", "eth", "eno", "enp", "wlan")):
                        return addr.address
    except Exception:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except OSError:
        pass
    return None


def _montar_urls(host: str, port: int, lan_ip: str | None, tailscale_ip: str | None) -> dict:
    local = f"http://127.0.0.1:{port}"
    urls = {"local": local, "lan": "", "tailscale": ""}
    if _is_loopback_host(host):
        return urls
    if host not in {"0.0.0.0", "::", ""}:
        urls["lan"] = f"http://{host}:{port}"
    if lan_ip:
        urls["lan"] = urls["lan"] or f"http://{lan_ip}:{port}"
    if tailscale_ip:
        urls["tailscale"] = f"http://{tailscale_ip}:{port}"
    return urls


def _get_tailscale_ip() -> str | None:
    try:
        res = subprocess.run(
            ["tailscale", "ip", "-4"],
            capture_output=True,
            text=True,
            timeout=2.5,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip().splitlines()[0].strip()
    except Exception:
        pass
    return None


def get_status(host: str | None = None, port: int | None = None) -> dict:
    host = host or DEFAULT_HOST
    port = int(port or DEFAULT_PORT)
    pid = _read_pid()
    pid_alive = _process_alive(pid)
    listeners = _port_listeners(port)
    port_open = _tcp_check(host, port)
    lan_ip = _get_lan_ip()
    tailscale_ip = _get_tailscale_ip()

    if not pid_alive and pid is not None:
        _clear_pid()
        pid = None

    active_pid = pid if pid_alive else (listeners[0]["pid"] if listeners else None)
    proc_info = None
    if active_pid and _process_alive(active_pid):
        try:
            p = psutil.Process(active_pid)
            proc_info = {
                "pid": active_pid,
                "name": p.name(),
                "memory_mb": round(p.memory_info().rss / (1024 * 1024), 1),
                "cpu_percent": p.cpu_percent(interval=0.05),
                "started_at": datetime.fromtimestamp(p.create_time()).strftime("%Y-%m-%d %H:%M:%S"),
            }
        except Exception:
            pass

    bind_ok = _listeners_atendem_host(listeners, host)
    if port_open and listeners and bind_ok:
        estado = "ONLINE"
    elif pid_alive or listeners:
        estado = "INICIANDO / PARCIAL"
    else:
        estado = "OFFLINE"

    state = _load_state()
    return {
        "status": estado,
        "running": bool(port_open or pid_alive or listeners),
        "port_listening": bool(listeners),
        "tcp_reachable": port_open,
        "bind_ok": bind_ok,
        "remote_accessible": _listeners_expostos(listeners),
        "host": host,
        "port": port,
        "lan_ip": lan_ip,
        "tailscale_ip": tailscale_ip,
        "urls": _montar_urls(host, port, lan_ip, tailscale_ip),
        "server_script": SERVER_SCRIPT,
        "pid": active_pid,
        "process": proc_info,
        "listeners": listeners,
        "log_file": str(LOG_FILE),
        "last_action": state.get("last_action"),
        "last_action_at": state.get("last_action_at"),
        "restarts": state.get("restarts", 0),
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def start_server(host: str | None = None, port: int | None = None) -> dict:
    host = host or DEFAULT_HOST
    port = int(port or DEFAULT_PORT)
    current = get_status(host, port)
    precisa_reiniciar = bool(current.get("port_listening") and not current.get("bind_ok"))
    if current["status"] == "ONLINE" and not precisa_reiniciar:
        if not _is_loopback_host(host) and not os.environ.get("ALFRED_API_TOKEN", "").strip():
            if not obter_api_token(criar=False):
                precisa_reiniciar = True
        if not precisa_reiniciar:
            return {"ok": True, "message": "Servidor já está ONLINE.", "status": current}
    if precisa_reiniciar:
        stop_server(host, port)
        time.sleep(0.4)

    script_path = PASTA_SERVIDOR / SERVER_SCRIPT
    if not script_path.exists():
        return {"ok": False, "message": f"Script '{SERVER_SCRIPT}' não encontrado em {PASTA_SERVIDOR}.", "status": current}

    env, erro_env = preparar_ambiente_servidor(host, port)
    if erro_env:
        return {"ok": False, "message": erro_env, "status": current}

    pythonw = _pythonw_path()
    creationflags = 0
    if os.name == "nt":
        creationflags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW

    with open(LOG_FILE, "a", encoding="utf-8") as log_f:
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log_f.write(f"\n[{ts}] Iniciando {SERVER_SCRIPT} em {host}:{port} via {pythonw.name}...\n")
        popen_kwargs = {
            "cwd": str(PASTA_BASE),
            "env": env,
            "stdout": log_f,
            "stderr": log_f,
            "stdin": subprocess.DEVNULL,
            "close_fds": True,
        }
        if os.name == "nt":
            popen_kwargs["creationflags"] = creationflags
        else:
            popen_kwargs["start_new_session"] = True
        proc = subprocess.Popen([str(pythonw), str(script_path)], **popen_kwargs)

    _write_pid(proc.pid)

    deadline = time.time() + 10.0
    while time.time() < deadline:
        if _tcp_check(host, port, timeout=0.4):
            break
        time.sleep(0.25)

    state = _load_state()
    state["last_action"] = "START"
    state["last_action_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    _save_state(state)

    updated = get_status(host, port)
    return {
        "ok": updated["running"],
        "message": "Servidor iniciado com sucesso." if updated["running"] else "Processo disparado; verifique o log se não abrir a porta.",
        "status": updated,
    }


def _terminate_pid(pid: int, timeout: float = 5.0) -> bool:
    try:
        parent = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return True
    except psutil.AccessDenied:
        return False

    targets = []
    try:
        targets = parent.children(recursive=True)
    except Exception:
        pass
    targets.append(parent)

    for p in targets:
        try:
            p.terminate()
        except Exception:
            pass

    gone, alive = psutil.wait_procs(targets, timeout=timeout)
    for p in alive:
        try:
            p.kill()
        except Exception:
            pass

    psutil.wait_procs(alive, timeout=2.0)
    return not _process_alive(pid)


def stop_server(host: str | None = None, port: int | None = None) -> dict:
    host = host or DEFAULT_HOST
    port = int(port or DEFAULT_PORT)
    pids_to_stop = set()
    tracked_pid = _read_pid()
    if tracked_pid:
        pids_to_stop.add(tracked_pid)

    for listener in _port_listeners(port):
        if listener.get("pid"):
            pids_to_stop.add(listener["pid"])

    stopped_any = False
    errors = []

    for pid in sorted(pids_to_stop):
        if _terminate_pid(pid):
            stopped_any = True
        else:
            errors.append(f"Não foi possível encerrar PID {pid} (permissão ou processo inexistente).")

    _clear_pid()

    deadline = time.time() + 4.0
    while time.time() < deadline and _port_listeners(port):
        time.sleep(0.2)

    state = _load_state()
    state["last_action"] = "STOP"
    state["last_action_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    _save_state(state)

    with open(LOG_FILE, "a", encoding="utf-8") as log_f:
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log_f.write(f"[{ts}] Comando STOP executado (PIDs: {sorted(pids_to_stop)}).\n")

    updated = get_status(host, port)
    ok = not updated["port_listening"] and not updated["pid"]
    msg = "Servidor desligado." if ok else "Tentativa de desligamento concluída com avisos."
    if errors:
        msg += " " + " ".join(errors)

    return {"ok": ok, "stopped_any": stopped_any, "message": msg, "status": updated}


def restart_server(host: str | None = None, port: int | None = None) -> dict:
    host = host or DEFAULT_HOST
    port = int(port or DEFAULT_PORT)
    stop_res = stop_server(host, port)
    time.sleep(0.5)
    start_res = start_server(host, port)

    state = _load_state()
    state["last_action"] = "RESTART"
    state["last_action_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    state["restarts"] = int(state.get("restarts", 0)) + 1
    _save_state(state)

    return {
        "ok": start_res["ok"],
        "message": f"Restart concluído: {start_res['message']}",
        "stop": stop_res,
        "start": start_res,
        "status": get_status(host, port),
    }


def tail_log(lines: int = 50) -> str:
    if not LOG_FILE.exists():
        return "Nenhum log registrado ainda."
    try:
        content = LOG_FILE.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(content[-max(1, min(lines, 300)):])
    except Exception as e:
        return f"Erro ao ler log: {e}"


def main() -> None:
    cmd = sys.argv[1].lower() if len(sys.argv) > 1 else "status"
    if cmd == "start":
        res = start_server()
    elif cmd == "stop":
        res = stop_server()
    elif cmd == "restart":
        res = restart_server()
    elif cmd == "log":
        print(tail_log(60))
        return
    else:
        res = get_status()
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
