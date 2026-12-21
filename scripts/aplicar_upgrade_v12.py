from __future__ import annotations
import argparse
from pathlib import Path
import shutil
import time


def backup(path: Path) -> Path:
    bdir = path.parent / ".backups_alfred" / "v12"
    bdir.mkdir(parents=True, exist_ok=True)
    dest = bdir / f"{path.name}.{time.strftime('%Y%m%d_%H%M%S')}.bak"
    shutil.copy2(path, dest)
    return dest


def patch_daemon(root: Path) -> bool:
    path = root / "app" / "alfred_daemon.py"
    if not path.exists(): return False
    text = path.read_text(encoding="utf-8")
    original = text
    if "from servicos.idioma_alfred import normalizar_comando_ptbr" not in text:
        marker = "from servicos.perfil_desempenho_alfred import PerformanceManager\n"
        text = text.replace(marker, marker + "from servicos.idioma_alfred import normalizar_comando_ptbr, parece_comando_operacional_ptbr\n")
    old = '        texto = (texto or "").strip()\n        if not texto:\n            return {"ok": False, "erro": "Comando vazio."}\n        self.last_command = texto\n'
    new = '        texto = normalizar_comando_ptbr((texto or "").strip(), remover_wake=True)\n        if not texto:\n            return {"ok": False, "erro": "Comando vazio."}\n        self.last_command = texto\n'
    if old in text:
        text = text.replace(old, new, 1)
    # Make routing aware of Portuguese operational phrases.
    old2 = '            simple = len(texto.split()) <= int(os.environ.get("ALFRED_FAST_MAX_WORDS", "18")) and not any(\n                k in lowered for k in (\n                    "pesquise", "pesquisa", "estude", "analise meu projeto", "execute o código", "mude", "delete", "apague"\n                )\n            )\n'
    new2 = '            simple = len(texto.split()) <= int(os.environ.get("ALFRED_FAST_MAX_WORDS", "18")) and not parece_comando_operacional_ptbr(texto)\n'
    if old2 in text:
        text = text.replace(old2, new2, 1)
    else:
        # fallback broad replace around simple = line
        text = text.replace('            simple = len(texto.split()) <= int(os.environ.get("ALFRED_FAST_MAX_WORDS", "18")) and not any(\n', '            simple = len(texto.split()) <= int(os.environ.get("ALFRED_FAST_MAX_WORDS", "18")) and not parece_comando_operacional_ptbr(texto) and not any(\n', 1)
    if text != original:
        backup(path); path.write_text(text, encoding="utf-8"); return True
    return False


def patch_tools(root: Path) -> bool:
    path = root / "nucleo" / "ferramentas_alfred.py"
    if not path.exists(): return False
    text = path.read_text(encoding="utf-8")
    original = text
    if "from servicos.idioma_alfred import prompt_ptbr" not in text:
        marker = "from caminhos_alfred import resolver_caminho_projeto\n"
        text = text.replace(marker, marker + "from servicos.idioma_alfred import prompt_ptbr\n")
    if 'partes = [base]' in text and 'partes = [base, prompt_ptbr()]' not in text:
        text = text.replace('    partes = [base]\n', '    partes = [base, prompt_ptbr()]\n', 1)
    if text != original:
        backup(path); path.write_text(text, encoding="utf-8"); return True
    return False


def patch_voice(root: Path) -> bool:
    path = root / "servicos" / "voz_alfred.py"
    if not path.exists(): return False
    text = path.read_text(encoding="utf-8")
    original = text
    text = text.replace('IDIOMA_STT = os.environ.get("ALFRED_STT_LANGUAGE", "pt")', 'IDIOMA_STT = os.environ.get("ALFRED_STT_LANGUAGE", "pt")', 1)
    text = text.replace('"beam_size": max(1, int(os.environ.get("ALFRED_STT_BEAM_SIZE", "5")))', '"beam_size": max(1, int(os.environ.get("ALFRED_STT_BEAM_SIZE", "3")))', 1)
    text = text.replace('"initial_prompt": os.environ.get("ALFRED_STT_INITIAL_PROMPT", "Olá, Alfred.")', '"initial_prompt": os.environ.get("ALFRED_STT_INITIAL_PROMPT", "Este áudio está em português brasileiro. Você está conversando com o A.L.F.R.E.D. Nomes e comandos importantes: Alfred, abrir, fechar, pesquisar, estudar, ler e-mails, sistema, modo jogo, música, aplicativo, arquivo, pasta, terminal.")', 1)
    text = text.replace('"hotwords": os.environ.get("ALFRED_STT_HOTWORDS", "Alfred, A.L.F.R.E.D.")', '"hotwords": os.environ.get("ALFRED_STT_HOTWORDS", "Alfred, A.L.F.R.E.D., abrir, pesquisar, estudar, e-mail, aplicativo, sistema, modo jogo")', 1)
    if 'from servicos.idioma_alfred import normalizar_comando_ptbr' not in text:
        marker = 'import numpy as np\n'
        text = text.replace(marker, marker + 'from servicos.idioma_alfred import normalizar_comando_ptbr\n', 1)
    text = text.replace('texto = normalizar_transcricao(texto_bruto)', 'texto = normalizar_comando_ptbr(normalizar_transcricao(texto_bruto), remover_wake=False)', 1)
    if text != original:
        backup(path); path.write_text(text, encoding="utf-8"); return True
    return False


def patch_service(root: Path) -> bool:
    path = root / "v12_overlay" / "systemd" / "alfred-agent.service"
    if not path.exists(): return False
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    args = ap.parse_args()
    root = Path(args.root).expanduser().resolve()
    results = {
        "daemon": patch_daemon(root),
        "tools": patch_tools(root),
        "voice": patch_voice(root),
    }
    print("Aplicação v12 concluída:", results)
    return 0

if __name__ == "__main__": raise SystemExit(main())
