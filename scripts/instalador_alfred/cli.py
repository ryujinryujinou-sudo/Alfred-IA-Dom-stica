"""CLI do instalador universal do ALFRED."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .dependencias import instalar_dependencias
from .integracao import configurar_integracao
from .requisitos import formatar_requisitos, verificar_requisitos
from .tutorial import mostrar_tutorial, texto_tutorial


def _raiz_padrao() -> Path:
    return Path(__file__).resolve().parents[2]


def criar_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Instalador universal do ALFRED (Linux, Windows e macOS)")
    ap.add_argument("--root", default=str(_raiz_padrao()), help="Pasta raiz do projeto ALFRED")
    ap.add_argument("--tutorial", action="store_true", help="Mostra o tutorial de wakeword e requisitos mínimos e sai")
    ap.add_argument("--ignorar-requisitos", action="store_true", help="Continua mesmo com requisitos mínimos bloqueantes não atendidos")
    ap.add_argument("--pular-dependencias", action="store_true", help="Não cria venv nem instala requirements")
    ap.add_argument("--sem-wakeword", action="store_true", help="Não tenta baixar o modelo de wakeword")
    ap.add_argument("--sem-obscura", action="store_true", help="Não baixa o navegador headless Obscura")
    ap.add_argument("--sem-integracao", action="store_true", help="Não cria atalhos, serviço systemd/LaunchAgent ou launchers")
    ap.add_argument("--sem-autostart", action="store_true", help="Cria integrações, mas não ativa autostart")
    return ap


def executar_instalacao(args: argparse.Namespace) -> int:
    root = Path(args.root).expanduser().resolve()
    if args.tutorial:
        mostrar_tutorial()
        return 0
    if not root.exists():
        print(f"[ERRO] Pasta raiz não encontrada: {root}", file=sys.stderr)
        return 2
    print("// INSTALADOR UNIVERSAL DO ALFRED // NETRUNNER OS v13.1")
    print(f"[INSTALADOR] Raiz: {root}")
    requisitos = verificar_requisitos(root)
    print("\n" + formatar_requisitos(requisitos))
    if not requisitos["ok"]:
        if not args.ignorar_requisitos:
            print("\n[ERRO] Requisitos mínimos não atendidos. Corrija os bloqueios ou use --ignorar-requisitos para tentar mesmo assim.", file=sys.stderr)
            return 3
        print("\n[AVISO] Continuando apesar dos requisitos mínimos não atendidos (--ignorar-requisitos).")
    if not args.pular_dependencias:
        try:
            deps = instalar_dependencias(
                root,
                criar_ambiente=True,
                baixar_wakeword=not args.sem_wakeword,
                baixar_obscura=not args.sem_obscura,
            )
        except Exception as exc:
            print(f"[ERRO] Falha ao instalar dependências: {exc}", file=sys.stderr)
            return 4
        if not deps.get("ok"):
            print("[ERRO] Dependências não instaladas: " + "; ".join(deps.get("mensagens", [])), file=sys.stderr)
            return 4
        for msg in deps.get("mensagens", []):
            print(f"[INSTALADOR] {msg}")
        venv_python = Path(deps["venv_python"])
    else:
        from .dependencias import executavel_venv
        venv_python = executavel_venv(root)
        if not venv_python.exists():
            venv_python = Path(sys.executable)
    if not args.sem_integracao:
        integ = configurar_integracao(root, venv_python, autostart=not args.sem_autostart)
        for caminho in integ.get("criados", []):
            print(f"[INSTALADOR] Criado: {caminho}")
        for aviso in integ.get("avisos", []):
            print(f"[INSTALADOR] Aviso: {aviso}")
    print("\n[INSTALADOR] Concluído.")
    if not args.pular_dependencias:
        print("[PRÓXIMOS PASSOS]")
        print("1. Instale o Ollama se ainda não tiver: https://ollama.com/download")
        print("2. Baixe os modelos locais: ollama pull qwen2.5-coder:7b")
        print("3. Opcional para visão: ollama pull moondream")
        print("4. Abra o Terminal Neural com ./iniciar_alfred.sh (Linux/macOS) ou iniciar_alfred.cmd (Windows)")
    print("\n" + texto_tutorial() + "\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = criar_parser()
    return executar_instalacao(parser.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
