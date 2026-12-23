"""Percepção de tela sob demanda do ALFRED.

A captura acontece apenas quando o usuário pergunta algo relevante (não há
monitoramento contínuo). O módulo tenta, em camadas e sem quebrar quando falta
algum componente:

1. identificar a janela ativa (ignorando as próprias janelas do ALFRED);
2. capturar uma imagem nova da tela;
3. ler texto via OCR (pytesseract/tesseract), se instalado;
4. ler a aba ativa do Chrome via DevTools local (127.0.0.1:9222), se disponível;
5. descrever visualmente com um modelo de visão local, se instalado;
6. compor um resumo curto e explícito sobre o que foi (ou não) possível ler.

Depois combina esse contexto com pesquisa web e o modelo local para responder
dúvidas sobre o que está aberto na tela.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

try:
    import pytesseract  # type: ignore
except Exception:
    pytesseract = None

try:
    import ollama  # type: ignore
except Exception:
    ollama = None


def _configurar_tesseract() -> str:
    """Descobre o Tesseract do sistema ou a instalação local do ALFRED."""
    if pytesseract is None:
        return ""
    cmd = os.environ.get("ALFRED_TESSERACT_CMD", "").strip()
    if not cmd or not Path(cmd).exists():
        cmd = shutil.which("tesseract") or ""
    if not cmd:
        raiz = Path.home() / ".local" / "opt" / "alfred-tesseract"
        binario = raiz / "usr" / "bin" / "tesseract"
        wrapper = Path.home() / ".local" / "bin" / "tesseract"
        if binario.exists():
            cmd = str(binario)
            lib = raiz / "usr" / "lib" / "x86_64-linux-gnu"
            tessdata = raiz / "usr" / "share" / "tesseract-ocr" / "5" / "tessdata"
            if lib.is_dir():
                atual = os.environ.get("LD_LIBRARY_PATH", "")
                if str(lib) not in atual.split(":"):
                    os.environ["LD_LIBRARY_PATH"] = f"{lib}{':' + atual if atual else ''}"
            if tessdata.is_dir():
                os.environ.setdefault("TESSDATA_PREFIX", str(tessdata))
        elif wrapper.exists():
            cmd = str(wrapper)
    if cmd:
        try:
            pytesseract.pytesseract.tesseract_cmd = cmd
        except Exception:
            pass
    return cmd


_configurar_tesseract()


def _env_flag(nome: str, padrao: bool = True) -> bool:
    valor = os.environ.get(nome)
    if valor is None:
        return padrao
    return str(valor).strip().lower() not in {"0", "false", "nao", "não", "off"}


def _sem_acento(texto: str) -> str:
    s = unicodedata.normalize("NFKD", texto or "")
    return "".join(ch for ch in s if not unicodedata.combining(ch))


def _normalizar(texto: str) -> str:
    s = _sem_acento(texto).lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9@._:/+-]+", " ", s)).strip()


def _executar(args: list[str], timeout: float = 3.0) -> tuple[bool, str]:
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return r.returncode == 0, (r.stdout or "").strip()
    except Exception as exc:
        return False, str(exc)


def _extrair_strings_xprop(saida: str) -> list[str]:
    vals = re.findall(r'"((?:[^"\\]|\\.)*)"', saida or "")
    return [v.replace('\\"', '"').replace("\\\\", "\\").strip() for v in vals if v.strip()]


def _props_janela(wid: str) -> dict[str, Any]:
    ok, saida = _executar(["xprop", "-id", wid, "_NET_WM_NAME", "WM_NAME", "WM_CLASS", "_NET_WM_PID"], timeout=2.0)
    if not ok and not saida:
        return {"id": wid, "titulo": "", "classe": "", "pid": 0}
    titulo = ""
    classe = ""
    pid = 0
    for linha in saida.splitlines():
        if "_NET_WM_NAME" in linha or "WM_NAME" in linha:
            vals = _extrair_strings_xprop(linha)
            if vals and not titulo:
                titulo = vals[0]
        elif "WM_CLASS" in linha:
            vals = _extrair_strings_xprop(linha)
            if vals:
                classe = vals[-1]
        elif "_NET_WM_PID" in linha:
            m = re.search(r"=\s*(\d+)", linha)
            if m:
                pid = int(m.group(1))
    return {"id": wid, "titulo": re.sub(r"\s+", " ", titulo).strip(), "classe": classe.strip(), "pid": pid}


def _processo_e_alfred(pid: int) -> bool:
    if not pid:
        return False
    if pid == os.getpid():
        return True
    try:
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes().decode("utf-8", errors="ignore")
        cmd_low = cmd.replace("\x00", " ").lower()
        return any(t in cmd_low for t in ("alfred.py", "voice_overlay_alfred", "alfred_daemon"))
    except Exception:
        return False


def _eh_janela_alfred(props: dict[str, Any]) -> bool:
    if _processo_e_alfred(int(props.get("pid") or 0)):
        return True
    texto = f"{props.get('titulo', '')} {props.get('classe', '')}".lower()
    if any(t in texto for t in ("voice_overlay", "voice link", "alfred-daemon", "netrunner os")):
        return True
    if any(t in texto for t in ("alfred",)) and not any(t in texto for t in ("alfred music", "alfred music player")):
        return True
    return False


def _eh_area_trabalho(props: dict[str, Any]) -> bool:
    classe = str(props.get("classe") or "").lower()
    titulo = str(props.get("titulo") or "").lower()
    if classe in {"desktop_window", "nemo-desktop", "cinnamon", "x-cinnamon"}:
        return True
    return titulo in {"desktop", "área de trabalho", "area de trabalho"}


_FIM_TITULO_APP = re.compile(
    r"\s+[-—–|]\s+(?:Google Chrome|Google-chrome|Chromium|Chromium-browser|Mozilla Firefox|Firefox|"
    r"Brave|Brave-browser|Microsoft Edge|Visual Studio Code|Code|Codium|VSCodium)\s*$",
    re.I,
)


def limpar_titulo_janela(titulo: str, app: str = "") -> str:
    """Remove sufixos do navegador/editor mantendo o título real da página/arquivo."""
    t = re.sub(r"\s+", " ", str(titulo or "")).strip()
    for _ in range(2):
        novo = _FIM_TITULO_APP.sub("", t).strip()
        if novo == t:
            break
        t = novo
    return t or str(titulo or "").strip()


def _rotulo_app(classe: str, titulo: str) -> tuple[str, str]:
    c = str(classe or "").lower()
    if any(k in c for k in ("chrome", "chromium", "firefox", "brave", "edge")):
        return "Google Chrome" if "chrome" in c else "Navegador", "navegador"
    if c in {"code", "codium", "vscodium"} or "visual studio" in c:
        return "Visual Studio Code", "editor"
    if any(k in c for k in ("gnome-terminal", "terminal", "konsole", "xterm", "tilix")):
        return "Terminal", "terminal"
    if any(k in c for k in ("nemo", "nautilus", "thunar", "dolphin")):
        return "Gerenciador de arquivos", "arquivos"
    if any(k in c for k in ("evince", "okular", "xpdf", "pdf")):
        return "Leitor de PDF", "documento"
    if any(k in c for k in ("libreoffice", "soffice", "writer", "calc")):
        return "LibreOffice", "documento"
    if "spotify" in c:
        return "Spotify", "midia"
    if "vlc" in c:
        return "VLC", "midia"
    if "obs" in c:
        return "OBS Studio", "midia"
    if "cinnamon-settings" in c:
        return "Configurações", "sistema"
    if c:
        return classe.strip() or "Aplicativo", "outro"
    t = str(titulo or "").lower()
    if any(k in t for k in ("google chrome", "mozilla firefox")):
        return "Navegador", "navegador"
    return "Aplicativo", "outro"


def janela_ativa() -> dict[str, Any]:
    """Retorna a janela em foco (ou a mais ao topo que não seja do ALFRED)."""
    vazio = {"id": "", "titulo": "", "titulo_limpo": "", "classe": "", "app": "Desconhecido", "tipo": "outro", "pid": 0}
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return vazio

    ativa: dict[str, Any] | None = None
    if shutil.which("xprop"):
        ok, saida = _executar(["xprop", "-root", "_NET_ACTIVE_WINDOW"], timeout=2.0)
        m = re.search(r"0x[0-9a-fA-F]+", saida or "")
        if ok and m and m.group(0) not in {"0x0", "0X0"}:
            props = _props_janela(m.group(0))
            if props.get("titulo") or props.get("classe"):
                if not _eh_janela_alfred(props) and not _eh_area_trabalho(props):
                    ativa = props

    if ativa is None and shutil.which("xprop"):
        for prop in ("_NET_CLIENT_LIST_STACKING", "_NET_CLIENT_LIST"):
            ok, saida = _executar(["xprop", "-root", prop], timeout=2.0)
            if not ok:
                continue
            ids = re.findall(r"0x[0-9a-fA-F]+", saida or "")
            for wid in reversed(ids):
                props = _props_janela(wid)
                if not props.get("titulo") and not props.get("classe"):
                    continue
                if _eh_janela_alfred(props) or _eh_area_trabalho(props):
                    continue
                ativa = props
                break
            if ativa is not None:
                break

    if ativa is None and shutil.which("wmctrl"):
        ok, saida = _executar(["wmctrl", "-lp"], timeout=2.5)
        if ok:
            linhas = [l for l in saida.splitlines() if l.strip()]
            for linha in reversed(linhas):
                partes = linha.split(None, 4)
                if len(partes) < 5:
                    continue
                wid, _desk, pid_s, _host, titulo = partes
                try:
                    pid = int(pid_s)
                except Exception:
                    pid = 0
                props = {"id": wid, "titulo": titulo.strip(), "classe": "", "pid": pid}
                if _eh_janela_alfred(props) or _eh_area_trabalho(props):
                    continue
                props_wm = _props_janela(wid) if shutil.which("xprop") else {}
                if props_wm.get("classe"):
                    props["classe"] = props_wm["classe"]
                ativa = props
                break

    if ativa is None:
        return vazio

    app, tipo = _rotulo_app(str(ativa.get("classe") or ""), str(ativa.get("titulo") or ""))
    titulo_limpo = limpar_titulo_janela(str(ativa.get("titulo") or ""), app)
    return {
        "id": str(ativa.get("id") or ""),
        "titulo": str(ativa.get("titulo") or ""),
        "titulo_limpo": titulo_limpo,
        "classe": str(ativa.get("classe") or ""),
        "app": app,
        "tipo": tipo,
        "pid": int(ativa.get("pid") or 0),
    }


# --------------------------------------------------------------------------- #
# Captura de tela sob demanda
# --------------------------------------------------------------------------- #


def _pasta_capturas() -> Path:
    try:
        from acoes_desktop_alfred import _pasta_capturas as pasta
        return pasta()
    except Exception:
        base = Path(os.environ.get("ALFRED_CAPTURAS_DIR", str(Path.home() / ".alfred" / "capturas")))
        base.mkdir(parents=True, exist_ok=True)
        return base


def _limpar_capturas_contexto(pasta: Path, manter: Path) -> None:
    try:
        for arq in pasta.glob("contexto_tela_*.png"):
            if arq.resolve() == manter.resolve():
                continue
            try:
                if time.time() - arq.stat().st_mtime > 3600:
                    arq.unlink()
            except Exception:
                continue
    except Exception:
        pass


def capturar_tela_para_contexto() -> dict[str, Any]:
    """Captura uma imagem nova da tela; nunca reaproveita uma captura antiga."""
    pasta = _pasta_capturas()
    destino = pasta / f"contexto_tela_{os.getpid()}.png"
    if destino.exists():
        try:
            destino.unlink()
        except Exception:
            pass
    erro = ""
    try:
        from PIL import ImageGrab  # type: ignore
        try:
            img = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY") or None)
        except TypeError:
            img = ImageGrab.grab()
        img.convert("RGB").save(destino, format="PNG")
        if destino.exists() and destino.stat().st_size > 0:
            _limpar_capturas_contexto(pasta, destino)
            return {"ok": True, "caminho": str(destino), "erro": ""}
        erro = "ImageGrab não gerou arquivo."
    except Exception as exc:
        erro = str(exc)
    try:
        from acoes_desktop_alfred import capturar_tela
        res = str(capturar_tela(destino.name) or "")
        if destino.exists() and destino.stat().st_size > 0:
            _limpar_capturas_contexto(pasta, destino)
            return {"ok": True, "caminho": str(destino), "erro": "", "via": "fallback"}
        erro = res or erro
    except Exception as exc:
        erro = f"{erro}; fallback: {exc}".strip("; ")
    return {"ok": False, "caminho": "", "erro": erro or "captura indisponível"}


# --------------------------------------------------------------------------- #
# OCR opcional
# --------------------------------------------------------------------------- #


def ocr_disponivel() -> bool:
    return pytesseract is not None and bool(_configurar_tesseract())


def _ocr_timeout_s() -> float:
    try:
        return max(0.4, min(float(os.environ.get("ALFRED_SCREEN_OCR_TIMEOUT_S", "2.5")), 12.0))
    except Exception:
        return 2.5


def _ocr_image_to_string(img: Any, lang: str, timeout_s: float) -> str:
    try:
        return str(pytesseract.image_to_string(img, lang=lang, timeout=timeout_s) or "")
    except TypeError:
        # Compatibilidade com wrappers/fakes antigos sem o parâmetro timeout.
        return str(pytesseract.image_to_string(img, lang=lang) or "")


def extrair_texto_ocr(caminho: str) -> str:
    if not caminho or not Path(caminho).exists() or not ocr_disponivel():
        return ""
    limite = max(500, min(int(os.environ.get("ALFRED_SCREEN_OCR_MAX_CHARS", "3500")), 8000))
    lang = os.environ.get("ALFRED_OCR_LANG", "por")
    timeout_s = _ocr_timeout_s()
    texto = ""
    try:
        from PIL import Image  # type: ignore
        with Image.open(caminho) as img:
            # Escala de tela já é legível para o Tesseract; grayscale evita
            # o custo de RGB + upscale e reduz o tempo pela metade.
            img = img.convert("L")
            w, h = img.size
            if max(w, h) < 700:
                escala = min(1.5, 900.0 / max(1, max(w, h)))
                if escala > 1.15:
                    img = img.resize((int(w * escala), int(h * escala)), Image.LANCZOS)
            try:
                texto = _ocr_image_to_string(img, lang, timeout_s)
            except Exception:
                texto = ""
            if not texto.strip() and lang == "por+eng":
                try:
                    texto = _ocr_image_to_string(img, "por", timeout_s)
                except Exception:
                    texto = ""
    except Exception:
        return ""
    linhas = []
    for linha in texto.splitlines():
        limpa = re.sub(r"\s+", " ", linha).strip()
        if len(limpa) >= 2:
            linhas.append(limpa)
    saida = "\n".join(linhas).strip()
    if len(saida) > limite:
        saida = saida[:limite].rsplit(" ", 1)[0] + "…"
    return saida


# --------------------------------------------------------------------------- #
# CDP opcional do Chrome (localhost)
# --------------------------------------------------------------------------- #


def _validar_base_cdp(base: str) -> str:
    try:
        p = urllib.parse.urlsplit(base)
        if p.scheme != "http" or p.hostname not in {"127.0.0.1", "localhost", "::1"}:
            return ""
        return base.rstrip("/")
    except Exception:
        return ""


def _cdp_base_local() -> str:
    return (_cdp_bases() or [""])[0]


def _cdp_bases() -> list[str]:
    configurada = _validar_base_cdp((os.environ.get("ALFRED_SCREEN_CDP_URL") or "").strip())
    if configurada:
        return [configurada]
    bases: list[str] = ["http://127.0.0.1:9222"]
    for rel in (
        ".config/google-chrome/DevToolsActivePort",
        ".config/chromium/DevToolsActivePort",
        ".config/google-chrome-beta/DevToolsActivePort",
    ):
        try:
            arq = Path.home() / rel
            if not arq.exists():
                continue
            porta = int((arq.read_text(encoding="utf-8", errors="ignore").splitlines() or [""])[0].strip())
            if 1 <= porta <= 65535:
                base = f"http://127.0.0.1:{porta}"
                if base not in bases:
                    bases.append(base)
        except Exception:
            continue
    return bases


def listar_abas_chrome(timeout: float = 1.2) -> list[dict[str, Any]]:
    abas: list[dict[str, Any]] = []
    for base in _cdp_bases():
        try:
            with urllib.request.urlopen(base + "/json/list", timeout=timeout) as resp:
                dados = json.loads(resp.read().decode("utf-8", errors="ignore"))
        except Exception:
            continue
        if not isinstance(dados, list):
            continue
        for item in dados:
            if not isinstance(item, dict) or item.get("type") != "page":
                continue
            url = str(item.get("url") or "")
            if url.startswith(("chrome://", "chrome-extension://", "devtools://", "edge://")):
                continue
            abas.append({
                "id": str(item.get("id") or ""),
                "titulo": str(item.get("title") or ""),
                "url": url,
                "ws": str(item.get("webSocketDebuggerUrl") or ""),
            })
        if abas or dados:
            return abas
    return abas


def _ws_enviar_texto(sock: socket.socket, texto: str) -> None:
    payload = texto.encode("utf-8")
    header = bytearray([0x81])
    n = len(payload)
    if n < 126:
        header.append(0x80 | n)
    elif n < 65536:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", n))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack("!Q", n))
    mask = os.urandom(4)
    header.extend(mask)
    mascarado = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    sock.sendall(bytes(header) + mascarado)


def _ws_evaluate(ws_url: str, expressao: str, timeout: float = 2.5) -> dict[str, Any] | None:
    try:
        p = urllib.parse.urlsplit(ws_url)
        if p.scheme != "ws" or p.hostname not in {"127.0.0.1", "localhost", "::1"}:
            return None
        host = p.hostname or "127.0.0.1"
        port = p.port or 80
        path = p.path or "/"
        if p.query:
            path += "?" + p.query
        sock = socket.create_connection((host, port), timeout=timeout)
        try:
            sock.settimeout(timeout)
            key = base64.b64encode(os.urandom(16)).decode("ascii")
            req = (
                f"GET {path} HTTP/1.1\r\n"
                f"Host: {host}:{port}\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\n"
                "Sec-WebSocket-Version: 13\r\n\r\n"
            )
            sock.sendall(req.encode("ascii"))
            buf = bytearray()
            while b"\r\n\r\n" not in buf:
                chunk = sock.recv(4096)
                if not chunk:
                    return None
                buf.extend(chunk)
                if len(buf) > 65536:
                    return None
            cabecalho, resto = bytes(buf).split(b"\r\n\r\n", 1)
            if b" 101 " not in cabecalho.split(b"\r\n", 1)[0]:
                return None
            buf = bytearray(resto)

            def recv_n(n: int) -> bytes:
                while len(buf) < n:
                    chunk = sock.recv(4096)
                    if not chunk:
                        raise ConnectionError("websocket fechado")
                    buf.extend(chunk)
                out = bytes(buf[:n])
                del buf[:n]
                return out

            _ws_enviar_texto(sock, json.dumps({
                "id": 1,
                "method": "Runtime.evaluate",
                "params": {"expression": expressao, "returnByValue": True},
            }))
            deadline = time.time() + timeout
            while time.time() < deadline:
                b1, b2 = recv_n(2)
                opcode = b1 & 0x0F
                masked = bool(b2 & 0x80)
                tam = b2 & 0x7F
                if tam == 126:
                    tam = struct.unpack("!H", recv_n(2))[0]
                elif tam == 127:
                    tam = struct.unpack("!Q", recv_n(8))[0]
                if tam > 2_000_000:
                    return None
                mascara = recv_n(4) if masked else b""
                payload = recv_n(tam)
                if masked:
                    payload = bytes(b ^ mascara[i % 4] for i, b in enumerate(payload))
                if opcode == 0x8:
                    return None
                if opcode != 0x1:
                    continue
                try:
                    obj = json.loads(payload.decode("utf-8", errors="ignore"))
                except Exception:
                    continue
                if obj.get("id") != 1:
                    continue
                valor = (((obj.get("result") or {}).get("result") or {}).get("value"))
                if isinstance(valor, str):
                    try:
                        valor = json.loads(valor)
                    except Exception:
                        return {"texto": valor}
                return valor if isinstance(valor, dict) else None
            return None
        finally:
            try:
                sock.close()
            except Exception:
                pass
    except Exception:
        return None


def _pontuar_aba(aba: dict[str, Any], tokens: set[str]) -> int:
    alvo = _normalizar(f"{aba.get('titulo', '')} {aba.get('url', '')}")
    return sum(1 for t in tokens if t in alvo)


def extrair_texto_navegador(pergunta: str = "", titulo_janela: str = "") -> dict[str, Any] | None:
    """Lê título/URL/texto da aba ativa do Chrome via CDP local, se habilitado."""
    abas = listar_abas_chrome()
    if not abas:
        return None
    tokens = {t for t in re.findall(r"[a-z0-9]{3,}", _normalizar(f"{pergunta} {titulo_janela}"))}
    ordenadas = sorted(abas, key=lambda a: _pontuar_aba(a, tokens), reverse=True)
    limite = max(500, min(int(os.environ.get("ALFRED_SCREEN_PAGE_MAX_CHARS", "5000")), 12000))
    try:
        prazo_total = max(0.5, min(float(os.environ.get("ALFRED_SCREEN_CDP_DEADLINE_S", "3.0")), 10.0))
    except Exception:
        prazo_total = 3.0
    try:
        max_abas = max(1, min(int(os.environ.get("ALFRED_SCREEN_CDP_MAX_TABS", "3")), len(ordenadas)))
    except Exception:
        max_abas = min(3, len(ordenadas))
    prazo = time.monotonic() + prazo_total
    for aba in ordenadas[:max_abas]:
        restante = prazo - time.monotonic()
        if restante <= 0.15:
            break
        ws = str(aba.get("ws") or "")
        if not ws:
            continue
        expressao = (
            "JSON.stringify({title: document.title || '', url: location.href || '', "
            f"text: ((document.body && document.body.innerText) ? document.body.innerText : '').slice(0, {limite})}})"
        )
        dados = _ws_evaluate(ws, expressao, timeout=min(2.0, restante))
        if not dados:
            continue
        texto = re.sub(r"[ \t]+", " ", str(dados.get("text") or ""))
        texto = re.sub(r"\n{2,}", "\n", texto).strip()[:limite]
        return {
            "titulo": str(dados.get("title") or aba.get("titulo") or ""),
            "url": str(dados.get("url") or aba.get("url") or ""),
            "texto": texto,
        }
    return None


# --------------------------------------------------------------------------- #
# Visão opcional
# --------------------------------------------------------------------------- #


def _iniciar_em_segundo_plano(fn: Any) -> dict[str, Any]:
    caixa: dict[str, Any] = {"pronto": threading.Event(), "valor": None, "erro": None}

    def _run() -> None:
        try:
            caixa["valor"] = fn()
        except Exception as exc:
            caixa["erro"] = exc
        finally:
            caixa["pronto"].set()

    threading.Thread(target=_run, daemon=True).start()
    return caixa


def _resultado_no_prazo(caixa: dict[str, Any], prazo_mono: float) -> tuple[Any, bool]:
    if not caixa["pronto"].is_set():
        restante = prazo_mono - time.monotonic()
        if restante <= 0 or not caixa["pronto"].wait(restante):
            return None, False
    if caixa.get("erro") is not None:
        raise caixa["erro"]
    return caixa.get("valor"), True


def _descricao_visual(caminho: str, pergunta: str = "", texto_ja_extraido: str = "") -> str:
    if not caminho:
        return ""
    try:
        p = _normalizar(pergunta)
        pede_visual = any(k in p for k in ("imagem", "foto", "figura", "grafico", "desenho", "diagrama", "video", "mapa", "icone", "aparencia"))
        if texto_ja_extraido and len(texto_ja_extraido) >= 200 and not pede_visual:
            return ""
        import visao_alfred
        modelo = visao_alfred.modelo_visao_disponivel()
        if not modelo:
            return ""
        prompt = (
            "Descreva em português do Brasil, em no máximo 3 frases, o que está visível "
            "nesta captura de tela (aplicativo, elementos principais, imagens e texto relevante)."
        )
        try:
            timeout = max(0.5, min(float(os.environ.get("ALFRED_SCREEN_VISION_TIMEOUT_S", "2.5")), 12.0))
        except Exception:
            timeout = 2.5
        try:
            resp = str(visao_alfred.analisar_imagem(caminho, prompt, timeout=timeout) or "").strip()
        except TypeError:
            resp = str(visao_alfred.analisar_imagem(caminho, prompt) or "").strip()
        if not resp or resp.startswith("Erro"):
            return ""
        if ":\n" in resp:
            resp = resp.split(":\n", 1)[1].strip()
        return resp[:900]
    except Exception:
        return ""


# --------------------------------------------------------------------------- #
# Contexto composto
# --------------------------------------------------------------------------- #


def capturar_contexto_tela(pergunta: str = "", usar_visao: bool = True, capturar: bool = True) -> dict[str, Any]:
    """Captura e resume o contexto visual/textual da tela no momento da pergunta."""
    janela = janela_ativa()
    if not _env_flag("ALFRED_SCREEN_CONTEXT", True):
        return {
            "ok": False, "janela": janela, "app": janela.get("app", ""), "titulo": janela.get("titulo_limpo", ""),
            "url": "", "texto_pagina": "", "texto_ocr": "", "descricao_visual": "", "caminho_captura": "",
            "resumo": "", "limitacao": "A percepção de tela está desativada (ALFRED_SCREEN_CONTEXT=0).",
        }

    usar_visao = usar_visao and _env_flag("ALFRED_SCREEN_VISION", True)
    usar_ocr = _env_flag("ALFRED_SCREEN_OCR", True)
    try:
        limite_ctx = max(0.8, min(float(os.environ.get("ALFRED_SCREEN_CONTEXT_TIMEOUT_S", "4.0")), 15.0))
    except Exception:
        limite_ctx = 4.0
    prazo = time.monotonic() + limite_ctx
    texto_pagina = ""
    url_pagina = ""
    titulo_pagina = ""

    caixa_nav = None
    if janela.get("tipo") == "navegador" or _env_flag("ALFRED_SCREEN_CDP_FORCE", False):
        caixa_nav = _iniciar_em_segundo_plano(
            lambda: extrair_texto_navegador(pergunta, str(janela.get("titulo_limpo") or ""))
        )

    def _capturar_e_ler() -> tuple[dict[str, Any], str]:
        info = capturar_tela_para_contexto() if capturar else {"ok": False, "caminho": "", "erro": "captura desativada"}
        cam = str(info.get("caminho") or "")
        ocr_txt = extrair_texto_ocr(cam) if (usar_ocr and cam) else ""
        return info, ocr_txt

    caixa_captura = _iniciar_em_segundo_plano(_capturar_e_ler)

    if caixa_nav is not None:
        try:
            dados_nav, _ = _resultado_no_prazo(caixa_nav, prazo)
        except Exception:
            dados_nav = None
        if dados_nav:
            texto_pagina = str(dados_nav.get("texto") or "").strip()
            url_pagina = str(dados_nav.get("url") or "").strip()
            titulo_pagina = str(dados_nav.get("titulo") or "").strip()

    captura: dict[str, Any] = {"ok": False, "caminho": "", "erro": "tempo esgotado na captura"}
    texto_ocr = ""
    try:
        lido, ok_captura = _resultado_no_prazo(caixa_captura, prazo)
        if ok_captura and lido:
            captura, texto_ocr = lido
    except Exception:
        pass
    caminho = str(captura.get("caminho") or "")
    descricao = ""
    if usar_visao and caminho and prazo > time.monotonic():
        try:
            caixa_visao = _iniciar_em_segundo_plano(
                lambda: _descricao_visual(caminho, pergunta, texto_pagina or texto_ocr)
            )
            valor_visao, _ = _resultado_no_prazo(caixa_visao, prazo)
            descricao = str(valor_visao or "")
        except Exception:
            descricao = ""

    titulo = titulo_pagina or str(janela.get("titulo_limpo") or "")
    app = str(janela.get("app") or "Aplicativo")
    partes: list[str] = []
    if titulo or janela.get("classe"):
        partes.append(f"Janela ativa: {titulo or '(sem título)'} (aplicativo: {app}).")
    if url_pagina:
        partes.append(f"URL da página: {url_pagina}")
    if texto_pagina:
        partes.append("Texto visível da página (extraído do navegador):\n" + texto_pagina[:4500])
        if texto_ocr and len(texto_pagina) < 300 and texto_ocr not in texto_pagina:
            partes.append("Texto adicional identificado por OCR:\n" + texto_ocr[:1200])
    elif texto_ocr:
        partes.append("Texto identificado na tela (OCR):\n" + texto_ocr[:3200])
    if descricao:
        partes.append("Descrição visual da tela: " + descricao)

    limitacao = ""
    if not (texto_pagina or texto_ocr or descricao):
        if janela.get("titulo") and not janela.get("id"):
            limitacao = "Não consegui acessar a tela atual; tenho apenas informações do ambiente."
        elif janela.get("id"):
            dica = ""
            if janela.get("tipo") == "navegador":
                dica = (
                    " Para ler o conteúdo de uma aba do Chrome, inicie-o com --remote-debugging-port=9222 "
                    "(em perfil dedicado) ou instale tesseract/pytesseract."
                )
            limitacao = (
                "Não consegui ler o texto interno da janela (OCR, depuração do navegador ou modelo de visão "
                "indisponíveis). Tenho apenas o título e o aplicativo da janela ativa." + dica
            )
        elif caminho:
            limitacao = "Capturei a tela, mas não identifiquei a janela ativa nem consegui ler texto legível."
        else:
            limitacao = "Não consegui capturar a tela nem identificar a janela ativa."
        if limitacao:
            partes.append("Limitação: " + limitacao)

    resumo = "\n\n".join(partes).strip()
    limite_resumo = max(1200, min(int(os.environ.get("ALFRED_SCREEN_CONTEXT_MAX_CHARS", "4800")), 9000))
    if len(resumo) > limite_resumo:
        resumo = resumo[:limite_resumo].rsplit(" ", 1)[0] + "…"

    ok = bool(janela.get("id") or texto_pagina or texto_ocr or descricao or caminho)
    return {
        "ok": ok,
        "janela": janela,
        "app": app,
        "titulo": titulo,
        "url": url_pagina,
        "texto_pagina": texto_pagina,
        "texto_ocr": texto_ocr,
        "descricao_visual": descricao,
        "caminho_captura": caminho,
        "resumo": resumo,
        "limitacao": limitacao,
    }


# --------------------------------------------------------------------------- #
# Intenção de olhar a tela
# --------------------------------------------------------------------------- #

_GATILHOS_EXPLICITOS = (
    "minha tela", "na tela", "nesta tela", "nessa tela", "na tela atual", "tela atual",
    "janela ativa", "janela aberta", "aba aberta", "aba do chrome", "no chrome", "do chrome",
    "o que estou vendo", "o que eu estou vendo", "o que estou lendo", "o que eu estou lendo",
    "olha aqui", "olha isso", "olhe aqui", "olhe isso", "olhe esse texto", "olha esse texto",
    "olha pra isso", "olha para isso", "olhe pra isso", "olhe para isso", "olha ai",
    "verifica isso", "verifique isso", "confere isso", "confira isso",
    "verifica esse texto", "verifique esse texto", "verifica este texto", "verifique este texto",
    "analisa isso", "analisa o que", "me ajuda com isso",
    "me explica isso", "o que significa isso", "o que e isso", "que erro e esse", "qual o erro",
    "o que esta aberto", "o que tem aberto", "le essa pagina", "leia essa pagina", "ler essa pagina",
    "resume essa pagina", "resuma essa pagina", "traduz essa pagina", "traduza essa pagina",
    "captura de tela", "print da tela",
)

_GATILHOS_DUVIDA = (
    "duvida", "nao entendi", "me explica", "me explique", "explica", "explique", "como funciona",
    "como resolver", "como resolve", "como faco", "como fazer", "qual a resposta", "me ajuda",
    "nao sei", "resolver", "exercicio", "questao", "resumo", "resumir", "traduz", "traduzir",
    "corrige", "corrigir", "revisa", "revisar", "analisa", "analisar",
)


def precisa_contexto_tela(texto: str, origem: str = "gui") -> bool:
    """Decide se a fala atual se beneficia de olhar a tela agora."""
    if not _env_flag("ALFRED_SCREEN_CONTEXT", True):
        return False
    n = _normalizar(texto)
    if not n:
        return False
    if any(g in n for g in _GATILHOS_EXPLICITOS):
        return True
    if any(g in n for g in _GATILHOS_DUVIDA):
        janela = janela_ativa()
        return janela.get("tipo") in {"navegador", "editor", "documento"}
    return False


# --------------------------------------------------------------------------- #
# Resposta sobre a tela (tela + web + modelo local)
# --------------------------------------------------------------------------- #

_PALAVRAS_GENERICAS = {
    "isso", "isto", "aqui", "ali", "tela", "minha", "janela", "aberta", "aberto", "aba", "chrome",
    "navegador", "pagina", "conteudo", "texto", "explica", "explique", "explicar", "significa",
    "significado", "o", "que", "e", "me", "ajuda", "ajude", "duvida", "estou", "vendo", "lendo",
    "estudando", "sobre", "disso", "dessa", "desse", "desta", "deste", "nessa", "nesta", "neste",
    "nesse", "ve", "olha", "olhe", "olhar", "analisa", "analise", "analisar", "leia", "ler", "ver",
    "verifica", "verifique", "verificar", "confere", "confira", "texto", "pode", "como", "porque",
    "por", "qual", "quem", "quando", "onde", "uma", "um", "de", "do", "da", "em", "no", "na", "para",
    "com", "aqui",
}


def _consulta_para_pesquisa(pergunta: str, ctx: dict[str, Any]) -> str:
    t = str(pergunta or "").strip()
    t = re.sub(
        r"^\s*(?:(?:ola|oi|ei)\s*[,: ]*\s*)?(?:alfred\s*[,:;!.-]*\s*)?",
        "",
        t,
        flags=re.I,
    )
    t = re.sub(
        r"^\s*(?:olha|olhe|olhar|analisa|analise|analisar|ve|ver|veja|leia|ler|le)\s+"
        r"(?:a\s+|minha\s+|na\s+|o que\s+(?:esta|tem)\s+na\s+)?(?:minha\s+)?(?:tela|janela)\s*(?:e\s+|,)?",
        "",
        t,
        flags=re.I,
    )
    t = re.sub(
        r"^\s*(?:olha|olhe|olhar|verifica|verifique|verificar|confere|confira)\s+"
        r"(?:isso|isto|aqui|esse texto|este texto|o texto|pra isso|para isso)"
        r"(?:\s+na\s+(?:minha\s+)?tela)?\s*(?:e\s+|,)?",
        "",
        t,
        flags=re.I,
    )
    t = re.sub(
        r"^\s*(?:na|da|nessa|nesta|sobre a)\s+(?:minha\s+|atual\s+)?(?:tela|janela|aba|pagina)(?:\s+aberta)?\s*(?:e\s+|,)?",
        "",
        t,
        flags=re.I,
    )
    t = re.sub(
        r"\b(?:na minha tela|da minha tela|na tela|nesta tela|nessa tela|na aba aberta|aba do chrome|"
        r"no chrome|do chrome|aqui na tela|na pagina aberta|nesta pagina|nessa pagina)\b",
        " ",
        t,
        flags=re.I,
    )
    t = re.sub(r"\s+(?:sobre\s+)?(?:isso|disso|dessa pagina|desta pagina)\s*[?.!]*$", "", t, flags=re.I)
    try:
        from roteador_capacidades import extrair_consulta_pesquisa
        t = extrair_consulta_pesquisa(t)
    except Exception:
        t = re.sub(
            r"^(?:pesquise|pesquisar|pesquisa|busque|buscar|procure|procurar|investigue|investigar|"
            r"me\s+explique|explique|me\s+explica|explica)\s+(?:sobre\s+|a\s+respeito\s+de\s+)?",
            "",
            t,
            flags=re.I,
        )
    t = re.sub(r"\s+", " ", t).strip(" .,:;-?!")
    tokens = [tok for tok in re.findall(r"[a-z0-9]{3,}", _normalizar(t)) if tok not in _PALAVRAS_GENERICAS]
    if tokens:
        return t[:220]
    titulo = str(ctx.get("titulo") or "").strip()
    tokens_titulo = [tok for tok in re.findall(r"[a-z0-9]{3,}", _normalizar(titulo)) if tok not in _PALAVRAS_GENERICAS]
    if tokens_titulo:
        return titulo[:220]
    texto = str(ctx.get("texto_pagina") or ctx.get("texto_ocr") or "").strip()
    if texto:
        primeira = re.split(r"(?<=[.!?])\s+|\n", texto)
        for frase in primeira[:8]:
            frase = re.sub(r"\s+", " ", frase).strip()
            if len(frase) >= 20:
                return frase[:200]
    return ""


def _quer_pesquisa_web(pergunta: str, ctx: dict[str, Any]) -> bool:
    n = _normalizar(pergunta)
    if any(k in n for k in ("pesquis", "internet", "na web", "google", "procura", "buscar", "busque", "fontes", "atualiz", "noticia")):
        return True
    if any(k in n for k in ("o que tem na tela", "o que esta na tela", "leia a tela", "ler a tela", "descreva a tela", "resuma a tela", "o que estou vendo", "o que eu estou vendo")):
        return False
    if not (ctx.get("titulo") or ctx.get("texto_pagina") or ctx.get("texto_ocr")):
        return False
    if not _env_flag("ALFRED_SCREEN_WEB_RESEARCH", True):
        return False
    pistas_pergunta = ("o que", "como", "por que", "porque", "qual", "quais", "quem", "quando", "onde",
                       "explique", "explica", "diferenca", "significa", "resolva", "resolver", "entendi", "duvida")
    return any(k in n for k in pistas_pergunta) or "?" in str(pergunta or "")


def _pergunta_pede_so_tela(pergunta: str) -> bool:
    n = _normalizar(pergunta)
    return any(k in n for k in (
        "o que tem na tela", "o que esta na tela", "leia a tela", "ler a tela", "descreva a tela",
        "descrever a tela", "o que estou vendo", "o que eu estou vendo", "resuma a tela",
    ))


def _resposta_extrativa_tela(pergunta: str, ctx: dict[str, Any], para_voz: bool) -> str:
    app = ctx.get("app") or "Aplicativo"
    titulo = str(ctx.get("titulo") or "").strip()
    texto = str(ctx.get("texto_pagina") or ctx.get("texto_ocr") or "").strip()
    descricao = str(ctx.get("descricao_visual") or "").strip()
    if texto:
        trecho = ""
        try:
            from internet_alfred import extrair_trechos_relevantes
            trecho = extrair_trechos_relevantes(texto, f"{pergunta} {titulo}", max_chars=520 if para_voz else 900, max_frases=3)
        except Exception:
            trecho = ""
        if not trecho:
            trecho = re.sub(r"\s+", " ", texto)[: (480 if para_voz else 800)]
        base = f"Na janela {app}" + (f" ({titulo})" if titulo else "") + f", o texto visível indica: {trecho}"
        return base
    if descricao:
        return f"Na tela, vejo o seguinte: {descricao}"
    if titulo:
        return (
            f"Consigo ver que a janela ativa é {titulo}, no aplicativo {app}, mas não consegui ler o "
            "conteúdo interno dela agora. Para eu analisar o texto, instale o OCR (tesseract e pytesseract) "
            "ou um modelo de visão local."
        )
    return "Não consegui identificar uma janela ativa legível na sua tela agora."


def _tem_conteudo_legivel_tela(ctx: dict[str, Any]) -> bool:
    return any(
        str(ctx.get(chave) or "").strip()
        for chave in ("texto_pagina", "texto_ocr", "descricao_visual")
    )


def _chat_sintese_tela(para_voz: bool, **kwargs) -> Any:
    padrao = "12" if para_voz else "25"
    try:
        timeout = max(1.0, min(float(os.environ.get("ALFRED_SCREEN_LLM_TIMEOUT_S", padrao)), 120.0))
    except Exception:
        timeout = float(padrao)
    cliente = None
    if hasattr(ollama, "Client"):
        try:
            cliente = ollama.Client(timeout=timeout)
        except Exception:
            cliente = None
    if cliente is not None:
        return cliente.chat(**kwargs)
    return ollama.chat(**kwargs)


def _sintetizar_resposta_tela(pergunta: str, ctx: dict[str, Any], para_voz: bool = False) -> str:
    resumo = str(ctx.get("resumo") or "").strip()
    if not resumo or not _tem_conteudo_legivel_tela(ctx):
        return _resposta_extrativa_tela(pergunta, ctx, para_voz)
    resposta_llm = ""
    if ollama is not None:
        try:
            from pesquisa_web_alfred import _limpar_resposta_voz, resolver_modelo_estudo
            limite_palavras = 110 if para_voz else 220
            prompt = (
                f"Pergunta do usuário: {pergunta or 'O que está na minha tela?'}\n"
                f"Responda em português do Brasil em no máximo {limite_palavras} palavras.\n"
                "Regras obrigatórias:\n"
                "- Use o contexto da tela abaixo como fonte principal.\n"
                "- Se o contexto não contiver a informação necessária, diga exatamente o que conseguiu ver e o que não conseguiu ler; não invente.\n"
                "- Se a pergunta pedir algo que depende de conhecimento externo, explique brevemente o que a tela mostra e o que não está visível.\n"
                "- Seja direto, em linguagem natural, sem markdown pesado.\n"
                + ("- Como a resposta será falada, use frases curtas.\n" if para_voz else "")
                + f"\nCONTEXTO DA TELA:\n{resumo[:3800]}"
            )
            resp = _chat_sintese_tela(
                para_voz,
                model=resolver_modelo_estudo(),
                messages=[
                    {"role": "system", "content": "Você é o ALFRED, assistente local preciso e honesto. Responda em pt-BR sobre o que é visível na tela."},
                    {"role": "user", "content": prompt},
                ],
                options={
                    "temperature": 0.12,
                    "num_ctx": int(os.environ.get("ALFRED_NUM_CTX", "4096")),
                    "num_predict": 200 if para_voz else 320,
                },
                keep_alive=os.environ.get("ALFRED_ESTUDO_KEEP_ALIVE", "30m"),
            )
            msg = resp.get("message", {}) if isinstance(resp, dict) else getattr(resp, "message", {})
            texto = msg.get("content", "") if isinstance(msg, dict) else getattr(msg, "content", "")
            resposta_llm = str(texto or "").strip()
            if resposta_llm and para_voz:
                resposta_llm = _limpar_resposta_voz(resposta_llm)
        except Exception:
            resposta_llm = ""
    if resposta_llm:
        return resposta_llm[:1200] if para_voz else resposta_llm
    return _resposta_extrativa_tela(pergunta, ctx, para_voz)


def responder_sobre_tela(pergunta: str, origem: str = "voice", para_voz: bool | None = None) -> str:
    """Olha a tela agora, pesquisa na web quando ajuda e devolve resposta curta e precisa."""
    voz = (origem == "voice") if para_voz is None else bool(para_voz)
    inicio = time.monotonic()
    padrao_total = "18" if voz else "40"
    try:
        total_s = max(0.5, min(float(os.environ.get("ALFRED_SCREEN_RESPONSE_TIMEOUT_S", padrao_total)), 120.0))
    except Exception:
        total_s = float(padrao_total)
    prazo_total = inicio + total_s

    ctx = capturar_contexto_tela(pergunta)
    if not ctx.get("ok"):
        lim = ctx.get("limitacao") or "Não consegui capturar a tela agora."
        return f"Não consegui acessar a sua tela: {lim}"

    resumo = str(ctx.get("resumo") or "").strip()
    if _quer_pesquisa_web(pergunta, ctx) and not _pergunta_pede_so_tela(pergunta):
        consulta = _consulta_para_pesquisa(pergunta, ctx)
        if consulta and prazo_total > time.monotonic():
            padrao_web = "9" if voz else "16"
            try:
                web_s = max(0.3, min(float(os.environ.get("ALFRED_SCREEN_WEB_TIMEOUT_S", padrao_web)), 60.0))
            except Exception:
                web_s = float(padrao_web)
            prazo_web = min(prazo_total, time.monotonic() + web_s)
            try:
                from pesquisa_web_alfred import responder_pesquisa_web

                def _pesquisar() -> str:
                    return str(responder_pesquisa_web(consulta, contexto_extra=resumo, para_voz=voz) or "").strip()

                caixa_web = _iniciar_em_segundo_plano(_pesquisar)
                resultado_web, concluiu = _resultado_no_prazo(caixa_web, prazo_web)
                resp = str(resultado_web or "").strip() if concluiu else ""
                if resp and not resp.startswith("Não consegui consultar a web agora") and "Não encontrei resultados suficientes" not in resp:
                    if not voz and (ctx.get("titulo") or ctx.get("texto_pagina")):
                        resp = f"Considerei a tela ativa ({ctx.get('app')}: {ctx.get('titulo')}).\n\n{resp}"
                    return resp
            except Exception:
                pass

    if prazo_total <= time.monotonic():
        return _resposta_extrativa_tela(pergunta, ctx, voz)
    try:
        caixa_sintese = _iniciar_em_segundo_plano(lambda: _sintetizar_resposta_tela(pergunta, ctx, para_voz=voz))
        resultado_sintese, concluiu = _resultado_no_prazo(caixa_sintese, prazo_total)
        if concluiu and resultado_sintese:
            return str(resultado_sintese)
    except Exception:
        pass
    return _resposta_extrativa_tela(pergunta, ctx, voz)


__all__ = [
    "janela_ativa",
    "limpar_titulo_janela",
    "capturar_tela_para_contexto",
    "ocr_disponivel",
    "extrair_texto_ocr",
    "listar_abas_chrome",
    "extrair_texto_navegador",
    "capturar_contexto_tela",
    "precisa_contexto_tela",
    "responder_sobre_tela",
]
