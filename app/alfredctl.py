from __future__ import annotations

import argparse
import json
import sys

from app.alfred_socket import send_request


def _print(result):
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))


def _garantir_paths() -> None:
    try:
        import caminhos_alfred  # noqa: F401
    except Exception:
        pass


def _local_v9(action: str, **payload) -> dict:
    _garantir_paths()
    if action == "memory":
        from v9_tools import (
            buscar_memoria, esquecer_memoria, indexar_conhecimento,
            memorizar_contexto, status_memoria,
        )
        op = payload.get("operacao", "status")
        if op == "status":
            return {"ok": True, "resultado": status_memoria()}
        if op == "buscar":
            return {"ok": True, "resultado": buscar_memoria(payload.get("consulta", ""), limite=int(payload.get("limite", 5)))}
        if op == "lembrar":
            return {"ok": True, "resultado": memorizar_contexto(payload.get("conteudo", ""), escopo=payload.get("escopo", "long_term"))}
        if op == "esquecer":
            res = esquecer_memoria(consulta=payload.get("consulta", ""), escopo=payload.get("escopo", ""), id=payload.get("id", ""))
            return {"ok": not res.startswith("0 "), "resultado": res}
        if op == "indexar":
            res = indexar_conhecimento(payload.get("caminho", ""), payload.get("extensoes", ""))
            return {"ok": not res.startswith("ERRO"), "resultado": res}
    if action == "research":
        from v9_tools import continuar_pesquisa_profunda, listar_sessoes_pesquisa, pesquisar_profundo
        op = payload.get("operacao", "sessions")
        if op == "sessions":
            return {"ok": True, "resultado": listar_sessoes_pesquisa()}
        if op == "deep":
            exportar_pdf = payload.get("exportar_pdf", not payload.get("sem_pdf", False))
            res = pesquisar_profundo(payload.get("consulta", ""), exportar_pdf=bool(exportar_pdf))
            return {"ok": not res.startswith(("ERRO", "Não consegui")), "resultado": res}
        if op == "continue":
            res = continuar_pesquisa_profunda(payload.get("consulta", "continuar"), payload.get("sessao_id", ""))
            return {"ok": not res.startswith(("ERRO", "Não consegui")), "resultado": res}
    if action == "monitor":
        from v9_tools import (
            adicionar_monitor_topico, listar_monitores_topicos,
            remover_monitor_topico, verificar_monitores_agora,
        )
        op = payload.get("operacao", "list")
        if op == "list":
            return {"ok": True, "resultado": listar_monitores_topicos()}
        if op == "add":
            return {"ok": True, "resultado": adicionar_monitor_topico(payload.get("topico", ""), intervalo_min=int(payload.get("intervalo_min", 120)), palavras_chave=payload.get("palavras_chave", ""))}
        if op == "remove":
            res = remover_monitor_topico(payload.get("identificador", ""))
            return {"ok": "encontrado" not in res.lower(), "resultado": res}
        if op == "check":
            return {"ok": True, "resultado": verificar_monitores_agora(True)}
    if action == "agenda":
        from v9_tools import (
            adicionar_lembrete_agenda, concluir_lembrete_agenda,
            listar_agenda_alfred, remover_lembrete_agenda,
        )
        op = payload.get("operacao", "list")
        if op == "list":
            return {"ok": True, "resultado": listar_agenda_alfred()}
        if op == "add":
            return {"ok": True, "resultado": adicionar_lembrete_agenda(payload.get("texto", ""), payload.get("quando", ""), payload.get("recorrencia", ""))}
        if op == "complete":
            res = concluir_lembrete_agenda(payload.get("identificador", ""))
            return {"ok": "não encontrado" not in res.lower(), "resultado": res}
        if op == "remove":
            res = remover_lembrete_agenda(payload.get("identificador", ""))
            return {"ok": "não encontrado" not in res.lower(), "resultado": res}
    if action == "doctor":
        _garantir_paths()
        from diagnostico_alfred import executar_diagnostico, rotacionar_logs
        rotacionados = rotacionar_logs()
        res = executar_diagnostico(incluir_ollama=bool(payload.get("incluir_ollama", True)), incluir_voz=bool(payload.get("incluir_voz", True)))
        res["logs_rotacionados"] = rotacionados
        return res
    if action == "benchmark":
        _garantir_paths()
        from diagnostico_alfred import executar_benchmark, rotacionar_logs
        rotacionar_logs()
        res = executar_benchmark(rapido=bool(payload.get("rapido", True)))
        return {"ok": True, **res}
    if action == "eval":
        _garantir_paths()
        from avaliacao_alfred import avaliar_offline
        return avaliar_offline(payload.get("arquivo") or None)
    if action == "profile":
        _garantir_paths()
        from budgets_alfred import aplicar_perfil, obter_perfil, orcamento_tarefa
        nome = payload.get("nome") or payload.get("perfil") or "status"
        if nome in {"status", ""}:
            return {"ok": True, "perfil": obter_perfil(), "orcamentos": {t: orcamento_tarefa(t) for t in ("chat_rapido", "pesquisa", "programacao", "ferramentas", "voz")}}
        return aplicar_perfil(nome)
    if action == "backup":
        from armazenamento_alfred import criar_backup
        return criar_backup(manter=payload.get("manter"), destino_dir=payload.get("destino") or None)
    if action == "restore":
        from armazenamento_alfred import listar_backups, restaurar_backup
        if payload.get("listar"):
            return {"ok": True, "backups": listar_backups(payload.get("destino") or None)}
        return restaurar_backup(payload.get("arquivo") or None, destino_dir=payload.get("destino") or None, criar_seguranca=not payload.get("sem_seguranca", False))
    return {"ok": False, "erro": f"ação local desconhecida: {action}"}


def _enviar_ou_local(action: str, payload: dict | None = None, **extra) -> dict:
    corpo = {"action": action, **(payload or {}), **extra}
    try:
        return send_request(action, **{k: v for k, v in corpo.items() if k != "action"})
    except Exception:
        if action in {"doctor", "benchmark", "eval", "profile", "memory", "research", "monitor", "agenda", "backup", "restore"}:
            return _local_v9(action, **{k: v for k, v in corpo.items() if k != "action"})
        raise


def _executar_local(args) -> dict:
    _garantir_paths()
    if args.cmd == "doctor":
        from diagnostico_alfred import executar_diagnostico, rotacionar_logs
        rotacionados = rotacionar_logs()
        res = executar_diagnostico(incluir_ollama=not args.sem_ollama)
        res["logs_rotacionados"] = rotacionados
        return res
    if args.cmd == "benchmark":
        from diagnostico_alfred import executar_benchmark, rotacionar_logs
        rotacionar_logs()
        res = executar_benchmark(rapido=not args.completo)
        return {"ok": True, **res}
    if args.cmd == "eval":
        from avaliacao_alfred import avaliar_offline
        return avaliar_offline(args.arquivo or None)
    if args.cmd == "profile":
        from budgets_alfred import aplicar_perfil, obter_perfil, orcamento_tarefa
        if args.nome in {"status", ""}:
            return {"ok": True, "perfil": obter_perfil(), "orcamentos": {t: orcamento_tarefa(t) for t in ("chat_rapido", "pesquisa", "programacao", "ferramentas", "voz")}}
        return aplicar_perfil(args.nome)
    if args.cmd == "backup":
        from armazenamento_alfred import criar_backup
        return criar_backup(manter=args.manter, destino_dir=args.destino or None)
    if args.cmd == "restore":
        from armazenamento_alfred import listar_backups, restaurar_backup
        if args.listar:
            return {"ok": True, "backups": listar_backups(args.destino or None)}
        return restaurar_backup(args.arquivo or None, destino_dir=args.destino or None, criar_seguranca=not args.sem_seguranca)
    if args.cmd == "memory":
        payload = {"operacao": args.mem_cmd}
        if args.mem_cmd == "buscar":
            payload.update(consulta=" ".join(args.consulta), limite=args.limite)
        elif args.mem_cmd == "lembrar":
            payload.update(conteudo=" ".join(args.conteudo), escopo=args.escopo)
        elif args.mem_cmd == "esquecer":
            payload.update(consulta=" ".join(args.consulta) if args.consulta else "", escopo=args.escopo or "", id=args.id or "")
        elif args.mem_cmd == "indexar":
            payload.update(caminho=args.caminho, extensoes=args.extensoes or "")
        return _enviar_ou_local("memory", payload)
    if args.cmd == "research":
        payload = {"operacao": {"deep": "deep", "sessions": "sessions", "continue": "continue"}.get(args.res_cmd, args.res_cmd)}
        if args.res_cmd == "deep":
            payload.update(consulta=" ".join(args.consulta), exportar_pdf=not args.sem_pdf)
        elif args.res_cmd == "continue":
            payload.update(consulta=" ".join(args.consulta), sessao_id=args.sessao or "")
        return _enviar_ou_local("research", payload)
    if args.cmd == "monitor":
        payload = {"operacao": args.mon_cmd}
        if args.mon_cmd == "add":
            payload.update(topico=" ".join(args.topico), intervalo_min=args.intervalo_min, palavras_chave=args.palavras or "")
        elif args.mon_cmd == "remove":
            payload.update(identificador=args.identificador)
        elif args.mon_cmd == "check":
            payload.update(forcar=True)
        return _enviar_ou_local("monitor", payload)
    if args.cmd == "agenda":
        payload = {"operacao": args.ag_cmd}
        if args.ag_cmd == "add":
            payload.update(texto=" ".join(args.texto), quando=args.quando or "", recorrencia=args.recorrencia or "")
        elif args.ag_cmd in {"complete", "remove"}:
            payload.update(identificador=args.identificador)
        return _enviar_ou_local("agenda", payload)
    return {"ok": False, "erro": "comando desconhecido"}


def main() -> int:
    parser = argparse.ArgumentParser(prog="alfredctl", description="Controle local do ALFRED desktop")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    p_say = sub.add_parser("say")
    p_say.add_argument("text", nargs="+")
    sub.add_parser("listen")
    sub.add_parser("voice")  # NETRUNNER OS v12.3 :: voice-ui command
    sub.add_parser("terminal")  # abre o Terminal Neural sem Voice Link
    sub.add_parser("server")  # abre o Manager do Servidor e liga o servidor
    p_wake = sub.add_parser("wake")
    p_wake.add_argument("mode", choices=["on", "off", "status"])
    sub.add_parser("gui")
    p_open = sub.add_parser("open")
    p_open.add_argument("name", nargs="+")
    p_apps = sub.add_parser("apps")
    p_apps.add_argument("--filter", default="")
    p_game = sub.add_parser("gaming")
    p_game.add_argument("mode", choices=["on", "off"])
    sub.add_parser("stop")

    p_doc = sub.add_parser("doctor")
    p_doc.add_argument("--sem-ollama", action="store_true")
    p_bench = sub.add_parser("benchmark")
    p_bench.add_argument("--completo", action="store_true")
    p_eval = sub.add_parser("eval")
    p_eval.add_argument("--arquivo", default="")
    p_prof = sub.add_parser("profile")
    p_prof.add_argument("nome", nargs="?", default="status")

    p_back = sub.add_parser("backup")
    p_back.add_argument("--manter", type=int, default=None)
    p_back.add_argument("--destino", default="")
    p_rest = sub.add_parser("restore")
    p_rest.add_argument("arquivo", nargs="?", default="")
    p_rest.add_argument("--listar", action="store_true")
    p_rest.add_argument("--sem-seguranca", action="store_true")
    p_rest.add_argument("--destino", default="")

    p_mem = sub.add_parser("memory")
    mem_sub = p_mem.add_subparsers(dest="mem_cmd", required=True)
    mem_sub.add_parser("status")
    p_mem_b = mem_sub.add_parser("buscar")
    p_mem_b.add_argument("consulta", nargs="+")
    p_mem_b.add_argument("--limite", type=int, default=5)
    p_mem_l = mem_sub.add_parser("lembrar")
    p_mem_l.add_argument("conteudo", nargs="+")
    p_mem_l.add_argument("--escopo", default="long_term")
    p_mem_f = mem_sub.add_parser("esquecer")
    p_mem_f.add_argument("consulta", nargs="*")
    p_mem_f.add_argument("--escopo", default="")
    p_mem_f.add_argument("--id", default="")
    p_mem_i = mem_sub.add_parser("indexar")
    p_mem_i.add_argument("caminho")
    p_mem_i.add_argument("--extensoes", default="")

    p_res = sub.add_parser("research")
    res_sub = p_res.add_subparsers(dest="res_cmd", required=True)
    p_res_d = res_sub.add_parser("deep")
    p_res_d.add_argument("consulta", nargs="+")
    p_res_d.add_argument("--sem-pdf", action="store_true")
    res_sub.add_parser("sessions")
    p_res_c = res_sub.add_parser("continue")
    p_res_c.add_argument("consulta", nargs="+")
    p_res_c.add_argument("--sessao", default="")

    p_mon = sub.add_parser("monitor")
    mon_sub = p_mon.add_subparsers(dest="mon_cmd", required=True)
    mon_sub.add_parser("list")
    p_mon_a = mon_sub.add_parser("add")
    p_mon_a.add_argument("topico", nargs="+")
    p_mon_a.add_argument("--intervalo-min", type=int, default=120)
    p_mon_a.add_argument("--palavras", default="")
    p_mon_r = mon_sub.add_parser("remove")
    p_mon_r.add_argument("identificador")
    mon_sub.add_parser("check")

    p_ag = sub.add_parser("agenda")
    ag_sub = p_ag.add_subparsers(dest="ag_cmd", required=True)
    ag_sub.add_parser("list")
    p_ag_a = ag_sub.add_parser("add")
    p_ag_a.add_argument("texto", nargs="+")
    p_ag_a.add_argument("--quando", default="")
    p_ag_a.add_argument("--recorrencia", default="")
    p_ag_c = ag_sub.add_parser("complete")
    p_ag_c.add_argument("identificador")
    p_ag_rm = ag_sub.add_parser("remove")
    p_ag_rm.add_argument("identificador")

    args = parser.parse_args()
    try:
        if args.cmd in {"doctor", "benchmark", "eval", "profile", "memory", "research", "monitor", "agenda", "backup", "restore"}:
            result = _executar_local(args)
        elif args.cmd == "status":
            result = send_request("status")
        elif args.cmd == "say":
            result = send_request("say", text=" ".join(args.text))
        elif args.cmd == "listen":
            result = send_request("listen")
        elif args.cmd == "voice":
            result = send_request("voice_ui")
        elif args.cmd == "terminal":
            result = send_request("terminal_ui")
        elif args.cmd == "server":
            result = send_request("server_ui")
        elif args.cmd == "wake":
            if args.mode == "status":
                result = send_request("status")
                result = {"ok": result.get("ok", False), "wakeword": result.get("wakeword", {})}
            else:
                result = send_request("wake", enabled=args.mode == "on")
        elif args.cmd == "gui":
            from app.alfred_launcher import open_gui
            return open_gui()
        elif args.cmd == "open":
            result = send_request("open", name=" ".join(args.name))
        elif args.cmd == "apps":
            result = send_request("list_apps", filter=args.filter)
        elif args.cmd == "gaming":
            result = send_request("gaming", enabled=args.mode == "on")
        else:
            result = send_request("stop")
        _print(result)
        return 0 if result.get("ok", False) else 1
    except Exception as exc:
        print(f"ALFRED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
