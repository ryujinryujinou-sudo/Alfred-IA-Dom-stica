import os
import json
import sqlite3
import datetime
from typing import List, Dict, Any, Optional

import caminhos_alfred as _cam

PASTA_BASE = str(_cam.PASTA_BASE)  # raiz do projeto
CAMINHO_DB = str(_cam.ARQUIVO_DB_PRINCIPAL)


def conectar_db(caminho: str = CAMINHO_DB) -> sqlite3.Connection:
    """Abre conexão SQLite leve e rápida para múltiplas threads."""
    conn = sqlite3.connect(caminho, timeout=10.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA cache_size=-8000;")
    conn.execute("PRAGMA temp_store=MEMORY;")
    return conn


def _agora_str() -> str:
    return datetime.datetime.now().strftime("%d/%m/%Y %H:%M:%S")


def inicializar_tabela_aprendizados(conn: Optional[sqlite3.Connection] = None) -> None:
    fechar = False
    if conn is None:
        conn = conectar_db()
        fechar = True
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS aprendizados_ia (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                origem TEXT NOT NULL DEFAULT 'Sistema',
                categoria_ia TEXT NOT NULL DEFAULT 'Geral',
                subcategoria TEXT NOT NULL DEFAULT 'Conhecimento',
                titulo TEXT NOT NULL,
                resumo_ia TEXT NOT NULL,
                conteudo_completo TEXT NOT NULL,
                caminho_arquivo TEXT NOT NULL DEFAULT '',
                tags TEXT NOT NULL DEFAULT '',
                criado_em TEXT NOT NULL,
                atualizado_em TEXT NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_aprendizados_origem_titulo
                ON aprendizados_ia (origem, titulo);
            CREATE INDEX IF NOT EXISTS idx_aprendizados_cat
                ON aprendizados_ia (categoria_ia, id DESC);
            """
        )
        conn.commit()
    finally:
        if fechar:
            conn.close()


def inicializar_banco(caminho: str = CAMINHO_DB) -> None:
    """Cria todas as tabelas do ALFRED v13.0 e garante compatibilidade com DatabaseNeuralUI."""
    with conectar_db(caminho) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS anotacoes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                categoria TEXT NOT NULL DEFAULT 'Geral',
                titulo TEXT NOT NULL,
                conteudo TEXT NOT NULL,
                criado_em TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS pensamentos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tipo TEXT NOT NULL DEFAULT 'Sistema',
                titulo TEXT NOT NULL,
                detalhes TEXT NOT NULL,
                data TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS metricas_tempo (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                data_hora TEXT NOT NULL,
                timestamp REAL NOT NULL,
                tipo TEXT NOT NULL,
                nome TEXT NOT NULL,
                duracao_segundos REAL NOT NULL,
                sucesso INTEGER NOT NULL DEFAULT 1,
                detalhes TEXT NOT NULL DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_metricas_tipo_id
                ON metricas_tempo (tipo, id DESC);

            CREATE TABLE IF NOT EXISTS prazos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                criado_em TEXT NOT NULL,
                prazo_alvo TEXT NOT NULL,
                prazo_formatado TEXT NOT NULL,
                titulo TEXT NOT NULL,
                prioridade TEXT NOT NULL DEFAULT 'Normal',
                observacao TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pendente',
                progresso_pct INTEGER NOT NULL DEFAULT 0,
                resultado_parcial TEXT NOT NULL DEFAULT '',
                concluido_em TEXT,
                no_prazo INTEGER,
                tipo TEXT NOT NULL DEFAULT 'missao',
                prompt TEXT NOT NULL DEFAULT '',
                iniciado_em TEXT,
                ultima_execucao TEXT,
                tentativas INTEGER NOT NULL DEFAULT 0,
                erro TEXT NOT NULL DEFAULT '',
                resultado_final TEXT NOT NULL DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_prazos_status
                ON prazos (status, prazo_alvo ASC);

            CREATE TABLE IF NOT EXISTS notificacoes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                data_hora TEXT NOT NULL,
                categoria TEXT NOT NULL,
                titulo TEXT NOT NULL,
                mensagem TEXT NOT NULL,
                canal TEXT NOT NULL DEFAULT 'ambos',
                entregue_telegram INTEGER NOT NULL DEFAULT 0,
                entregue_pc INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_notif_id
                ON notificacoes (id DESC);

            CREATE TABLE IF NOT EXISTS meta_migracao (
                chave TEXT PRIMARY KEY,
                executado_em TEXT NOT NULL
            );
            """
        )
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(prazos)").fetchall()}
        if "progresso_pct" not in cols:
            conn.execute("ALTER TABLE prazos ADD COLUMN progresso_pct INTEGER NOT NULL DEFAULT 0;")
        if "resultado_parcial" not in cols:
            conn.execute("ALTER TABLE prazos ADD COLUMN resultado_parcial TEXT NOT NULL DEFAULT '';")
        novas_colunas = {
            "tipo": "ALTER TABLE prazos ADD COLUMN tipo TEXT NOT NULL DEFAULT 'missao'",
            "prompt": "ALTER TABLE prazos ADD COLUMN prompt TEXT NOT NULL DEFAULT ''",
            "iniciado_em": "ALTER TABLE prazos ADD COLUMN iniciado_em TEXT",
            "ultima_execucao": "ALTER TABLE prazos ADD COLUMN ultima_execucao TEXT",
            "tentativas": "ALTER TABLE prazos ADD COLUMN tentativas INTEGER NOT NULL DEFAULT 0",
            "erro": "ALTER TABLE prazos ADD COLUMN erro TEXT NOT NULL DEFAULT ''",
            "resultado_final": "ALTER TABLE prazos ADD COLUMN resultado_final TEXT NOT NULL DEFAULT ''",
        }
        for nome, sql in novas_colunas.items():
            if nome not in cols:
                conn.execute(sql)

        inicializar_tabela_aprendizados(conn)
        conn.commit()


def db_inserir_aprendizado_ia(
    titulo: str,
    resumo_ia: str = "",
    conteudo_completo: str = "",
    origem: str = "Sistema",
    categoria_ia: str = "Geral",
    subcategoria: str = "Conhecimento",
    caminho_arquivo: str = "",
    tags: str = "",
) -> int:
    agora = _agora_str()
    resumo = (resumo_ia or conteudo_completo[:220]).strip()
    conteudo = (conteudo_completo or resumo).strip()
    with conectar_db() as conn:
        inicializar_tabela_aprendizados(conn)
        conn.execute(
            """
            INSERT INTO aprendizados_ia
                (origem, categoria_ia, subcategoria, titulo, resumo_ia, conteudo_completo, caminho_arquivo, tags, criado_em, atualizado_em)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(origem, titulo) DO UPDATE SET
                categoria_ia = excluded.categoria_ia,
                resumo_ia = excluded.resumo_ia,
                conteudo_completo = excluded.conteudo_completo,
                caminho_arquivo = excluded.caminho_arquivo,
                tags = excluded.tags,
                atualizado_em = excluded.atualizado_em
            """,
            (origem, categoria_ia, subcategoria, titulo, resumo, conteudo, caminho_arquivo, tags, agora, agora),
        )
        row = conn.execute(
            "SELECT id FROM aprendizados_ia WHERE origem = ? AND titulo = ?", (origem, titulo)
        ).fetchone()
        return int(row["id"]) if row else 0


def db_listar_aprendizados_ia(
    categoria: Optional[str] = None,
    busca: str = "",
    limite: int = 150,
) -> List[Dict[str, Any]]:
    with conectar_db() as conn:
        inicializar_tabela_aprendizados(conn)
        sql = "SELECT * FROM aprendizados_ia WHERE 1=1"
        params: List[Any] = []
        if categoria and categoria.lower() not in ("todas", "todos", "all"):
            sql += " AND categoria_ia = ?"
            params.append(categoria)
        if busca.strip():
            termo = f"%{busca.strip()}%"
            sql += " AND (titulo LIKE ? OR resumo_ia LIKE ? OR tags LIKE ?)"
            params.extend([termo, termo, termo])
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limite)
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


def db_contar_categorias_aprendizados() -> Dict[str, int]:
    with conectar_db() as conn:
        inicializar_tabela_aprendizados(conn)
        rows = conn.execute(
            "SELECT categoria_ia, COUNT(*) as total FROM aprendizados_ia GROUP BY categoria_ia ORDER BY total DESC"
        ).fetchall()
        return {r["categoria_ia"]: int(r["total"]) for r in rows}


def db_atualizar_categoria_aprendizado(item_id: int, nova_categoria: str) -> bool:
    with conectar_db() as conn:
        cur = conn.execute(
            "UPDATE aprendizados_ia SET categoria_ia = ?, atualizado_em = ? WHERE id = ?",
            (nova_categoria, _agora_str(), item_id),
        )
        return cur.rowcount > 0


def db_sincronizar_aprendizados_legados(pasta_base: str = PASTA_BASE) -> int:
    inseridos = 0
    agora = _agora_str()
    with conectar_db() as conn:
        inicializar_tabela_aprendizados(conn)
        pastas_indexadas = []
        if pasta_base and os.path.isdir(pasta_base):
            pastas_indexadas.append(pasta_base)
            for sub in _cam.NOMES_PASTAS_INDEXAVEIS:
                p_sub = os.path.join(pasta_base, sub)
                if os.path.isdir(p_sub):
                    pastas_indexadas.append(p_sub)

        for pasta_scan in pastas_indexadas:
            for nome in os.listdir(pasta_scan):
                if nome.startswith(".") or nome == "__pycache__":
                    continue
                caminho = os.path.join(pasta_scan, nome)
                if not os.path.isfile(caminho):
                    continue
                ext = os.path.splitext(nome)[1].lower()
                if ext not in (".py", ".json", ".db", ".bat", ".md", ".txt"):
                    continue
                cat = "Código & Módulos" if ext == ".py" else ("Dados & Persistência" if ext in (".json", ".db") else "Recursos do Sistema")
                tam_kb = round(os.path.getsize(caminho) / 1024.0, 1)
                resumo = f"Arquivo registrado em {caminho} ({tam_kb} KB)."
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO aprendizados_ia
                        (origem, categoria_ia, subcategoria, titulo, resumo_ia, conteudo_completo, caminho_arquivo, tags, criado_em, atualizado_em)
                    VALUES ('Arquivo Local', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (cat, ext.lstrip(".").upper() or "ARQ", nome, resumo, resumo, caminho, f"arquivo,{ext.lstrip('.')}", agora, agora),
                )
                inseridos += cur.rowcount
                if cur.rowcount == 0:
                    conn.execute(
                        "UPDATE aprendizados_ia SET caminho_arquivo = ?, resumo_ia = ?, atualizado_em = ? "
                        "WHERE origem = 'Arquivo Local' AND titulo = ? AND caminho_arquivo <> ?",
                        (caminho, resumo, agora, nome, caminho),
                    )

        arq_anot = str(_cam.ARQUIVO_ANOTACOES_ALFRED)
        if os.path.exists(arq_anot):
            try:
                with open(arq_anot, "r", encoding="utf-8") as f:
                    lista = json.load(f)
                if isinstance(lista, list):
                    for item in lista[-100:]:
                        titulo = str(item.get("titulo", "")).strip()
                        conteudo = str(item.get("conteudo", "")).strip()
                        cat = str(item.get("categoria", "Geral")).strip() or "Geral"
                        if titulo:
                            cur = conn.execute(
                                """
                                INSERT OR IGNORE INTO aprendizados_ia
                                    (origem, categoria_ia, subcategoria, titulo, resumo_ia, conteudo_completo, caminho_arquivo, tags, criado_em, atualizado_em)
                                VALUES ('Anotação', ?, 'Nota Estruturada', ?, ?, ?, '', ?, ?, ?)
                                """,
                                (cat, titulo, conteudo[:240], conteudo, cat.lower(), agora, agora),
                            )
                            inseridos += cur.rowcount
            except Exception:
                pass
        conn.commit()
    return inseridos


def db_registrar_metrica_tempo(
    data_hora: str, timestamp: float, tipo: str, nome: str, duracao_segundos: float, sucesso: bool = True, detalhes: str = ""
) -> None:
    with conectar_db() as conn:
        conn.execute(
            """
            INSERT INTO metricas_tempo (data_hora, timestamp, tipo, nome, duracao_segundos, sucesso, detalhes)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (data_hora, timestamp, tipo, nome, duracao_segundos, 1 if sucesso else 0, detalhes[:400]),
        )


def db_listar_metricas_tempo(limite: int = 40) -> List[Dict[str, Any]]:
    with conectar_db() as conn:
        rows = conn.execute("SELECT * FROM metricas_tempo ORDER BY id DESC LIMIT ?", (limite,)).fetchall()
        return [dict(r) for r in rows]


def db_estatisticas_tempo() -> Dict[str, Any]:
    with conectar_db() as conn:
        total = conn.execute("SELECT COUNT(*) as c FROM metricas_tempo").fetchone()["c"]
        r_resp = conn.execute("SELECT AVG(duracao_segundos) as m FROM metricas_tempo WHERE tipo = 'resposta'").fetchone()["m"]
        r_ferr = conn.execute("SELECT AVG(duracao_segundos) as m FROM metricas_tempo WHERE tipo = 'ferramenta'").fetchone()["m"]
        return {
            "total": int(total or 0),
            "media_respostas": float(r_resp) if r_resp is not None else None,
            "media_ferramentas": float(r_ferr) if r_ferr is not None else None,
        }


def db_registrar_notificacao(
    data_hora: str, categoria: str, titulo: str, mensagem: str, canal: str = "ambos",
    entregue_telegram: bool = False, entregue_pc: bool = False
) -> None:
    with conectar_db() as conn:
        conn.execute(
            """
            INSERT INTO notificacoes (data_hora, categoria, titulo, mensagem, canal, entregue_telegram, entregue_pc)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (data_hora, categoria, titulo, mensagem, canal, 1 if entregue_telegram else 0, 1 if entregue_pc else 0),
        )


def db_listar_notificacoes(limite: int = 50) -> List[Dict[str, Any]]:
    with conectar_db() as conn:
        rows = conn.execute("SELECT * FROM notificacoes ORDER BY id DESC LIMIT ?", (limite,)).fetchall()
        return [dict(r) for r in rows]


def db_inserir_prazo(
    titulo: str, prazo_alvo_iso: str, prazo_formatado: str, prioridade: str = "Normal", observacao: str = "",
    tipo: str = "missao", prompt: str = "",
) -> int:
    with conectar_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO prazos (criado_em, prazo_alvo, prazo_formatado, titulo, prioridade, observacao, status, progresso_pct, resultado_parcial, tipo, prompt)
            VALUES (?, ?, ?, ?, ?, ?, 'pendente', 0, '', ?, ?)
            """,
            (_agora_str(), prazo_alvo_iso, prazo_formatado, titulo, prioridade, observacao, tipo, prompt),
        )
        return int(cur.lastrowid or 0)


def db_listar_prazos(status: Optional[str] = None) -> List[Dict[str, Any]]:
    with conectar_db() as conn:
        if status and status != "todos":
            rows = conn.execute("SELECT * FROM prazos WHERE status = ? ORDER BY prazo_alvo ASC", (status,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM prazos ORDER BY CASE status WHEN 'em_andamento' THEN 0 WHEN 'pendente' THEN 1 ELSE 2 END, prazo_alvo ASC").fetchall()
        return [dict(r) for r in rows]


def db_atualizar_progresso_prazo(prazo_id: int, progresso_pct: int, resultado_parcial: str = "", status: str = "em_andamento") -> None:
    with conectar_db() as conn:
        conn.execute(
            "UPDATE prazos SET progresso_pct = ?, resultado_parcial = ?, status = ? WHERE id = ?",
            (min(100, max(0, progresso_pct)), resultado_parcial, status, prazo_id),
        )


def db_concluir_prazo(prazo_id: int, resultado_final: str = "", no_prazo: bool = True) -> bool:
    with conectar_db() as conn:
        cur = conn.execute(
            """
            UPDATE prazos
            SET status = 'concluido', progresso_pct = 100, resultado_parcial = ?, concluido_em = ?, no_prazo = ?
            WHERE id = ?
            """,
            (resultado_final, _agora_str(), 1 if no_prazo else 0, prazo_id),
        )
        return cur.rowcount > 0


def db_obter_prazo(prazo_id: int) -> Dict[str, Any] | None:
    with conectar_db() as conn:
        row = conn.execute("SELECT * FROM prazos WHERE id = ?", (prazo_id,)).fetchone()
        return dict(row) if row else None


def db_iniciar_prazo(prazo_id: int) -> bool:
    agora = _agora_str()
    with conectar_db() as conn:
        cur = conn.execute(
            "UPDATE prazos SET status = 'em_andamento', iniciado_em = COALESCE(iniciado_em, ?), ultima_execucao = ?, tentativas = tentativas + 1, erro = '' WHERE id = ? AND status IN ('pendente','em_andamento')",
            (agora, agora, prazo_id),
        )
        return cur.rowcount > 0


def db_registrar_erro_prazo(prazo_id: int, erro: str) -> bool:
    with conectar_db() as conn:
        cur = conn.execute(
            "UPDATE prazos SET status = 'em_andamento', erro = ?, ultima_execucao = ? WHERE id = ?",
            (str(erro)[:2000], _agora_str(), prazo_id),
        )
        return cur.rowcount > 0


def db_cancelar_prazo(prazo_id: int) -> bool:
    with conectar_db() as conn:
        cur = conn.execute("UPDATE prazos SET status = 'cancelado', concluido_em = ? WHERE id = ? AND status NOT IN ('concluido','cancelado','expirado')", (_agora_str(), prazo_id))
        return cur.rowcount > 0


def db_expirar_prazo(prazo_id: int) -> bool:
    with conectar_db() as conn:
        cur = conn.execute("UPDATE prazos SET status = 'expirado', no_prazo = 0, concluido_em = ? WHERE id = ? AND status NOT IN ('concluido','cancelado','expirado')", (_agora_str(), prazo_id))
        return cur.rowcount > 0
