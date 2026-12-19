"""
Central de caminhos do ALFRED

Estrutura do projeto:

    A.L.F.R.E.D/
    ├── alfred.py                 ponto de entrada (HUD desktop)
    ├── caminhos_alfred.py        ESTE arquivo: único lugar que sabe onde cada coisa mora
    ├── iniciar_alfred.bat        launcher do HUD
    ├── abrir_manager_ui.bat      launcher do gerenciador do servidor
    ├── nucleo/                   cérebro: ferramentas, banco, multitarefa, personalidade, tempo
    ├── servicos/                 serviços: internet, visão, curiosidade, notificações, telegram
    ├── interface/                painéis da UI: patches, xadrez, programação, database
    ├── servidor/                 API (server_alfred), controlador, painel de controle
    ├── web/                      HUD web / PWA (index.html, manifest.json, sw.js)
    ├── recursos/                 ícones e outros recursos estáticos
    ├── dados/                    bancos .db e JSONs de memória/estado
    │   └── runtime/              pid, estado do controlador, estado ao vivo do PC
    ├── logs/                     logs do sistema e do servidor
    └── backups/                  backups gerados pelo sistema de patches

Os módulos continuam sendo importados pelo nome (ex.: `from ferramentas_alfred import X`),
porque este arquivo registra as subpastas de código no sys.path ao ser importado.
Todo ponto de entrada precisa fazer `import caminhos_alfred` ANTES de importar os demais módulos.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

PASTA_BASE = Path(__file__).resolve().parent

PASTA_NUCLEO = PASTA_BASE / "nucleo"
PASTA_SERVICOS = PASTA_BASE / "servicos"
PASTA_INTERFACE = PASTA_BASE / "interface"
PASTA_SERVIDOR = PASTA_BASE / "servidor"

PASTA_WEB = PASTA_BASE / "web"
PASTA_RECURSOS = PASTA_BASE / "recursos"

PASTA_DADOS = PASTA_BASE / "dados"
PASTA_RUNTIME = PASTA_DADOS / "runtime"
PASTA_LOGS = PASTA_BASE / "logs"
PASTA_BACKUPS = PASTA_BASE / "backups"

PASTAS_CODIGO = (PASTA_NUCLEO, PASTA_SERVICOS, PASTA_INTERFACE, PASTA_SERVIDOR)

PASTAS_BUSCA = (
    PASTA_BASE,
    PASTA_NUCLEO,
    PASTA_SERVICOS,
    PASTA_INTERFACE,
    PASTA_SERVIDOR,
    PASTA_WEB,
    PASTA_RECURSOS,
    PASTA_DADOS,
)

NOMES_PASTAS_INDEXAVEIS = ("nucleo", "servicos", "interface", "servidor", "web", "dados")

ARQUIVO_DB_PRINCIPAL = PASTA_DADOS / "alfred.db"
ARQUIVO_DB_MEMORIA = PASTA_DADOS / "alfred_memoria.db"

ARQUIVO_MEMORIA = PASTA_DADOS / "memoria_alfred.json"
ARQUIVO_ANOTACOES_ALFRED = PASTA_DADOS / "anotacoes_alfred.json"
ARQUIVO_ALFRED_ANOTACOES = PASTA_DADOS / "alfred_anotacoes.json"
ARQUIVO_PENSAMENTOS_ALFRED = PASTA_DADOS / "pensamentos_alfred.json"
ARQUIVO_ALFRED_PENSAMENTOS = PASTA_DADOS / "alfred_pensamentos.json"
ARQUIVO_ALFRED_LICOES = PASTA_DADOS / "alfred_licoes_ecc.json"

ARQUIVO_PATCHES = PASTA_DADOS / "patches_alfred.json"
ARQUIVO_SUGESTOES = PASTA_DADOS / "sugestoes_alfred.json"
ARQUIVO_NOTIFICACOES = PASTA_DADOS / "notificacoes_alfred.json"
ARQUIVO_METRICAS_TEMPO = PASTA_DADOS / "metricas_tempo_alfred.json"
ARQUIVO_PRAZOS = PASTA_DADOS / "prazos_alfred.json"
ARQUIVO_PERSONALIDADE = PASTA_DADOS / "perfil_personalidade.json"

ESTADO_PC_FILE = PASTA_RUNTIME / ".alfred_live_pc.json"
PID_FILE = PASTA_RUNTIME / ".alfred_server.pid"
STATE_FILE = PASTA_RUNTIME / ".alfred_controller_state.json"

LOG_SISTEMA = PASTA_LOGS / "alfred_sistema.log"
LOG_SERVIDOR = PASTA_LOGS / "alfred_server.log"

ARQUIVO_ICONE = PASTA_RECURSOS / "alfred.ico"


def garantir_pastas() -> None:
    """Garante diretórios essenciais; falhas de filesystem são fatais para o runtime."""
    for pasta in (PASTA_DADOS, PASTA_RUNTIME, PASTA_LOGS, PASTA_BACKUPS):
        try:
            pasta.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise RuntimeError(f"Não foi possível preparar o diretório do ALFRED: {pasta}") from exc


def registrar_sys_path() -> None:
    for pasta in reversed(PASTAS_CODIGO):
        p = str(pasta)
        if p not in sys.path:
            sys.path.insert(0, p)
    raiz = str(PASTA_BASE)
    if raiz not in sys.path:
        sys.path.append(raiz)


def localizar_arquivo_codigo(nome: str) -> Optional[Path]:
    if not nome:
        return None
    candidato = Path(nome)
    if candidato.is_absolute():
        return candidato if candidato.exists() else None

    direto = PASTA_BASE / candidato
    if direto.exists():
        return direto

    base = candidato.name
    for pasta in PASTAS_BUSCA:
        achado = pasta / base
        if achado.exists():
            return achado
    return None


def resolver_caminho_projeto(caminho: str) -> str:
    if not caminho:
        return str(PASTA_BASE)
    if os.path.isabs(caminho):
        return caminho
    achado = localizar_arquivo_codigo(caminho)
    if achado is not None:
        return str(achado)
    return str(PASTA_BASE / caminho)


def caminho_dado(nome: str) -> str:
    return str(PASTA_DADOS / nome)


garantir_pastas()
registrar_sys_path()

ARQUIVO_LICOES = (PASTA_DADOS / "licoes_alfred.json") if "PASTA_DADOS" in globals() else (PASTA_BASE / "dados" / "licoes_alfred.json")
