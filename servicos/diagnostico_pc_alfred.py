"""Diagnóstico local do PC: RAM, CPU, discos físicos, partições e espaço livre."""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import unicodedata
from datetime import datetime
from typing import Any


_FSTYPES_IGNORADOS = {
    "squashfs", "tmpfs", "devtmpfs", "proc", "sysfs", "overlay", "autofs",
    "nsfs", "cgroup", "cgroup2", "pstore", "debugfs", "tracefs", "securityfs",
    "fusectl", "mqueue", "hugetlbfs", "configfs", "ramfs", "binfmt_misc",
    "efivarfs", "rpc_pipefs",
}


def _norm(texto: str) -> str:
    base = unicodedata.normalize("NFKD", str(texto or ""))
    base = "".join(ch for ch in base if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", base.lower()).strip()


def parece_pedido_diagnostico_pc(texto: str) -> bool:
    """Reconhece pedidos explícitos de diagnóstico de hardware/recursos do PC."""
    t = _norm(texto)
    if not t:
        return False
    if "alfred" in t and not re.search(r"\b(?:pc|computador|maquina|notebook|ram|disco|ssd|hd|particao|hardware)\b", t):
        return False
    hardware = re.search(
        r"\b(?:pc|computador|maquina|notebook|ram|memoria(?:\s+ram)?|disco|discos|"
        r"ssd|hd|armazenamento|particao|particoes|espaco(?:\s+livre|\s+em\s+disco)?|"
        r"hardware|cpu|processador|sistema\s+de\s+arquivos)\b",
        t,
    )
    if not hardware:
        return False
    diagnostico = re.search(r"\b(?:diagnostico|diagnosticar|diagnostique|diagnostica|checar|cheque|analisar|analise)\b", t)
    if diagnostico and not re.search(r"\b(?:alfred|do\s+pc|do\s+computador|da\s+maquina|maquina|pc|computador|hardware|ram|disco|discos)\b", t):
        return False
    if diagnostico:
        return True
    consulta = re.search(
        r"\b(?:quanto|quantos|quanta|quantas|usando|uso|usada|usado|livre|livres|"
        r"ocupado|ocupados|disponivel|disponiveis|status|mostrar|mostre|ver|veja|"
        r"verificar|verifique|medir|mede|puxando|consumindo|tem\s+no|tenho|restante)\b",
        t,
    )
    if consulta:
        return True
    return bool(re.search(r"\b(?:meu|minha|deste|desse|neste|nessa)\s+(?:pc|computador|maquina|disco|ram|memoria)\b", t))


def _round_gb(valor: float) -> float:
    try:
        return round(float(valor) / (1024 ** 3), 2)
    except Exception:
        return 0.0


def _fmt_num(valor: float, casas: int = 2) -> str:
    try:
        return f"{float(valor):.{casas}f}".replace(".", ",")
    except Exception:
        return str(valor)


def _fmt_pct(valor: float) -> str:
    return f"{_fmt_num(valor, 1)}%"


def _cpu_percentual() -> float:
    try:
        import psutil
    except Exception:
        return 0.0
    try:
        return round(float(psutil.cpu_percent(interval=0.05)), 1)
    except TypeError:
        try:
            return round(float(psutil.cpu_percent()), 1)
        except Exception:
            return 0.0
    except Exception:
        return 0.0


def _coletar_discos_fisicos() -> list[dict[str, Any]]:
    discos: list[dict[str, Any]] = []
    try:
        proc = subprocess.run(
            ["lsblk", "-J", "-b", "-o", "NAME,TYPE,SIZE,MODEL,ROTA"],
            capture_output=True,
            text=True,
            timeout=4,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            dados = json.loads(proc.stdout)
            def _visitar(itens: list[dict[str, Any]]) -> None:
                for item in itens or []:
                    tipo = str(item.get("type") or "").lower()
                    nome = str(item.get("name") or "")
                    if tipo == "disk":
                        rota = item.get("rota")
                        if isinstance(rota, bool):
                            midia = "HD" if rota else "SSD"
                        elif str(rota).strip() in {"1", "true", "True"}:
                            midia = "HD"
                        elif str(rota).strip() in {"0", "false", "False"}:
                            midia = "SSD"
                        else:
                            midia = ""
                        tamanho = _round_gb(float(item.get("size") or 0))
                        discos.append({
                            "nome": nome,
                            "dispositivo": f"/dev/{nome}",
                            "tipo": "fisico",
                            "midia": midia,
                            "tamanho_gb": tamanho,
                            "modelo": str(item.get("model") or "").strip(),
                        })
                    _visitar(item.get("children") or [])
            _visitar(dados.get("blockdevices") or [])
    except Exception:
        pass
    return discos


def _coletar_particoes() -> list[dict[str, Any]]:
    particoes: list[dict[str, Any]] = []
    try:
        import psutil
    except Exception:
        psutil = None
    vistas: set[tuple[str, str]] = set()
    brutas: list[Any] = []
    if psutil is not None:
        try:
            brutas = list(psutil.disk_partitions(all=False))
        except Exception:
            brutas = []
    for p in brutas:
        dispositivo = str(getattr(p, "device", "") or "")
        ponto = str(getattr(p, "mountpoint", "") or "")
        fstype = str(getattr(p, "fstype", "") or "")
        if not ponto or not os.path.isdir(ponto):
            continue
        if fstype.lower() in _FSTYPES_IGNORADOS or dispositivo.startswith("/dev/loop"):
            continue
        if ponto.startswith(("/snap", "/run/user", "/var/lib/docker")):
            continue
        chave = (dispositivo, ponto)
        if chave in vistas:
            continue
        vistas.add(chave)
        try:
            uso = shutil.disk_usage(ponto)
            total = _round_gb(uso.total)
            livre = _round_gb(uso.free)
            usado = _round_gb(uso.used)
            percentual = round((uso.used / uso.total) * 100, 1) if uso.total else 0.0
        except Exception:
            continue
        particoes.append({
            "dispositivo": dispositivo,
            "ponto_montagem": ponto,
            "sistema_arquivos": fstype,
            "total_gb": total,
            "usado_gb": usado,
            "livre_gb": livre,
            "percentual_usado": percentual,
        })
    if not particoes:
        try:
            uso = shutil.disk_usage("/")
            particoes.append({
                "dispositivo": "raiz",
                "ponto_montagem": "/",
                "sistema_arquivos": "rootfs",
                "total_gb": _round_gb(uso.total),
                "usado_gb": _round_gb(uso.used),
                "livre_gb": _round_gb(uso.free),
                "percentual_usado": round((uso.used / uso.total) * 100, 1) if uso.total else 0.0,
            })
        except Exception:
            pass
    return particoes


def coletar_diagnostico_pc() -> dict[str, Any]:
    """Coleta RAM, swap, CPU, discos físicos e uso de espaço em disco."""
    try:
        import psutil
    except Exception as exc:
        return {"ok": False, "erro": f"psutil indisponível para diagnóstico do PC: {exc}", "timestamp": datetime.now().isoformat(timespec="seconds")}
    try:
        vm = psutil.virtual_memory()
        swap = psutil.swap_memory()
    except Exception as exc:
        return {"ok": False, "erro": f"falha ao ler memória do sistema: {exc}", "timestamp": datetime.now().isoformat(timespec="seconds")}
    try:
        nucleos_logicos = int(psutil.cpu_count(logical=True) or 0)
        nucleos_fisicos = int(psutil.cpu_count(logical=False) or 0)
    except Exception:
        nucleos_logicos = 0
        nucleos_fisicos = 0
    try:
        carga = [round(v, 2) for v in os.getloadavg()]
    except Exception:
        carga = []
    discos = _coletar_discos_fisicos()
    particoes = _coletar_particoes()
    if discos:
        total_discos = len(discos)
    else:
        dispositivos = {p["dispositivo"] for p in particoes if str(p.get("dispositivo", "")).startswith("/dev/")}
        total_discos = len(dispositivos) if dispositivos else (1 if particoes else 0)
        if total_discos:
            for p in particoes:
                if str(p.get("dispositivo", "")).startswith("/dev/") or not discos:
                    nome = os.path.basename(str(p.get("dispositivo") or "")) or "volume"
                    discos.append({
                        "nome": nome,
                        "dispositivo": str(p.get("dispositivo") or ""),
                        "tipo": "volume",
                        "midia": "",
                        "tamanho_gb": p.get("total_gb", 0.0),
                        "modelo": "",
                    })
                    if len(discos) >= total_discos:
                        break
    ram = {
        "total_gb": _round_gb(getattr(vm, "total", 0)),
        "usada_gb": _round_gb(getattr(vm, "used", 0)),
        "disponivel_gb": _round_gb(getattr(vm, "available", 0)),
        "livre_gb": _round_gb(getattr(vm, "free", 0)),
        "percentual_usado": round(float(getattr(vm, "percent", 0.0) or 0.0), 1),
    }
    swap_info = {
        "total_gb": _round_gb(getattr(swap, "total", 0)),
        "usada_gb": _round_gb(getattr(swap, "used", 0)),
        "livre_gb": _round_gb(getattr(swap, "free", 0)),
        "percentual_usado": round(float(getattr(swap, "percent", 0.0) or 0.0), 1),
    }
    return {
        "ok": True,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "hostname": socket.gethostname(),
        "ram": ram,
        "swap": swap_info,
        "cpu": {
            "percentual": _cpu_percentual(),
            "nucleos_logicos": nucleos_logicos,
            "nucleos_fisicos": nucleos_fisicos,
            "carga": carga,
        },
        "discos": discos,
        "particoes": particoes,
        "total_discos": total_discos,
    }


def formatar_diagnostico_pc(dados: dict[str, Any] | None = None) -> str:
    """Formata o diagnóstico do PC em texto curto em português do Brasil."""
    info = dados if isinstance(dados, dict) else coletar_diagnostico_pc()
    if not info.get("ok"):
        return f"Não consegui diagnosticar o PC: {info.get('erro') or 'erro desconhecido'}"
    ram = info.get("ram") or {}
    swap = info.get("swap") or {}
    cpu = info.get("cpu") or {}
    discos = info.get("discos") or []
    particoes = info.get("particoes") or []
    linhas: list[str] = ["Diagnóstico do PC:"]
    linhas.append(
        f"RAM: {_fmt_num(ram.get('usada_gb', 0))} GB usados de {_fmt_num(ram.get('total_gb', 0))} GB "
        f"({_fmt_pct(ram.get('percentual_usado', 0))} em uso) // "
        f"{_fmt_num(ram.get('disponivel_gb', 0))} GB disponíveis // {_fmt_num(ram.get('livre_gb', 0))} GB livres"
    )
    if float(swap.get("total_gb") or 0) > 0:
        linhas.append(
            f"Swap: {_fmt_num(swap.get('usada_gb', 0))} GB usados de {_fmt_num(swap.get('total_gb', 0))} GB "
            f"({_fmt_pct(swap.get('percentual_usado', 0))})"
        )
    if cpu.get("nucleos_logicos"):
        extra_cpu = ""
        if cpu.get("carga"):
            extra_cpu = " // carga " + ", ".join(_fmt_num(v) for v in cpu["carga"][:3])
        linhas.append(
            f"CPU: {_fmt_pct(cpu.get('percentual', 0))} em uso // "
            f"{int(cpu.get('nucleos_logicos') or 0)} núcleos lógicos{extra_cpu}"
        )
    total_discos = int(info.get("total_discos") or len(discos))
    linhas.append(f"Discos físicos: {total_discos}")
    for disco in discos[:8]:
        detalhes: list[str] = []
        if disco.get("modelo"):
            detalhes.append(str(disco["modelo"]))
        if disco.get("midia"):
            detalhes.append(str(disco["midia"]))
        tamanho = f"{_fmt_num(disco.get('tamanho_gb', 0))} GB"
        sufixo = f" ({' // '.join(detalhes)})" if detalhes else ""
        linhas.append(f"- {disco.get('nome') or disco.get('dispositivo')}: {tamanho}{sufixo}")
    linhas.append(f"Partições montadas: {len(particoes)}")
    for p in particoes[:12]:
        linhas.append(
            f"- {p.get('ponto_montagem')}: {_fmt_num(p.get('livre_gb', 0))} GB livres de "
            f"{_fmt_num(p.get('total_gb', 0))} GB ({_fmt_pct(p.get('percentual_usado', 0))} usado) "
            f"[{p.get('sistema_arquivos') or 'fs'}]"
        )
    return "\n".join(linhas)
