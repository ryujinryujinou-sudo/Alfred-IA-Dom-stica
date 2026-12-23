import ast
import builtins
import datetime
import difflib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple


MAPA_MODULO_PARA_PACOTE: Dict[str, str] = {
    "PIL": "Pillow",
    "cv2": "opencv-python",
    "sklearn": "scikit-learn",
    "yaml": "PyYAML",
    "bs4": "beautifulsoup4",
    "dotenv": "python-dotenv",
    "dateutil": "python-dateutil",
    "serial": "pyserial",
    "usb": "pyusb",
    "gi": "PyGObject",
    "wx": "wxPython",
    "fitz": "PyMuPDF",
    "docx": "python-docx",
    "openpyxl": "openpyxl",
    "pandas": "pandas",
    "numpy": "numpy",
    "scipy": "scipy",
    "matplotlib": "matplotlib",
    "requests": "requests",
    "httpx": "httpx",
    "aiohttp": "aiohttp",
    "fastapi": "fastapi",
    "uvicorn": "uvicorn",
    "pydantic": "pydantic",
    "psutil": "psutil",
    "pytesseract": "pytesseract",
    "speech_recognition": "SpeechRecognition",
    "pyaudio": "PyAudio",
    "pyttsx3": "pyttsx3",
    "edge_tts": "edge-tts",
    "pygame": "pygame",
    "customtkinter": "customtkinter",
    "ollama": "ollama",
    "duckduckgo_search": "duckduckgo-search",
    "ddgs": "ddgs",
    "cryptography": "cryptography",
    "jwt": "PyJWT",
    "paramiko": "paramiko",
    "watchdog": "watchdog",
    "rich": "rich",
    "tqdm": "tqdm",
}


def _obter_modulos_stdlib() -> set[str]:
    nomes = set(sys.builtin_module_names)
    stdlib_names = getattr(sys, "stdlib_module_names", None)
    if stdlib_names:
        nomes.update(stdlib_names)
    nomes.update({
        "os", "sys", "re", "json", "ast", "math", "time", "datetime", "pathlib",
        "shutil", "subprocess", "tempfile", "threading", "sqlite3", "urllib",
        "typing", "dataclasses", "collections", "itertools", "functools",
        "builtins", "difflib", "importlib", "io", "csv", "hashlib", "base64",
        "socket", "logging", "traceback", "inspect", "random", "uuid", "copy",
        "tkinter", "ctypes", "asyncio", "concurrent", "queue", "struct",
    })
    return nomes


@dataclass
class ResultadoAutoevolucao:
    sucesso: bool
    motivo: str
    novo_codigo: str = ""
    diff: str = ""
    backup_path: str = ""
    licao_aprendida: str = ""
    tentativas: int = 1
    requer_instalacao: bool = False
    pacotes_faltantes: List[str] = field(default_factory=list)
    comando_bash: str = ""
    argumento_alfred: str = ""
    codigo_pendente: str = ""


class GerenciadorAutoEvolucao:
    """
    Coordena alterações automáticas em arquivos Python do ALFRED (NETRUNNER OS) com:
    - Detecção de bibliotecas externas ausentes antes da aplicação + geração de comando bash exato
    - Diagnóstico de causa raiz de erros de sintaxe, truncamento, f-strings e símbolos
    - Bloqueio estático de símbolos indefinidos (ex.: NameError / imports ausentes) e APIs obsoletas
    - Autocorreção dirigida com feedback do erro exato antes de bloquear
    - Deduplicação inteligente de lições aprendidas + aprendizado de padrões de falha
    - Preservação estrita de símbolos públicos (funções, classes e constantes) via AST
    - Validação de sintaxe + importação em subprocesso isolado + rollback automático
    """

    def __init__(self, pasta_base: str, pasta_backups: str, arquivo_licoes: str = "", max_tentativas_reparo: int = 2):
        self.pasta_base = os.path.abspath(pasta_base)
        self.pasta_backups = os.path.abspath(pasta_backups)
        self.arquivo_licoes = arquivo_licoes or os.path.join(self.pasta_base, "dados", "licoes_alfred.json")
        self.max_tentativas_reparo = max(1, int(max_tentativas_reparo))

    def carregar_licoes(self, limite: int = 8) -> List[Dict[str, Any]]:
        if not os.path.exists(self.arquivo_licoes):
            return []
        try:
            with open(self.arquivo_licoes, "r", encoding="utf-8") as f:
                dados = json.load(f)
            if isinstance(dados, list):
                return dados[-limite:] if limite > 0 else dados
        except Exception:
            pass
        return []

    def _modulos_locais_projeto(self) -> set[str]:
        locais: set[str] = set()
        for raiz, dirs, arquivos in os.walk(self.pasta_base):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in {"__pycache__", "venv", ".venv", "backups", "logs", "dados"}]
            for arq in arquivos:
                if arq.endswith(".py"):
                    locais.add(os.path.splitext(arq)[0])
        return locais

    def detectar_dependencias_ausentes(self, codigo: str) -> List[Dict[str, str]]:
        """
        Inspeciona via AST todos os imports (inclusive dentro de try/except ImportError)
        e identifica quais bibliotecas externas não estão instaladas no ambiente atual.
        Retorna lista de dicts: [{"modulo": "PIL", "pacote": "Pillow"}, ...].
        """
        try:
            arvore = ast.parse(codigo)
        except SyntaxError:
            return []

        modulos_importados: List[str] = []
        for no in ast.walk(arvore):
            if isinstance(no, ast.Import):
                for alias in no.names:
                    raiz = alias.name.split(".")[0].strip()
                    if raiz and raiz not in modulos_importados:
                        modulos_importados.append(raiz)
            elif isinstance(no, ast.ImportFrom):
                if getattr(no, "level", 0) == 0 and no.module:
                    raiz = no.module.split(".")[0].strip()
                    if raiz and raiz not in modulos_importados:
                        modulos_importados.append(raiz)

        stdlib = _obter_modulos_stdlib()
        locais = self._modulos_locais_projeto()
        faltantes: List[Dict[str, str]] = []
        pacotes_vistos: set[str] = set()

        for mod in modulos_importados:
            if mod in stdlib or mod in locais:
                continue
            try:
                spec = importlib.util.find_spec(mod)
            except Exception:
                spec = None
            if spec is None:
                pacote = MAPA_MODULO_PARA_PACOTE.get(mod, mod)
                if pacote not in pacotes_vistos:
                    pacotes_vistos.add(pacote)
                    faltantes.append({"modulo": mod, "pacote": pacote})

        return faltantes

    def montar_comando_bash_instalacao(self, pacotes: List[str]) -> str:
        """Gera o comando bash exato para ativar a .venv (se existir) e instalar os pacotes."""
        lista_limpa = [re.sub(r"[^a-zA-Z0-9._\-=\[\]<>]", "", p) for p in pacotes if p]
        if not lista_limpa:
            return ""
        pacotes_str = " ".join(lista_limpa)
        venv_activate = os.path.join(self.pasta_base, ".venv", "bin", "activate")
        if os.path.exists(venv_activate):
            return f'cd "{self.pasta_base}" && source .venv/bin/activate && pip install {pacotes_str}'
        return f'cd "{self.pasta_base}" && "{sys.executable}" -m pip install {pacotes_str}'

    def gerar_argumentacao_instalacao(
        self,
        arquivo: str,
        titulo: str,
        detalhe: str,
        faltantes: List[Dict[str, str]],
        invocar_llm: Optional[Callable[[str, str], str]] = None,
    ) -> str:
        """
        Faz o ALFRED argumentar tecnicamente por que a instalação do(s) pacote(s)
        é necessária para executar a melhoria solicitada.
        """
        nomes_pacotes = ", ".join(f"{f['pacote']} (módulo `{f['modulo']}`)" for f in faltantes)
        fallback = (
            f"Para implementar '{titulo}' em `{arquivo}`, o código gerado depende de {nomes_pacotes}. "
            f"Sem essa biblioteca instalada no ambiente virtual do ALFRED, a execução cairia em fallback "
            f"ou falharia com ImportError. Instalando-a agora, o módulo ganha suporte nativo e completo para "
            f"{detalhe or titulo}."
        )
        if invocar_llm is None:
            return fallback

        try:
            system_msg = (
                "Você é o ALFRED (NETRUNNER OS), assistente técnico do usuário. "
                "Explique de forma direta, persuasiva e técnica (em 3 a 5 linhas, sem enrolação) "
                "por que o usuário precisa instalar a(s) biblioteca(s) Python solicitada(s) para que "
                "a autoimplementação funcione plenamente."
            )
            user_prompt = (
                f"Arquivo alvo: {arquivo}\n"
                f"Melhoria a implementar: {titulo}\n"
                f"Detalhes técnicos: {detalhe}\n"
                f"Pacote(s) faltante(s) detectado(s): {nomes_pacotes}\n\n"
                "Apresente seu argumento técnico ao usuário explicando o ganho funcional e o que deixaria "
                "de funcionar sem esse pacote."
            )
            resp = invocar_llm(system_msg, user_prompt).strip()
            return resp if len(resp) >= 25 else fallback
        except Exception:
            return fallback

    @staticmethod
    def _classificar_e_diagnosticar_erro(arquivo: str, erro_tecnico: str, codigo_candidato: str = "") -> Tuple[str, str, str]:
        """
        Retorna (categoria, regra_preventiva, causa_raiz) analisando tanto a mensagem
        de erro quanto indícios estruturais do código candidato (como truncamento ou f-strings).
        """
        erro_low = (erro_tecnico or "").lower()
        cand_strip = (codigo_candidato or "").strip()
        parece_truncado = bool(
            cand_strip
            and (
                cand_strip.endswith(("(", "[", "{", ",", ":", "\\", "+", "-", "=", "."))
                or cand_strip.count("```") % 2 != 0
                or cand_strip.count("(") > cand_strip.count(")") + 1
                or cand_strip.count("[") > cand_strip.count("]") + 1
                or cand_strip.count("{") > cand_strip.count("}") + 1
            )
        )

        if "símbolos existentes bloqueada" in erro_low or "importerror" in erro_low:
            categoria = "CONTRATO_DE_IMPORTS"
            causa_raiz = "O modelo reescreveu o módulo omitindo símbolos públicos já importados por outros arquivos."
            regra = (
                f"Ao editar '{arquivo}', preserve 100% das funções, classes e constantes existentes no topo "
                f"e nas assinaturas públicas; adicione ou altere apenas o necessário."
            )
        elif "não definido no escopo" in erro_low or "atributo obsoleto" in erro_low or "nameerror" in erro_low:
            categoria = "SIMBOLO_NAO_DEFINIDO"
            causa_raiz = (
                "O código gerado referenciou uma classe, variável ou atributo (como `Image` ou `ANTIALIAS`) "
                "que não está importado no módulo ou foi removido na versão instalada da biblioteca."
            )
            regra = (
                f"Em '{arquivo}', garanta que toda classe/função externa esteja importada no topo do arquivo "
                f"e use APIs atuais (ex.: `Image.Resampling.LANCZOS` em vez de `Image.ANTIALIAS`)."
            )
        elif "unterminated f-string" in erro_low or "f-string" in erro_low:
            categoria = "FSTRING_E_ASPAS"
            causa_raiz = (
                "O modelo gerou uma f-string multi-linha ou com aspas/chaves sem fechamento/escape adequado, "
                "frequentemente por corte de tokens ou mistura de aspas simples/duplas."
            )
            regra = (
                f"Em '{arquivo}', evite f-strings longas ou multi-linha; prefira concatenação explícita ou "
                f"formatacao simples com aspas consistentes e verifique se toda aspa/chave foi fechada."
            )
        elif parece_truncado or "was never closed" in erro_low or "unexpected eof" in erro_low:
            categoria = "TRUNCAMENTO_DE_SAIDA"
            causa_raiz = (
                "A resposta do modelo foi cortada antes de fechar parênteses/blocos (limite de tokens "
                "atingido ou arquivo alvo grande demais para reescrita integral)."
            )
            regra = (
                f"Para '{arquivo}', gere trechos curtos, completos e auto-contidos, fechando todos os "
                f"parênteses '()', colchetes '[]', chaves '{{}}' e blocos try/except antes de encerrar."
            )
        elif "sintaxe" in erro_low or "syntaxerror" in erro_low or "indentationerror" in erro_low:
            categoria = "SINTAXE_E_INDENTACAO"
            causa_raiz = "O código gerado violou a gramática Python (indentação inconsistente ou expressão incompleta)."
            regra = (
                f"Em '{arquivo}', use indentação estrita de 4 espaços, nunca misture tabs com espaços e "
                f"valide mentalmente cada bloco antes de retornar."
            )
        elif "importação" in erro_low or "modulenotfounderror" in erro_low or "attributeerror" in erro_low:
            categoria = "DEPENDENCIAS_E_ATRIBUTOS"
            causa_raiz = "Referência a módulo, função ou atributo inexistente ou não importado no escopo do arquivo."
            regra = (
                f"Em '{arquivo}', utilize apenas imports e símbolos já declarados ou importados explicitamente "
                f"no próprio módulo."
            )
        elif "tempo esgotado" in erro_low or "timeout" in erro_low:
            categoria = "LOOP_OU_BLOQUEIO_NO_IMPORT"
            causa_raiz = "Execução demorada ou bloqueante durante a importação do módulo no sandbox."
            regra = (
                f"Em '{arquivo}', não execute loops, I/O pesado ou chamadas de rede no nível superior "
                f"do módulo; mantenha tudo dentro de funções."
            )
        else:
            categoria = "EDICAO_CIRURGICA"
            causa_raiz = f"Falha durante validação do candidato: {erro_tecnico[:140]}"
            regra = (
                f"Aplique mudança mínima e isolada em '{arquivo}', sem alterar trechos não relacionados."
            )

        return categoria, regra, causa_raiz

    def registrar_licao_erro(
        self,
        arquivo: str,
        sugestao_id: str,
        titulo: str,
        erro_tecnico: str,
        detalhes_extra: str = "",
        codigo_candidato: str = "",
    ) -> str:
        """
        Interpreta a falha, evita duplicatas idênticas consecutivas (incrementando
        `ocorrencias` em vez de poluir o histórico com o mesmo erro repetido) e persiste
        em dados/licoes_alfred.json.
        """
        categoria, regra, causa_raiz = self._classificar_e_diagnosticar_erro(
            arquivo=arquivo,
            erro_tecnico=erro_tecnico,
            codigo_candidato=codigo_candidato,
        )

        os.makedirs(os.path.dirname(os.path.abspath(self.arquivo_licoes)), exist_ok=True)
        licoes = self.carregar_licoes(limite=0)
        agora_str = datetime.datetime.now().strftime("%d/%m/%Y %H:%M:%S")

        for item in reversed(licoes):
            if (
                str(item.get("arquivo", "")) == str(arquivo)
                and str(item.get("categoria", "")) == categoria
                and str(item.get("regra_aprendida", "")) == regra
            ):
                item["ocorrencias"] = int(item.get("ocorrencias", 1)) + 1
                item["ultima_ocorrencia"] = agora_str
                item["data"] = agora_str
                item["erro_detectado"] = erro_tecnico[:300]
                item["causa_raiz"] = causa_raiz[:300]
                item["sugestao_id"] = str(sugestao_id)
                item["titulo_sugestao"] = titulo
                with open(self.arquivo_licoes, "w", encoding="utf-8") as f:
                    json.dump(licoes[-100:], f, ensure_ascii=False, indent=2)
                return regra

        novo_id = (max([int(l.get("id", 0)) for l in licoes if str(l.get("id", "")).isdigit()] + [0]) + 1)
        registro = {
            "id": novo_id,
            "data": agora_str,
            "ultima_ocorrencia": agora_str,
            "ocorrencias": 1,
            "origem": "auto_evolucao",
            "categoria": categoria,
            "arquivo": arquivo,
            "sugestao_id": str(sugestao_id),
            "titulo_sugestao": titulo,
            "erro_detectado": erro_tecnico[:300],
            "causa_raiz": causa_raiz[:300],
            "regra_aprendida": regra,
            "detalhes": detalhes_extra[:300],
        }
        licoes.append(registro)
        with open(self.arquivo_licoes, "w", encoding="utf-8") as f:
            json.dump(licoes[-100:], f, ensure_ascii=False, indent=2)
        return regra

    def obter_contexto_licoes_para_prompt(self, arquivo: str = "", limite: int = 6) -> str:
        """Formata as lições aprendidas relevantes (incluindo causa raiz e recorrência) para o prompt."""
        licoes = self.carregar_licoes(limite=0)
        if not licoes:
            return ""
        especificas = [
            l for l in licoes if arquivo and os.path.basename(str(l.get("arquivo", ""))) == os.path.basename(arquivo)
        ]
        gerais = [l for l in licoes if l not in especificas]
        selecionadas = (especificas[-4:] + gerais[-2:])[-limite:]
        if not selecionadas:
            return ""
        linhas = ["LIÇÕES APRENDIDAS COM ERROS ANTERIORES (OBRIGATÓRIO RESPEITAR):"]
        for l in selecionadas:
            oc = int(l.get("ocorrencias", 1))
            tag_oc = f" [x{oc}]" if oc > 1 else ""
            causa = f" | Causa: {l['causa_raiz']}" if l.get("causa_raiz") else ""
            linhas.append(f"- [{l.get('categoria', 'GERAL')}{tag_oc}] {l.get('regra_aprendida', '')}{causa}")
        return "\n".join(linhas)

    @staticmethod
    def _extrair_simbolos_topo(codigo: str) -> Dict[str, str]:
        """Mapeia nomes de funções, classes e constantes de topo para o tipo do nó AST."""
        simbolos: Dict[str, str] = {}
        arvore = ast.parse(codigo)
        for no in arvore.body:
            if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)):
                simbolos[no.name] = "funcao"
            elif isinstance(no, ast.ClassDef):
                simbolos[no.name] = "classe"
            elif isinstance(no, ast.Assign):
                for alvo in no.targets:
                    if isinstance(alvo, ast.Name) and not alvo.id.startswith("_"):
                        simbolos[alvo.id] = "constante"
            elif isinstance(no, ast.AnnAssign) and isinstance(no.target, ast.Name):
                if not no.target.id.startswith("_"):
                    simbolos[no.target.id] = "constante"
        return simbolos

    @staticmethod
    def _verificar_nomes_indefinidos(codigo_original: str, codigo_candidato: str) -> List[str]:
        """
        Detecta nomes de variáveis/classes/funções usados no código candidato que não
        existem no código original, nos imports do candidato ou nos builtins do Python.
        """
        try:
            arvore_cand = ast.parse(codigo_candidato)
            arvore_orig = ast.parse(codigo_original)
        except SyntaxError:
            return []

        definidos: set[str] = set(dir(builtins))

        for tree in (arvore_orig, arvore_cand):
            for no in ast.walk(tree):
                if isinstance(no, ast.Import):
                    for alias in no.names:
                        nome_local = alias.asname or alias.name.split(".")[0]
                        definidos.add(nome_local)
                elif isinstance(no, ast.ImportFrom):
                    for alias in no.names:
                        if alias.name == "*":
                            continue
                        nome_local = alias.asname or alias.name
                        definidos.add(nome_local)
                elif isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    definidos.add(no.name)
                elif isinstance(no, ast.Name) and isinstance(no.ctx, ast.Store):
                    definidos.add(no.id)
                elif isinstance(no, ast.arg):
                    definidos.add(no.arg)
                elif isinstance(no, ast.ExceptHandler) and isinstance(no.name, str):
                    definidos.add(no.name)

        usados_sem_definicao: List[str] = []
        for no in ast.walk(arvore_cand):
            if isinstance(no, ast.Name) and isinstance(no.ctx, ast.Load):
                if no.id not in definidos and no.id not in usados_sem_definicao:
                    usados_sem_definicao.append(no.id)
        return usados_sem_definicao

    @staticmethod
    def _verificar_atributos_obsoletos(codigo_candidato: str) -> List[str]:
        """Detecta atributos removidos em versões recentes de bibliotecas comuns (ex.: PIL)."""
        problemas: List[str] = []
        try:
            arvore = ast.parse(codigo_candidato)
        except SyntaxError:
            return problemas
        for no in ast.walk(arvore):
            if isinstance(no, ast.Attribute) and no.attr == "ANTIALIAS":
                problemas.append("Image.ANTIALIAS (removido no Pillow 10+; use Image.Resampling.LANCZOS)")
        return problemas

    @staticmethod
    def _localizar_funcao_alvo(codigo: str, titulo: str, detalhe: str) -> Optional[Tuple[str, int, int]]:
        """
        Localiza função existente mencionada explicitamente no título/detalhe, ou identifica
        candidatos por palavras-chave relevantes quando o nome exato não aparece literal.
        """
        texto_busca = f"{titulo} {detalhe}".lower()
        arvore = ast.parse(codigo)
        funcoes_topo: List[Tuple[str, int, int]] = []
        for no in arvore.body:
            if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)):
                inicio = getattr(no, "lineno", None)
                fim = getattr(no, "end_lineno", None)
                if isinstance(inicio, int) and isinstance(fim, int) and fim >= inicio:
                    funcoes_topo.append((no.name, inicio, fim))

        for nome, inicio, fim in funcoes_topo:
            if len(nome) >= 4 and nome.lower() in texto_busca:
                return nome, inicio, fim

        palavras = [p for p in re.findall(r"[a-zA-Z_]{4,}", texto_busca) if p not in {"funcao", "função", "melhoria", "arquivo", "detalhes"}]
        for nome, inicio, fim in funcoes_topo:
            nome_low = nome.lower()
            if any(p in nome_low for p in palavras):
                return nome, inicio, fim

        return None

    @staticmethod
    def _extrair_bloco_codigo(bruto: str) -> str:
        texto = (bruto or "").strip()
        if "```python" in texto:
            parte = texto.split("```python", 1)[1]
            return parte.split("```", 1)[0].strip()
        if "```" in texto:
            partes = texto.split("```")
            if len(partes) >= 3:
                bloco = partes[1]
                linhas = bloco.splitlines()
                if linhas and linhas[0].strip().isalpha():
                    bloco = "\n".join(linhas[1:])
                return bloco.strip()
            if len(partes) == 2:
                bloco = partes[1]
                linhas = bloco.splitlines()
                if linhas and linhas[0].strip().isalpha():
                    bloco = "\n".join(linhas[1:])
                return bloco.strip()
        return texto

    def _validar_codigo_candidato(
        self,
        codigo_original: str,
        codigo_candidato: str,
        caminho_alvo: str,
    ) -> Tuple[bool, str]:
        if not codigo_candidato or len(codigo_candidato.strip()) < 20:
            return False, "Código candidato vazio ou curto demais."

        try:
            ast.parse(codigo_candidato)
        except SyntaxError as exc:
            linha = getattr(exc, "lineno", "?")
            return False, f"Erro de sintaxe na linha {linha}: {exc.msg}"

        nomes_faltantes = self._verificar_nomes_indefinidos(codigo_original, codigo_candidato)
        if nomes_faltantes:
            return False, f"Símbolo não definido no escopo ({', '.join(nomes_faltantes[:5])})."

        attrs_obsoletos = self._verificar_atributos_obsoletos(codigo_candidato)
        if attrs_obsoletos:
            return False, f"Atributo obsoleto detectado: {attrs_obsoletos[0]}."

        simbolos_originais = self._extrair_simbolos_topo(codigo_original)
        simbolos_novos = self._extrair_simbolos_topo(codigo_candidato)
        removidos = [nome for nome in simbolos_originais if nome not in simbolos_novos]
        if removidos:
            exemplos = ", ".join(removidos[:6])
            return False, f"Remoção de símbolos existentes bloqueada ({exemplos})."

        diretorio_alvo = os.path.dirname(os.path.abspath(caminho_alvo))
        os.makedirs(diretorio_alvo, exist_ok=True)

        fd_real, caminho_teste = tempfile.mkstemp(
            prefix=".tmp_validar_",
            suffix=".py",
            dir=diretorio_alvo,
        )
        os.close(fd_real)
        try:
            with open(caminho_teste, "w", encoding="utf-8", newline="\n") as f:
                f.write(codigo_candidato)

            codigo_verificacao = (
                "import importlib.util, sys\n"
                f"sys.path.insert(0, {self.pasta_base!r})\n"
                f"sys.path.insert(0, {diretorio_alvo!r})\n"
                "try:\n"
                "    import caminhos_alfred\n"
                "except Exception:\n"
                "    pass\n"
                f"spec = importlib.util.spec_from_file_location('alfred_cand_check', {caminho_teste!r})\n"
                "mod = importlib.util.module_from_spec(spec)\n"
                "spec.loader.exec_module(mod)\n"
            )
            proc = subprocess.run(
                [sys.executable, "-c", codigo_verificacao],
                capture_output=True,
                text=True,
                timeout=15,
                cwd=self.pasta_base,
            )
            if proc.returncode != 0:
                ultima_linha = (proc.stderr or proc.stdout or "").strip().splitlines()
                resumo = ultima_linha[-1] if ultima_linha else "Falha ao importar módulo."
                return False, f"Falha no teste de importação: {resumo[:110]}"
        except subprocess.TimeoutExpired:
            return False, "Tempo esgotado durante validação do módulo."
        finally:
            if os.path.exists(caminho_teste):
                try:
                    os.remove(caminho_teste)
                except OSError:
                    pass

        return True, "OK"

    def gravar_codigo_validado(
        self,
        caminho_alvo: str,
        relativo_alvo: str,
        sugestao_id: str,
        titulo: str,
        codigo_original: str,
        codigo_candidato: str,
        tentativas: int = 1,
    ) -> ResultadoAutoevolucao:
        """Valida, faz backup e grava efetivamente o código no disco."""
        valido, motivo_val = self._validar_codigo_candidato(codigo_original, codigo_candidato, caminho_alvo)
        if not valido:
            licao = self.registrar_licao_erro(
                relativo_alvo, sugestao_id, titulo, motivo_val, codigo_candidato=codigo_candidato
            )
            return ResultadoAutoevolucao(
                sucesso=False,
                motivo=motivo_val,
                licao_aprendida=licao,
                tentativas=tentativas,
            )

        if codigo_candidato.strip() == codigo_original.strip():
            return ResultadoAutoevolucao(
                sucesso=False,
                motivo="Nenhuma alteração útil gerada pelo modelo.",
                tentativas=tentativas,
            )

        os.makedirs(self.pasta_backups, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = os.path.join(self.pasta_backups, f"{os.path.basename(relativo_alvo)}.{stamp}.bak")
        shutil.copy2(caminho_alvo, backup_path)

        try:
            with open(caminho_alvo, "w", encoding="utf-8", newline="\n") as f:
                f.write(codigo_candidato)
        except Exception as exc:
            shutil.copy2(backup_path, caminho_alvo)
            motivo_io = f"Falha ao gravar arquivo: {exc}"
            licao = self.registrar_licao_erro(
                relativo_alvo, sugestao_id, titulo, motivo_io, codigo_candidato=codigo_candidato
            )
            return ResultadoAutoevolucao(
                sucesso=False, motivo=motivo_io, licao_aprendida=licao, tentativas=tentativas
            )

        diff_texto = "".join(
            difflib.unified_diff(
                codigo_original.splitlines(keepends=True),
                codigo_candidato.splitlines(keepends=True),
                fromfile=f"antes/{relativo_alvo}",
                tofile=f"depois/{relativo_alvo}",
                n=2,
            )
        )
        return ResultadoAutoevolucao(
            sucesso=True,
            motivo="Patch validado e aplicado com segurança.",
            novo_codigo=codigo_candidato,
            diff=diff_texto[:3500],
            backup_path=backup_path,
            tentativas=tentativas,
        )

    @staticmethod
    def _mesclar_snippet(codigo_original: str, snippet: str) -> Tuple[bool, str, str]:
        texto = (snippet or "").strip()
        if not texto:
            return False, "", "Snippet vazio."
        try:
            arvore_snip = ast.parse(texto)
            arvore_orig = ast.parse(codigo_original)
        except SyntaxError as exc:
            return False, "", f"Erro de sintaxe no snippet (linha {exc.lineno}): {exc.msg}"

        permitidos = (
            ast.Import,
            ast.ImportFrom,
            ast.FunctionDef,
            ast.AsyncFunctionDef,
            ast.ClassDef,
            ast.Assign,
            ast.AnnAssign,
        )
        for indice, no in enumerate(arvore_snip.body):
            if isinstance(no, ast.Expr) and isinstance(no.value, ast.Constant) and isinstance(no.value.value, str):
                if indice == 0:
                    continue
            if not isinstance(no, permitidos):
                return False, "", f"Snippet contém instrução de topo não permitida ({type(no).__name__})."
            if isinstance(no, (ast.Assign, ast.AnnAssign)) and no.value is not None:
                if any(isinstance(sub, ast.Call) for sub in ast.walk(no.value)):
                    return False, "", "Snippet contém chamada executável em constante de topo."

        simbolos_originais = set(GerenciadorAutoEvolucao._extrair_simbolos_topo(codigo_original))
        simbolos_snippet = GerenciadorAutoEvolucao._extrair_simbolos_topo(texto)
        conflitos = [nome for nome in simbolos_snippet if nome in simbolos_originais]
        if conflitos:
            return False, "", f"Símbolo(s) já existente(s) no arquivo: {', '.join(conflitos[:5])}."

        linhas_snip = texto.splitlines()
        linhas_orig = codigo_original.splitlines()

        chaves_originais = {
            ast.dump(no, include_attributes=False)
            for no in arvore_orig.body
            if isinstance(no, (ast.Import, ast.ImportFrom))
        }
        novos_imports: List[str] = []
        for no in arvore_snip.body:
            if not isinstance(no, (ast.Import, ast.ImportFrom)):
                continue
            if isinstance(no, ast.ImportFrom) and no.module == "__future__":
                continue
            chave = ast.dump(no, include_attributes=False)
            if chave in chaves_originais:
                continue
            chaves_originais.add(chave)
            inicio = (no.lineno or 1) - 1
            fim = no.end_lineno or no.lineno or 1
            trecho = "\n".join(linhas_snip[inicio:fim]).strip()
            if trecho:
                novos_imports.append(trecho)

        blocos_corpo: List[str] = []
        for indice, no in enumerate(arvore_snip.body):
            if isinstance(no, (ast.Import, ast.ImportFrom)):
                continue
            if indice == 0 and isinstance(no, ast.Expr) and isinstance(no.value, ast.Constant) and isinstance(no.value.value, str):
                continue
            inicio = (no.lineno or 1) - 1
            fim = no.end_lineno or no.lineno or 1
            bloco = "\n".join(linhas_snip[inicio:fim]).rstrip()
            if bloco:
                blocos_corpo.append(bloco)

        if not blocos_corpo:
            return False, "", "Snippet não contém funções, classes ou constantes novas."

        if novos_imports:
            indice_insercao = 0
            for indice, no in enumerate(arvore_orig.body):
                eh_docstring = (
                    indice == 0
                    and isinstance(no, ast.Expr)
                    and isinstance(no.value, ast.Constant)
                    and isinstance(no.value.value, str)
                )
                if eh_docstring or isinstance(no, (ast.Import, ast.ImportFrom)):
                    indice_insercao = no.end_lineno or no.lineno or indice_insercao
                    continue
                break
            linhas_orig[indice_insercao:indice_insercao] = novos_imports

        base = "\n".join(linhas_orig).rstrip()
        corpo = "\n\n\n".join(blocos_corpo)
        candidato = f"{base}\n\n\n{corpo}\n" if base else f"{corpo}\n"
        return True, candidato, "OK"

    def aplicar_snippet_sugestao(
        self,
        caminho_alvo: str,
        relativo_alvo: str,
        sugestao_id: str,
        titulo: str,
        detalhe: str,
        snippet: str,
        invocar_llm: Optional[Callable[[str, str], str]] = None,
        ignorar_verificacao_dependencias: bool = False,
    ) -> ResultadoAutoevolucao:
        with open(caminho_alvo, "r", encoding="utf-8", errors="replace") as f:
            codigo_original = f.read()

        snippet_atual = self._extrair_bloco_codigo(snippet or "").strip()
        if not snippet_atual:
            motivo = "Snippet da sugestão está vazio."
            licao = self.registrar_licao_erro(relativo_alvo, sugestao_id, titulo, motivo)
            return ResultadoAutoevolucao(sucesso=False, motivo=motivo, licao_aprendida=licao)

        if any(token in snippet_atual for token in ("__import__", "eval(", "exec(", "os.system(", "subprocess.Popen(")):
            motivo = "Snippet contém operação executável de risco e foi bloqueado."
            licao = self.registrar_licao_erro(relativo_alvo, sugestao_id, titulo, motivo, codigo_candidato=snippet_atual)
            return ResultadoAutoevolucao(sucesso=False, motivo=motivo, licao_aprendida=licao)

        contexto_licoes = self.obter_contexto_licoes_para_prompt(arquivo=relativo_alvo)
        ultimo_erro = ""

        for tentativa in range(1, self.max_tentativas_reparo + 1):
            ok_merge, candidato, motivo_merge = self._mesclar_snippet(codigo_original, snippet_atual)
            if not ok_merge:
                ultimo_erro = motivo_merge
            else:
                if not ignorar_verificacao_dependencias:
                    faltantes = self.detectar_dependencias_ausentes(candidato)
                    if faltantes:
                        pacotes = [f["pacote"] for f in faltantes]
                        return ResultadoAutoevolucao(
                            sucesso=False,
                            motivo=f"Dependência(s) externa(s) exigida(s): {', '.join(pacotes)}",
                            tentativas=tentativa,
                            requer_instalacao=True,
                            pacotes_faltantes=pacotes,
                            comando_bash=self.montar_comando_bash_instalacao(pacotes),
                            argumento_alfred=self.gerar_argumentacao_instalacao(
                                arquivo=relativo_alvo,
                                titulo=titulo,
                                detalhe=detalhe,
                                faltantes=faltantes,
                                invocar_llm=invocar_llm,
                            ),
                            codigo_pendente=candidato,
                        )
                valido, motivo_val = self._validar_codigo_candidato(codigo_original, candidato, caminho_alvo)
                if valido:
                    return self.gravar_codigo_validado(
                        caminho_alvo=caminho_alvo,
                        relativo_alvo=relativo_alvo,
                        sugestao_id=sugestao_id,
                        titulo=titulo,
                        codigo_original=codigo_original,
                        codigo_candidato=candidato,
                        tentativas=tentativa,
                    )
                ultimo_erro = motivo_val

            if invocar_llm is None or tentativa >= self.max_tentativas_reparo:
                break
            system_msg = (
                "Você é um engenheiro Python sênior. Reescreva o snippet para cumprir a melhoria "
                "sem alterar símbolos já existentes no arquivo, sem instruções executáveis no topo, "
                "com imports válidos e sintaxe Python correta. Retorne apenas o código dentro de ```python ... ```."
            )
            user_prompt = (
                f"Arquivo destino: {relativo_alvo}\n"
                f"Melhoria (#{sugestao_id}): {titulo}\n"
                f"Detalhes: {detalhe}\n"
                f"TENTATIVA ANTERIOR FALHOU COM: {ultimo_erro}\n"
                f"{contexto_licoes}\n"
                "SNIPPET ATUAL:\n"
                f"```python\n{snippet_atual}\n```"
            )
            bruto = invocar_llm(system_msg, user_prompt)
            reparado = self._extrair_bloco_codigo(bruto)
            if not reparado or reparado == snippet_atual:
                break
            snippet_atual = reparado

        licao = self.registrar_licao_erro(
            relativo_alvo,
            sugestao_id,
            titulo,
            ultimo_erro or "Falha de validação do snippet.",
            codigo_candidato=snippet_atual,
        )
        return ResultadoAutoevolucao(
            sucesso=False,
            motivo=ultimo_erro or "Falha de validação do snippet.",
            licao_aprendida=licao,
            tentativas=self.max_tentativas_reparo,
        )

    def aplicar_sugestao(
        self,
        caminho_alvo: str,
        relativo_alvo: str,
        sugestao_id: str,
        titulo: str,
        detalhe: str,
        invocar_llm: Callable[[str, str], str],
        ignorar_verificacao_dependencias: bool = False,
    ) -> ResultadoAutoevolucao:
        with open(caminho_alvo, "r", encoding="utf-8", errors="replace") as f:
            codigo_original = f.read()

        contexto_licoes = self.obter_contexto_licoes_para_prompt(arquivo=relativo_alvo)
        alvo_funcao = self._localizar_funcao_alvo(codigo_original, titulo, detalhe)
        linhas_orig = codigo_original.splitlines(keepends=True)

        ultimo_erro = ""
        ultimo_candidato = ""

        for tentativa in range(1, self.max_tentativas_reparo + 1):
            aviso_reparo = ""
            if tentativa > 1 and ultimo_erro:
                aviso_reparo = (
                    f"\nTENTATIVA ANTERIOR ({tentativa - 1}) FALHOU COM: {ultimo_erro}\n"
                    f"Corrija EXATAMENTE esse problema sem truncar o código nem deixar strings/parênteses abertos.\n"
                )

            if alvo_funcao:
                nome_fn, inicio, fim = alvo_funcao
                trecho_fn = "".join(linhas_orig[inicio - 1 : fim])
                system_msg = (
                    "Você é um engenheiro Python sênior. Reescreva APENAS a função solicitada "
                    "preservando assinatura, comportamento compatível, tratamento de erros e sintaxe Python válida. "
                    "Use apenas imports e símbolos já existentes no arquivo ou importe localmente dentro da função. "
                    "Retorne somente o código da função dentro de ```python ... ```."
                )
                user_prompt = (
                    f"Arquivo: {relativo_alvo}\n"
                    f"Função alvo: {nome_fn}\n"
                    f"Melhoria (#{sugestao_id}): {titulo}\n"
                    f"Detalhes: {detalhe}\n"
                    f"{contexto_licoes}\n{aviso_reparo}\n"
                    "CÓDIGO ATUAL DA FUNÇÃO:\n"
                    f"```python\n{trecho_fn}\n```"
                )
                bruto = invocar_llm(system_msg, user_prompt)
                fn_atualizada = self._extrair_bloco_codigo(bruto)
                ultimo_candidato = fn_atualizada
                try:
                    ast.parse(fn_atualizada)
                    if not fn_atualizada.endswith("\n"):
                        fn_atualizada += "\n"
                    codigo_candidato = (
                        "".join(linhas_orig[: inicio - 1])
                        + fn_atualizada
                        + "".join(linhas_orig[fim:])
                    )
                except SyntaxError as exc:
                    ultimo_erro = f"Erro de sintaxe na função '{nome_fn}' (linha {exc.lineno}): {exc.msg}"
                    continue
            else:
                system_msg = (
                    "Você é um engenheiro Python sênior. Escreva APENAS uma nova função auxiliar "
                    "bem estruturada, limpa e com sintaxe Python 100% válida para atender à melhoria. "
                    "Se precisar de biblioteca externa (como PIL/Image), importe-a dentro da própria função com try/except. "
                    "Retorne somente a função dentro de ```python ... ```."
                )
                user_prompt = (
                    f"Arquivo destino: {relativo_alvo}\n"
                    f"Melhoria (#{sugestao_id}): {titulo}\n"
                    f"Detalhes: {detalhe}\n"
                    f"{contexto_licoes}\n{aviso_reparo}"
                )
                bruto = invocar_llm(system_msg, user_prompt)
                bloco_novo = self._extrair_bloco_codigo(bruto)
                ultimo_candidato = bloco_novo
                try:
                    ast.parse(bloco_novo)
                    if not bloco_novo.endswith("\n"):
                        bloco_novo += "\n"
                    separador = "\n\n\n" if not codigo_original.endswith("\n") else "\n\n"
                    codigo_candidato = codigo_original + separador + bloco_novo
                except SyntaxError as exc:
                    ultimo_erro = f"Erro de sintaxe na nova função (linha {exc.lineno}): {exc.msg}"
                    continue

            if not ignorar_verificacao_dependencias:
                faltantes = self.detectar_dependencias_ausentes(codigo_candidato)
                if faltantes:
                    pacotes = [f["pacote"] for f in faltantes]
                    cmd_bash = self.montar_comando_bash_instalacao(pacotes)
                    argumento = self.gerar_argumentacao_instalacao(
                        arquivo=relativo_alvo,
                        titulo=titulo,
                        detalhe=detalhe,
                        faltantes=faltantes,
                        invocar_llm=invocar_llm,
                    )
                    return ResultadoAutoevolucao(
                        sucesso=False,
                        motivo=f"Dependência(s) externa(s) exigida(s): {', '.join(pacotes)}",
                        tentativas=tentativa,
                        requer_instalacao=True,
                        pacotes_faltantes=pacotes,
                        comando_bash=cmd_bash,
                        argumento_alfred=argumento,
                        codigo_pendente=codigo_candidato,
                    )

            valido, motivo_val = self._validar_codigo_candidato(codigo_original, codigo_candidato, caminho_alvo)
            if valido:
                return self.gravar_codigo_validado(
                    caminho_alvo=caminho_alvo,
                    relativo_alvo=relativo_alvo,
                    sugestao_id=sugestao_id,
                    titulo=titulo,
                    codigo_original=codigo_original,
                    codigo_candidato=codigo_candidato,
                    tentativas=tentativa,
                )

            ultimo_erro = motivo_val

        licao = self.registrar_licao_erro(
            relativo_alvo,
            sugestao_id,
            titulo,
            ultimo_erro or "Falha de validação após tentativas de reparo.",
            codigo_candidato=ultimo_candidato,
        )
        return ResultadoAutoevolucao(
            sucesso=False,
            motivo=ultimo_erro or "Falha na validação do código.",
            licao_aprendida=licao,
            tentativas=self.max_tentativas_reparo,
        )
