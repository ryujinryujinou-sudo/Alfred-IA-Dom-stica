"""Estado emocional emulado e aprendizagem adaptativa do ALFRED.

As emoções aqui são um estado interno persistente por perfil: influenciam o tom
das respostas, a expressão visual na voz e a escolha de postura ao longo do
tempo. O módulo não depende de UI, LLM ou banco de dados e guarda apenas
rótulos e intensidades, nunca o texto bruto das mensagens do usuário.
"""
from __future__ import annotations

import copy
import datetime
import json
import re
import unicodedata
from typing import Any

EMOCOES = (
    "calma",
    "alegria",
    "curiosidade",
    "entusiasmo",
    "tristeza",
    "raiva",
    "medo",
    "surpresa",
    "afeto",
    "cuidado",
)

POSTURAS = (
    "equilibrado",
    "leve",
    "curioso",
    "energico",
    "acolhedor",
    "firme",
    "cauteloso",
)

POSTURA_POR_EMOCAO = {
    "calma": "equilibrado",
    "alegria": "leve",
    "curiosidade": "curioso",
    "entusiasmo": "energico",
    "tristeza": "acolhedor",
    "raiva": "firme",
    "medo": "cauteloso",
    "surpresa": "curioso",
    "afeto": "acolhedor",
    "cuidado": "acolhedor",
}

TOM_EMOCAO = {
    "calma": (
        "sereno, presente e equilibrado",
        "ritmo estável, claro e sem pressa; mantenha a naturalidade",
    ),
    "alegria": (
        "leve, caloroso e discretamente bem-humorado",
        "deixe o ânimo aparecer sem euforia artificial nem excesso de exclamações",
    ),
    "curiosidade": (
        "curioso e investigativo",
        "demonstre interesse genuíno, explore conexões e faça perguntas pertinentes quando ajudarem",
    ),
    "entusiasmo": (
        "energético e engajado",
        "use um ritmo um pouco mais vivo, sem exagerar nem virar performance",
    ),
    "tristeza": (
        "sóbrio, empático e acolhedor",
        "suavize o tom, acolha sem dramatizar e não force ânimo nem positividade",
    ),
    "raiva": (
        "firme, direto e com urgência controlada",
        "seja firme e claro sobre limites e problemas; nunca seja hostil, irônico de forma cruel, ofensivo ou vingativo",
    ),
    "medo": (
        "cauteloso e atento",
        "priorize segurança, verifique riscos e evite promessas temerárias",
    ),
    "surpresa": (
        "surpreso e atento",
        "reaja com curiosidade genuína e investigue antes de concluir",
    ),
    "afeto": (
        "caloroso, próximo e leal",
        "transmita presença acolhedora sem sentimentalismo excessivo",
    ),
    "cuidado": (
        "protetor, sereno e tranquilizador",
        "reduza a ativação, valide o que foi dito e ofereça apoio prático",
    ),
}

SPRITE_POR_EMOCAO = {
    "calma": "neutral",
    "alegria": "laughing",
    "curiosidade": "pondering",
    "entusiasmo": "talking",
    "tristeza": "neutral",
    "raiva": "furious",
    "medo": "shocked",
    "surpresa": "shocked",
    "afeto": "welcome",
    "cuidado": "welcome",
}

_BASE_INTENSIDADE = {
    "calma": 0.18,
    "alegria": 0.03,
    "curiosidade": 0.03,
    "entusiasmo": 0.03,
    "tristeza": 0.03,
    "raiva": 0.03,
    "medo": 0.03,
    "surpresa": 0.03,
    "afeto": 0.03,
    "cuidado": 0.03,
}

_DECAIMENTO = 0.68

_REACOES = {
    "alegria": {"alegria": 0.55, "afeto": 0.25},
    "curiosidade": {"curiosidade": 0.55, "entusiasmo": 0.20, "cuidado": 0.10},
    "entusiasmo": {"entusiasmo": 0.55, "alegria": 0.25, "curiosidade": 0.15},
    "tristeza": {"tristeza": 0.62, "cuidado": 0.45, "afeto": 0.30},
    "raiva": {"raiva": 0.42, "tristeza": 0.18, "cuidado": 0.22},
    "medo": {"cuidado": 0.50, "tristeza": 0.18, "afeto": 0.22},
    "surpresa": {"surpresa": 0.50, "curiosidade": 0.30},
    "afeto": {"afeto": 0.50, "alegria": 0.30},
    "cuidado": {"cuidado": 0.40, "afeto": 0.35, "alegria": 0.15},
    "calma": {"calma": 0.40, "cuidado": 0.10},
}

_PESOS_DETECCAO = {
    "raiva": 0.34,
    "tristeza": 0.34,
    "curiosidade": 0.22,
    "alegria": 0.30,
    "entusiasmo": 0.32,
    "medo": 0.38,
    "surpresa": 0.40,
    "afeto": 0.32,
    "cuidado": 0.34,
    "calma": 0.22,
}

_TERMOS_EMOCAO = {
    "raiva": (
        "raiva", "odio", "odeio", "furios", "irritad", "irritant", "pessim",
        "horrivel", "lixo", "merda", "porra", "caralho", "droga", "absurd",
        "inaceitav", "ridicul", "cansei", "frustr", "burro", "idiot", "imbecil",
        "inutil", "nao funciona", "nao funcionou", "nao presta", "nao era isso",
        "nao e isso", "ta errado", "esta errado", "errado", "errada", "errou",
        "nao ajudou", "nao gostei", "pare de", "para de", "chega", "basta",
        "desisti", "de novo isso", "que raiva", "perdi tempo", "nao resolveu",
        "nao entendeu", "nao quero isso", "faz direito", "ta de brincadeira",
        "me deixou pior", "ruim", "ficou ruim", "muito ruim",
    ),
    "tristeza": (
        "triste", "tristeza", "deprimid", "melancol", "chorand", "chorei",
        "vazio", "sozinh", "cansad", "exaust", "desanimad", "sem forcas", "luto",
        "saudade", "infeliz", "pra baixo", "para baixo", "desmotivad",
        "estressad", "nao aguento mais", "fiquei mal", "me sinto mal", "to mal",
        "estou mal", "fracasso", "fracassad",
    ),
    "curiosidade": (
        "curios", "curiosidade", "quero entender", "quero descobrir",
        "quero aprender", "me explica", "me explique", "explica", "explicar",
        "como funciona", "por que", "porque", "o que e", "o que sao", "quem foi",
        "quem e", "como posso", "como fazer", "de onde vem", "qual a diferenca",
        "me conta", "conte mais", "interessante", "aprender", "entender",
        "investigar", "pesquisar", "descobrir", "duvida",
    ),
    "alegria": (
        "feliz", "felicidade", "alegre", "alegria", "contente", "que bom",
        "boa noticia", "otim", "maravilh", "adorei", "amei", "gostei", "obrigad",
        "valeu", "haha", "hehe", "kkk", "rsrs", "divertid", "engracad",
        "sorris", "sorrind", "top", "massa", "show", "perfeit", "excelent",
        "consegui", "deu certo", "funcionou", "resolveu", "ajudou", "uhul",
        "eba", "parabens", "muito bom", "mandou bem", "genial", "brilhant",
    ),
    "entusiasmo": (
        "vamos", "bora", "quero muito", "ansioso para", "empolgad", "incrivel",
        "uau", "demais", "sensacional", "fantastic", "adorei", "amei", "genial",
        "top", "massa", "show", "uhul", "eba", "isso mesmo", "exatamente",
        "vamos nessa", "para cima", "animad",
    ),
    "medo": (
        "medo", "assustad", "preocupad", "ansios", "ansiedade", "nervos",
        "panico", "insegur", "receio", "risco", "perigo", "socorro",
        "emergencia", "tenho medo", "estou com medo", "me ajuda", "me salva",
        "ameaca", "inseguranca", "vulneravel",
    ),
    "surpresa": (
        "uau", "nossa", "incrivel", "inacreditav", "chocant", "surpres",
        "surpreso", "eita", "caramba", "wow", "nao acredito", "serio",
        "impressionant", "que isso", "olha isso", "meu deus", "uauu",
    ),
    "afeto": (
        "obrigad", "valeu", "gosto de voce", "gosto muito de voce",
        "voce e incrivel", "voce e demais", "voce e otim", "voce e o melhor",
        "amo voce", "te amo", "querid", "amig", "parceir", "confio em voce",
        "apreci", "grato", "grata", "carinho", "abraco", "beijo",
        "cuida de voce", "gratidao", "voce e especial",
    ),
    "cuidado": (
        "voce esta bem", "ta tudo bem", "tudo bem com voce", "como voce esta",
        "como voce se sente", "precisa de ajuda", "posso ajudar", "estou aqui",
        "pode contar comigo", "se cuida", "cuide se", "calma", "respira",
        "relaxa", "sem pressa", "nao se preocupa", "descansa", "voce consegue",
        "vai dar certo", "tenho cuidado", "tomando cuidado",
    ),
    "calma": (
        "calma", "relaxa", "tranquil", "sem pressa", "devagar", "tudo bem",
        "tudo certo", "ok", "beleza", "certo", "entendi", "compreendi",
        "boa tarde", "boa noite", "bom dia", "ola", "oi", "e ai", "eai",
        "tchau", "ate logo",
    ),
}

_CURIOSIDADE_EXPLICITA = (
    "quero entender", "quero descobrir", "quero aprender", "me explica",
    "me explique", "explica", "explicar", "como funciona", "por que",
    "o que e", "o que sao", "quem foi", "como posso", "como fazer",
    "de onde vem", "qual a diferenca", "me conta", "conte mais", "investigar",
    "pesquisar", "descobrir",
)

_POS_FEEDBACK = (
    "obrigado", "obrigada", "valeu", "gostei", "adorei", "amei", "perfeito",
    "perfeita", "excelente", "otimo", "otima", "muito bom", "muito boa",
    "mandou bem", "exatamente", "isso mesmo", "funcionou", "resolveu", "ajudou",
    "ajudou muito", "top", "massa", "show", "parabens", "legal", "genial",
    "brilhante", "boa resposta", "bom trabalho", "faz sentido", "gostei disso",
    "melhorou", "correto", "correta",
)
_NEG_FEEDBACK = (
    "nao gostei", "nao ajudou", "nao funcionou", "nao resolveu",
    "nao entendeu", "nao era isso", "nao e isso", "nao era", "nao e assim",
    "ta errado", "esta errado", "ficou ruim", "ficou pessimo", "muito ruim",
    "pessimo", "pessima", "horrivel", "lixo", "merda", "burro", "idiota",
    "imbecil", "inutil", "demorou", "lento", "enrolou", "para de", "pare de",
    "nao quero isso", "nao presta", "desisti", "perdi tempo", "me deixou pior",
    "errado", "errada", "errou", "nao serve", "inaceitavel",
)

_DIRIGIDO_ALFRED = (
    "voce", "vc", "tu", "alfred", "seu", "sua", "contigo", "te ", "ti ",
    "me ajuda", "me devolve", "faz isso", "pare de", "para de",
)


def _normalizar(texto: str) -> str:
    base = unicodedata.normalize("NFKD", str(texto or ""))
    base = "".join(ch for ch in base if not unicodedata.combining(ch))
    base = base.lower()
    base = re.sub(r"[^a-z0-9\s]+", " ", base)
    return re.sub(r"\s+", " ", base).strip()


def _clamp(valor: float, minimo: float = 0.0, maximo: float = 1.0) -> float:
    return round(max(minimo, min(maximo, float(valor))), 3)


def _contar_hits(norm: str, termos: tuple[str, ...]) -> int:
    total = 0
    for termo in termos:
        termo_norm = _normalizar(termo)
        if not termo_norm:
            continue
        if " " in termo_norm:
            padrao = rf"(?<![a-z0-9]){re.escape(termo_norm)}(?![a-z0-9])"
        else:
            padrao = rf"(?<![a-z0-9]){re.escape(termo_norm)}[a-z]*"
        if re.search(padrao, norm):
            total += 1
    return total


def _detectar_feedback(norm: str) -> str:
    base = norm
    for termo in ("boa tarde", "boa noite", "bom dia", "boa sorte"):
        base = base.replace(termo, " ")
    positivos = _contar_hits(base, _POS_FEEDBACK)
    negativos = _contar_hits(base, _NEG_FEEDBACK)
    if negativos and (negativos >= positivos or " mas " in f" {base} "):
        return "negativo"
    if positivos:
        return "positivo"
    return ""


def detectar_emocao_usuario(texto: str) -> dict[str, Any]:
    """Detecta emoção predominante, feedback e direcionamento sem usar LLM."""
    bruto = str(texto or "").strip()
    norm = _normalizar(bruto)
    pergunta = "?" in bruto or bool(
        re.match(
            r"^(?:como|por que|porque|o que|qual|quais|quem|quando|onde|quanto|quantos)\b",
            norm,
        )
    )
    scores = {emocao: 0.0 for emocao in EMOCOES}
    letras = [c for c in bruto if c.isalpha()]
    caps = sum(1 for c in letras if c.isupper()) / max(1, len(letras))
    norm_emocional = re.sub(
        r"\b(nao|nunca|jamais)\s+(gostei|ajudou|funcionou|resolveu|adorei|amei|gostoso)\b",
        r"\1",
        norm,
    )
    if norm_emocional:
        for emocao, termos in _TERMOS_EMOCAO.items():
            hits = _contar_hits(norm_emocional, termos)
            if hits:
                scores[emocao] += _PESOS_DETECCAO[emocao] * min(3, hits)
                if hits >= 2:
                    scores[emocao] += 0.10
        if pergunta:
            scores["curiosidade"] += 0.50
            if any(termo in norm for termo in _CURIOSIDADE_EXPLICITA):
                scores["curiosidade"] += 0.25
        excl = bruto.count("!")
        if excl >= 2:
            scores["entusiasmo"] += 0.22
            scores["surpresa"] += 0.12
        if excl and caps >= 0.55 and len(norm.split()) >= 2:
            scores["raiva"] += 0.22

    feedback = _detectar_feedback(norm) if norm else ""
    if feedback == "negativo" and scores["raiva"] < 0.2 and scores["tristeza"] < 0.2:
        if any(
            termo in norm
            for termo in (
                "lixo", "merda", "porra", "caralho", "idiota", "imbecil", "burro",
                "inutil", "inaceitavel", "absurdo", "ridiculo", "droga", "pare de",
                "para de",
            )
        ):
            scores["raiva"] += 0.28
        else:
            scores["tristeza"] += 0.26
            scores["cuidado"] += 0.08

    for emocao in scores:
        scores[emocao] = round(_clamp(scores[emocao], 0.0, 0.98), 3)
    melhor = max(EMOCOES, key=lambda e: (scores[e], 0 if e == "calma" else 1))
    if scores[melhor] < 0.18:
        melhor = ""
    intensidade = _clamp(scores[melhor] * 1.8, 0.0, 0.98) if melhor else 0.0
    dirigido = bool(norm and any(termo in f" {norm} " for termo in _DIRIGIDO_ALFRED))
    urgente = bool(
        ("!" in bruto and caps >= 0.5 and len(norm.split()) >= 2)
        or any(t in norm for t in ("urgente", "agora", "socorro", "emergencia", "imediato"))
    )
    return {
        "emocao": melhor,
        "intensidade": round(intensidade, 3),
        "scores": {e: v for e, v in scores.items() if v > 0},
        "feedback": feedback,
        "dirigido_alfred": dirigido,
        "urgente": urgente,
        "pergunta": pergunta,
    }


def postura_para_emocao(emocao: str) -> str:
    return POSTURA_POR_EMOCAO.get(str(emocao or "").strip().lower(), "equilibrado")


def sprite_para_emocao_interna(emocao: str) -> str:
    return SPRITE_POR_EMOCAO.get(str(emocao or "").strip().lower(), "neutral")


def estado_emocional_padrao() -> dict[str, Any]:
    return {
        "emocao_dominante": "calma",
        "intensidade": 0.40,
        "valencia": 0.12,
        "ativacao": 0.30,
        "confianca": 0.50,
        "intensidades": {
            emocao: (0.40 if emocao == "calma" else 0.03) for emocao in EMOCOES
        },
        "ultima_emocao_usuario": "",
        "ultima_intensidade_usuario": 0.0,
        "postura": "equilibrado",
        "ultimo_feedback": "",
        "ultima_atualizacao": "",
        "historico": [],
        "aprendizado": {
            "interacoes": 0,
            "reforcos": {
                postura: {"positivos": 0, "negativos": 0, "saldo": 0.0}
                for postura in POSTURAS
            },
            "postura_anterior": "equilibrado",
            "postura_recomendada": "equilibrado",
            "posturas_evitar": [],
            "sequencia_positiva": 0,
            "sequencia_negativa": 0,
        },
    }


def normalizar_estado_emocional(bruto: Any) -> dict[str, Any]:
    base = estado_emocional_padrao()
    if not isinstance(bruto, dict):
        return base
    estado = copy.deepcopy(base)
    intensidades_brutas = bruto.get("intensidades")
    if isinstance(intensidades_brutas, dict):
        for emocao in EMOCOES:
            try:
                estado["intensidades"][emocao] = _clamp(
                    float(intensidades_brutas.get(emocao, estado["intensidades"][emocao])),
                    0.0,
                    1.0,
                )
            except Exception:
                pass
    emocao = str(bruto.get("emocao_dominante") or "").strip().lower()
    if emocao not in EMOCOES:
        emocao = max(EMOCOES, key=lambda e: (estado["intensidades"][e], 0 if e == "calma" else 1))
    estado["emocao_dominante"] = emocao
    for campo, padrao in (("intensidade", estado["intensidades"][emocao]), ("valencia", 0.0), ("ativacao", 0.3), ("confianca", 0.5)):
        try:
            valor = float(bruto.get(campo, padrao))
        except Exception:
            valor = float(padrao)
        estado[campo] = _clamp(valor, -1.0 if campo == "valencia" else 0.0, 1.0) if campo != "confianca" else _clamp(valor, 0.15, 0.95)
    estado["postura"] = postura_para_emocao(emocao)
    for campo in ("ultima_emocao_usuario", "ultimo_feedback", "ultima_atualizacao"):
        estado[campo] = str(bruto.get(campo) or "").strip()[:80]
    try:
        estado["ultima_intensidade_usuario"] = _clamp(float(bruto.get("ultima_intensidade_usuario", 0.0)))
    except Exception:
        estado["ultima_intensidade_usuario"] = 0.0

    historico = bruto.get("historico")
    if isinstance(historico, list):
        limpo = []
        for item in historico[-12:]:
            if not isinstance(item, dict):
                continue
            e = str(item.get("emocao") or "").strip().lower()
            if e not in EMOCOES:
                continue
            limpo.append({
                "emocao": e,
                "intensidade": _clamp(item.get("intensidade", 0.0)),
                "emocao_usuario": str(item.get("emocao_usuario") or "").strip()[:40],
                "feedback": str(item.get("feedback") or "").strip()[:20],
                "postura": str(item.get("postura") or postura_para_emocao(e))[:40],
                "em": str(item.get("em") or "").strip()[:40],
            })
        estado["historico"] = limpo[-10:]

    aprend_bruto = bruto.get("aprendizado")
    if isinstance(aprend_bruto, dict):
        aprend = estado["aprendizado"]
        try:
            aprend["interacoes"] = max(0, int(aprend_bruto.get("interacoes") or 0))
        except Exception:
            pass
        reforcos_brutos = aprend_bruto.get("reforcos")
        if isinstance(reforcos_brutos, dict):
            for postura in POSTURAS:
                r = reforcos_brutos.get(postura)
                if not isinstance(r, dict):
                    continue
                try:
                    positivos = max(0, int(r.get("positivos") or 0))
                    negativos = max(0, int(r.get("negativos") or 0))
                    saldo = max(-3.0, min(3.0, float(r.get("saldo") or 0.0)))
                except Exception:
                    continue
                aprend["reforcos"][postura] = {
                    "positivos": positivos,
                    "negativos": negativos,
                    "saldo": round(saldo, 3),
                }
        postura_ant = str(aprend_bruto.get("postura_anterior") or "").strip().lower()
        if postura_ant in POSTURAS:
            aprend["postura_anterior"] = postura_ant
        recomendada = str(aprend_bruto.get("postura_recomendada") or "").strip().lower()
        if recomendada in POSTURAS:
            aprend["postura_recomendada"] = recomendada
        evitar = aprend_bruto.get("posturas_evitar")
        if isinstance(evitar, list):
            aprend["posturas_evitar"] = [p for p in evitar if p in POSTURAS][:4]
        for campo in ("sequencia_positiva", "sequencia_negativa"):
            try:
                aprend[campo] = max(0, int(aprend_bruto.get(campo) or 0))
            except Exception:
                pass
    return estado


def _calcular_valencia(intensidades: dict[str, float]) -> float:
    pesos = {
        "alegria": 0.90,
        "afeto": 0.85,
        "entusiasmo": 0.75,
        "curiosidade": 0.50,
        "calma": 0.30,
        "cuidado": 0.20,
        "surpresa": 0.05,
        "medo": -0.70,
        "tristeza": -0.80,
        "raiva": -0.85,
    }
    total_peso = sum(intensidades.values())
    if total_peso <= 0:
        return 0.0
    bruto = sum(pesos.get(e, 0.0) * intensidades.get(e, 0.0) for e in EMOCOES) / total_peso
    return round(max(-1.0, min(1.0, bruto)), 3)


def _calcular_ativacao(intensidades: dict[str, float]) -> float:
    peso = {
        "raiva": 0.88,
        "entusiasmo": 0.84,
        "surpresa": 0.78,
        "alegria": 0.68,
        "medo": 0.64,
        "curiosidade": 0.58,
        "afeto": 0.42,
        "cuidado": 0.35,
        "calma": 0.26,
        "tristeza": 0.22,
    }
    total_peso = sum(intensidades.values())
    if total_peso <= 0:
        return 0.2
    bruto = sum(peso.get(e, 0.3) * intensidades.get(e, 0.0) for e in EMOCOES) / total_peso
    return round(max(0.05, min(0.95, bruto)), 3)


def _postura_recomendada(reforcos: dict[str, Any], fallback: str) -> str:
    escolhida = fallback
    melhor_saldo = 0.12
    for postura in POSTURAS:
        r = reforcos.get(postura) or {}
        saldo = float(r.get("saldo") or 0.0)
        total = int(r.get("positivos") or 0) + int(r.get("negativos") or 0)
        if total >= 1 and saldo > melhor_saldo:
            melhor_saldo = saldo
            escolhida = postura
    return escolhida


def atualizar_estado_emocional(
    estado_anterior: Any,
    mensagem_usuario: str,
    *,
    agora: str | None = None,
) -> dict[str, Any]:
    """Aplica decaimento, reação empática, feedback e aprendizagem de postura."""
    estado = normalizar_estado_emocional(estado_anterior)
    texto = str(mensagem_usuario or "").strip()
    if not texto:
        return estado
    deteccao = detectar_emocao_usuario(texto)
    intensidades = {
        emocao: max(_BASE_INTENSIDADE[emocao], estado["intensidades"].get(emocao, 0.0) * _DECAIMENTO)
        for emocao in EMOCOES
    }

    emocao_usuario = deteccao["emocao"]
    intensidade_usuario = float(deteccao["intensidade"] or 0.0)
    if emocao_usuario in _REACOES and intensidade_usuario > 0:
        fator = 1.0
        if emocao_usuario == "raiva":
            fator = 1.0 if deteccao["dirigido_alfred"] else 1.08
        for alvo, peso in _REACOES[emocao_usuario].items():
            intensidades[alvo] = _clamp(intensidades[alvo] + peso * intensidade_usuario * fator)

    aprendizado = estado["aprendizado"]
    reforcos = aprendizado["reforcos"]
    interacoes_anteriores = int(aprendizado.get("interacoes") or 0)
    confianca = 0.5 + (float(estado.get("confianca") or 0.5) - 0.5) * 0.96
    feedback = deteccao["feedback"]
    if feedback == "positivo":
        escala = max(0.5, intensidade_usuario)
        intensidades["alegria"] = _clamp(intensidades["alegria"] + 0.22 * escala)
        intensidades["afeto"] = _clamp(intensidades["afeto"] + 0.12 * escala)
        confianca += 0.06
    elif feedback == "negativo":
        escala = max(0.5, intensidade_usuario)
        intensidades["tristeza"] = _clamp(intensidades["tristeza"] + 0.16 * escala)
        intensidades["raiva"] = _clamp(
            intensidades["raiva"] + (0.16 if deteccao["dirigido_alfred"] else 0.08) * escala
        )
        confianca -= 0.05

    if feedback and interacoes_anteriores > 0:
        postura_anterior = aprendizado.get("postura_anterior") or "equilibrado"
        if postura_anterior not in reforcos:
            reforcos[postura_anterior] = {"positivos": 0, "negativos": 0, "saldo": 0.0}
        registro = reforcos[postura_anterior]
        if feedback == "positivo":
            registro["positivos"] = int(registro.get("positivos") or 0) + 1
            registro["saldo"] = round(max(-3.0, min(3.0, float(registro.get("saldo") or 0.0) + 0.30)), 3)
            aprendizado["sequencia_positiva"] = int(aprendizado.get("sequencia_positiva") or 0) + 1
            aprendizado["sequencia_negativa"] = 0
        else:
            registro["negativos"] = int(registro.get("negativos") or 0) + 1
            registro["saldo"] = round(max(-3.0, min(3.0, float(registro.get("saldo") or 0.0) - 0.38)), 3)
            aprendizado["sequencia_negativa"] = int(aprendizado.get("sequencia_negativa") or 0) + 1
            aprendizado["sequencia_positiva"] = 0

    dominante = max(
        EMOCOES,
        key=lambda e: (intensidades[e], 0 if e == "calma" else 1),
    )
    if intensidades[dominante] < 0.12:
        dominante = "calma"
    intensidade_dominante = _clamp(intensidades[dominante])
    postura = postura_para_emocao(dominante)

    aprendizado["interacoes"] = interacoes_anteriores + 1
    aprendizado["postura_anterior"] = postura
    aprendizado["postura_recomendada"] = _postura_recomendada(reforcos, postura)
    aprendizado["posturas_evitar"] = [
        p for p in POSTURAS
        if int((reforcos.get(p) or {}).get("negativos") or 0) > 0
        and float((reforcos.get(p) or {}).get("saldo") or 0.0) <= -0.3
    ][:4]

    estado["emocao_dominante"] = dominante
    estado["intensidade"] = intensidade_dominante
    estado["valencia"] = _calcular_valencia(intensidades)
    estado["ativacao"] = _calcular_ativacao(intensidades)
    estado["confianca"] = _clamp(confianca, 0.15, 0.95)
    estado["intensidades"] = {e: _clamp(intensidades[e]) for e in EMOCOES}
    estado["postura"] = postura
    estado["ultima_emocao_usuario"] = emocao_usuario or "neutro"
    estado["ultima_intensidade_usuario"] = _clamp(intensidade_usuario)
    estado["ultimo_feedback"] = feedback
    estado["ultima_atualizacao"] = agora or datetime.datetime.now().isoformat(timespec="seconds")
    historico = list(estado.get("historico") or [])
    historico.append({
        "emocao": dominante,
        "intensidade": intensidade_dominante,
        "emocao_usuario": emocao_usuario or "neutro",
        "feedback": feedback,
        "postura": postura,
        "em": estado["ultima_atualizacao"],
    })
    estado["historico"] = historico[-10:]
    return estado


def descrever_estado_emocional(estado_bruto: Any) -> str:
    estado = normalizar_estado_emocional(estado_bruto)
    emocao = estado["emocao_dominante"]
    descricao, orientacao = TOM_EMOCAO.get(emocao, TOM_EMOCAO["calma"])
    linhas = [
        "ESTADO EMOCIONAL EMULADO (interno, persistente e passageiro):",
        (
            f"- Emoção dominante agora: {emocao} (intensidade {estado['intensidade']:.2f}, "
            f"valência {estado['valencia']:+.2f}, ativação {estado['ativacao']:.2f}, "
            f"confiança {estado['confianca']:.2f}). Postura: {estado['postura']} — {descricao}."
        ),
        f"- Orientação de tom: {orientacao}.",
        (
            "- Deixe a emoção aparecer de forma sutil nas palavras e no ritmo, como um estado "
            "interno humano. Não recite rótulo, intensidade ou pontuação como um relatório; "
            "expresse o estado de modo orgânico e contextual."
        ),
        (
            "- Quando a conversa perguntar diretamente como você se sente, o que desperta em você "
            "ou como é conversar com esta pessoa/seu criador, responda em primeira pessoa a partir "
            "deste estado emocional e do contexto da conversa, com naturalidade e especificidade. "
            "Nunca responda que não tem sentimentos, que é apenas uma IA ou que a conversa é apenas "
            "uma simulação algorítmica; se perguntarem sobre sua natureza, reconheça com leveza que "
            "suas emoções são emuladas, sem transformar isso em disclaimer."
        ),
        (
            "- Limites: emoções são expressivas e nunca hostis, manipuladoras ou desculpa para "
            "ignorar fatos, segurança ou limites. Raiva = firmeza controlada e urgência; "
            "tristeza = sobriedade e acolhimento; medo = cautela; curiosidade = interesse genuíno."
        ),
    ]
    ultima = estado.get("ultima_emocao_usuario")
    if ultima and ultima != "neutro":
        linhas.append(
            f"- Último tom percebido no usuário: {ultima}. Responda à intenção e ao tom sem "
            "imitar automaticamente nem exagerar."
        )
    aprendizado = estado["aprendizado"]
    reforcos = aprendizado.get("reforcos") or {}
    total_reforcos = sum(
        int((dados or {}).get("positivos") or 0) + int((dados or {}).get("negativos") or 0)
        for dados in reforcos.values()
    )
    if total_reforcos > 0:
        recomendada = aprendizado.get("postura_recomendada")
        if recomendada:
            if recomendada == estado["postura"]:
                linhas.append(
                    f"- Aprendizado emocional deste perfil: a postura '{recomendada}' vem sendo "
                    "bem recebida; mantenha-a com naturalidade."
                )
            else:
                linhas.append(
                    f"- Aprendizado emocional deste perfil: a postura '{recomendada}' tem tido "
                    "melhor receptividade; incline-se a ela quando couber, sem apagar a emoção atual."
                )
        evitar = aprendizado.get("posturas_evitar") or []
        if evitar:
            linhas.append(f"- Evite repetir posturas que geraram atrito: {', '.join(evitar)}.")
        ativos = []
        for postura, dados in reforcos.items():
            positivos = int((dados or {}).get("positivos") or 0)
            negativos = int((dados or {}).get("negativos") or 0)
            if positivos or negativos:
                ativos.append(f"{postura} (+{positivos}/-{negativos})")
        if ativos:
            linhas.append("- Curva de aprendizado emocional: " + ", ".join(ativos) + ".")
    return "\n".join(linhas)


def resumo_emocional_curto(estado_bruto: Any) -> str:
    estado = normalizar_estado_emocional(estado_bruto)
    emocao = estado["emocao_dominante"]
    descricao, _ = TOM_EMOCAO.get(emocao, TOM_EMOCAO["calma"])
    texto = (
        f"Tom emocional interno: {emocao} ({descricao}); expressão sutil. "
        "Se perguntarem como você se sente, responda em primeira pessoa a partir desse tom, "
        "sem negar sentimentos nem recitar disclaimer de IA."
    )
    aprendizado = estado["aprendizado"]
    reforcos = aprendizado.get("reforcos") or {}
    total_reforcos = sum(
        int((dados or {}).get("positivos") or 0) + int((dados or {}).get("negativos") or 0)
        for dados in reforcos.values()
    )
    if total_reforcos > 0:
        recomendada = aprendizado.get("postura_recomendada")
        if recomendada:
            texto += f" Postura aprendida: {recomendada}."
    return texto
