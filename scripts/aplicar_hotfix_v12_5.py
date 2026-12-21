#!/usr/bin/env python3
from __future__ import annotations

import argparse
import ast
import re
import shutil
import sys
import textwrap
from datetime import datetime
from pathlib import Path

MARKER = "# NETRUNNER OS v12.5 :: capability-routing-hotfix"
ROUTER_FILE = "nucleo/roteador_capacidades.py"

ROUTER = r'''# NETRUNNER OS v12.5 :: capability-routing-hotfix
"""Roteamento determinístico das capacidades rápidas do A.L.F.R.E.D.

Esta camada fica antes do LLM/orquestrador para comandos que não precisam de
raciocínio generativo: relógio local e pesquisa web. O objetivo é reduzir
latência e impedir que essas capacidades dependam do timeout do orquestrador.
"""
from __future__ import annotations

import os
import re
from typing import Any


_SEARCH_TERMS = (
    "pesquis", "pesquisa", "pesquise", "buscar", "busque", "procura", "procure",
    "internet", "na web", "web", "online", "site", "sites", "notícia", "noticias",
    "novidade", "novidades", "atualização", "atualizações", "atualizacoes", "fontes",
)
_TIME_TERMS = (
    "que horas", "qual a hora", "qual é a hora", "qual e a hora", "horário atual",
    "horario atual", "hora atual", "me diga a hora", "me fala a hora", "me fale a hora",
    "horas são", "horas sao", "hora agora", "agora são", "agora sao",
)
_NEWS_TERMS = ("notícia", "noticias", "novidade", "novidades", "atualizações", "atualizacoes", "últimas notícias", "ultimas noticias")


def _normalizar(texto: str) -> str:
    return " ".join((texto or "").strip().lower().split())


def _hora_local() -> str:
    try:
        from tempo_alfred import obter_data_hora_local
    except Exception:
        obter_data_hora_local = None
    if obter_data_hora_local is not None:
        try:
            valor = obter_data_hora_local()
            if isinstance(valor, dict):
                for chave in ("texto", "resposta", "data_hora", "datetime", "hora"):
                    if valor.get(chave):
                        return str(valor[chave]).strip()
            if valor:
                return str(valor).strip()
        except Exception:
            pass
    try:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        tz = os.environ.get("TZ", "America/Belem")
        agora = datetime.now(ZoneInfo(tz))
        return agora.strftime("Agora são %H:%M, em %d/%m/%Y.")
    except Exception:
        from datetime import datetime
        return datetime.now().strftime("Agora são %H:%M, em %d/%m/%Y.")


def _pesquisa_web(consulta: str, noticias: bool) -> str:
    try:
        from servicos.internet_alfred import pesquisar_noticias_web, pesquisar_e_aprofundar, pesquisar_internet
    except Exception as exc:
        raise RuntimeError(f"Módulo de pesquisa web indisponível: {exc}") from exc

    texto = (consulta or "").strip()
    if not texto:
        raise RuntimeError("Consulta de pesquisa vazia.")

    if noticias:
        resposta = pesquisar_noticias_web(texto, max_resultados=5)
    else:
        # O modo aprofundado já existente faz a busca e tenta ler páginas-fonte,
        # sem passar pelo orquestrador/LLM. Caímos para a busca simples se ele
        # estiver indisponível na versão instalada.
        try:
            resposta = pesquisar_e_aprofundar(texto)
        except TypeError:
            resposta = pesquisar_internet(texto, max_resultados=5)
        except Exception:
            resposta = pesquisar_internet(texto, max_resultados=5)

    resposta = str(resposta or "").strip()
    if not resposta:
        return "Não encontrei resultados para essa pesquisa."
    limite = max(2000, int(os.environ.get("ALFRED_CAPABILITY_RESULT_MAX_CHARS", "9000")))
    if len(resposta) > limite:
        resposta = resposta[:limite].rstrip() + "\n\n[resultado truncado pelo limite de transporte]"
    return resposta


def classificar_capacidade(texto: str) -> str | None:
    t = _normalizar(texto)
    if not t:
        return None
    if any(term in t for term in _TIME_TERMS):
        # Não confundir previsão meteorológica nem horário explicitamente pedido
        # para outra cidade/país com o relógio local.
        if any(k in t for k in ("clima", "tempo", "previsão", "previsao", "meteorolog")):
            return None
        local_cues = ("em casa", "aqui", "por aqui", "local", "daqui")
        external_location = re.search(r"\b(?:em|no|na)\s+[a-zà-ÿ][a-zà-ÿ -]{1,40}", t)
        if external_location and not any(cue in t for cue in local_cues):
            return None
        return "horario"
    if any(term in t for term in _SEARCH_TERMS):
        return "pesquisa_noticias" if any(term in t for term in _NEWS_TERMS) else "pesquisa"
    return None


def executar_capacidade(texto: str, origem: str = "desktop") -> dict[str, Any]:
    capacidade = classificar_capacidade(texto)
    if capacidade is None:
        return {"handled": False}

    try:
        if capacidade == "horario":
            resposta = _hora_local()
        else:
            consulta = (texto or "").strip()
            # Remove prefixos conversacionais sem destruir o assunto.
            consulta = re.sub(r"^(por favor[,:]?\s+)?", "", consulta, flags=re.I)
            consulta = re.sub(r"^(pesquise|pesquisa|buscar|busque|procure|procura)\s+(na\s+internet|na\s+web|na\s+rede|online)?\s*", "", consulta, flags=re.I)
            consulta = consulta.strip(" .,:;-") or texto
            resposta_bruta = _pesquisa_web(consulta, capacidade == "pesquisa_noticias")
            if capacidade == "pesquisa_noticias":
                resposta = f"Pesquisa web concluída para: {consulta}\n\n{resposta_bruta}"
            else:
                resposta = f"Pesquisa web concluída para: {consulta}\n\n{resposta_bruta}"
        return {
            "handled": True,
            "ok": True,
            "capacidade": capacidade,
            "origem": origem,
            "resposta": str(resposta).strip(),
        }
    except Exception as exc:
        return {
            "handled": True,
            "ok": False,
            "capacidade": capacidade,
            "origem": origem,
            "erro": f"Falha na capacidade {capacidade}: {exc}",
            "resposta": f"Não consegui concluir a capacidade {capacidade}: {exc}",
        }


__all__ = ["classificar_capacidade", "executar_capacidade"]
'''

DAEMON_IMPORT = 'from roteador_capacidades import executar_capacidade\n'
DAEMON_ROUTE = '''            try:\n                capability = executar_capacidade(texto, origem=origem)\n            except Exception as exc:\n                capability = {"handled": False, "erro": str(exc)}\n            if capability.get("handled"):\n                reply = str(capability.get("resposta") or capability.get("erro") or "Operação concluída.").strip()\n                self.last_response = reply\n                if capability.get("ok", False):\n                    self.state = "IDLE"\n                    return {"ok": True, "resposta": reply, "capacidade": capability.get("capacidade")}\n                self.last_error = str(capability.get("erro") or "Falha na capacidade.")\n                self.state = "IDLE"\n                return {"ok": False, "resposta": reply, "erro": self.last_error, "capacidade": capability.get("capacidade")}\n'''

ALFRED_IMPORT = 'from nucleo.roteador_capacidades import executar_capacidade\n'
ALFRED_ROUTE = '''    try:\n        capability = executar_capacidade(texto, origem="gui")\n    except Exception:\n        capability = {"handled": False}\n    if capability.get("handled"):\n        resposta_cap = str(capability.get("resposta") or capability.get("erro") or "Operação concluída.").strip()\n        if _INSTANCIA_APP is not None:\n            try:\n                with _INSTANCIA_APP._lock_chat:\n                    if not isinstance(_INSTANCIA_APP.historico, list) or not _INSTANCIA_APP.historico:\n                        _INSTANCIA_APP.historico = [_montar_system_prompt_com_personalidade()]\n                    _INSTANCIA_APP.historico.append({"role": "user", "content": texto})\n                    _INSTANCIA_APP.historico.append({"role": "assistant", "content": resposta_cap})\n                try:\n                    _INSTANCIA_APP.after(0, _INSTANCIA_APP._append_chat, f"ALFRED > {resposta_cap}\\n\\n")\n                except Exception:\n                    pass\n            except Exception:\n                pass\n        if not capability.get("ok", False):\n            raise RuntimeError(str(capability.get("erro") or resposta_cap))\n        return resposta_cap\n'''

WAKE_BLOCK_OLD = '''                process = subprocess.Popen(\n                    [str(python_ui), str(launcher)],\n                    cwd=str(ROOT),\n                    env=env,\n                    stdout=subprocess.DEVNULL,\n                    stderr=subprocess.DEVNULL,\n                    start_new_session=True,\n                )'''
WAKE_BLOCK_NEW = '''                log_dir = ROOT / "dados" / "runtime" / "logs"\n                log_dir.mkdir(parents=True, exist_ok=True)\n                log_path = log_dir / "voice_link_ui.log"\n                env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")\n                env.setdefault("DISPLAY", ":0")\n                env.setdefault("XAUTHORITY", str(Path.home() / ".Xauthority"))\n                env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path={env['XDG_RUNTIME_DIR']}/bus")\n                env["ALFRED_VOICE_UI_LOG"] = str(log_path)\n                log_handle = open(log_path, "a", encoding="utf-8", buffering=1)\n                log_handle.write(f"\\n[{datetime.now().isoformat(timespec='seconds')}] Voice Link spawn pid=?\\n")\n                process = subprocess.Popen(\n                    [str(python_ui), str(launcher)],\n                    cwd=str(ROOT),\n                    env=env,\n                    stdout=log_handle,\n                    stderr=subprocess.STDOUT,\n                    start_new_session=True,\n                )\n                log_handle.write(f"[{datetime.now().isoformat(timespec='seconds')}] Voice Link pid={process.pid} iniciado\\n")\n                log_handle.close()'''

WAKE_START_REPLACE = 'self.wake_listener.start(self.listen_once)'
WAKE_START_NEW = 'self.wake_listener.start(self._on_wake_word)'


def backup(path: Path, root: Path, stamp: str, backup_root: Path) -> Path:
    rel = path.relative_to(root)
    dest = backup_root / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, dest)
    return dest


def insert_after_imports(text: str, import_line: str) -> str:
    if import_line in text:
        return text
    lines = text.splitlines(keepends=True)
    idx = 0
    while idx < len(lines) and (lines[idx].startswith("#") or lines[idx].strip() == "" or lines[idx].startswith(("from __future__", "import ", "from "))):
        idx += 1
    lines.insert(idx, import_line)
    return "".join(lines)


def patch_daemon(root: Path) -> tuple[bool, str]:
    path = root / "app" / "alfred_daemon.py"
    text = path.read_text(encoding="utf-8")
    changed = False
    text2 = insert_after_imports(text, DAEMON_IMPORT)
    if text2 != text:
        text, changed = text2, True

    marker_route = MARKER + " :: command"
    if marker_route not in text:
        anchor = '            parsed = interpretar_comando_rapido(texto)\n'
        if anchor not in text:
            raise RuntimeError("Não encontrei o ponto de entrada do command() em app/alfred_daemon.py")
        route = f"            {marker_route}\n" + DAEMON_ROUTE
        text = text.replace(anchor, route + anchor, 1)
        changed = True

    if WAKE_BLOCK_OLD in text:
        text = text.replace(WAKE_BLOCK_OLD, WAKE_BLOCK_NEW, 1)
        changed = True
    elif 'stdout=log_handle' not in text and 'ALFRED_VOICE_UI_LOG' not in text:
        popen_re = re.compile(
            r'(?P<indent>\s+)process\s*=\s*subprocess\.Popen\(\n'
            r'(?P<body>.*?stdout\s*=\s*subprocess\.DEVNULL,.*?'
            r'stderr\s*=\s*subprocess\.DEVNULL,.*?'
            r'start_new_session\s*=\s*True,\n(?P=indent)\))',
            flags=re.S,
        )
        m = popen_re.search(text)
        if not m:
            raise RuntimeError("Não encontrei o bloco de Popen do Voice Link para tornar o log persistente")
        block = textwrap.dedent(WAKE_BLOCK_NEW).strip('\n')
        replacement = '\n'.join((m.group('indent') + line if line else '') for line in block.splitlines())
        text = text[:m.start()] + replacement + text[m.end():]
        changed = True

    if text.count(WAKE_START_REPLACE):
        text = text.replace(WAKE_START_REPLACE, WAKE_START_NEW)
        changed = True

    path.write_text(text, encoding="utf-8")
    return changed, str(path)


def patch_alfred(root: Path) -> tuple[bool, str]:
    path = root / "alfred.py"
    text = path.read_text(encoding="utf-8")
    changed = False
    if ALFRED_IMPORT not in text:
        anchor = 'from multitarefa_alfred_2 import OrquestradorMultitarefaAlfred\n'
        if anchor not in text:
            raise RuntimeError("Não encontrei os imports esperados em alfred.py")
        text = text.replace(anchor, anchor + ALFRED_IMPORT, 1)
        changed = True

    marker_route = MARKER + " :: responder"
    if marker_route not in text:
        anchors = [
            '    if not texto:\n        return "Comando vazio recebido."\n',
            "    if not texto:\n        return 'Comando vazio recebido.'\n",
        ]
        anchor = next((a for a in anchors if a in text), None)
        if anchor is None:
            raise RuntimeError("Não encontrei o início de responder_alfred() em alfred.py")
        text = text.replace(anchor, anchor + f"\n    # {marker_route}\n" + ALFRED_ROUTE + "\n", 1)
        changed = True
    path.write_text(text, encoding="utf-8")
    return changed, str(path)


def write_router(root: Path) -> tuple[bool, str]:
    path = root / ROUTER_FILE
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    if old == ROUTER:
        return False, str(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(ROUTER, encoding="utf-8")
    return True, str(path)


def write_tests(root: Path) -> Path:
    path = root / "tests" / "test_capability_router_v125.py"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(r'''from __future__ import annotations

from nucleo.roteador_capacidades import classificar_capacidade


def test_horario_local():
    assert classificar_capacidade("Que horas são?") == "horario"
    assert classificar_capacidade("Me diga a hora agora") == "horario"


def test_pesquisa_web():
    assert classificar_capacidade("Pesquise na internet as principais novidades sobre inteligência artificial") == "pesquisa_noticias"
    assert classificar_capacidade("Procure na web documentação sobre Python") == "pesquisa"


def test_nao_confundir_clima_ou_fuso():
    assert classificar_capacidade("Como está o clima agora?") is None
    assert classificar_capacidade("Que horas são em Tóquio?") is None


def test_comando_comum_nao_forca_capacidade():
    assert classificar_capacidade("Abra o terminal") is None
''' , encoding="utf-8")
    return path


def patch_notes(root: Path, stamp: str, backups: list[str]) -> Path:
    path = root / "NOTAS_V12_5.md"
    path.write_text(f'''# A.L.F.R.E.D. // NETRUNNER OS — v12.5 Capability Routing Hotfix\n\nAplicado em: {stamp}\n\n## Objetivo\n\nHotfix exclusivamente funcional antes do trabalho de front-end. Nenhum componente visual, layout, cor, tipografia ou fluxo de interface foi redesenhado.\n\n## Correções\n\n- Pesquisa web e notícias são atendidas antes do orquestrador/LLM.\n- Horário local usa a ferramenta local, sem depender do LLM ou da internet.\n- `alfredctl wake` volta a abrir o Voice Link pelo callback de wake-word, em vez de entrar diretamente no `listen_once`.\n- O processo da Voice UI mantém a sessão independente do terminal e recebe variáveis de ambiente mínimas para X11/DBus quando ausentes.\n- stdout/stderr do Voice Link deixam de ser descartados e passam a `dados/runtime/logs/voice_link_ui.log`.\n- A pesquisa retorna resultados reais mesmo quando a síntese do modelo não é necessária; não entra no caminho lento do orquestrador.\n- Falhas de capacidade são devolvidas como erro explícito em vez de cair em resposta genérica.\n\n## Voz\n\nO VAD continua encerrando o turno quando detecta silêncio sustentado, com limite máximo configurável (`ALFRED_VOICE_MAX_TURN_S`, padrão 15s). O hotfix não mantém o microfone aberto por 15s após o usuário parar de falar; os 15s permanecem como janela máxima de captura, preservando a resposta rápida.\n\n## Backups\n\n{chr(10).join("- " + x for x in backups) if backups else "- Nenhum backup novo."}\n\n## Validação\n\nApós aplicar, validar com:\n\n```bash\npython -m compileall -q alfred.py app nucleo servicos tests\npython -m pytest -q tests/test_capability_router_v124.py 2>/dev/null || true\nsystemctl --user daemon-reload\nsystemctl --user restart alfred-agent.service\n~/.local/bin/alfredctl status\n```\n\nTestes funcionais prioritários:\n\n```bash\ntime ~/.local/bin/alfredctl say "Que horas são?"\ntime ~/.local/bin/alfredctl say "Pesquise na internet as principais novidades sobre inteligência artificial"\n~/.local/bin/alfredctl voice\ntail -n 80 dados/runtime/logs/voice_link_ui.log\nloginctl show-user "$USER" -p Linger\n```\n''', encoding="utf-8")
    return path


def main() -> int:
    ap = argparse.ArgumentParser(description="Aplica o hotfix funcional NETRUNNER OS v12.5")
    ap.add_argument("--root", default=".")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    required = [root / "app" / "alfred_daemon.py", root / "alfred.py"]
    for p in required:
        if not p.exists():
            raise SystemExit(f"[ERRO] arquivo obrigatório não encontrado: {p}")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_root = root / "backups" / "NETRUNNER_OS_V12_5" / stamp
    targets = [root / "app" / "alfred_daemon.py", root / "alfred.py"]
    backup_paths: list[str] = []
    if not args.dry_run:
        for p in targets:
            backup_paths.append(str(backup(p, root, stamp, backup_root)))

    before = {p: p.read_text(encoding="utf-8") for p in targets}
    try:
        if args.dry_run:
            daemon_changed = MARKER + " :: command" not in before[targets[0]]
            alfred_changed = MARKER + " :: responder" not in before[targets[1]]
            router_changed = not (root / ROUTER_FILE).exists()
        else:
            router_changed, _ = write_router(root)
            daemon_changed, _ = patch_daemon(root)
            alfred_changed, _ = patch_alfred(root)
            write_tests(root)
            for p in targets:
                ast.parse(p.read_text(encoding="utf-8"))
            ast.parse((root / ROUTER_FILE).read_text(encoding="utf-8"))
    except Exception:
        if not args.dry_run:
            for p, original in before.items():
                p.write_text(original, encoding="utf-8")
            if backup_root.exists():
                shutil.rmtree(backup_root, ignore_errors=True)
        raise

    if args.dry_run:
        print("[DRY-RUN] NETRUNNER OS v12.5")
        print(f"[DRY-RUN] daemon: {'PATCH' if daemon_changed else 'OK'}")
        print(f"[DRY-RUN] alfred.py: {'PATCH' if alfred_changed else 'OK'}")
        print(f"[DRY-RUN] router: {'ADD/REPLACE' if router_changed else 'OK'}")
        print("[DRY-RUN] tests: ADD/UPDATE tests/test_capability_router_v125.py")
        print("[DRY-RUN] nenhum arquivo alterado")
    else:
        notes = patch_notes(root, stamp, backup_paths)
        print("[OK] NETRUNNER OS v12.5 aplicado")
        print(f"[OK] daemon alterado: {daemon_changed}")
        print(f"[OK] alfred.py alterado: {alfred_changed}")
        print(f"[OK] router alterado: {router_changed}")
        print(f"[OK] backup: {backup_root}")
        print(f"[OK] notas: {notes}")
        print("[PRÓXIMO] systemctl --user daemon-reload")
        print("[PRÓXIMO] systemctl --user restart alfred-agent.service")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
