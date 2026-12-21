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
from typing import Any, Callable, Dict, List, Tuple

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

PASTA_BASE = str(_cam.PASTA_BASE)
DB_PATH = str(_cam.ARQUIVO_DB_MEMORIA)
LOG_FILE = str(_cam.LOG_SISTEMA)
BACKUP_DIR = str(_cam.PASTA_BACKUPS)
ARQUIVO_ANOTACOES = str(_cam.ARQUIVO_ALFRED_ANOTACOES)
ARQUIVO_PENSAMENTOS = str(_cam.ARQUIVO_ALFRED_PENSAMENTOS)
ARQUIVO_LICOES = str(getattr(_cam, "ARQUIVO_LICOES", Path(PASTA_BASE) / "dados" / "licoes_alfred.json"))

MODELO_TEXTO = os.environ.get("ALFRED_MODELO_TEXTO", "qwen2.5-coder:7b")
KEEP_ALIVE_PADRAO = os.environ.get("ALFRED_KEEP_ALIVE", "60s")
TEMPO_ESPERA = int(re.search(r"\d+", str(KEEP_ALIVE_PADRAO)).group()) if re.search(r"\d+", str(KEEP_ALIVE_PADRAO)) else 60

OPCOES_CHAT: Dict[str, Any] = {
    "temperature": 0.25,
    "num_ctx": 1536,
    "num_predict": 384,
}

OPCOES_RAPIDAS: Dict[str, Any] = {
    "temperature": 0.2,
    "num_ctx": 1536,
    "num_predict": 256,
}

OPCOES_ULTRA_RAPIDAS: Dict[str, Any] = {
    "temperature": 0.2,
    "num_ctx": 1536,
    "num_predict": 256,
}

OPCOES_CODIGO: Dict[str, Any] = {
    "temperature": 0.12,
    "num_ctx": 4096,
    "num_predict": 2048,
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


def carregar_anotacoes() -> List[Dict[str, Any]]:
    return _ler_json_lista(ARQUIVO_ANOTACOES)


def salvar_anotacao(titulo: str, conteudo: str, categoria: str = "Geral") -> Dict[str, Any]:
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
    return _ler_json_lista(ARQUIVO_PENSAMENTOS)


def registrar_pensamento_pesquisa(titulo: str, detalhes: str) -> Dict[str, Any]:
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
    return SKILLS_ECC.get((nome or "").strip().lower(), "")


def montar_prompt_sistema(
    contexto_extra: str = "",
    identidade: str = "ALFRED",
    modo_rapido: bool = False,
    skills_ativas: list[str] | None = None,
) -> str:
    """Monta o prompt base de sistema do NETRUNNER OS com skills enxutas e lições aprendidas."""
    if modo_rapido:
        base = (
            "Você é o " + identidade + " (NETRUNNER OS). Responda de forma direta, "
            "técnica, objetiva e útil sem enrolação."
        )
    else:
        base = (
            "Você é o " + identidade + " (NETRUNNER OS), um assistente técnico e operacional direto, "
            "objetivo e focado em resolver problemas com segurança e precisão."
        )

    partes = [base]

    if skills_ativas:
        regras = ["- [" + s.upper() + "] " + SKILLS_ECC[s] for s in skills_ativas if s in SKILLS_ECC]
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
    s = str(valor or "60s").strip()
    if s.isdigit():
        return f"{s}s"
    return s or "60s"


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
    destino = os.path.join(BACKUP_DIR, f"{os.path.basename(caminho_arquivo)}.{stamp}.bak")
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
    """Heurística simples para indicar se a solicitação pede uso de ferramentas/ações."""
    t = (texto or "").strip().lower()
    if not t:
        return False
    palavras_chave = (
        "arquivo", "ficheiro", "pasta", "diretório", "directório", "ler", "escrever",
        "criar", "editar", "apagar", "executar", "rodar", "comando", "terminal",
        "buscar", "pesquisar", "procurar", "analisar", "revisar", "código", "codigo",
        "internet", "na web", "notícias", "noticias", "novidades", "mais recentes",
        "anotação", "anotacao", "nota", "pensamento", "backup", "vscode", "git",
        "ferramenta", "ferramentas", "sistema", "log", "banco", "sqlite",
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


def criar_arquivo(caminho: str, conteudo: str = "", validar: bool = True) -> str:
    """Cria ou atualiza um arquivo dentro do projeto com backup e validação opcional de sintaxe."""
    rel = (caminho or "").strip()
    if not rel:
        return "ERRO: Caminho de arquivo não informado."

    try:
        destino = Path(resolver_caminho_projeto(rel)).resolve()
    except Exception:
        destino = (Path(PASTA_BASE) / rel).resolve()

    try:
        destino.relative_to(Path(PASTA_BASE).resolve())
    except ValueError:
        return "ERRO: escrita fora da pasta do projeto bloqueada pela política de segurança."

    if destino.suffix.lower() == ".py" and validar:
        ok, msg = _validar_codigo_antes_de_aplicar(conteudo, str(destino) if destino.exists() else "")
        if not ok:
            return f"ERRO de validação antes de salvar '{rel}': {msg}"

    try:
        if destino.exists():
            criar_backup_arquivo(str(destino))
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(conteudo, encoding="utf-8")
        return f"Arquivo salvo com sucesso: {destino}"
    except Exception as exc:
        registrar_log(f"Erro ao criar arquivo ({destino}): {exc}", "ERROR")
        return f"ERRO ao salvar arquivo '{rel}': {exc}"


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


def preparar_voice_call_sessao(canal: str = "local_audio", idioma: str = "pt-BR") -> Dict[str, Any]:
    """Retorna o estado real do pipeline local de voz."""
    try:
        from voz_alfred import status_voz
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
    "criar_arquivo": criar_arquivo,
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
