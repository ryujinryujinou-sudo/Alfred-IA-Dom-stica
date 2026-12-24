"""Ações práticas de desktop para o ALFRED: apps, URLs, volume e captura de tela."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import caminhos_alfred as _cam


def _pasta_capturas() -> Path:
    base = Path(os.environ.get("ALFRED_CAPTURAS_DIR", str(_cam.PASTA_RUNTIME / "capturas")))
    base.mkdir(parents=True, exist_ok=True)
    return base


def listar_aplicativos_sistema(filtro: str = "") -> str:
    """Lista aplicativos desktop instalados (opcionalmente filtrando por nome)."""
    try:
        from app_launcher_alfred import listar_aplicativos
        apps = listar_aplicativos((filtro or "").strip())
    except Exception as exc:
        return f"ERRO ao listar aplicativos: {exc}"
    if not apps:
        return f"Nenhum aplicativo encontrado para '{filtro}'." if filtro else "Nenhum aplicativo encontrado."
    linhas = [f"Aplicativos disponíveis ({len(apps)}" + (f", filtro '{filtro}'" if filtro else "") + "):"]
    for app in apps[:60]:
        linhas.append(f"- {app.get('nome', '?')} [{Path(str(app.get('desktop') or '')).stem}]")
    if len(apps) > 60:
        linhas.append(f"... e mais {len(apps) - 60}.")
    return "\n".join(linhas)


def abrir_aplicativo_sistema(nome: str) -> str:
    """Abre um aplicativo do sistema pelo nome ou alias."""
    q = (nome or "").strip()
    if not q:
        return "ERRO: informe o nome do aplicativo."
    try:
        from app_launcher_alfred import abrir_aplicativo
        res = abrir_aplicativo(q)
    except Exception as exc:
        return f"ERRO ao abrir aplicativo '{q}': {exc}"
    if not res.get("ok"):
        return f"ERRO: {res.get('erro') or 'não foi possível abrir o aplicativo.'}"
    rotulo = res.get("nome") or res.get("aplicativo") or q
    return f"Aplicativo aberto: {rotulo} (modo={res.get('modo', '?')}, pid={res.get('pid', '?')})."


def abrir_url_sistema(url: str) -> str:
    """Abre uma URL no navegador padrão do sistema."""
    try:
        from app_launcher_alfred import abrir_url
        res = abrir_url(url)
    except Exception as exc:
        return f"ERRO ao abrir URL: {exc}"
    if not res.get("ok"):
        return f"ERRO: {res.get('erro') or 'URL inválida.'}"
    return f"URL aberta no navegador padrão: {res.get('url', url)}"


def _executar(args: list[str], timeout: int = 6) -> tuple[bool, str]:
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        saida = ((r.stdout or "") + (" " + r.stderr if r.stderr else "")).strip()
        return r.returncode == 0, saida
    except Exception as exc:
        return False, str(exc)


def _status_volume(tool: str) -> str:
    if tool == "wpctl":
        ok, saida = _executar(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
        if not ok:
            return ""
        m = re.search(r"Volume:\s*([0-9.]+)", saida)
        if not m:
            return saida
        pct = int(round(float(m.group(1)) * 100))
        if "[MUTED]" in saida:
            return f"Volume: {pct}% (mudo)"
        return f"Volume: {pct}%"
    if tool == "pactl":
        ok, saida = _executar(["pactl", "get-sink-volume", "@DEFAULT_SINK@"])
        if not ok:
            return ""
        m = re.search(r"(\d+)%", saida)
        _, mute_saida = _executar(["pactl", "get-sink-mute", "@DEFAULT_SINK@"])
        pct = f"Volume: {m.group(1)}%" if m else saida
        if "yes" in mute_saida.lower():
            pct += " (mudo)"
        return pct
    if tool == "amixer":
        ok, saida = _executar(["amixer", "-D", "pulse", "get", "Master"])
        if not ok:
            return ""
        m = re.search(r"\[(\d+)%\]", saida)
        return f"Volume: {m.group(1)}%" if m else saida
    return ""


def _status_volume_macos() -> str:
    ok, saida = _executar(["osascript", "-e", "output volume of (get volume settings)"])
    if not ok or not saida.strip():
        return ""
    m = re.search(r"(\d+)", saida)
    if not m:
        return ""
    status = f"Volume: {m.group(1)}%"
    ok_mute, mute = _executar(["osascript", "-e", "output muted of (get volume settings)"])
    if ok_mute and mute.strip().lower() == "true":
        status += " (mudo)"
    return status


def _controlar_volume_macos(acao_eff: str, valor_int: int, passo: int) -> str:
    if acao_eff == "estado":
        return _status_volume_macos() or "ERRO: não foi possível consultar o volume do sistema."
    if acao_eff == "aumentar":
        script = f"set volume output volume ((output volume of (get volume settings)) + {passo})"
    elif acao_eff == "diminuir":
        script = f"set volume output volume ((output volume of (get volume settings)) - {passo})"
    elif acao_eff == "definir":
        script = f"set volume output volume {valor_int}"
    else:
        script = "set volume output muted not (output muted of (get volume settings))"
    ok, saida = _executar(["osascript", "-e", script])
    if not ok:
        return f"ERRO ao controlar volume via osascript: {saida[:180]}"
    rotulo = {
        "aumentar": f"Volume aumentado em {passo}%",
        "diminuir": f"Volume diminuído em {passo}%",
        "definir": f"Volume definido em {valor_int}%",
        "mudo": "Mudo alternado",
    }[acao_eff]
    return f"{rotulo} (macOS). {_status_volume_macos()}".strip()


def _controlar_volume_windows(acao_eff: str, valor_int: int, passo: int) -> str:
    nircmd = shutil.which("nircmd") or shutil.which("nircmd.exe")
    if nircmd:
        if acao_eff == "estado":
            return "Volume: controle do Windows via nircmd (estado exato indisponível)."
        if acao_eff == "aumentar":
            args = [nircmd, "changesysvolume", str(int(65535 * passo / 100))]
        elif acao_eff == "diminuir":
            args = [nircmd, "changesysvolume", str(-int(65535 * passo / 100))]
        elif acao_eff == "definir":
            args = [nircmd, "setsysvolume", str(int(65535 * valor_int / 100))]
        else:
            args = [nircmd, "mutesysvolume", "2"]
        ok, saida = _executar(args)
        if not ok:
            return f"ERRO ao controlar volume via nircmd: {saida[:180]}"
        rotulo = {
            "aumentar": f"Volume aumentado em {passo}%",
            "diminuir": f"Volume diminuído em {passo}%",
            "definir": f"Volume definido em {valor_int}%",
            "mudo": "Mudo alternado",
        }[acao_eff]
        return f"{rotulo} (Windows/nircmd)."
    if acao_eff == "estado":
        return "Volume: controle do Windows (estado exato indisponível sem nircmd)."
    if acao_eff == "definir":
        return "ERRO: no Windows, volume absoluto exige nircmd; use aumentar, diminuir ou mudo."
    tecla = {"aumentar": 175, "diminuir": 174, "mudo": 173}[acao_eff]
    repeticoes = passo if acao_eff in ("aumentar", "diminuir") else 1
    script = f"$w=New-Object -ComObject WScript.Shell; 1..{repeticoes}|%{{$w.SendKeys([char]{tecla})}}"
    powershell = shutil.which("powershell") or shutil.which("powershell.exe") or "powershell"
    ok, saida = _executar([powershell, "-NoProfile", "-Command", script])
    if not ok:
        return f"ERRO ao controlar volume no Windows: {saida[:180]}"
    rotulo = {
        "aumentar": f"Volume aumentado em {passo}%",
        "diminuir": f"Volume diminuído em {passo}%",
        "mudo": "Mudo alternado",
    }[acao_eff]
    return f"{rotulo} (Windows)."


def controlar_volume(acao: str = "estado", valor: int = 0) -> str:
    """Controla o volume do sistema: estado, aumentar, diminuir, definir ou mudo."""
    acao_norm = (acao or "estado").strip().lower()
    mapa = {
        "aumentar": "aumentar", "subir": "aumentar", "up": "aumentar", "mais": "aumentar",
        "diminuir": "diminuir", "abaixar": "diminuir", "descer": "diminuir", "down": "diminuir", "menos": "diminuir",
        "mudo": "mudo", "mutar": "mudo", "mute": "mudo", "alternar_mudo": "mudo", "toggle": "mudo",
        "definir": "definir", "set": "definir", "ajustar": "definir",
        "estado": "estado", "status": "estado", "consultar": "estado",
    }
    acao_eff = mapa.get(acao_norm)
    if not acao_eff:
        return "ERRO: ação inválida. Use estado, aumentar, diminuir, definir ou mudo."
    try:
        valor_int = int(valor or 0)
    except (TypeError, ValueError):
        return "ERRO: valor de volume inválido."
    if acao_eff == "definir" and not (0 <= valor_int <= 100):
        return "ERRO: para definir o volume informe valor entre 0 e 100."
    passo = valor_int if valor_int > 0 else 5
    passo = max(1, min(passo, 50))

    tool = ""
    for candidato in ("wpctl", "pactl", "amixer"):
        if shutil.which(candidato):
            tool = candidato
            break
    if not tool:
        if sys.platform == "darwin" and shutil.which("osascript"):
            return _controlar_volume_macos(acao_eff, valor_int, passo)
        if os.name == "nt" or sys.platform == "win32":
            return _controlar_volume_windows(acao_eff, valor_int, passo)
        return "ERRO: nenhum utilitário de áudio disponível (wpctl, pactl ou amixer)."

    if acao_eff == "estado":
        status = _status_volume(tool)
        return status or "ERRO: não foi possível consultar o volume do sistema."

    args: list[str]
    if tool == "wpctl":
        if acao_eff == "aumentar":
            args = ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{passo}%+"]
        elif acao_eff == "diminuir":
            args = ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{passo}%-"]
        elif acao_eff == "definir":
            args = ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{valor_int / 100:.2f}"]
        else:
            args = ["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"]
    elif tool == "pactl":
        if acao_eff == "aumentar":
            args = ["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"+{passo}%"]
        elif acao_eff == "diminuir":
            args = ["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"-{passo}%"]
        elif acao_eff == "definir":
            args = ["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{valor_int}%"]
        else:
            args = ["pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle"]
    else:
        if acao_eff == "aumentar":
            args = ["amixer", "-D", "pulse", "sset", "Master", f"{passo}%+"]
        elif acao_eff == "diminuir":
            args = ["amixer", "-D", "pulse", "sset", "Master", f"{passo}%-"]
        elif acao_eff == "definir":
            args = ["amixer", "-D", "pulse", "sset", "Master", f"{valor_int}%"]
        else:
            args = ["amixer", "-D", "pulse", "sset", "Master", "toggle"]

    ok, saida = _executar(args)
    if not ok:
        return f"ERRO ao controlar volume via {tool}: {saida[:180]}"
    status = _status_volume(tool)
    rotulo = {
        "aumentar": f"Volume aumentado em {passo}%",
        "diminuir": f"Volume diminuído em {passo}%",
        "definir": f"Volume definido em {valor_int}%",
        "mudo": "Mudo alternado",
    }[acao_eff]
    return f"{rotulo} ({tool}). {status}".strip()


def capturar_tela(nome_arquivo: str = "") -> str:
    """Captura a tela atual e salva uma imagem PNG em dados/runtime/capturas."""
    pasta = _pasta_capturas()
    nome = os.path.basename((nome_arquivo or "").strip())
    nome = re.sub(r"[^0-9A-Za-z._-]+", "_", nome)
    if nome and not nome.lower().endswith(".png"):
        nome += ".png"
    if not nome:
        nome = f"captura_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
    destino = (pasta / nome).resolve()
    try:
        destino.relative_to(pasta.resolve())
    except ValueError:
        return "ERRO: nome de arquivo inválido para captura."

    ferramentas = [
        ("gnome-screenshot", lambda p: ["gnome-screenshot", "-f", str(p)]),
        ("scrot", lambda p: ["scrot", str(p)]),
        ("import", lambda p: ["import", "-window", "root", str(p)]),
        ("grim", lambda p: ["grim", str(p)]),
        ("screencapture", lambda p: ["screencapture", "-x", str(p)]),
    ]
    for binario, montar in ferramentas:
        if not shutil.which(binario):
            continue
        ok, saida = _executar(montar(destino), timeout=15)
        if ok and destino.exists() and destino.stat().st_size > 0:
            return f"Captura de tela salva em: {destino}"
        if ok:
            continue
        return f"ERRO ao capturar tela com {binario}: {saida[:180]}"
    if os.name == "nt" or sys.platform in ("darwin", "win32"):
        try:
            from PIL import ImageGrab
            img = ImageGrab.grab()
            img.save(destino, "PNG")
            if destino.exists() and destino.stat().st_size > 0:
                return f"Captura de tela salva em: {destino}"
        except Exception as exc:
            return f"ERRO ao capturar tela via Pillow: {exc}"
    return "ERRO: nenhuma ferramenta de captura disponível (gnome-screenshot, scrot, import, grim ou screencapture)."


def _anotar_imagem(origem: str | Path, texto: str, destino: str | Path | None = None) -> str:
    """Desenha uma faixa de anotação discreta na paleta NETRUNNER sobre a captura."""
    from PIL import Image, ImageDraw, ImageFont

    img = Image.open(origem).convert("RGB")
    largura, altura = img.size
    texto_limpo = " ".join(str(texto or "Anotação ALFRED").split())[:180] or "Anotação ALFRED"
    faixa = max(46, min(110, int(altura * 0.11)))
    draw = ImageDraw.Draw(img, "RGBA")
    draw.rectangle([0, altura - faixa, largura, altura], fill=(7, 1, 4, 225))
    draw.line([(0, altura - faixa), (largura, altura - faixa)], fill=(197, 0, 60, 255), width=2)
    fonte = None
    for nome in ("DejaVuSansMono.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"):
        try:
            fonte = ImageFont.truetype(nome, max(14, faixa // 3))
            break
        except Exception:
            continue
    if fonte is None:
        fonte = ImageFont.load_default()
    # Ajusta o texto para caber na largura disponível.
    while len(texto_limpo) > 4:
        caixa = draw.textbbox((0, 0), texto_limpo, font=fonte)
        if (caixa[2] - caixa[0]) <= largura - 28:
            break
        texto_limpo = texto_limpo[:-2].rstrip()
    if len(texto_limpo) != len(" ".join(str(texto or "Anotação ALFRED").split())[:180]):
        texto_limpo += "…"
    draw.text((14, altura - faixa + max(8, (faixa - 16) // 2)), texto_limpo, fill=(85, 234, 212, 255), font=fonte)
    alvo = Path(destino) if destino else Path(origem).with_name(Path(origem).stem + "_anotada.png")
    alvo.parent.mkdir(parents=True, exist_ok=True)
    img.save(alvo, "PNG")
    return str(alvo.resolve())


def capturar_tela_anotada(nome_arquivo: str = "", texto: str = "") -> str:
    """Captura a tela e adiciona uma anotação curta na faixa inferior."""
    resultado = capturar_tela(nome_arquivo)
    if not resultado.startswith("Captura de tela salva em:"):
        return resultado
    caminho = resultado.split("Captura de tela salva em:", 1)[1].strip()
    try:
        anotada = _anotar_imagem(caminho, texto)
        return f"Captura anotada salva em: {anotada}"
    except Exception as exc:
        return f"ERRO ao anotar captura: {exc}"


def _executar_texto(args: list[str], texto: str = "", timeout: int = 4) -> tuple[bool, str]:
    try:
        proc = subprocess.run(args, input=texto if texto else None, capture_output=True, text=True, timeout=timeout)
        if proc.returncode == 0:
            return True, proc.stdout
        return False, (proc.stderr or proc.stdout or "").strip()
    except Exception as exc:
        return False, str(exc)


def ler_area_transferencia() -> str:
    """Lê a área de transferência (X11/Wayland, macOS ou Windows)."""
    for binario, args in (("wl-paste", ["wl-paste", "--no-newline"]), ("xclip", ["xclip", "-selection", "clipboard", "-o"]), ("xsel", ["xsel", "--clipboard", "--output"])):
        if not shutil.which(binario):
            continue
        ok, saida = _executar_texto(args)
        if ok:
            return saida[:20000]
    if sys.platform == "darwin" and shutil.which("pbpaste"):
        ok, saida = _executar_texto(["pbpaste"])
        if ok:
            return saida[:20000]
    if os.name == "nt" or sys.platform == "win32":
        powershell = shutil.which("powershell") or shutil.which("powershell.exe")
        if powershell:
            ok, saida = _executar_texto([powershell, "-NoProfile", "-Command", "Get-Clipboard -Raw"])
            if ok:
                return saida[:20000]
    return "ERRO: nenhum utilitário de área de transferência disponível (wl-paste, xclip, xsel, pbpaste ou Get-Clipboard)."


def definir_area_transferencia(texto: str) -> str:
    """Copia texto para a área de transferência."""
    conteudo = str(texto or "")
    for binario, args in (("wl-copy", ["wl-copy"]), ("xclip", ["xclip", "-selection", "clipboard"]), ("xsel", ["xsel", "--clipboard", "--input"])):
        if not shutil.which(binario):
            continue
        ok, erro = _executar_texto(args, conteudo)
        if ok:
            return f"Texto copiado para a área de transferência ({binario})."
        return f"ERRO ao copiar para área de transferência: {erro}"
    if sys.platform == "darwin" and shutil.which("pbcopy"):
        ok, erro = _executar_texto(["pbcopy"], conteudo)
        if ok:
            return "Texto copiado para a área de transferência (pbcopy)."
        return f"ERRO ao copiar para área de transferência: {erro}"
    if os.name == "nt" or sys.platform == "win32":
        powershell = shutil.which("powershell") or shutil.which("powershell.exe")
        if powershell:
            ok, erro = _executar_texto(
                [powershell, "-NoProfile", "-Command", "$input | Set-Clipboard"],
                conteudo,
            )
            if ok:
                return "Texto copiado para a área de transferência (Set-Clipboard)."
            return f"ERRO ao copiar para área de transferência: {erro}"
    return "ERRO: nenhum utilitário de área de transferência disponível (wl-copy, xclip, xsel, pbcopy ou Set-Clipboard)."
