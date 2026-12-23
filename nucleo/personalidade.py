import os
import json
import datetime
import contextvars
import threading
from contextlib import contextmanager
from typing import Dict, Any, List

import caminhos_alfred as _cam

PASTA_BASE = str(_cam.PASTA_BASE)
ARQUIVO_PERSONALIDADE = str(_cam.ARQUIVO_PERSONALIDADE)

ESTADO_PADRAO: Dict[str, Any] = {
    "criador": {
        "nome": "Criador",
        "tratamento_preferido": "Criador",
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
        nome = criador.get("nome", "Usuário" if self._personalizado else "Criador")
        tratamento = criador.get("tratamento_preferido", nome if self._personalizado else "Criador")
        rotulo = "usuário" if self._personalizado or usuario_id else "Criador"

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
