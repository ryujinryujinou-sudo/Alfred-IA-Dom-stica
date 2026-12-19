"""
Organiza uma pasta do A.L.F.R.E.D. que ainda tem arquivos soltos na raiz (estrutura antiga).

Uso (feche o HUD e o servidor antes):
    python organizar_projeto.py             -> só mostra o que seria feito (simulação)
    python organizar_projeto.py --aplicar   -> executa

Regras:
  * Código (.py, .bat, web, recursos): o arquivo da raiz é uma cópia antiga. Se a versão organizada
    já existe na subpasta, a cópia solta vai para _legado_raiz/ (nunca é apagada). Se não existe,
    o arquivo é movido para a subpasta.
  * Dados (.json, .db, -wal, -shm): vale o arquivo MAIS NOVO, pois a raiz pode ter dados vivos
    gerados depois do zip. O outro vai para _legado_raiz/.
  * .backups_alfred/ -> backups/ (mescla, sem sobrescrever).
  * Arquivos que o script não reconhece ficam onde estão e são listados no final.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
LEGADO = RAIZ / "_legado_raiz"

CODIGO = {
    "nucleo": ["ferramentas_alfred.py", "banco_alfred.py", "multitarefa_alfred.py", "personalidade.py", "tempo_alfred.py"],
    "servicos": ["internet_alfred.py", "visao_alfred.py", "curiosidade_alfred.py", "notificacao_alfred.py", "telegram_alfred.py"],
    "interface": ["patches_alfred.py", "xadrez_alfred.py", "programacao_alfred.py", "database_ui_alfred.py"],
    "servidor": ["server_alfred.py", "server_controller.py", "control_app.py", "manager_desktop.py"],
    "web": ["index.html", "manifest.json", "sw.js", "manager_ui.html"],
    "recursos": ["alfred.ico"],
}
DESTINO_CODIGO = {nome: pasta for pasta, nomes in CODIGO.items() for nome in nomes}
# Versões numeradas antigas do servidor (server_alfred_2.py ... server_alfred_5.py)
for _i in range(2, 10):
    DESTINO_CODIGO[f"server_alfred_{_i}.py"] = "servidor"

FICAM_NA_RAIZ = {
    "alfred.py", "caminhos_alfred.py", "organizar_projeto.py",
    "iniciar_alfred.bat", "abrir_manager_ui.bat",
}

EXTENSOES_DADOS = (".db", ".db-wal", ".db-shm", ".db-journal")
RUNTIME = {
    ".alfred_server.pid", ".alfred_controller_state.json", ".alfred_live_pc.json",
    "_alfred_server.pid", "_alfred_controller_state.json", "_alfred_live_pc.json",  # nomes sem o ponto
}
PIDS_ANTIGOS = {".alfred_server.pid", "_alfred_server.pid"}
NOME_RUNTIME_CORRETO = {
    "_alfred_server.pid": ".alfred_server.pid",
    "_alfred_controller_state.json": ".alfred_controller_state.json",
    "_alfred_live_pc.json": ".alfred_live_pc.json",
}


def classificar(arq: Path):
    """Retorna (pasta_destino, tipo, nome_final) ou None se não reconhecido."""
    nome = arq.name
    if nome in FICAM_NA_RAIZ:
        return None
    if nome in RUNTIME:
        return "dados/runtime", "runtime", NOME_RUNTIME_CORRETO.get(nome, nome)
    if nome in DESTINO_CODIGO:
        return DESTINO_CODIGO[nome], "codigo", nome
    if nome.endswith(".log"):
        return "logs", "dados", nome
    if nome.endswith(".json") or nome.lower().endswith(EXTENSOES_DADOS):
        return "dados", "dados", nome
    return None


def para_legado(arq: Path, aplicar: bool, log: list[str]) -> None:
    destino = LEGADO / arq.name
    if destino.exists():
        destino = LEGADO / f"{arq.stem}.{datetime.now():%Y%m%d_%H%M%S}{arq.suffix}"
    log.append(f"   copia solta -> _legado_raiz/{destino.name}")
    if aplicar:
        LEGADO.mkdir(exist_ok=True)
        shutil.move(str(arq), str(destino))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true", help="executa as movimentações (padrão: só simula)")
    args = ap.parse_args()
    aplicar = args.aplicar

    print(f"Raiz do projeto: {RAIZ}")
    print("MODO:", "APLICANDO" if aplicar else "SIMULAÇÃO (use --aplicar para executar)")
    print()

    movidos = 0
    ignorados: list[str] = []
    raiz_venceu: dict[str, bool] = {}  # banco.db -> True se a cópia da raiz foi a escolhida

    def eh_sidecar(a: Path) -> bool:
        return a.name.lower().endswith(("-wal", "-shm", "-journal"))

    for arq in sorted(RAIZ.iterdir(), key=lambda a: (eh_sidecar(a), a.name)):
        if not arq.is_file():
            continue
        if arq.name in PIDS_ANTIGOS:
            # PID antigo nunca é migrado: o número pode pertencer a outro programa hoje
            print(f"{arq.name}  (PID antigo; descartado para evitar encerrar o processo errado)")
            para_legado(arq, aplicar, [])
            movidos += 1
            continue
        cls = classificar(arq)
        if cls is None:
            if arq.name not in FICAM_NA_RAIZ:
                ignorados.append(arq.name)
            continue

        pasta, tipo, nome_final = cls
        destino = RAIZ / pasta / nome_final
        log: list[str] = []

        if not destino.exists() and eh_sidecar(arq) and raiz_venceu.get(arq.name.rsplit("-", 1)[0]) is False:
            log.append(f"{arq.name}  (o .db da raiz não foi o escolhido; este arquivo auxiliar vira legado)")
            para_legado(arq, aplicar, log)
            movidos += 1
        elif not destino.exists():
            log.append(f"{arq.name}  ->  {pasta}/{nome_final}")
            if aplicar:
                destino.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(arq), str(destino))
            movidos += 1
        elif tipo == "codigo":
            log.append(f"{arq.name}  (já existe em {pasta}/)")
            para_legado(arq, aplicar, log)
            movidos += 1
        else:  # dados / runtime / logs: fica o mais novo (os dados do zip vêm datados de 1980)
            if eh_sidecar(arq):
                base_db = arq.name.rsplit("-", 1)[0]
                raiz_ganha = raiz_venceu.get(base_db, arq.stat().st_mtime > destino.stat().st_mtime)
            else:
                raiz_ganha = arq.stat().st_mtime > destino.stat().st_mtime
                raiz_venceu[arq.name] = raiz_ganha

            if raiz_ganha:
                log.append(f"{arq.name}  (versão da raiz é a mais nova; passa a valer em {pasta}/{nome_final})")
                if aplicar:
                    destino_legado = LEGADO / f"{destino.stem}.zip_{datetime.now():%Y%m%d_%H%M%S}{destino.suffix}"
                    LEGADO.mkdir(exist_ok=True)
                    shutil.move(str(destino), str(destino_legado))
                    shutil.move(str(arq), str(destino))
                else:
                    log.append("   versão que veio no zip -> _legado_raiz/")
            else:
                log.append(f"{arq.name}  ({pasta}/{nome_final} é mais novo; a cópia da raiz vira legado)")
                para_legado(arq, aplicar, log)
            movidos += 1

        print("\n".join(log))

    # .backups_alfred -> backups
    antigo = RAIZ / ".backups_alfred"
    if antigo.is_dir():
        novo = RAIZ / "backups"
        itens = [p for p in antigo.iterdir() if p.is_file()]
        print(f".backups_alfred/  ->  backups/  ({len(itens)} arquivo(s))")
        if aplicar:
            novo.mkdir(exist_ok=True)
            for p in itens:
                alvo = novo / p.name
                if not alvo.exists():
                    shutil.move(str(p), str(alvo))
            try:
                antigo.rmdir()
            except OSError:
                pass  # sobrou algo (ex.: arquivo já existente); mantém a pasta antiga
        movidos += 1

    print()
    print(f"{movidos} item(ns) {'processado(s)' if aplicar else 'a processar'}.")
    if ignorados:
        print("Arquivos não reconhecidos (ficaram na raiz):")
        for n in ignorados:
            print("  -", n)
    if not aplicar:
        print("\nNada foi alterado. Rode novamente com --aplicar para executar.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
