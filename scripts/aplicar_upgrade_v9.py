#!/usr/bin/env python3
"""Aplica o upgrade v9 sem sobrescrever a base local inteira.

A atualização é um overlay incremental. Ela faz backups dos arquivos alterados e usa
âncoras textuais conservadoras para preservar customizações locais.
"""
from __future__ import annotations

import argparse
import ast
import re
import shutil
from datetime import datetime
from pathlib import Path

OVERLAY_ROOT = Path(__file__).resolve().parents[1]


def backup(path: Path, backup_root: Path) -> Path:
    if not path.exists():
        raise FileNotFoundError(path)
    destino = backup_root / path.relative_to(backup_root.parents[1]) if False else None
    rel = path.name
    target = backup_root / f"{rel}.{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.bak"
    shutil.copy2(path, target)
    return target


def write_new(rel: str, root: Path, backup_root: Path) -> None:
    src = OVERLAY_ROOT / rel
    dst = root / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        backup(dst, backup_root)
    shutil.copy2(src, dst)


def ensure_python(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def assert_compiles(path: Path) -> None:
    ast.parse(ensure_python(path), filename=str(path))


def patch_text(path: Path, transform):
    original = ensure_python(path)
    updated = transform(original)
    if updated == original:
        return False
    path.write_text(updated, encoding="utf-8")
    assert_compiles(path)
    return True


def patch_ferramentas(path: Path) -> bool:
    def transform(text: str) -> str:
        # Prompt: deixar explícito que a capacidade web é real quando as ferramentas estão disponíveis.
        if "CAPACIDADES WEB DO NETRUNNER OS" not in text:
            text = text.replace(
                "    partes = [base]\n",
                "    partes = [base]\n"
                "    partes.append(\n"
                "        \"CAPACIDADES WEB DO NETRUNNER OS: quando o usuário pedir pesquisa, estudo,\"\n"
                "        \" internet, notícias, fontes, sites ou investigação, use as ferramentas web\"\n"
                "        \" disponíveis em vez de afirmar que não possui acesso à internet.\"\n"
                "    )\n",
                1,
            )

        # Heurística de ferramentas: inclui pedidos explícitos de pesquisa/estudo.
        if '"estude", "estudar", "internet"' not in text:
            marker = "    return any(p in t for p in palavras_chave)\n"
            inject = (
                "    if any(p in t for p in (\n"
                "        \"estude\", \"estudar\", \"na internet\", \"internet\", \"navegue\",\n"
                "        \"navegar\", \"fontes\", \"artigos\", \"pesquisa\", \"pesquisar\",\n"
                "        \"investigue\", \"notícia\", \"noticias\", \"notícias\", \"recente\",\n"
                "        \"atualidades\", \"dados atuais\", \"informações atuais\",\n"
                "    )):\n"
                "        return True\n"
                f"{marker}"
            )
            text = text.replace(marker, inject, 1)

        # Novas ferramentas v9, antes do mapa final.
        if "def pesquisar_web_inteligente(" not in text:
            marker = "MAPA_FERRAMENTAS: Dict[str, Callable[..., Any]] = {"
            funcs = '''def pesquisar_web_inteligente(consulta: str, max_resultados: int = 6) -> str:\n    """Pesquisa web com leitura das principais fontes e proteção SSRF."""\n    from pesquisa_web_alfred import pesquisar_web_inteligente as _pesquisar\n    return _pesquisar(consulta, max_resultados=max_resultados)\n\n\ndef estudar_assuntos_web(assuntos: str, contexto: str = "") -> str:\n    """Estuda um ou mais assuntos na web e registra o aprendizado no ALFRED."""\n    from pesquisa_web_alfred import estudar_solicitacao as _estudar\n    historico = [{"role": "assistant", "content": contexto}] if contexto else []\n    return _estudar(assuntos, historico=historico)\n\n\n'''
            text = text.replace(marker, funcs + marker, 1)

        # Registrar as novas ferramentas no mapa sem duplicar.
        if '"pesquisar_web_inteligente": pesquisar_web_inteligente' not in text:
            text = text.replace(
                '    "pesquisar_e_aprofundar": pesquisar_e_aprofundar,\n',
                '    "pesquisar_e_aprofundar": pesquisar_e_aprofundar,\n'
                '    "pesquisar_web_inteligente": pesquisar_web_inteligente,\n'
                '    "estudar_assuntos_web": estudar_assuntos_web,\n',
                1,
            )
        return text

    return patch_text(path, transform)


def patch_multitarefa(path: Path) -> bool:
    def transform(text: str) -> str:
        if "from pesquisa_web_alfred import estudar_solicitacao" not in text:
            text = text.replace(
                "from ferramentas_alfred import (\n",
                "from pesquisa_web_alfred import estudar_solicitacao, emitir_status\nfrom ferramentas_alfred import (\n",
                1,
            )

        if "if categoria_intencao == \"pesquisa\":" not in text:
            match = re.search(r'^(\s*)msg_limpa = str\(mensagem.*?\)\.strip\(\)\s*\n', text, flags=re.MULTILINE)
            anchor = match.group(0) if match else ''
            indent = match.group(1) if match else '        '
            branch = f'''{indent}msg_limpa = str(mensagem or "").strip()\n{indent}categoria_intencao = self.classificar_intencao(msg_limpa)\n{indent}if categoria_intencao == "pesquisa":\n{indent}    tarefa_pesquisa = self._registrar_tarefa("pesquisa", msg_limpa[:55] or "Pesquisa web", origem)\n\n{indent}    def _exec_pesquisa():\n{indent}        t0 = time.perf_counter()\n{indent}        try:\n{indent}            self._atualizar_tarefa(tarefa_pesquisa, progresso="Pesquisando na web…")\n{indent}            emitir_status(on_chunk, "pesquisando", "Consultando a internet e coletando fontes…")\n{indent}            resultado = estudar_solicitacao(\n{indent}                msg_limpa,\n{indent}                historico=historico,\n{indent}                on_status=on_chunk,\n{indent}            )\n{indent}            dur = time.perf_counter() - t0\n{indent}            self._atualizar_tarefa(\n{indent}                tarefa_pesquisa,\n{indent}                status="concluida",\n{indent}                progresso=f"Pesquisa concluída em {{dur:.2f}}s",\n{indent}                duracao=dur,\n{indent}                resultado=resultado,\n{indent}            )\n{indent}            if on_done:\n{indent}                on_done(resultado, dur, True)\n{indent}        except Exception as exc:\n{indent}            dur = time.perf_counter() - t0\n{indent}            self._atualizar_tarefa(\n{indent}                tarefa_pesquisa,\n{indent}                status="erro",\n{indent}                progresso=f"Erro web: {{str(exc)[:80]}}",\n{indent}                duracao=dur,\n{indent}                resultado=str(exc),\n{indent}            )\n{indent}            emitir_status(on_chunk, "erro", "A pesquisa web encontrou uma falha.")\n{indent}            if on_done:\n{indent}                on_done(f"Erro na pesquisa web: {{exc}}", dur, False)\n\n{indent}    self._pool_pesquisa.submit(_exec_pesquisa)\n{indent}    return tarefa_pesquisa.id\n'''
            if not anchor:
                raise RuntimeError("Não encontrei o ponto de entrada de submeter_chat() para o upgrade v9.")
            text = text.replace(anchor, branch, 1)

        # Usa a categoria já calculada para distinguir ferramentas de conversa.
        text = text.replace(
            "        usar_tools = precisa_ferramentas(msg_limpa)\n        cat = \"ferramentas\" if usar_tools else \"chat_rapido\"\n",
            "        usar_tools = categoria_intencao in {\"ferramentas\", \"programacao\"} or precisa_ferramentas(msg_limpa)\n        cat = \"ferramentas\" if usar_tools else \"chat_rapido\"\n",
            1,
        )

        # Status inicial para o chat simples e para o caminho de ferramentas.
        if "emitir_status(on_chunk, \"pensando\", \"Analisando sua mensagem…\")" not in text:
            text = text.replace(
                "            try:\n                prompt_sys = montar_prompt_sistema(modo_rapido=not usar_tools)\n",
                "            try:\n                if usar_tools:\n                    emitir_status(on_chunk, \"estruturando\", \"Estruturando sua solicitação e verificando ferramentas…\")\n                else:\n                    emitir_status(on_chunk, \"pensando\", \"Analisando sua mensagem…\")\n                prompt_sys = montar_prompt_sistema(modo_rapido=not usar_tools)\n",
                1,
            )

        # Atualiza status por rodada de uso de ferramentas.
        if "emitir_status(on_chunk, \"ferramentas\", f\"Usando ferramentas" not in text:
            text = text.replace(
                '                        self._atualizar_tarefa(tarefa, progresso=f"Raciocinando / ferramentas — rodada {rodada + 1}/{max_tool_rounds}...")\n',
                '                        self._atualizar_tarefa(tarefa, progresso=f"Raciocinando / ferramentas — rodada {rodada + 1}/{max_tool_rounds}...")\n'
                '                        emitir_status(on_chunk, "ferramentas", f"Usando ferramentas — rodada {rodada + 1}/{max_tool_rounds}…")\n',
                1,
            )
        return text

    return patch_text(path, transform)


def patch_ui(path: Path) -> bool:
    def transform(text: str) -> str:
        # Label de atividade no cabeçalho do chat.
        if "self.lbl_status_ia = ctk.CTkLabel" not in text:
            needle = '        self.lbl_latencia = ctk.CTkLabel(header, text="[FILA :: 0 ATIVAS]", font=("Consolas", 11, "bold"), text_color=CP_GREEN)\n\n        self.lbl_latencia.pack(side="right", padx=8)\n'
            inject = needle + (
                '        self.lbl_status_ia = ctk.CTkLabel(\n'
                '            header,\n'
                '            text="[ALFRED :: PRONTO]",\n'
                '            font=("Consolas", 10, "bold"),\n'
                '            text_color=CP_CYAN,\n'
                '        )\n'
                '        self.lbl_status_ia.pack(side="right", padx=8)\n'
            )
            if needle in text:
                text = text.replace(needle, inject, 1)

        if "def _atualizar_status_ia(self, texto: str):" not in text:
            anchor = "    def enviar_mensagem(self):\n"
            method = '''    def _atualizar_status_ia(self, texto: str):\n        """Atualiza o indicador de atividade sem poluir o histórico do chat."""\n        label = getattr(self, "lbl_status_ia", None)\n        texto = str(texto or "ALFRED está processando…").strip()\n        if label is None:\n            try:\n                self._append_chat(f"[ALFRED :: {texto}]\n")\n            except Exception:\n                pass\n            return\n        label.configure(text=f"[ALFRED :: {texto.upper()}]")\n\n'''
            if anchor in text:
                text = text.replace(anchor, method + anchor, 1)

        # Intercepta eventos de status do orquestrador antes de imprimir o chunk como resposta.
        if "chunk.startswith(\"__ALFRED_STATUS__::\")" not in text:
            needle = '            if not chunk:\n                return\n\n            recebeu_chunk[0] = True\n'
            inject = '''            if not chunk:\n                return\n            if chunk.startswith("__ALFRED_STATUS__::"):\n                partes_status = chunk.split("::", 2)\n                mensagem_status = partes_status[2] if len(partes_status) >= 3 else "ALFRED está processando…"\n                self.after(0, self._atualizar_status_ia, mensagem_status)\n                return\n\n            recebeu_chunk[0] = True\n'''
            if needle in text:
                text = text.replace(needle, inject, 1)

        # Estado final.
        if 'self._atualizar_status_ia("PRONTO")' not in text:
            needle = '            self.lbl_ultimo_tempo.configure(text=f"[TEMPO :: {duracao:.2f}s]")\n'
            inject = '            self._atualizar_status_ia("PRONTO")\n' + needle
            if needle in text:
                text = text.replace(needle, inject, 1)
        return text

    return patch_text(path, transform)


def main() -> int:
    parser = argparse.ArgumentParser(description="Aplica NETRUNNER OS v9 — Web Intelligence + Activity Status")
    parser.add_argument("--root", required=True, help="Raiz do projeto ALFRED")
    args = parser.parse_args()
    root = Path(args.root).expanduser().resolve()
    if not (root / "alfred.py").exists():
        raise SystemExit(f"Projeto não encontrado em: {root}")

    backup_root = root / ".backups_alfred" / "v9"
    backup_root.mkdir(parents=True, exist_ok=True)

    for rel in ("servicos/pesquisa_web_alfred.py", "nucleo/status_alfred.py"):
        write_new(rel, root, backup_root)

    alterados: list[str] = []
    for rel, fn in (
        ("nucleo/ferramentas_alfred.py", patch_ferramentas),
        ("nucleo/multitarefa_alfred_2.py", patch_multitarefa),
        ("alfred.py", patch_ui),
    ):
        path = root / rel
        if not path.exists():
            print(f"AVISO: arquivo não encontrado, ignorado: {rel}")
            continue
        backup(path, backup_root)
        if fn(path):
            alterados.append(rel)
        else:
            # Não modificado; remove o backup redundante mais recente não é necessário.
            pass

    # Validação sintática de todos os módulos novos e alterados.
    for rel in ("servicos/pesquisa_web_alfred.py", "nucleo/status_alfred.py", *alterados):
        assert_compiles(root / rel)

    print("NETRUNNER OS v9 aplicado.")
    print("Arquivos novos: servicos/pesquisa_web_alfred.py, nucleo/status_alfred.py")
    print("Arquivos alterados:")
    for item in alterados:
        print(f"  - {item}")
    print(f"Backups: {backup_root}")
    print("Próximo passo: python -m pytest -q tests/test_v9_web_intelligence.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
