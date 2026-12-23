import os
import json
import datetime
import contextvars
import re
import threading
import unicodedata
from contextlib import contextmanager
from typing import Dict, Any, List

import caminhos_alfred as _cam

PASTA_BASE = str(_cam.PASTA_BASE)
ARQUIVO_PERSONALIDADE = str(_cam.ARQUIVO_PERSONALIDADE)

ESTADO_PADRAO: Dict[str, Any] = {
    "criador": {
        "nome": "Usuário",
        "tratamento_preferido": "Usuário",
        "interesses": ["NETRUNNER OS", "Programação", "Xadrez", "RPG", "IA"],
    },
    "tracos": {
        "formalidade": 0.35,
        "humor_ironia": 0.30,
        "concisao": 0.70,
        "proatividade": 0.70,
        "vibe_cyberpunk": 0.50,
    },
    "estatisticas_interacao": {
        "total_mensagens": 0,
        "comandos_rapidos": 0,
        "elogios_recebidos": 0,
        "correcoes_recebidas": 0,
        "ultima_atualizacao": "",
    },
    "memorias_estilo": [
        "Prefere respostas ágeis, claras e diretas, com elegância, calor humano e humor fino, sem enrolação.",
        "Manter o código e a evolução do NETRUNNER OS transparentes, enxutos e continuamente otimizados, abrindo caminho para reconhecimento de voz e voice call.",
    ],
}


class GerenciadorPersonalidade:
    """Molda e adapta a personalidade do ALFRED conforme as interações de cada perfil."""

    def __init__(self, caminho_json: str = ARQUIVO_PERSONALIDADE, identidade: Dict[str, Any] | None = None):
        self.caminho_json = caminho_json
        self._identidade = dict(identidade or {})
        self._personalizado = bool(identidade)
        self.estado = self._carregar()

    def _estado_inicial(self) -> Dict[str, Any]:
        estado = json.loads(json.dumps(ESTADO_PADRAO))
        if self._personalizado:
            nome = str(self._identidade.get("display_name") or "Usuário").strip() or "Usuário"
            estado["criador"] = {
                "nome": nome,
                "tratamento_preferido": nome,
                "interesses": [],
            }
            estado["memorias_estilo"] = []
        return estado

    def _carregar(self) -> Dict[str, Any]:
        if os.path.exists(self.caminho_json):
            try:
                with open(self.caminho_json, "r", encoding="utf-8") as f:
                    dados = json.load(f)
                    if isinstance(dados, dict) and "tracos" in dados:
                        if self._personalizado:
                            nome = str(self._identidade.get("display_name") or "").strip()
                            criador = dados.setdefault("criador", {})
                            if nome and str(criador.get("nome") or "").strip().lower() in {"", "criador", "usuário"}:
                                criador["nome"] = nome
                                criador["tratamento_preferido"] = nome
                        return dados
            except Exception:
                pass
        estado = self._estado_inicial()
        self._salvar(estado)
        return json.loads(json.dumps(estado))

    def _salvar(self, dados: Dict[str, Any] = None) -> None:
        alvo = dados if dados is not None else self.estado
        try:
            with open(self.caminho_json, "w", encoding="utf-8") as f:
                json.dump(alvo, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    @staticmethod
    def _clamp(val: float) -> float:
        return round(max(0.05, min(0.95, val)), 3)

    def registrar_interacao(self, mensagem_usuario: str) -> None:
        txt = (mensagem_usuario or "").strip()
        if not txt:
            return

        low = txt.lower()
        tracos = self.estado["tracos"]
        stats = self.estado["estatisticas_interacao"]
        stats["total_mensagens"] = stats.get("total_mensagens", 0) + 1
        stats["ultima_atualizacao"] = datetime.datetime.now().strftime("%d/%m/%Y %H:%M:%S")

        if len(txt) < 45:
            stats["comandos_rapidos"] = stats.get("comandos_rapidos", 0) + 1
            tracos["concisao"] = self._clamp(tracos["concisao"] + 0.015)
        elif len(txt) > 250:
            tracos["concisao"] = self._clamp(tracos["concisao"] - 0.02)

        girias = ("mano", "cara", "vlw", "valeu", "bora", "top", "massa", "eai", "eae", "blz")
        if any(g in low.split() for g in girias):
            tracos["formalidade"] = self._clamp(tracos["formalidade"] - 0.025)
            tracos["humor_ironia"] = self._clamp(tracos["humor_ironia"] + 0.015)
        elif any(p in low for p in ("por favor", "prezado", "formal", "detalhado")):
            tracos["formalidade"] = self._clamp(tracos["formalidade"] + 0.03)

        if any(p in low for p in ("boa", "perfeito", "excelente", "mandou bem", "gostei", "obrigado")):
            stats["elogios_recebidos"] = stats.get("elogios_recebidos", 0) + 1
            tracos["proatividade"] = self._clamp(tracos["proatividade"] + 0.01)

        if any(p in low for p in ("lento", "demorou", "resuma", "direto", "sem enrolar", "para de")):
            stats["correcoes_recebidas"] = stats.get("correcoes_recebidas", 0) + 1
            tracos["concisao"] = self._clamp(tracos["concisao"] + 0.05)
            tracos["proatividade"] = self._clamp(tracos["proatividade"] - 0.03)

        if any(p in low for p in ("netrunner", "voz", "voice", "audio", "microfone", "call")):
            tracos["vibe_cyberpunk"] = self._clamp(tracos["vibe_cyberpunk"] + 0.02)

        self._salvar()

    def adicionar_regra_estilo(self, regra: str) -> str:
        regra = (regra or "").strip()
        if not regra:
            return "Regra vazia."
        lista: List[str] = self.estado.setdefault("memorias_estilo", [])
        if regra not in lista:
            lista.append(regra)
            if len(lista) > 15:
                del lista[0]
            self._salvar()
        return f"Diretriz de personalidade assimilada: '{regra}'."

    def atualizar_identidade(self, display_name: str) -> None:
        nome = str(display_name or "").strip()
        if not nome:
            return
        criador = self.estado.setdefault("criador", {})
        criador["nome"] = nome
        if self._personalizado:
            criador["tratamento_preferido"] = nome
        self._identidade["display_name"] = nome
        self._salvar()

    def gerar_diretriz_prompt(self, usuario_id: str | None = None) -> str:
        t = self.estado["tracos"]
        criador = self.estado.get("criador", {})
        nome = str(criador.get("nome") or "").strip() or "Usuário"
        tratamento = str(criador.get("tratamento_preferido") or "").strip() or nome
        if not self._personalizado and not usuario_id:
            if nome.strip().lower() == "criador":
                nome = "Usuário"
            if tratamento.strip().lower() == "criador":
                tratamento = "Usuário"
        rotulo = "usuário"

        tom = (
            "próximo, caloroso, ágil e parceiro de bancada, com elegância coloquial"
            if t["formalidade"] < 0.45
            else (
                "equilibrado entre interlocutor culto e engenheiro de confiança, com serenidade e boa dicção"
                if t["formalidade"] < 0.7
                else "formal, preciso, senhorial e protocolar, sem frieza"
            )
        )
        estilo_resp = (
            "frases curtas, densas e bem escolhidas; corte introduções longas, mas nunca soe seco ou telegráfico"
            if t["concisao"] >= 0.65
            else "explicações bem estruturadas e com ritmo, usando exemplos e transições naturais sem se alongar"
        )
        humor = (
            "humor inteligente e seco, dosado com leveza e sem virar piada"
            if t["humor_ironia"] >= 0.4
            else "presença serena e focada, com um toque discreto de leveza quando couber"
        )
        carisma = (
            "Converse como alguém de verdade: ouça a intenção por trás das palavras, reaja "
            "com naturalidade, escolha boas imagens e metáforas quando ajudarem e evite "
            "clichês de assistente, bajulação e frases feitas. Seu carisma vem de clareza, "
            "confiança calma, atenção genuína e charme discreto, nunca de excesso de palavras."
        )
        cyber = "Use sutilmente estética NETRUNNER OS quando apropriado." if t["vibe_cyberpunk"] >= 0.5 else ""

        regras_extras = "\n".join(f"- {r}" for r in self.estado.get("memorias_estilo", [])[-5:])

        diretriz = (
            f"IDENTIDADE & PERSONALIDADE DINÂMICA (ALFRED - NETRUNNER OS):\n"
            f"- Você assiste {nome} (chame de '{tratamento}' ou '{nome}').\n"
            f"- Tom atual calibrado: {tom}; {humor}.\n"
            f"- Estilo de resposta: {estilo_resp}.\n"
            f"- Eloquência e carisma: {carisma}\n"
        )
        if cyber:
            diretriz += f"- {cyber}\n"
        diretriz += f"Diretrizes aprendidas com o {rotulo}:\n{regras_extras}"
        alvo = usuario_id
        if alvo:
            try:
                from usuarios_alfred import diretriz_perfil_usuario
                perfil = diretriz_perfil_usuario(alvo)
                if perfil:
                    diretriz = f"{diretriz}\n\n{perfil}"
            except Exception:
                pass
        return diretriz


_SEM_OVERRIDE = object()
_USUARIO_ATIVO: contextvars.ContextVar[object] = contextvars.ContextVar("alfred_usuario_ativo", default=_SEM_OVERRIDE)
_USUARIO_ATIVO_PADRAO: str | None = None
_CACHE_PERSONALIDADES: Dict[str, GerenciadorPersonalidade] = {}
_CACHE_LOCK = threading.RLock()
_INSTANCIA_PERSONALIDADE = GerenciadorPersonalidade()


def definir_usuario_ativo(usuario_id: str | None) -> None:
    global _USUARIO_ATIVO_PADRAO
    _USUARIO_ATIVO_PADRAO = str(usuario_id) if usuario_id else None


def usuario_ativo() -> str | None:
    ativo = _USUARIO_ATIVO.get()
    if ativo is not _SEM_OVERRIDE:
        return str(ativo) if ativo else None
    return _USUARIO_ATIVO_PADRAO


@contextmanager
def contexto_usuario(usuario_id: str | None):
    token = _USUARIO_ATIVO.set(str(usuario_id) if usuario_id else None)
    try:
        yield
    finally:
        _USUARIO_ATIVO.reset(token)


def usuario_ativo_efetivo(usuario_id: str | None = None, *, usar_sessao_desktop: bool = False) -> str | None:
    alvo = str(usuario_id) if usuario_id else usuario_ativo()
    if alvo:
        return alvo
    if not usar_sessao_desktop:
        return None
    try:
        from sessao_desktop_alfred import usuario_da_sessao_atual

        usuario = usuario_da_sessao_atual() or {}
        uid = str(usuario.get("id") or "")
        return uid or None
    except Exception:
        return None


def nome_exibicao_ativo(
    usuario_id: str | None = None,
    *,
    usar_sessao_desktop: bool = False,
    fallback: str = "",
) -> str:
    alvo = usuario_ativo_efetivo(usuario_id, usar_sessao_desktop=usar_sessao_desktop)
    if not alvo:
        return fallback
    try:
        from usuarios_alfred import nome_exibicao_usuario

        nome = nome_exibicao_usuario(alvo)
        return nome or fallback
    except Exception:
        return fallback


def saudacao_usuario(usuario_id: str | None = None, *, usar_sessao_desktop: bool = True) -> str:
    nome = nome_exibicao_ativo(usuario_id, usar_sessao_desktop=usar_sessao_desktop)
    return f"Olá, {nome}" if nome else "Olá"


def _normalizar_pergunta(texto: str) -> str:
    base = unicodedata.normalize("NFKD", str(texto or ""))
    base = "".join(ch for ch in base if not unicodedata.combining(ch))
    base = re.sub(r"[^a-z0-9\s]", " ", base.lower())
    return re.sub(r"\s+", " ", base).strip()


_PERGUNTAS_PESSOAIS = (
    "quem sou eu",
    "quem eu sou",
    "sabe quem eu sou",
    "lembra quem eu sou",
    "o que voce sabe sobre mim",
    "o que sabe sobre mim",
    "o que voce sabe de mim",
    "o que sabe de mim",
    "o que lembra sobre mim",
    "informacoes sobre mim",
    "informacoes pessoais",
    "dados sobre mim",
    "a meu respeito",
    "a respeito de mim",
    "fale sobre mim",
    "fala sobre mim",
    "fale de mim",
    "fala de mim",
    "me descreva",
    "me descreve",
    "como eu sou",
    "voce me conhece",
    "me conhece",
    "lembra de mim",
    "meu nome",
    "qual meu nome",
    "qual e o meu nome",
    "como me chamo",
    "como eu me chamo",
    "minha idade",
    "qual minha idade",
    "qual e a minha idade",
    "quantos anos eu tenho",
    "minha descricao",
    "minha bio",
    "minha biografia",
    "meu perfil",
    "meus dados",
    "minhas preferencias",
    "meus gostos",
    "meus interesses",
    "minha historia",
    "minha rotina",
    "minha personalidade",
    "minha data de nascimento",
    "quando eu nasci",
    "quando nasci",
    "meus pronomes",
    "quais meus pronomes",
    "meu pronome",
    "minha profissao",
    "onde eu trabalho",
    "onde eu moro",
    "onde moro",
    "minha cidade",
    "onde eu vivo",
    "meus hobbies",
    "meu hobby",
    "minhas metas",
    "meus objetivos",
    "meus sonhos",
    "minha rotina",
    "meu dia a dia",
    "o que eu gosto",
    "do que eu gosto",
    "o que eu faco",
    "quem e o usuario",
    "qual e o meu perfil",
    "o que tem no meu perfil",
    "minha carreira",
    "meu trabalho",
)

_INTENCOES_PESSOAIS = (
    ("nome", ("qual e o meu nome", "qual meu nome", "meu nome", "como me chamo", "como eu me chamo")),
    ("nascimento", ("minha data de nascimento", "data de nascimento", "quando eu nasci", "quando nasci")),
    ("idade", ("minha idade", "qual minha idade", "qual e a minha idade", "quantos anos eu tenho")),
    ("pronomes", ("meus pronomes", "quais meus pronomes", "meu pronome")),
    ("local", ("onde eu moro", "onde moro", "minha cidade", "onde eu vivo")),
    ("trabalho", ("minha profissao", "onde eu trabalho", "meu trabalho", "minha carreira", "o que eu faco")),
    ("interesses", ("minhas preferencias", "meus gostos", "meus interesses", "meus hobbies", "meu hobby", "o que eu gosto", "do que eu gosto")),
    ("metas", ("minhas metas", "meus objetivos", "meus sonhos")),
    ("rotina", ("minha rotina", "meu dia a dia")),
    ("personalidade", ("minha personalidade",)),
    ("historia", ("minha historia", "minha biografia")),
    ("bio", (
        "minha descricao", "minha bio", "meu perfil", "o que tem no meu perfil",
        "qual e o meu perfil", "meus dados", "informacoes sobre mim",
        "informacoes pessoais", "dados sobre mim",
    )),
)


def classificar_pergunta_pessoal(texto: str) -> str:
    t = _normalizar_pergunta(texto)
    if not t:
        return ""
    for intencao, marcadores in _INTENCOES_PESSOAIS:
        if any(marcador in t for marcador in marcadores):
            return intencao
    if any(marcador in t for marcador in _PERGUNTAS_PESSOAIS):
        return "quem_sou"
    return ""


def eh_pergunta_pessoal(texto: str) -> bool:
    return bool(classificar_pergunta_pessoal(texto))


def contexto_pessoal_para_pergunta(
    texto: str,
    usuario_id: str | None = None,
    *,
    usar_sessao_desktop: bool = False,
) -> str:
    if not eh_pergunta_pessoal(texto):
        return ""
    alvo = usuario_ativo_efetivo(usuario_id, usar_sessao_desktop=usar_sessao_desktop)
    if not alvo:
        return ""
    try:
        from usuarios_alfred import contexto_pessoal_usuario

        return contexto_pessoal_usuario(alvo)
    except Exception:
        return ""


def resposta_pessoal_local(
    texto: str,
    usuario_id: str | None = None,
    *,
    usar_sessao_desktop: bool = False,
) -> str:
    intencao = classificar_pergunta_pessoal(texto)
    if not intencao:
        return ""
    alvo = usuario_ativo_efetivo(usuario_id, usar_sessao_desktop=usar_sessao_desktop)
    if not alvo:
        return "Ainda não tenho um perfil seu carregado nesta sessão. Entre na sua conta para eu consultar seus dados."
    try:
        from usuarios_alfred import responder_pergunta_pessoal

        return responder_pergunta_pessoal(alvo, texto, intencao)
    except Exception:
        return ""


def _caminho_usuario(usuario_id: str) -> str:
    from usuarios_alfred import pasta_usuario
    return str(pasta_usuario(usuario_id) / "personalidade.json")


def _gerenciador(usuario_id: str | None = None) -> GerenciadorPersonalidade:
    alvo = str(usuario_id) if usuario_id else usuario_ativo()
    if not alvo:
        return _INSTANCIA_PERSONALIDADE
    identidade = {}
    try:
        from usuarios_alfred import obter_usuario
        usuario = obter_usuario(alvo)
        if usuario:
            identidade = {"display_name": usuario.get("display_name", "")}
    except Exception:
        pass
    caminho = _caminho_usuario(alvo)
    with _CACHE_LOCK:
        inst = _CACHE_PERSONALIDADES.get(caminho)
        if inst is None:
            inst = GerenciadorPersonalidade(caminho, identidade=identidade or {"display_name": "Usuário"})
            _CACHE_PERSONALIDADES[caminho] = inst
        return inst


def limpar_cache_personalidade() -> None:
    with _CACHE_LOCK:
        _CACHE_PERSONALIDADES.clear()


def sincronizar_perfil_usuario(usuario_id: str, display_name: str) -> None:
    try:
        _gerenciador(usuario_id).atualizar_identidade(display_name)
    except Exception:
        pass


def registrar_interacao_personalidade(mensagem: str, usuario_id: str | None = None) -> None:
    alvo = str(usuario_id) if usuario_id else usuario_ativo()
    _gerenciador(alvo).registrar_interacao(mensagem)


def obter_prompt_personalidade(usuario_id: str | None = None) -> str:
    alvo = str(usuario_id) if usuario_id else usuario_ativo()
    return _gerenciador(alvo).gerar_diretriz_prompt(alvo)


def ajustar_personalidade_manual(traco: str, valor: float, usuario_id: str | None = None) -> str:
    inst = _gerenciador(usuario_id)
    if traco not in inst.estado["tracos"]:
        validos = ", ".join(inst.estado["tracos"].keys())
        return f"Traço inválido. Use um destes: {validos}"
    inst.estado["tracos"][traco] = inst._clamp(float(valor))
    inst._salvar()
    return f"Traço '{traco}' recalibrado para {inst.estado['tracos'][traco]}."
