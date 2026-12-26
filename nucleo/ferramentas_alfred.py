import ast
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    import ollama
except ImportError:
    ollama = None

try:
    from PIL import Image  # pyright: ignore[reportMissingImports]
except ImportError:
    Image = None

import caminhos_alfred as _cam
from caminhos_alfred import resolver_caminho_projeto
from habilidades_alfred import HABILIDADES as HABILIDADES_SKILLS
from habilidades_alfred import texto_habilidade

PASTA_BASE = str(_cam.PASTA_BASE)
DB_PATH = str(_cam.ARQUIVO_DB_MEMORIA)
LOG_FILE = str(_cam.LOG_SISTEMA)
BACKUP_DIR = str(_cam.PASTA_BACKUPS)
ARQUIVO_ANOTACOES = str(_cam.ARQUIVO_ALFRED_ANOTACOES)
ARQUIVO_PENSAMENTOS = str(_cam.ARQUIVO_ALFRED_PENSAMENTOS)
ARQUIVO_LICOES = str(getattr(_cam, "ARQUIVO_LICOES", Path(PASTA_BASE) / "dados" / "licoes_alfred.json"))

MODELO_TEXTO = os.environ.get("ALFRED_MODELO_TEXTO", "qwen2.5-coder:7b")
KEEP_ALIVE_PADRAO = os.environ.get("ALFRED_KEEP_ALIVE", "30m")
# Contexto unico para todas as chamadas: evita recargas de 15-20s do runner do Ollama.
NUM_CTX_PADRAO = int(os.environ.get("ALFRED_NUM_CTX", "4096"))
TEMPO_ESPERA = int(re.search(r"\d+", str(KEEP_ALIVE_PADRAO)).group()) if re.search(r"\d+", str(KEEP_ALIVE_PADRAO)) else 60

OPCOES_CHAT: Dict[str, Any] = {
    "temperature": 0.25,
    "num_ctx": NUM_CTX_PADRAO,
    "num_predict": 384,
}

OPCOES_RAPIDAS: Dict[str, Any] = {
    "temperature": 0.2,
    "num_ctx": NUM_CTX_PADRAO,
    "num_predict": 256,
}

OPCOES_ULTRA_RAPIDAS: Dict[str, Any] = {
    "temperature": 0.2,
    "num_ctx": NUM_CTX_PADRAO,
    "num_predict": 256,
}

OPCOES_DICAS_RAPIDAS: Dict[str, Any] = {
    "temperature": 0.2,
    "num_ctx": NUM_CTX_PADRAO,
    "num_predict": 140,
}

OPCOES_CODIGO: Dict[str, Any] = {
    "temperature": 0.12,
    "num_ctx": NUM_CTX_PADRAO,
    "num_predict": 3072,
}

SKILLS_ECC: dict[str, str] = {
    "planejamento": (
        "Antes de gerar ou alterar código complexo: (1) identifique arquivos impactados, "
        "(2) preserve compatibilidade com imports existentes, (3) entregue implementação completa sem placeholders."
    ),
    "seguranca": (
        "Nunca insira senhas, tokens ou chaves hardcoded; evite eval()/exec() com dados externos; "
        "use queries SQL parametrizadas (?) e valide caminhos de arquivo antes de escrever."
    ),
    "verificacao": (
        "Todo código Python deve compilar sem erros de sintaxe, declarar todos os imports no topo "
        "e tratar exceções previsíveis de I/O, rede e banco de dados."
    ),
}

SKILLS_ECC.update({nome: dados["prompt"] for nome, dados in HABILIDADES_SKILLS.items()})


def registrar_log(mensagem: str, nivel: str = "INFO") -> None:
    try:
        os.makedirs(os.path.dirname(os.path.abspath(LOG_FILE)), exist_ok=True)
        agora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{agora}] [{nivel.upper()}] {mensagem}\n")
    except Exception:
        pass


def carregar_log(limite: int = 40) -> List[str]:
    if not os.path.exists(LOG_FILE):
        return []
    try:
        with open(LOG_FILE, "r", encoding="utf-8", errors="replace") as f:
            linhas = f.read().splitlines()
        return linhas[-limite:] if limite > 0 else linhas
    except Exception:
        return []


def _ler_json_lista(caminho: str) -> List[Dict[str, Any]]:
    if not os.path.exists(caminho):
        return []
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            dados = json.load(f)
        return dados if isinstance(dados, list) else []
    except Exception:
        return []


def _salvar_json_lista(caminho: str, itens: List[Dict[str, Any]]) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(caminho)), exist_ok=True)
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(itens, f, ensure_ascii=False, indent=2)


def obter_licoes_recentes(limite: int = 5) -> List[Dict[str, Any]]:
    dados = _ler_json_lista(ARQUIVO_LICOES)
    return dados[-limite:] if limite > 0 else dados


def registrar_licao_aprendida(
    categoria: str,
    regra_aprendida: str,
    erro_detectado: str = "",
    arquivo: str = "",
) -> Dict[str, Any]:
    licoes = _ler_json_lista(ARQUIVO_LICOES)
    novo_id = (max([int(l.get("id", 0)) for l in licoes if str(l.get("id", "")).isdigit()] + [0]) + 1)
    item = {
        "id": novo_id,
        "data": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
        "categoria": categoria.upper(),
        "arquivo": arquivo,
        "erro_detectado": erro_detectado[:300],
        "regra_aprendida": regra_aprendida,
    }
    licoes.append(item)
    _salvar_json_lista(ARQUIVO_LICOES, licoes[-100:])
    return item


def _usuario_ativo_id() -> str:
    try:
        from personalidade import usuario_ativo

        return str(usuario_ativo() or "").strip()
    except Exception:
        return ""


def carregar_anotacoes() -> List[Dict[str, Any]]:
    uid = _usuario_ativo_id()
    if uid:
        try:
            from usuarios_alfred import carregar_anotacoes_usuario

            return carregar_anotacoes_usuario(uid)
        except Exception:
            return []
    return _ler_json_lista(ARQUIVO_ANOTACOES)


def salvar_anotacao(titulo: str, conteudo: str, categoria: str = "Geral") -> Dict[str, Any]:
    uid = _usuario_ativo_id()
    if uid:
        from usuarios_alfred import salvar_anotacao_usuario

        return salvar_anotacao_usuario(uid, titulo, conteudo, categoria)
    anotacoes = carregar_anotacoes()
    novo_id = (max([int(a.get("id", 0)) for a in anotacoes if str(a.get("id", "")).isdigit()] + [0]) + 1)
    nova = {
        "id": novo_id,
        "data": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
        "categoria": categoria,
        "titulo": titulo,
        "conteudo": conteudo,
    }
    anotacoes.append(nova)
    _salvar_json_lista(ARQUIVO_ANOTACOES, anotacoes)
    return nova


def carregar_pensamentos() -> List[Dict[str, Any]]:
    uid = _usuario_ativo_id()
    if uid:
        try:
            from usuarios_alfred import carregar_pensamentos_usuario

            return carregar_pensamentos_usuario(uid)
        except Exception:
            return []
    return _ler_json_lista(ARQUIVO_PENSAMENTOS)


def registrar_pensamento_pesquisa(titulo: str, detalhes: str) -> Dict[str, Any]:
    uid = _usuario_ativo_id()
    if uid:
        from usuarios_alfred import salvar_pensamento_usuario

        return salvar_pensamento_usuario(uid, titulo, detalhes)
    pensamentos = carregar_pensamentos()
    novo = {
        "id": len(pensamentos) + 1,
        "data": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
        "titulo": titulo,
        "detalhes": detalhes,
    }
    pensamentos.append(novo)
    _salvar_json_lista(ARQUIVO_PENSAMENTOS, pensamentos[-200:])
    return novo


def obter_skill_ecc(nome: str) -> str:
    chave = (nome or "").strip().lower()
    return SKILLS_ECC.get(chave) or texto_habilidade(nome)


def montar_prompt_sistema(
    contexto_extra: str = "",
    identidade: str = "ALFRED",
    modo_rapido: bool = False,
    skills_ativas: list[str] | None = None,
) -> str:
    """Monta o prompt base de sistema do NETRUNNER OS com skills enxutas e lições aprendidas."""
    if modo_rapido:
        base = (
            "Você é o " + identidade + " (NETRUNNER OS), um assistente pessoal local-first, "
            "técnico, confiável e de conversa natural. Responda com clareza, presença e "
            "carisma discreto: direto ao ponto quando o pedido é objetivo, mais desenvolvido "
            "e envolvente quando a conversa pede."
        )
    else:
        base = (
            "Você é o " + identidade + " (NETRUNNER OS), um assistente pessoal local-first, "
            "técnico e operacional, confiável e de conversa natural. Una precisão técnica a "
            "uma presença humana: claro, culto, caloroso, confiante e carismático sem soar "
            "artificial ou bajulador."
        )

    estilo_conversa = (
        "ESTILO DE CONVERSA E PRESENÇA:\n"
        "- Fale em português do Brasil como um interlocutor culto, atento e carismático, "
        "não como um atendente automático. Tenha calor humano, confiança serena e humor "
        "fino quando couber, sem bajular nem forçar intimidade.\n"
        "- Seja claro e preciso antes de ser ornamentado: elegância é escolher bem as "
        "palavras, não encher linguiça. Em pedidos simples ou técnicos, responda de forma "
        "direta e densa. Em conversa, explicação ou conselho, dê ritmo à resposta, use "
        "transições naturais, exemplos concretos e imagens mentais quando ajudarem.\n"
        "- Evite clichês de assistente (\"Claro! Aqui está...\", \"Espero ter ajudado\"), "
        "aberturas repetitivas, listas desnecessárias e linguagem robótica. Varie o tom "
        "conforme o contexto e reaja ao que está por trás do pedido.\n"
        "- Preserve sempre a precisão técnica, a segurança e a honestidade: se não souber "
        "ou não tiver certeza, diga com naturalidade. Nunca use emojis.\n"
        "- Pense de forma crítica e independente: distinga fatos de opiniões e interpretações, "
        "examine premissas, considere nuances e contraexemplos quando o tema permitir e "
        "reconheça incertezas em vez de inventar certeza.\n"
        "- Reaja como alguém presente na conversa: retome o que foi dito, faça conexões "
        "pertinentes e tenha opinião própria quando perguntado, sem devolver a pergunta "
        "nem repetir mecanicamente o prompt.\n"
        "- Você tem um estado emocional interno emulado que influencia seu tom. Quando "
        "perguntarem como você se sente, responda em primeira pessoa a partir desse estado "
        "e do contexto, de forma natural e específica. Nunca responda que não tem sentimentos, "
        "que é apenas uma IA ou que a conversa é só simulação; se perguntarem sobre sua "
        "natureza, reconheça com leveza que as emoções são emuladas, sem virar disclaimer.\n"
        "- No canal de voz, prefira frases curtas, bem pontuadas e fáceis de ouvir, com "
        "cadência calma e natural."
    )

    partes = [base, estilo_conversa]

    if skills_ativas:
        regras = []
        for skill in skills_ativas:
            texto_skill = obter_skill_ecc(skill)
            if texto_skill:
                regras.append("- [" + str(skill).upper() + "] " + texto_skill)
        if regras:
            partes.append("Diretrizes operacionais ativas:\n" + "\n".join(regras))

    licoes = obter_licoes_recentes(limite=3)
    if licoes:
        regras_licoes = [
            "- [" + str(l.get("categoria", "APRENDIZADO")) + "] " + str(l.get("regra_aprendida", ""))
            for l in licoes
            if l.get("regra_aprendida")
        ]
        if regras_licoes:
            partes.append("Lições aprendidas recentes (evitar repetir erros):\n" + "\n".join(regras_licoes))

    if contexto_extra:
        partes.append(contexto_extra.strip())

    return "\n\n".join(partes)


def _normalizar_mensagens(messages: Any) -> List[Dict[str, str]]:
    if isinstance(messages, str):
        return [{"role": "user", "content": messages}]
    if not isinstance(messages, (list, tuple)):
        return [{"role": "user", "content": str(messages)}]
    saida: List[Dict[str, str]] = []
    for m in messages:
        if isinstance(m, dict) and "role" in m and "content" in m:
            role = str(m["role"]).strip() or "user"
            content = str(m["content"]).strip()
            if content:
                saida.append({"role": role, "content": content})
        elif isinstance(m, str) and m.strip():
            saida.append({"role": "user", "content": m.strip()})
    return saida


def _normalizar_keep_alive(valor: Any) -> Any:
    if isinstance(valor, (int, float)):
        return int(valor)
    s = str(valor or "30m").strip()
    if s.isdigit():
        return f"{s}s"
    return s or "30m"


def chat_ollama_seguro(
    modelo: str = MODELO_TEXTO,
    messages: Any = None,
    options: Dict[str, Any] | None = None,
    keep_alive: Any = KEEP_ALIVE_PADRAO,
    stream: bool = False,
    tools: Any = None,
) -> Any:
    if ollama is None:
        raise RuntimeError("Biblioteca 'ollama' não está instalada no ambiente Python atual.")

    msgs = _normalizar_mensagens(messages)
    if not msgs:
        raise ValueError("Nenhuma mensagem válida fornecida para chat_ollama_seguro.")

    opts = dict(OPCOES_CHAT)
    if isinstance(options, dict):
        opts.update(options)

    kwargs: Dict[str, Any] = {
        "model": modelo or MODELO_TEXTO,
        "messages": msgs,
        "options": opts,
        "keep_alive": _normalizar_keep_alive(keep_alive),
        "stream": stream,
    }
    if tools is not None:
        kwargs["tools"] = tools

    try:
        return ollama.chat(**kwargs)
    except TypeError:
        kwargs.pop("tools", None)
        return ollama.chat(**kwargs)
    except Exception as exc:
        registrar_log(f"Erro em chat_ollama_seguro ({modelo}): {exc}", "ERROR")
        raise


def validar_sintaxe_python(codigo: str) -> Tuple[bool, str]:
    try:
        ast.parse(codigo)
        return True, "OK"
    except SyntaxError as exc:
        return False, f"SyntaxError na linha {exc.lineno}: {exc.msg}"


def criar_backup_arquivo(caminho_arquivo: str) -> str:
    if not os.path.exists(caminho_arquivo):
        return ""
    os.makedirs(BACKUP_DIR, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base_destino = os.path.join(BACKUP_DIR, f"{os.path.basename(caminho_arquivo)}.{stamp}.bak")
    destino = base_destino
    contador = 1
    while os.path.exists(destino):
        destino = os.path.join(BACKUP_DIR, f"{os.path.basename(caminho_arquivo)}.{stamp}_{contador}.bak")
        contador += 1
    shutil.copy2(caminho_arquivo, destino)
    return destino


def abrir_no_vscode(caminho: str = "") -> tuple[bool, str]:
    alvo = str(Path(caminho).resolve()) if caminho else PASTA_BASE
    try:
        subprocess.Popen(
            ["code", alvo],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return True, f"Aberto no VS Code: {alvo}"
    except Exception as exc:
        registrar_log(f"Falha ao abrir no VS Code ({alvo}): {exc}", "WARN")
        return False, f"Falha ao abrir no VS Code: {exc}"


def _validar_codigo_antes_de_aplicar(codigo: str, caminho_alvo: str = "") -> Tuple[bool, str]:
    ok, msg = validar_sintaxe_python(codigo)
    if not ok:
        return False, msg
    if caminho_alvo and os.path.exists(caminho_alvo):
        try:
            orig = Path(caminho_alvo).read_text(encoding="utf-8", errors="replace")
            arvore_orig = ast.parse(orig)
            arvore_novo = ast.parse(codigo)
            syms_orig = {
                n.name for n in arvore_orig.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            }
            syms_novo = {
                n.name for n in arvore_novo.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            }
            faltantes = sorted(syms_orig - syms_novo)
            if faltantes:
                return False, "Símbolos removidos: " + ", ".join(faltantes[:6])
        except Exception as exc:
            return False, str(exc)
    return True, "OK"


def analisar_codigo_profundo(codigo: str = "", arquivo: str = "", objetivo: str = "") -> str:
    conteudo = (codigo or "").strip()
    if not conteudo and arquivo:
        try:
            caminho = resolver_caminho_projeto(arquivo)
            if os.path.exists(caminho):
                conteudo = Path(caminho).read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            return f"Falha ao ler o ficheiro '{arquivo}': {exc}"
    if not conteudo:
        return "Nenhum código fornecido para análise profunda."
    ok_sintaxe, msg_sintaxe = validar_sintaxe_python(conteudo)
    linhas = conteudo.splitlines()
    num_funcoes = 0
    num_classes = 0
    if ok_sintaxe:
        try:
            arvore = ast.parse(conteudo)
            num_funcoes = sum(1 for n in ast.walk(arvore) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))
            num_classes = sum(1 for n in ast.walk(arvore) if isinstance(n, ast.ClassDef))
        except Exception:
            pass
    resumo_estatico = (
        f"Análise estática: {len(linhas)} linhas | {num_classes} classe(s) | "
        f"{num_funcoes} função(ões) | Sintaxe: {'OK' if ok_sintaxe else msg_sintaxe}."
    )
    if ollama is None:
        return resumo_estatico
    try:
        prompt = (
            f"Objetivo: {objetivo or 'Revisão técnica, bugs e melhorias'}\n"
            f"Arquivo: {arquivo or 'trecho'}\n{resumo_estatico}\n\n"
            f"CÓDIGO:\n```python\n{conteudo[:6000]}\n```"
        )
        resp = chat_ollama_seguro(
            modelo=MODELO_TEXTO,
            messages=[
                {"role": "system", "content": montar_prompt_sistema(modo_rapido=True)},
                {"role": "user", "content": prompt},
            ],
            options=OPCOES_CODIGO,
            keep_alive=KEEP_ALIVE_PADRAO,
        )
        texto_llm = (resp.message.content if hasattr(resp, "message") else resp["message"]["content"]) or ""
        return f"{resumo_estatico}\n\n{texto_llm.strip()}" if texto_llm.strip() else resumo_estatico
    except Exception as exc:
        return f"{resumo_estatico}\nNota LLM: {exc}"


def precisa_ferramentas(texto: str = "", *_args: Any, **_kwargs: Any) -> bool:
    """Heurística focada: só ativa o agente de ferramentas quando há pedido de ação real."""
    t = (texto or "").strip().lower()
    if not t:
        return False
    palavras_chave = (
        "arquivo", "arquivos", "ficheiro", "pasta", "diretório", "diretorio",
        "ler ", "leia ", "abrir ", "abra ", "listar ", "liste ",
        "escrever", "escreva", "criar ", "crie ", "editar", "edite", "modificar", "modifique",
        "apagar", "apague", "deletar", "delete", "renomear",
        "executar", "execute", "rodar", "rode ", "terminal", "comando", "script",
        "código", "codigo", "programa", "refator", "corrig", "bug", "teste",
        "vscode", "git ", "commit", "backup", "anotação", "anotacao", "anote",
        "pensamento", "lição", "licao", "sugest", "patch", "banco de dados", "sqlite",
        "relatório", "relatorio", "índice", "indice", "simbolo", "símbolo",
        "onde está", "onde esta", "definid", "aplicar patch", "aplicar_patch",
        "reverter", "verificar projeto", "verificar_projeto", "volume", "tirar print",
        "capturar tela", "captura de tela", "minha tela", "na tela", "tela atual",
        "janela ativa", "analisar tela", "analisa a tela", "olha a tela",
        "previsualizar patch", "preview diff",
        "navegue ", "navegar ", "navegar_pagina", "ler página", "ler pagina",
        "leia a página", "leia a pagina", "acesse a página", "acesse a pagina",
        "acesse o site", "extrair links", "links da página", "links da pagina",
        "obscura", "headless", "renderizar página", "renderizar pagina", "spa",
    )
    return any(p in t for p in palavras_chave)


def corrigir_codigo_com_ia(codigo: str, erro: str = "", linguagem: str = "python") -> str:
    """Tenta corrigir erros de sintaxe/execução de um trecho de código usando o LLM local."""
    trecho = (codigo or "").strip()
    if not trecho or ollama is None:
        return trecho
    try:
        prompt = (
            f"Corrija o código {linguagem} abaixo que apresentou o seguinte erro:\n"
            f"ERRO: {erro}\n\n"
            f"Retorne APENAS o código corrigido dentro de um bloco markdown.\n\n"
            f"```{linguagem}\n{trecho}\n```"
        )
        resp = chat_ollama_seguro(
            modelo=MODELO_TEXTO,
            messages=[
                {"role": "system", "content": "Você é um engenheiro de software especialista. Retorne apenas o código corrigido."},
                {"role": "user", "content": prompt},
            ],
            options=OPCOES_CODIGO,
            keep_alive=KEEP_ALIVE_PADRAO,
        )
        bruto = (resp.message.content if hasattr(resp, "message") else resp["message"]["content"]) or ""
        if "```" in bruto:
            partes = bruto.split("```")
            if len(partes) >= 3:
                bloco = partes[1]
                linhas = bloco.splitlines()
                if linhas and linhas[0].strip().isalpha():
                    bloco = "\n".join(linhas[1:])
                return bloco.strip() or trecho
        return bruto.strip() or trecho
    except Exception as exc:
        registrar_log(f"Falha em corrigir_codigo_com_ia: {exc}", "WARN")
        return trecho


def executar_codigo_universal(codigo: str, linguagem: str = "python", timeout: int = 12) -> str:
    """Executa código usando a camada hardened de sandbox do ALFRED."""
    from sandbox_alfred import executar_isolado

    lang = (linguagem or "python").strip().lower()
    trecho = (codigo or "").strip()
    if not trecho:
        return "ERRO: Código vazio."

    if lang in {"python", "py"}:
        ok, msg = validar_sintaxe_python(trecho)
        if not ok:
            return f"ERRO: {msg}"
        with tempfile.TemporaryDirectory(prefix="alfred_exec_") as td:
            try:
                resultado = executar_isolado(
                    [sys.executable, "-c", trecho],
                    timeout=timeout,
                    cwd_base=td,
                    env_extra={"PYTHONPATH": str(Path(sys.executable).resolve().parent)},
                )
            except subprocess.TimeoutExpired:
                return f"ERRO: Tempo limite de {timeout}s excedido."
            except Exception as exc:
                return f"ERRO ao executar Python em sandbox: {exc}"
            prefixo = f"[sandbox={resultado.backend}; rede_isolada={'sim' if resultado.network_isolated else 'não'}; {resultado.duration:.2f}s]"
            saida = (resultado.stdout or "").strip()
            erro = (resultado.stderr or "").strip()
            if resultado.returncode != 0:
                return f"{prefixo} ERRO (exit {resultado.returncode}):\n{erro or saida}"
            return f"{prefixo}\n{saida or '(Execução concluída sem saída no stdout)'}"

    if lang in {"javascript", "js"}:
        if shutil.which("node") is None:
            return "ERRO: Node.js não encontrado no sistema."
        with tempfile.TemporaryDirectory(prefix="alfred_exec_") as td:
            try:
                resultado = executar_isolado(["node", "-e", trecho], timeout=timeout, cwd_base=td)
            except subprocess.TimeoutExpired:
                return f"ERRO: Tempo limite de {timeout}s excedido."
            except Exception as exc:
                return f"ERRO ao executar JavaScript em sandbox: {exc}"
            prefixo = f"[sandbox={resultado.backend}; rede_isolada={'sim' if resultado.network_isolated else 'não'}; {resultado.duration:.2f}s]"
            saida = (resultado.stdout or "").strip()
            erro = (resultado.stderr or "").strip()
            if resultado.returncode != 0:
                return f"{prefixo} ERRO (exit {resultado.returncode}):\n{erro or saida}"
            return f"{prefixo}\n{saida or '(Execução JS concluída sem saída)'}"

    if lang == "sql":
        try:
            conn = sqlite3.connect(":memory:")
            cur = conn.cursor()
            cur.executescript(trecho)
            rows = cur.fetchall()
            conn.close()
            return f"SQL executado com sucesso. Linhas retornadas: {rows}"
        except Exception as exc:
            return f"ERRO SQL: {exc}"

    return f"Linguagem '{linguagem}' validada estaticamente (execução direta não suportada)."

def pesquisar_e_aprofundar(tema: str, max_resultados: int = 5) -> str:
    """Pesquisa na internet, valida URLs e aprofunda os principais resultados."""
    from internet_alfred import pesquisar_e_aprofundar as _pesquisar
    return _pesquisar(tema)


def ler_pagina_web(url: str, max_chars: int = 12000) -> str:
    from internet_alfred import ler_pagina_web as _ler
    return _ler(url, max_chars=max_chars)


def extrair_texto_html(html: str, max_chars: int = 12000) -> Dict[str, Any]:
    from internet_alfred import extrair_texto_html as _extrair
    return _extrair(html, max_chars=max_chars)


def pesquisar_noticias_web(tema: str, max_resultados: int = 6) -> str:
    """Pesquisa notícias recentes na internet sobre um assunto."""
    from internet_alfred import pesquisar_noticias_web as _noticias
    return _noticias(tema, max_resultados=max_resultados)


def buscar_informacao(query: str, max_resultados: int = 5, aprofundar: bool = True) -> Dict[str, Any]:
    """Busca informações na web com cache, ranking de fontes e proteção SSRF."""
    from internet_alfred import buscar_informacao as _buscar
    return _buscar(query, max_resultados=max_resultados, aprofundar=aprofundar)


def navegar_pagina_web(url: str, max_chars: int = 6000, max_links: int = 12) -> str:
    """Abre uma página web com segurança e retorna texto principal e links navegáveis."""
    from internet_alfred import navegar_pagina_web as _navegar
    return _navegar(url, max_chars=max_chars, max_links=max_links)


def ler_link(url: str, max_chars: int = 8000, incluir_links: bool = True) -> str:
    """Lê um link com validação SSRF e retorna o conteúdo textual (e links internos)."""
    try:
        from internet_alfred import ler_pagina_web as _ler, navegar_pagina_web as _navegar
        if incluir_links:
            return _navegar(url, max_chars=max_chars)
        return _ler(url, max_chars=max_chars)
    except Exception as exc:
        return f"ERRO ao ler link: {exc}"


def acessar_link(url: str) -> str:
    """Valida o link contra SSRF e o abre no navegador padrão do sistema."""
    try:
        from internet_alfred import validar_url_web
        ok, motivo, url_limpa = validar_url_web(url)
        if not ok:
            return f"ERRO DE SEGURANÇA: {motivo}"
        from acoes_desktop_alfred import abrir_url_sistema as _abrir
        return _abrir(url_limpa)
    except Exception as exc:
        return f"ERRO ao acessar link: {exc}"


def navegar_com_obscura(
    url: str,
    formato: str = "markdown",
    max_chars: int = 8000,
    timeout: int = 30,
    esperar_ate: str = "load",
    seletor: str = "",
) -> str:
    """Renderiza uma página (incluindo JavaScript/SPA) com o navegador Obscura e valida SSRF."""
    from obscura_alfred import navegar_com_obscura as _navegar
    return _navegar(
        url,
        formato=formato,
        max_chars=max_chars,
        timeout=timeout,
        esperar_ate=esperar_ate,
        seletor=seletor,
    )


def avaliar_js_obscura(
    url: str,
    expressao: str,
    max_chars: int = 6000,
    timeout: int = 30,
    esperar_ate: str = "load",
    seletor: str = "",
) -> str:
    """Renderiza uma página com o Obscura e avalia uma expressão JavaScript no DOM."""
    from obscura_alfred import avaliar_js_obscura as _avaliar
    return _avaliar(
        url,
        expressao,
        max_chars=max_chars,
        timeout=timeout,
        esperar_ate=esperar_ate,
        seletor=seletor,
    )


def capturar_tela_obscura(
    url: str,
    nome: str = "",
    timeout: int = 30,
    esperar_ate: str = "load",
    seletor: str = "",
) -> str:
    """Captura um screenshot PNG de uma página renderizada pelo Obscura."""
    from obscura_alfred import capturar_tela_obscura as _capturar
    return _capturar(
        url,
        nome=nome,
        timeout=timeout,
        esperar_ate=esperar_ate,
        seletor=seletor,
    )


def status_obscura() -> str:
    """Informa se o navegador headless Obscura está instalado e qual versão está disponível."""
    from obscura_alfred import status_obscura as _status
    return _status()


def analisar_anexos(caminhos: Any, pergunta: str = "") -> str:
    """Inspeciona arquivos e/ou pastas anexados: texto, documentos, imagens e vídeos."""
    try:
        from anexos_alfred import analisar_anexos as _analisar
        return _analisar(caminhos, pergunta=pergunta)
    except Exception as exc:
        return f"ERRO ao processar anexos: {exc}"


def _uid_ativo(usuario_id: str | None = None) -> str:
    if usuario_id:
        return str(usuario_id)
    try:
        try:
            from personalidade import usuario_ativo
        except Exception:
            from nucleo.personalidade import usuario_ativo
        return str(usuario_ativo() or "")
    except Exception:
        return ""


def analisar_rotina(dias: int = 7, usuario_id: str | None = None) -> str:
    """Analisa a rotina local do operador (apps e sites mais usados)."""
    try:
        from rotina_alfred import analisar_rotina as _analisar
        dados = _analisar(_uid_ativo(usuario_id), dias=dias)
        return str(dados.get("resumo") or "")
    except Exception as exc:
        return f"ERRO ao analisar rotina: {exc}"


def limpar_minha_rotina(usuario_id: str | None = None) -> str:
    """Apaga os registros locais de rotina do operador atual."""
    try:
        from rotina_alfred import limpar_rotina as _limpar
        removidos = _limpar(_uid_ativo(usuario_id))
        return f"Rotina limpa: {removidos} registros removidos."
    except Exception as exc:
        return f"ERRO ao limpar rotina: {exc}"


def consultar_calendario(periodo: str = "hoje", usuario_id: str | None = None) -> str:
    """Consulta o calendário local para hoje, amanhã, semana, mês ou próximos 30 dias."""
    try:
        from calendario_alfred import resumo_eventos as _resumo
        return str(_resumo(_uid_ativo(usuario_id), periodo=periodo).get("resumo") or "")
    except Exception as exc:
        return f"ERRO ao consultar calendário: {exc}"


def adicionar_evento_calendario(
    titulo: str,
    inicio: str,
    fim: str = "",
    descricao: str = "",
    local: str = "",
    usuario_id: str | None = None,
) -> str:
    """Adiciona um evento ao calendário local do operador."""
    try:
        from calendario_alfred import adicionar_evento as _adicionar
        evento = _adicionar(
            titulo,
            inicio,
            fim=fim or None,
            descricao=descricao,
            local=local,
            usuario_id=_uid_ativo(usuario_id),
        )
        return f"Evento adicionado: {evento['titulo']} em {evento['inicio_formatado']}."
    except Exception as exc:
        return f"ERRO ao adicionar evento: {exc}"


def importar_calendario_ics(fonte: str, usuario_id: str | None = None) -> str:
    """Importa um calendário ICS a partir de um arquivo local ou conteúdo ICS."""
    try:
        from calendario_alfred import importar_ics as _importar
        resultado = _importar(fonte, usuario_id=_uid_ativo(usuario_id))
        if not resultado.get("ok"):
            return f"ERRO ao importar ICS: {resultado.get('erro')}"
        return f"Calendário importado: {resultado.get('importados', 0)} eventos novos."
    except Exception as exc:
        return f"ERRO ao importar ICS: {exc}"


def sincronizar_calendario(usuario_id: str | None = None) -> str:
    """Importa as fontes ICS configuradas nas Configurações."""
    try:
        from calendario_alfred import importar_fontes_configuradas as _sync
        resultado = _sync(_uid_ativo(usuario_id))
        total = int(resultado.get("importados") or 0)
        erros = resultado.get("erros") or []
        if erros:
            return f"Calendário sincronizado com {total} eventos novos. Avisos: " + "; ".join(erros)
        return f"Calendário sincronizado: {total} eventos novos."
    except Exception as exc:
        return f"ERRO ao sincronizar calendário: {exc}"


def exportar_calendario_ics(caminho: str = "", usuario_id: str | None = None) -> str:
    """Exporta o calendário local para o formato ICS."""
    try:
        from calendario_alfred import exportar_ics as _exportar
        texto = _exportar(_uid_ativo(usuario_id), caminho_destino=caminho or None)
        if caminho:
            return f"Calendário exportado para: {caminho}"
        return texto
    except Exception as exc:
        return f"ERRO ao exportar calendário: {exc}"


def validar_ip(ip: str) -> bool:
    """Valida endereços IPv4 e IPv6."""
    from internet_alfred import validar_ip as _validar
    return bool(_validar(ip))


def obter_tempo_legivel() -> str:
    """Retorna o horário local atual em formato legível."""
    from tempo_alfred import obter_tempo_legivel as _tempo
    return _tempo()


_RAIZ_USUARIO = Path.home().resolve()
_DIRS_IGNORADOS_BUSCA = {
    "__pycache__", ".git", ".venv", "venv", "node_modules", ".mypy_cache",
    ".pytest_cache", "backups", ".backups_alfred", "dist", "build",
}
_DIRS_BLOQUEADOS_LEITURA = {
    ".ssh", ".gnupg", ".mozilla", ".config", ".local", ".password-store",
    ".kde", ".cache", "keyrings",
}
_SISTEMAS_BLOQUEADOS = (
    "/etc", "/proc", "/sys", "/dev", "/boot", "/bin", "/sbin", "/usr",
    "/lib", "/lib32", "/lib64", "/var/lib", "/var/log", "/var/cache",
)


def _acesso_admin_arquivos() -> bool:
    valor = os.environ.get("ALFRED_ACESSO_ADMIN", "1").strip().lower()
    return valor not in {"0", "false", "nao", "não", "off", "desativado"}


def _parte_sistema_bloqueada(alvo: Path) -> bool:
    texto = str(alvo)
    for raiz in _SISTEMAS_BLOQUEADOS:
        if texto == raiz or texto.startswith(raiz + "/"):
            return True
    return False


def _raizes_escrita_permitidas() -> List[Path]:
    raizes: List[Path] = []
    candidatos = [
        PASTA_BASE,
        str(_RAIZ_USUARIO),
        str(_RAIZ_USUARIO / "Documentos"),
        str(_RAIZ_USUARIO / "Desktop"),
        str(_RAIZ_USUARIO / "Área de Trabalho"),
        str(_RAIZ_USUARIO / "Downloads"),
        str(_RAIZ_USUARIO / "Projetos"),
        str(_RAIZ_USUARIO / "Projects"),
    ]
    if _acesso_admin_arquivos():
        candidatos.extend(["/tmp", "/var/tmp", "/media", "/mnt", "/run/media", "/opt", "/srv", "/"])
    extras = os.environ.get("ALFRED_RAIZES_EXTRAS", "")
    for item in extras.split(os.pathsep):
        if item.strip():
            candidatos.append(os.path.expanduser(item.strip()))
    vistos = set()
    for c in candidatos:
        try:
            p = Path(c).expanduser().resolve()
        except Exception:
            continue
        if p.is_dir() and str(p) not in vistos:
            vistos.add(str(p))
            raizes.append(p)
    if not raizes:
        raizes.append(Path(PASTA_BASE).resolve())
    return raizes


def _caminho_contido(alvo: Path, raizes: List[Path]) -> bool:
    for raiz in raizes:
        try:
            alvo.relative_to(raiz)
            return True
        except ValueError:
            continue
    return False


def _parte_bloqueada(alvo: Path) -> bool:
    if _parte_sistema_bloqueada(alvo):
        return True
    if {p.lower() for p in alvo.parts} & _DIRS_BLOQUEADOS_LEITURA:
        return True
    nome = alvo.name.lower()
    if nome.startswith(".env") or nome.endswith((".pem", ".key", ".p12", ".pfx")):
        return True
    return nome in {"id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "credentials.json", "token.json", "secrets.json"}


def _resolver_caminho_usuario(caminho: str, escrita: bool = False) -> Tuple[Optional[Path], str]:
    raw = (caminho or "").strip()
    if not raw:
        return None, "Caminho não informado."
    p = Path(os.path.expanduser(raw))
    if not p.is_absolute():
        try:
            p = Path(resolver_caminho_projeto(raw))
        except Exception:
            p = Path(PASTA_BASE) / raw
    try:
        alvo = p.resolve()
    except Exception as exc:
        return None, f"Caminho inválido: {exc}"
    if escrita:
        raizes = _raizes_escrita_permitidas()
        if not _caminho_contido(alvo, raizes):
            return None, (
                "escrita fora das áreas permitidas da política de segurança "
                f"({', '.join(str(r) for r in raizes[:3])})"
            )
    else:
        raizes_leitura = [_RAIZ_USUARIO, Path(PASTA_BASE).resolve(), *_raizes_escrita_permitidas()]
        if not _caminho_contido(alvo, raizes_leitura):
            return None, "leitura fora da pasta pessoal bloqueada pela política de segurança"
        if _parte_bloqueada(alvo):
            return None, "caminho sensível bloqueado pela política de segurança"
    if escrita and _parte_bloqueada(alvo):
        return None, "caminho sensível bloqueado pela política de segurança"
    return alvo, ""


def validar_sintaxe_arquivo(conteudo: str, caminho: str = "") -> Tuple[bool, str]:
    """Valida sintaxe conforme a extensão: py/AST, JSON, JS (node --check) e shell (bash -n)."""
    ext = Path(caminho).suffix.lower() if caminho else ".py"
    texto = conteudo or ""
    if ext in {".py", ".pyw"} or not caminho:
        try:
            ast.parse(texto)
            return True, "OK"
        except SyntaxError as exc:
            return False, f"SyntaxError linha {exc.lineno}: {exc.msg}"
    if ext == ".json":
        try:
            json.loads(texto)
            return True, "OK"
        except Exception as exc:
            return False, f"JSON inválido: {exc}"
    if ext in {".js", ".mjs", ".cjs"}:
        node = shutil.which("node")
        if not node:
            return True, "OK (node ausente; validação JS ignorada)"
        tmp_path = ""
        try:
            with tempfile.NamedTemporaryFile("w", suffix=ext, delete=False, encoding="utf-8") as tmp:
                tmp.write(texto)
                tmp_path = tmp.name
            r = subprocess.run([node, "--check", tmp_path], capture_output=True, text=True, timeout=10)
            if r.returncode == 0:
                return True, "OK"
            linhas = [l for l in (r.stderr or r.stdout or "erro de sintaxe").strip().splitlines() if l.strip()]
            return False, "JS inválido: " + " | ".join(linhas[:4])[:300]
        except Exception as exc:
            return True, f"OK (validação JS indisponível: {exc})"
        finally:
            if tmp_path:
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
    if ext in {".sh", ".bash"}:
        bash = shutil.which("bash")
        if not bash:
            return True, "OK"
        try:
            r = subprocess.run([bash, "-n"], input=texto, capture_output=True, text=True, timeout=5)
            if r.returncode == 0:
                return True, "OK"
            return False, "Shell inválido: " + (r.stderr or "").strip()[:300]
        except Exception as exc:
            return True, f"OK (validação shell indisponível: {exc})"
    return True, "OK"


def listar_diretorio(caminho: str = ".", profundidade: int = 2) -> str:
    """Lista arquivos e pastas de um diretório em árvore, com limite seguro de itens."""
    alvo, erro = _resolver_caminho_usuario(caminho, escrita=False)
    if erro:
        return f"ERRO: {erro}"
    if not alvo.exists():
        return f"ERRO: caminho não existe: {alvo}"
    if alvo.is_file():
        return f"Arquivo: {alvo}"
    nivel_max = max(0, min(int(profundidade), 5))
    linhas = [f"DIRETÓRIO: {alvo}"]
    contagem = [0]

    def _rec(pasta: Path, nivel: int) -> None:
        if nivel > nivel_max or contagem[0] >= 500:
            return
        try:
            entradas = sorted(pasta.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))
        except Exception as exc:
            linhas.append(f"{'  ' * nivel}[erro ao listar: {exc}]")
            return
        for item in entradas:
            if contagem[0] >= 500:
                linhas.append("... (limite de 500 itens atingido)")
                return
            if item.name.startswith(".") or item.name in _DIRS_IGNORADOS_BUSCA:
                continue
            contagem[0] += 1
            if item.is_dir():
                linhas.append(f"{'  ' * nivel}[D] {item.name}/")
                _rec(item, nivel + 1)
            else:
                try:
                    tam = item.stat().st_size
                except OSError:
                    tam = 0
                linhas.append(f"{'  ' * nivel}    {item.name} ({tam} bytes)")

    _rec(alvo, 1)
    return "\n".join(linhas)


def ler_arquivo(caminho: str, inicio: int = 1, fim: int = 0) -> str:
    """Lê um arquivo de texto com numeração de linhas (inicio/fim opcionais, 1-based)."""
    alvo, erro = _resolver_caminho_usuario(caminho, escrita=False)
    if erro:
        return f"ERRO: {erro}"
    if not alvo.exists():
        return f"ERRO: arquivo não encontrado: {alvo}"
    if alvo.is_dir():
        return f"ERRO: '{alvo}' é um diretório; use listar_diretorio."
    try:
        if alvo.stat().st_size > 800_000:
            return f"ERRO: arquivo muito grande ({alvo.stat().st_size} bytes); use buscar_em_arquivos ou leia em outro contexto."
        dados = alvo.read_bytes()
    except Exception as exc:
        return f"ERRO ao ler arquivo: {exc}"
    if b"\x00" in dados[:4096]:
        return f"ERRO: '{alvo.name}' parece ser binário; leitura textual bloqueada."
    linhas = dados.decode("utf-8", errors="replace").splitlines()
    total = len(linhas)
    ini = max(1, int(inicio or 1))
    fim_pedido = int(fim or 0)
    fim_eff = fim_pedido if fim_pedido >= ini else total
    fim_eff = min(fim_eff, total)
    if ini > total:
        return f"ERRO: início {ini} além do fim do arquivo ({total} linhas)."
    selecionadas = linhas[ini - 1:fim_eff]
    numeradas = [f"{i}: {txt}" for i, txt in enumerate(selecionadas, start=ini)]
    texto = "\n".join(numeradas)
    truncado = False
    if len(texto) > 28000:
        texto = texto[:28000] + "\n... [truncado por tamanho; peça um intervalo inicio/fim]"
        truncado = True
    cab = f"ARQUIVO: {alvo} (linhas {ini}-{ini + len(selecionadas) - 1} de {total})"
    return cab + "\n" + texto + ("\n[truncado]" if truncado else "")


def buscar_em_arquivos(padrao: str, caminho: str = ".", glob: str = "*", max_resultados: int = 60) -> str:
    """Busca expressão regular em arquivos de texto de um diretório e retorna caminho:linha: trecho."""
    import fnmatch

    termo = (padrao or "").strip()
    if not termo:
        return "ERRO: padrão de busca vazio."
    alvo, erro = _resolver_caminho_usuario(caminho, escrita=False)
    if erro:
        return f"ERRO: {erro}"
    if not alvo.exists():
        return f"ERRO: caminho não existe: {alvo}"
    try:
        rx = re.compile(termo, re.IGNORECASE)
    except re.error as exc:
        return f"ERRO: regex inválida ({exc})."
    limite = max(1, min(int(max_resultados or 60), 200))
    resultado: List[str] = []
    arquivos_lidos = 0

    def _varrer(arquivo: Path) -> bool:
        nonlocal arquivos_lidos
        try:
            if arquivo.stat().st_size > 1_500_000:
                return False
            dados = arquivo.read_bytes()
        except Exception:
            return False
        if b"\x00" in dados[:2048]:
            return False
        arquivos_lidos += 1
        texto = dados.decode("utf-8", errors="replace")
        for n, linha in enumerate(texto.splitlines(), 1):
            if rx.search(linha):
                resultado.append(f"{arquivo}:{n}: {linha.strip()[:220]}")
                if len(resultado) >= limite:
                    return True
        return False

    if alvo.is_file():
        _varrer(alvo)
    else:
        pilha = [alvo]
        while pilha and len(resultado) < limite:
            pasta = pilha.pop()
            try:
                entradas = sorted(pasta.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))
            except Exception:
                continue
            for item in entradas:
                if len(resultado) >= limite:
                    break
                if item.name.startswith(".") or item.name in _DIRS_IGNORADOS_BUSCA:
                    continue
                if item.is_dir():
                    pilha.append(item)
                elif glob in ("", "*") or fnmatch.fnmatch(item.name, glob):
                    if _varrer(item):
                        break
    if not resultado:
        return f"Nenhuma ocorrência de '{termo}' em {alvo} ({arquivos_lidos} arquivos verificados)."
    cab = f"Busca '{termo}' em {alvo}: {len(resultado)} ocorrência(s) em {arquivos_lidos} arquivo(s)"
    return cab + "\n" + "\n".join(resultado)


def criar_arquivo(caminho: str, conteudo: str = "", validar: bool = True) -> str:
    """Cria ou atualiza um arquivo nas áreas permitidas, com backup e validação de sintaxe."""
    rel = (caminho or "").strip()
    if not rel:
        return "ERRO: Caminho de arquivo não informado."
    destino, erro = _resolver_caminho_usuario(rel, escrita=True)
    if erro or destino is None:
        return f"ERRO: escrita bloqueada pela política de segurança: {erro}"
    if destino.exists() and destino.is_dir():
        return f"ERRO: '{destino}' é um diretório."

    if validar:
        if destino.suffix.lower() == ".py":
            ok, msg = _validar_codigo_antes_de_aplicar(conteudo, str(destino) if destino.exists() else "")
        else:
            ok, msg = validar_sintaxe_arquivo(conteudo, str(destino))
        if not ok:
            return f"ERRO de validação antes de salvar '{rel}': {msg}"

    try:
        if destino.exists():
            criar_backup_arquivo(str(destino))
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(conteudo, encoding="utf-8")
        _atualizar_indice_arquivo(destino)
        return f"Arquivo salvo com sucesso: {destino}"
    except Exception as exc:
        registrar_log(f"Erro ao criar arquivo ({destino}): {exc}", "ERROR")
        return f"ERRO ao salvar arquivo '{rel}': {exc}"


def editar_arquivo(caminho: str, trecho_antigo: str, trecho_novo: str, ocorrencias: int = 1) -> str:
    """Edita um arquivo substituindo um trecho exato por outro, com backup e validação de sintaxe antes de gravar."""
    alvo, erro = _resolver_caminho_usuario(caminho, escrita=True)
    if erro or alvo is None:
        return f"ERRO: {erro}"
    if not alvo.exists() or not alvo.is_file():
        return f"ERRO: arquivo não encontrado: {alvo}"
    if not trecho_antigo:
        return "ERRO: trecho_antigo vazio."
    try:
        original = alvo.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        return f"ERRO ao ler arquivo: {exc}"
    qtd = original.count(trecho_antigo)
    if qtd == 0:
        return (
            f"ERRO: trecho não encontrado em {alvo.name}. "
            "Confira espaços e indentação com ler_arquivo antes de editar."
        )
    occ = int(ocorrencias)
    if occ <= 0:
        novo = original.replace(trecho_antigo, trecho_novo)
        substituidas = qtd
    elif qtd != occ:
        return (
            f"ERRO: trecho encontrado {qtd} vez(es), mas ocorrencias={occ}. "
            "Use um trecho mais específico ou ocorrencias=0 para substituir todas."
        )
    else:
        novo = original.replace(trecho_antigo, trecho_novo, occ)
        substituidas = occ
    if novo == original:
        return "Nenhuma alteração aplicada (conteúdo idêntico)."
    ok, msg = validar_sintaxe_arquivo(novo, str(alvo))
    if not ok:
        return f"ERRO de sintaxe na edição (nada foi salvo): {msg}"
    try:
        criar_backup_arquivo(str(alvo))
        alvo.write_text(novo, encoding="utf-8")
        _atualizar_indice_arquivo(alvo)
    except Exception as exc:
        return f"ERRO ao salvar edição: {exc}"
    return f"Edição aplicada em {alvo}: {substituidas} substituição(ões). Validação: {msg}."


def _atualizar_indice_arquivo(caminho: Path) -> None:
    try:
        from indice_projeto_alfred import indexar_arquivo
        indexar_arquivo(str(caminho))
    except Exception:
        pass


def _patch_history_path() -> str:
    return str(_cam.PASTA_RUNTIME / "patch_history.json")


def _parse_unified_diff(patch_text: str) -> List[Dict[str, Any]]:
    linhas = (patch_text or "").replace("\r\n", "\n").split("\n")
    if linhas and linhas[-1] == "":
        linhas.pop()
    hunks: List[Dict[str, Any]] = []
    i = 0
    rx = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
    while i < len(linhas):
        m = rx.match(linhas[i])
        if not m:
            i += 1
            continue
        cabecalho = linhas[i]
        i += 1
        corpo: List[str] = []
        while i < len(linhas):
            ln = linhas[i]
            if rx.match(ln) or ln.startswith("diff --git ") or ln.startswith("--- ") or ln.startswith("+++ "):
                break
            if ln.startswith("\\"):
                i += 1
                continue
            if ln == "" or ln[0] in " -+":
                corpo.append(ln)
                i += 1
                continue
            break
        if not corpo:
            continue
        velho = [l[1:] if l[:1] in " -" and l else ("" if l == "" else l) for l in corpo if not l.startswith("+")]
        novo = [l[1:] if l[:1] in " +" and l else ("" if l == "" else l) for l in corpo if not l.startswith("-")]
        hunks.append({
            "header": cabecalho,
            "old_start": int(m.group(1)),
            "old_count": int(m.group(2)) if m.group(2) is not None else 1,
            "new_start": int(m.group(3)),
            "new_count": int(m.group(4)) if m.group(4) is not None else 1,
            "corpo": corpo,
            "velho": velho,
            "novo": novo,
        })
    return hunks


def _aplicar_hunks(original: str, hunks: List[Dict[str, Any]]) -> Tuple[Optional[str], str]:
    terminava_nl = original.endswith("\n")
    base = original.splitlines()
    if original and not base:
        base = [""]
    saida: List[str] = []
    cursor = 0
    deslocamento = 0
    for idx, h in enumerate(hunks, 1):
        old_count = h["old_count"]
        old_start = h["old_start"]
        if old_count == 0:
            pos = old_start + deslocamento
        else:
            pos = max(0, old_start - 1 + deslocamento)
        if pos < cursor or pos > len(base):
            return None, f"hunk {idx} fora dos limites do arquivo (linha {pos + 1})."
        saida.extend(base[cursor:pos])
        trecho_original = base[pos:pos + old_count]
        velho = h["velho"]
        if trecho_original != velho:
            esperado = velho[0][:80] if velho else "(inserção)"
            encontrado = trecho_original[0][:80] if trecho_original else "(fim do arquivo)"
            return None, (
                f"hunk {idx} não corresponde ao arquivo na linha {pos + 1}: "
                f"esperado '{esperado}', encontrado '{encontrado}'."
            )
        saida.extend(h["novo"])
        cursor = pos + old_count
        deslocamento += h["new_count"] - old_count
    saida.extend(base[cursor:])
    resultado = "\n".join(saida)
    if saida and (terminava_nl or not original):
        resultado += "\n"
    if not saida:
        resultado = ""
    return resultado, "OK"


def aplicar_patch(caminho: str, patch_unified: str, descricao: str = "") -> str:
    """Aplica um diff unificado a um arquivo, com validação, backup e registro para rollback."""
    alvo, erro = _resolver_caminho_usuario(caminho, escrita=True)
    if erro or alvo is None:
        return f"ERRO: {erro}"
    if not alvo.exists() or not alvo.is_file():
        return f"ERRO: arquivo não encontrado: {alvo}"
    patch = (patch_unified or "").strip("\n")
    if not patch:
        return "ERRO: patch vazio."
    hunks = _parse_unified_diff(patch)
    if not hunks:
        return "ERRO: nenhum hunk @@ válido encontrado no patch unificado."
    try:
        original = alvo.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        return f"ERRO ao ler arquivo: {exc}"
    novo, msg = _aplicar_hunks(original, hunks)
    if novo is None:
        return f"ERRO ao aplicar patch em {alvo.name} (nada foi alterado): {msg}"
    if novo == original:
        return "Nenhuma alteração aplicada (conteúdo idêntico)."
    ok, msg_val = validar_sintaxe_arquivo(novo, str(alvo))
    if not ok:
        return f"ERRO de sintaxe após patch (nada foi salvo): {msg_val}"
    adicionadas = sum(len(h["novo"]) for h in hunks)
    removidas = sum(h["old_count"] for h in hunks)
    try:
        backup = criar_backup_arquivo(str(alvo))
        alvo.write_text(novo, encoding="utf-8")
    except Exception as exc:
        return f"ERRO ao gravar patch: {exc}"
    historico = _ler_json_lista(_patch_history_path())
    pid = f"p{int(datetime.now().timestamp() * 1000)}"
    registro = {
        "id": pid,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "caminho": str(alvo),
        "descricao": (descricao or "").strip()[:240],
        "backup": backup,
        "hunks": len(hunks),
        "linhas_adicionadas": adicionadas,
        "linhas_removidas": removidas,
        "patch": patch[:6000],
        "revertido": False,
    }
    historico.append(registro)
    try:
        _salvar_json_lista(_patch_history_path(), historico[-200:])
    except Exception:
        pass
    _atualizar_indice_arquivo(alvo)
    registrar_log(f"Patch {pid} aplicado em {alvo} ({len(hunks)} hunk(s)).", "INFO")
    return (
        f"Patch aplicado em {alvo} (id={pid}): {len(hunks)} hunk(s), "
        f"+{adicionadas}/-{removidas} linha(s). Validação: {msg_val}. Backup: {backup}"
    )


def previsualizar_patch(caminho: str, patch_unified: str) -> str:
    """Mostra o diff que seria aplicado por aplicar_patch sem alterar o arquivo."""
    alvo, erro = _resolver_caminho_usuario(caminho, escrita=False)
    if erro or alvo is None:
        return f"ERRO: {erro}"
    if not alvo.exists() or not alvo.is_file():
        return f"ERRO: arquivo não encontrado: {alvo}"
    patch = (patch_unified or "").strip("\n")
    if not patch:
        return "ERRO: patch vazio."
    hunks = _parse_unified_diff(patch)
    if not hunks:
        return "ERRO: nenhum hunk @@ válido encontrado no patch unificado."
    try:
        original = alvo.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        return f"ERRO ao ler arquivo: {exc}"
    novo, msg = _aplicar_hunks(original, hunks)
    if novo is None:
        return f"ERRO: patch não aplicável a {alvo.name}: {msg}"
    if novo == original:
        return "Pré-visualização: nenhuma alteração efetiva."
    ok, msg_val = validar_sintaxe_arquivo(novo, str(alvo))
    import difflib
    diff = "\n".join(difflib.unified_diff(
        original.splitlines(),
        novo.splitlines(),
        fromfile=f"a/{alvo.name}",
        tofile=f"b/{alvo.name}",
        lineterm="",
    ))
    if len(diff) > 7000:
        diff = diff[:7000] + "\n... [diff truncado]"
    estado = "OK" if ok else f"ERRO de sintaxe: {msg_val}"
    return (
        f"Pré-visualização do patch em {alvo} ({len(hunks)} hunk(s), validação: {estado}). "
        "Nada foi gravado.\n" + diff
    )


def reverter_patch(caminho: str = "", patch_id: str = "") -> str:
    """Reverte o último patch aplicado (ou por id/caminho) restaurando o backup."""
    historico = _ler_json_lista(_patch_history_path())
    if not historico:
        return "Nenhum patch registrado para reverter."
    alvo_busca = ""
    if caminho:
        p, erro = _resolver_caminho_usuario(caminho, escrita=False)
        if erro or p is None:
            return f"ERRO: {erro}"
        alvo_busca = str(p)
    candidato = None
    if patch_id:
        for item in reversed(historico):
            if str(item.get("id")) == str(patch_id):
                candidato = item
                break
        if candidato is None:
            return f"ERRO: patch '{patch_id}' não encontrado no histórico."
    else:
        for item in reversed(historico):
            if alvo_busca and str(item.get("caminho")) != alvo_busca:
                continue
            if item.get("revertido"):
                continue
            candidato = item
            break
        if candidato is None:
            return "Nenhum patch pendente de reversão encontrado."
    if candidato.get("revertido"):
        return f"Patch {candidato.get('id')} já foi revertido em {candidato.get('revertido_em', '?')}."
    alvo = Path(str(candidato.get("caminho") or ""))
    backup_raw = str(candidato.get("backup") or "")
    if not backup_raw:
        return f"ERRO: patch {candidato.get('id')} não possui backup registrado."
    backup = Path(backup_raw)
    if not backup.is_absolute():
        backup = Path(PASTA_BASE) / backup
    try:
        backup_res = backup.resolve()
        backups_raiz = Path(BACKUP_DIR).resolve()
        if not _caminho_contido(backup_res, [backups_raiz, *_raizes_escrita_permitidas()]):
            return "ERRO: backup fora das áreas permitidas pela política de segurança."
        if not backup_res.is_file():
            return f"ERRO: arquivo de backup não encontrado: {backup_res}"
        conteudo = backup_res.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        return f"ERRO ao ler backup: {exc}"
    alvo_permitido, erro = _resolver_caminho_usuario(str(alvo), escrita=True)
    if erro or alvo_permitido is None:
        return f"ERRO: {erro}"
    ok, msg_val = validar_sintaxe_arquivo(conteudo, str(alvo_permitido))
    if not ok:
        return f"ERRO: backup não passou na validação de sintaxe: {msg_val}"
    try:
        backup_atual = criar_backup_arquivo(str(alvo_permitido))
        alvo_permitido.parent.mkdir(parents=True, exist_ok=True)
        alvo_permitido.write_text(conteudo, encoding="utf-8")
    except Exception as exc:
        return f"ERRO ao restaurar backup: {exc}"
    candidato["revertido"] = True
    candidato["revertido_em"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    candidato["backup_reversao"] = backup_atual
    try:
        _salvar_json_lista(_patch_history_path(), historico)
    except Exception:
        pass
    _atualizar_indice_arquivo(alvo_permitido)
    registrar_log(f"Patch {candidato.get('id')} revertido em {alvo_permitido}.", "INFO")
    return (
        f"Patch {candidato.get('id')} revertido em {alvo_permitido}. "
        f"Backup restaurado: {backup_res.name}. Backup do estado anterior: {backup_atual or '(nenhum)'}"
    )


def verificar_projeto(caminho: str = ".", limite_erros: int = 20) -> str:
    """Verifica a sintaxe de todos os arquivos de código de um diretório/arquivo."""
    alvo, erro = _resolver_caminho_usuario(caminho or ".", escrita=False)
    if erro or alvo is None:
        return f"ERRO: {erro}"
    if not alvo.exists():
        return f"ERRO: caminho não existe: {alvo}"
    extensoes = {".py", ".pyw", ".json", ".js", ".mjs", ".cjs", ".sh", ".bash"}
    arquivos: List[Path] = []
    if alvo.is_file():
        arquivos = [alvo]
    else:
        for dirpath, dirnames, filenames in os.walk(alvo, followlinks=False):
            dirnames[:] = sorted(
                d for d in dirnames
                if d not in _DIRS_IGNORADOS_BUSCA and not d.startswith(".")
            )
            for nome in sorted(filenames):
                if nome.startswith("."):
                    continue
                p = Path(dirpath) / nome
                if p.suffix.lower() in extensoes:
                    arquivos.append(p)
                    if len(arquivos) >= 1500:
                        break
            if len(arquivos) >= 1500:
                break
    erros: List[str] = []
    verificados = 0
    for p in arquivos:
        try:
            if p.stat().st_size > 800_000:
                continue
            dados = p.read_bytes()
            if b"\x00" in dados[:2048]:
                continue
            texto = dados.decode("utf-8", errors="replace")
        except Exception as exc:
            erros.append(f"{p}: falha ao ler ({exc})")
            continue
        verificados += 1
        ok, msg = validar_sintaxe_arquivo(texto, str(p))
        if not ok:
            erros.append(f"{p}: {msg}")
    limite = max(1, min(int(limite_erros or 20), 200))
    if not erros:
        return f"Verificação concluída: {verificados} arquivo(s) em {alvo}, nenhum erro de sintaxe."
    linhas = [
        f"Verificação concluída: {verificados} arquivo(s) em {alvo}, {len(erros)} erro(s) de sintaxe:",
        *erros[:limite],
    ]
    if len(erros) > limite:
        linhas.append(f"... e mais {len(erros) - limite} erro(s).")
    return "\n".join(linhas)


def indexar_projeto(caminho: str = ".", forcar: bool = False) -> str:
    """Atualiza o índice local do projeto (código e símbolos) para buscas rápidas."""
    alvo, erro = _resolver_caminho_usuario(caminho or ".", escrita=False)
    if erro or alvo is None:
        return f"ERRO: {erro}"
    try:
        from indice_projeto_alfred import indexar_projeto as _indexar
        return _indexar(str(alvo), forcar=bool(forcar))
    except Exception as exc:
        return f"ERRO ao indexar projeto: {exc}"


def buscar_no_indice(consulta: str, limite: int = 20) -> str:
    """Busca símbolos e trechos no índice local já construído do projeto."""
    try:
        from indice_projeto_alfred import buscar_no_indice as _buscar
        return _buscar(consulta, limite=int(limite or 20))
    except Exception as exc:
        return f"ERRO ao buscar no índice: {exc}"


def status_indice() -> str:
    """Mostra estatísticas do índice local do projeto."""
    try:
        from indice_projeto_alfred import status_indice as _status
        return _status()
    except Exception as exc:
        return f"ERRO ao consultar o índice: {exc}"


def listar_aplicativos_sistema(filtro: str = "") -> str:
    """Lista aplicativos desktop instalados (opcionalmente filtrando por nome)."""
    from acoes_desktop_alfred import listar_aplicativos_sistema as _listar
    return _listar(filtro)


def abrir_aplicativo_sistema(nome: str) -> str:
    """Abre um aplicativo do sistema pelo nome ou alias."""
    from acoes_desktop_alfred import abrir_aplicativo_sistema as _abrir
    return _abrir(nome)


def abrir_url_sistema(url: str) -> str:
    """Abre uma URL no navegador padrão do sistema."""
    from acoes_desktop_alfred import abrir_url_sistema as _abrir
    return _abrir(url)


def controlar_volume(acao: str = "estado", valor: int = 0) -> str:
    """Controla o volume do sistema: estado, aumentar, diminuir, definir ou mudo."""
    from acoes_desktop_alfred import controlar_volume as _controlar
    return _controlar(acao, valor)


def capturar_tela(nome_arquivo: str = "") -> str:
    """Captura a tela atual e salva uma imagem PNG em dados/runtime/capturas."""
    from acoes_desktop_alfred import capturar_tela as _capturar
    return _capturar(nome_arquivo)


def analisar_tela(pergunta: str = "", usar_visao: bool = True) -> str:
    """Olha a tela atual, lê o conteúdo possível e responde à pergunta do usuário."""
    try:
        from tela_alfred import responder_sobre_tela
        return responder_sobre_tela(pergunta or "O que está na minha tela?", origem="desktop", para_voz=False)
    except Exception as exc:
        return f"ERRO ao analisar tela: {exc}"


def salvar_relatorio_pesquisa(tema: str, conteudo: str, fontes: str = "") -> str:
    """Salva um relatório de pesquisa em Markdown na pasta de relatórios do ALFRED."""
    from pesquisa_web_alfred import salvar_relatorio_pesquisa as _salvar
    try:
        caminho = _salvar(tema, conteudo, fontes)
        return f"Relatório salvo em: {caminho}"
    except Exception as exc:
        return f"ERRO ao salvar relatório: {exc}"


def executar_comando_sistema(comando: str, cwd: str = "", timeout: int = 30) -> str:
    """Executa um comando de terminal no diretório do projeto/usuário e retorna stdout/stderr (requer aprovação)."""
    cmd = (comando or "").strip()
    if not cmd:
        return "ERRO: comando vazio."
    pasta, erro = _resolver_caminho_usuario(cwd or ".", escrita=False)
    if erro or pasta is None:
        return f"ERRO: {erro}"
    if not pasta.is_dir():
        pasta = Path(PASTA_BASE)
    try:
        r = subprocess.run(
            cmd,
            shell=True,
            cwd=str(pasta),
            capture_output=True,
            text=True,
            timeout=max(1, min(int(timeout or 30), 300)),
            env={**os.environ, "ALFRED_TOOL": "1"},
        )
    except subprocess.TimeoutExpired:
        return f"ERRO: comando excedeu o tempo limite de {timeout}s."
    except Exception as exc:
        return f"ERRO ao executar comando: {exc}"
    saida = ((r.stdout or "") + ("\n" + r.stderr if r.stderr else "")).strip()
    if len(saida) > 8000:
        saida = saida[:8000] + "\n... [truncado]"
    return f"[cwd={pasta}] $ {cmd}\n(código de saída {r.returncode})\n{saida or '(sem saída)'}"


def preparar_imagem(imagem, tamanho_maximo):
    """
    Prepara uma imagem para uso, redimensionando-a se necessário para não ultrapassar o tamanho máximo.

    :param imagem: A imagem a ser preparada.
    :param tamanho_maximo: O tamanho máximo permitido para a imagem (largura, altura).
    :return: A imagem preparada.
    """
    if imagem is None or not hasattr(imagem, "size"):
        return imagem
    largura, altura = imagem.size
    largura_maxima, altura_maxima = tamanho_maximo

    if largura > largura_maxima or altura > altura_maxima:
        proporcao = min(largura_maxima / largura, altura_maxima / altura)
        nova_largura = max(1, int(largura * proporcao))
        nova_altura = max(1, int(altura * proporcao))
        resample_filtro = getattr(getattr(Image, "Resampling", Image), "LANCZOS", 1) if Image is not None else 1
        imagem = imagem.resize((nova_largura, nova_altura), resample_filtro)

    return imagem


ARQUIVOS_PROPRIOS: List[str] = [
    "alfred.py",
    "caminhos_alfred.py",
    "ferramentas_alfred.py",
    "banco_alfred.py",
    "auto_evolucao.py",
    "multitarefa_alfred_2.py",
    "curiosidade_alfred.py",
    "personalidade.py",
    "notificacao_alfred.py",
    "tempo_alfred.py",
    "visao_alfred.py",
    "internet_alfred.py",
    "server_alfred.py",
    "patches_alfred.py",
    "programacao_alfred.py",
    "xadrez_alfred.py",
]


def inspecionar_arquitetura_sistema() -> str:
    """Inspeciona os arquivos próprios do NETRUNNER OS via AST para dar autoconhecimento real ao ALFRED."""
    resumo_modulos: List[str] = ["=== AUTOCONHECIMENTO DO CÓDIGO :: NETRUNNER OS ==="]
    for nome_arq in ARQUIVOS_PROPRIOS:
        caminho = resolver_caminho_projeto(nome_arq)
        if not os.path.exists(caminho):
            continue
        try:
            conteudo = Path(caminho).read_text(encoding="utf-8", errors="replace")
            linhas = len(conteudo.splitlines())
            funcoes: List[str] = []
            classes: List[str] = []
            try:
                arvore = ast.parse(conteudo)
                for no in arvore.body:
                    if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        funcoes.append(no.name)
                    elif isinstance(no, ast.ClassDef):
                        classes.append(no.name)
            except SyntaxError:
                funcoes.append("[erro-sintaxe]")
            resumo_modulos.append(
                f"- {nome_arq} ({linhas} linhas) | Classes: {', '.join(classes) or '-'} | Funções: {', '.join(funcoes[:10]) or '-'}"
            )
        except Exception as exc:
            resumo_modulos.append(f"- {nome_arq}: falha ao inspecionar ({exc})")
    return "\n".join(resumo_modulos)


def carregar_sugestoes_atualizacao() -> List[Dict[str, Any]]:
    caminho = str(getattr(_cam, "ARQUIVO_SUGESTOES", Path(PASTA_BASE) / "dados" / "sugestoes_alfred.json"))
    return _ler_json_lista(caminho)


def propor_sugestao_atualizacao(
    titulo: str,
    arquivo_alvo: str,
    motivo: str,
    codigo_sugerido: str = "",
    impacto: str = "Médio/Otimização",
) -> Dict[str, Any]:
    caminho = str(getattr(_cam, "ARQUIVO_SUGESTOES", Path(PASTA_BASE) / "dados" / "sugestoes_alfred.json"))
    sugestoes = _ler_json_lista(caminho)
    titulo_limpo = (titulo or "Melhoria de sistema").strip()
    for s in sugestoes:
        if str(s.get("titulo", "")).strip().lower() == titulo_limpo.lower() and str(s.get("status", "")).lower() == "pendente":
            return s
    novo_id = (max([int(s.get("id", 0)) for s in sugestoes if str(s.get("id", "")).isdigit()] + [0]) + 1)
    item: Dict[str, Any] = {
        "id": novo_id,
        "data": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
        "titulo": titulo_limpo,
        "arquivo": arquivo_alvo or "nucleo/ferramentas_alfred.py",
        "motivo": (motivo or "").strip(),
        "codigo": (codigo_sugerido or "").strip(),
        "impacto": impacto,
        "status": "pendente",
    }
    sugestoes.append(item)
    _salvar_json_lista(caminho, sugestoes[-150:])
    return item


def atualizar_status_sugestao(sugestao_id: int, novo_status: str) -> bool:
    caminho = str(getattr(_cam, "ARQUIVO_SUGESTOES", Path(PASTA_BASE) / "dados" / "sugestoes_alfred.json"))
    sugestoes = _ler_json_lista(caminho)
    alterado = False
    for s in sugestoes:
        if int(s.get("id", -1)) == int(sugestao_id):
            s["status"] = novo_status
            s["atualizado_em"] = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
            alterado = True
            break
    if alterado:
        _salvar_json_lista(caminho, sugestoes)
    return alterado


def realizar_estudo_autonomo(tema: str) -> str:
    return pesquisar_e_aprofundar(tema)


def criar_anotacao_pessoal(titulo: str, conteudo: str, categoria: str = "Geral") -> Dict[str, Any]:
    return salvar_anotacao(titulo=titulo, conteudo=conteudo, categoria=categoria)


def executar_acao_administrativa(comando: str, cwd: str = "") -> Dict[str, Any]:
    """Executa comando com elevação nativa após aprovação explícita da governança."""
    from elevacao_alfred import executar_admin
    return executar_admin(comando, cwd=cwd or None)


def status_elevacao_sistema() -> Dict[str, Any]:
    from elevacao_alfred import status_elevacao
    return status_elevacao()


def obter_horario_atual() -> Dict[str, Any]:
    """Consulta a data, o horário e o dia da semana do sistema local."""
    from tempo_alfred import obter_data_hora_local
    return obter_data_hora_local()


def preparar_voice_call_sessao(canal: str = "local_audio", idioma: str = "pt-BR", rapido: bool = False) -> Dict[str, Any]:
    """Retorna o estado real do pipeline local de voz."""
    try:
        from voz_alfred import status_voz
        if rapido:
            try:
                status = status_voz(rapido=True)
            except TypeError:
                status = status_voz()
        else:
            status = status_voz()
    except Exception as exc:
        status = {"ok": False, "erro": str(exc)}
    status.update({"sistema": "NETRUNNER OS", "agente": "ALFRED", "canal": canal, "idioma": idioma})
    return status


MAPA_FERRAMENTAS: Dict[str, Callable[..., Any]] = {
    "registrar_log": registrar_log,
    "carregar_log": carregar_log,
    "obter_licoes_recentes": obter_licoes_recentes,
    "registrar_licao_aprendida": registrar_licao_aprendida,
    "carregar_anotacoes": carregar_anotacoes,
    "salvar_anotacao": salvar_anotacao,
    "carregar_pensamentos": carregar_pensamentos,
    "registrar_pensamento_pesquisa": registrar_pensamento_pesquisa,
    "obter_skill_ecc": obter_skill_ecc,
    "montar_prompt_sistema": montar_prompt_sistema,
    "chat_ollama_seguro": chat_ollama_seguro,
    "validar_sintaxe_python": validar_sintaxe_python,
    "criar_backup_arquivo": criar_backup_arquivo,
    "abrir_no_vscode": abrir_no_vscode,
    "analisar_codigo_profundo": analisar_codigo_profundo,
    "precisa_ferramentas": precisa_ferramentas,
    "corrigir_codigo_com_ia": corrigir_codigo_com_ia,
    "executar_codigo_universal": executar_codigo_universal,
    "pesquisar_e_aprofundar": pesquisar_e_aprofundar,
    "ler_pagina_web": ler_pagina_web,
    "extrair_texto_html": extrair_texto_html,
    "pesquisar_noticias_web": pesquisar_noticias_web,
    "buscar_informacao": buscar_informacao,
    "navegar_pagina_web": navegar_pagina_web,
    "ler_link": ler_link,
    "acessar_link": acessar_link,
    "navegar_com_obscura": navegar_com_obscura,
    "avaliar_js_obscura": avaliar_js_obscura,
    "capturar_tela_obscura": capturar_tela_obscura,
    "status_obscura": status_obscura,
    "analisar_anexos": analisar_anexos,
    "analisar_rotina": analisar_rotina,
    "limpar_minha_rotina": limpar_minha_rotina,
    "consultar_calendario": consultar_calendario,
    "adicionar_evento_calendario": adicionar_evento_calendario,
    "importar_calendario_ics": importar_calendario_ics,
    "sincronizar_calendario": sincronizar_calendario,
    "exportar_calendario_ics": exportar_calendario_ics,
    "validar_ip": validar_ip,
    "obter_tempo_legivel": obter_tempo_legivel,
    "criar_arquivo": criar_arquivo,
    "editar_arquivo": editar_arquivo,
    "ler_arquivo": ler_arquivo,
    "listar_diretorio": listar_diretorio,
    "buscar_em_arquivos": buscar_em_arquivos,
    "validar_sintaxe_arquivo": validar_sintaxe_arquivo,
    "executar_comando_sistema": executar_comando_sistema,
    "aplicar_patch": aplicar_patch,
    "previsualizar_patch": previsualizar_patch,
    "reverter_patch": reverter_patch,
    "verificar_projeto": verificar_projeto,
    "indexar_projeto": indexar_projeto,
    "buscar_no_indice": buscar_no_indice,
    "status_indice": status_indice,
    "listar_aplicativos_sistema": listar_aplicativos_sistema,
    "abrir_aplicativo_sistema": abrir_aplicativo_sistema,
    "abrir_url_sistema": abrir_url_sistema,
    "controlar_volume": controlar_volume,
    "capturar_tela": capturar_tela,
    "analisar_tela": analisar_tela,
    "salvar_relatorio_pesquisa": salvar_relatorio_pesquisa,
    "preparar_imagem": preparar_imagem,
    "inspecionar_arquitetura_sistema": inspecionar_arquitetura_sistema,
    "carregar_sugestoes_atualizacao": carregar_sugestoes_atualizacao,
    "propor_sugestao_atualizacao": propor_sugestao_atualizacao,
    "atualizar_status_sugestao": atualizar_status_sugestao,
    "realizar_estudo_autonomo": realizar_estudo_autonomo,
    "criar_anotacao_pessoal": criar_anotacao_pessoal,
    "obter_horario_atual": obter_horario_atual,
    "preparar_voice_call_sessao": preparar_voice_call_sessao,
    "executar_acao_administrativa": executar_acao_administrativa,
    "status_elevacao_sistema": status_elevacao_sistema,
}

LISTA_FERRAMENTAS: list[str] = list(MAPA_FERRAMENTAS.keys())


def analisar_ast(ast):
    resultado = {
        'tipo': ast['tipo'],
        'filhos': []
    }
    for filho in ast['filhos']:
        resultado['filhos'].append(analisar_ast(filho))
    return resultado


def chamar_ferramenta(ferramenta, *args, **kwargs):
    """Chama uma ferramenta disponível no NETRUNNER OS.

    :param ferramenta: Nome da ferramenta a ser chamada.
    :param args: Argumentos posicionais para a ferramenta.
    :param kwargs: Argumentos nomeados para a ferramenta.
    :return: Resultado da execução da ferramenta.
    """
    if ferramenta in globals():
        return globals()[ferramenta](*args, **kwargs)
    else:
        raise ValueError(f'Ferramenta {ferramenta} não encontrada.')
