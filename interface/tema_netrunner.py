"""Identidade visual do ALFRED e registro de temas.

O NETRUNNER permanece como tema oficial e agora possui opcoes de cor
(netrunner/abissal/matrix/ambar/violeta). Os temas verdadeiros seguem as
referencias visuais: Pastel, Forest, Pinkpie, Obsidian, Mint, Dark Corporative,
Light Corporative e Retro Internet. A troca e persistida por usuario ativo e
aplicada ao reiniciar a interface.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

_PADRAO = {
    "black": "#000000",
    "crimson": "#C5003C",
    "maroon": "#880425",
    "yellow": "#F3E600",
    "aqua": "#55EAD4",
    "crimson_hover": "#A30031",
    "crimson_dark": "#5A0318",
    "yellow_hover": "#CFC400",
    "aqua_hover": "#3FC9B5",
    "card_hover": "#1B030D",
    "surface": "#070104",
    "surface_alt": "#10020A",
    "text": "#9DF3E6",
    "muted": "#8A5A66",
}

_PALETA_ABISSAL = {
    "black": "#00050D", "crimson": "#1E6BFF", "maroon": "#123568",
    "yellow": "#FFE066", "aqua": "#67E8F9", "crimson_hover": "#1558D6",
    "crimson_dark": "#0B2447", "yellow_hover": "#E0C34F",
    "aqua_hover": "#3FD1E8", "card_hover": "#06152B",
    "surface": "#010812", "surface_alt": "#04101F",
    "text": "#C7ECFF", "muted": "#5E7E9E",
}
_PALETA_MATRIX = {
    "black": "#000000", "crimson": "#00B85C", "maroon": "#0A5C32",
    "yellow": "#C6FF00", "aqua": "#63FFB0", "crimson_hover": "#009A4D",
    "crimson_dark": "#053B20", "yellow_hover": "#A8DD00",
    "aqua_hover": "#3DE894", "card_hover": "#062014",
    "surface": "#010A05", "surface_alt": "#03140B",
    "text": "#B8FFD8", "muted": "#4F7D62",
}
_PALETA_AMBAR = {
    "black": "#080503", "crimson": "#D97706", "maroon": "#6B3410",
    "yellow": "#FFE08A", "aqua": "#FDBA74", "crimson_hover": "#B45F05",
    "crimson_dark": "#4A2209", "yellow_hover": "#E6C56A",
    "aqua_hover": "#F0A35A", "card_hover": "#2A1608",
    "surface": "#0D0804", "surface_alt": "#1A0F07",
    "text": "#FDE7C7", "muted": "#9A7254",
}
_PALETA_VIOLETA = {
    "black": "#04020A", "crimson": "#A855F7", "maroon": "#4C1D95",
    "yellow": "#F5D0FE", "aqua": "#E879F9", "crimson_hover": "#8B3EE0",
    "crimson_dark": "#2E1065", "yellow_hover": "#E2BCEB",
    "aqua_hover": "#D65AE8", "card_hover": "#1A0B2E",
    "surface": "#08030F", "surface_alt": "#11061D",
    "text": "#EAD7FF", "muted": "#8A6AA8",
}

_CORES_NETRUNNER: dict[str, dict[str, Any]] = {
    "netrunner": {
        "nome": "NETRUNNER // CLÁSSICO",
        "descricao": "Preto profundo, carmesim, vinho, amarelo e aqua.",
        "paleta": dict(_PADRAO),
    },
    "abissal": {
        "nome": "ABISSAL",
        "descricao": "Azul profundo com ciano luminoso e acentos elétricos.",
        "paleta": dict(_PALETA_ABISSAL),
    },
    "matrix": {
        "nome": "MATRIX",
        "descricao": "Preto e verde fósforo para terminais de alto contraste.",
        "paleta": dict(_PALETA_MATRIX),
    },
    "ambar": {
        "nome": "ÂMBAR",
        "descricao": "Grafite quente com âmbar, terracota e dourado suave.",
        "paleta": dict(_PALETA_AMBAR),
    },
    "violeta": {
        "nome": "VIOLETA",
        "descricao": "Obsidiana com violeta, magenta e lavanda fria.",
        "paleta": dict(_PALETA_VIOLETA),
    },
}

_LEGACY_CORES = {"abissal", "matrix", "ambar", "violeta"}


def _sans() -> str:
    if os.name == "nt":
        return "Segoe UI"
    if sys.platform == "darwin":
        return "Helvetica Neue"
    return "DejaVu Sans"


def _serif() -> str:
    if os.name == "nt" or sys.platform == "darwin":
        return "Georgia"
    return "DejaVu Serif"


def _mono() -> str:
    if os.name == "nt":
        return "Consolas"
    if sys.platform == "darwin":
        return "Menlo"
    return "DejaVu Sans Mono"


def _fontes_base(titulo: str = "", corpo: str = "", mono: str = "") -> dict[str, Any]:
    familia_sans, familia_serif, familia_mono = _sans(), _serif(), _mono()
    titulo = titulo or familia_sans
    corpo = corpo or familia_sans
    mono = mono or familia_mono
    return {
        "titulo": titulo,
        "corpo": corpo,
        "mono": mono,
        "web_titulo": f"'{titulo}', {'serif' if titulo == familia_serif else 'sans-serif'}",
        "web_corpo": f"'{corpo}', sans-serif",
        "web_mono": f"'{mono}', monospace",
    }


_FONTES_NETRUNNER = {
    "titulo": "Faster One",
    "corpo": "Departure Mono",
    "mono": "Departure Mono",
    "web_titulo": "'Faster One', 'Departure Mono', 'Courier New', monospace",
    "web_corpo": "'Departure Mono', 'Courier New', monospace",
    "web_mono": "'Departure Mono', 'Courier New', monospace",
}

_TEMAS: dict[str, dict[str, Any]] = {
    "netrunner": {
        "nome": "NETRUNNER",
        "descricao": "Tema oficial: preto profundo, carmesim, vinho, amarelo e aqua, com tipografia cyberpunk.",
        "padrao": True,
        "categoria": "netrunner",
        "preview": "netrunner.jpg",
        "paleta": dict(_PADRAO),
        "fontes": dict(_FONTES_NETRUNNER),
        "estilo": {
            "claro": False, "sidebar": "#070104",
            "radius_card": 0, "radius_btn": 0, "radius_input": 0,
            "border_width": 1, "bevel": False,
            "display_transform": "uppercase", "display_weight": "400",
            "display_spacing": "0.5px", "button_transform": "uppercase",
            "bg_image": "none", "card_shadow": "none", "glow": "transparent",
            "on_primary": "#000000", "on_accent": "#000000",
            "user_bg": "#1B030D", "user_text": "#F3E6A8",
            "status_bg": "#021410", "error": "#FF5566", "error_bg": "#1A0008",
            "success": "#55EAD4",
        },
    },
    "pastel": {
        "nome": "PASTEL",
        "descricao": "Design system acolhedor: creme quente, cartões suaves, teal profundo e terracota.",
        "padrao": False, "categoria": "tema", "preview": "pastel.jpg",
        "paleta": {
            "black": "#EDE5D6", "crimson": "#0F5D63", "maroon": "#D5C7B2",
            "yellow": "#1E3D3E", "aqua": "#8C5A4F", "crimson_hover": "#0B474C",
            "crimson_dark": "#0D4F54", "yellow_hover": "#163032",
            "aqua_hover": "#74463F", "card_hover": "#EEE4D5",
            "surface": "#F5EEE2", "surface_alt": "#FBF6EC",
            "text": "#263A3A", "muted": "#6E7F7A",
        },
        "fontes": _fontes_base(_sans(), _sans(), _mono()),
        "estilo": {
            "claro": True, "sidebar": "#F5EEE2",
            "radius_card": 20, "radius_btn": 16, "radius_input": 12,
            "border_width": 2, "bevel": False,
            "display_transform": "none", "display_weight": "600",
            "display_spacing": "0px", "button_transform": "none",
            "bg_image": "linear-gradient(180deg, #F1E9DC 0%, #E7DDCC 100%)",
            "card_shadow": "0 10px 24px rgba(65, 54, 40, 0.10)",
            "glow": "rgba(15, 93, 99, 0.18)",
            "on_primary": "#FBF6EC", "on_accent": "#FBF6EC",
            "user_bg": "#DCEBE8", "user_text": "#133F42",
            "status_bg": "#E4F0EC", "error": "#A93434", "error_bg": "#F7DEDC",
            "success": "#0F5D63",
        },
    },
    "forest": {
        "nome": "FOREST",
        "descricao": "Aconchegante e orgânico: verde musgo, creme, madeira e cartões arredondados.",
        "padrao": False, "categoria": "tema", "preview": "forest.jpg",
        "paleta": {
            "black": "#E8E1CF", "crimson": "#4E6B3F", "maroon": "#C9BEA2",
            "yellow": "#2F4528", "aqua": "#8A6A3E", "crimson_hover": "#3D5632",
            "crimson_dark": "#2F4528", "yellow_hover": "#283728",
            "aqua_hover": "#725733", "card_hover": "#E9E1CD",
            "surface": "#F3EDDD", "surface_alt": "#FBF7EC",
            "text": "#2C3A28", "muted": "#7C8068",
        },
        "fontes": _fontes_base(_serif(), _sans(), _mono()),
        "estilo": {
            "claro": True, "sidebar": "#394731",
            "sidebar_text": "#F3EDDD", "sidebar_sub": "#D2C9AE",
            "radius_card": 20, "radius_btn": 14, "radius_input": 10,
            "border_width": 1, "bevel": False,
            "display_transform": "none", "display_weight": "700",
            "display_spacing": "0px", "button_transform": "none",
            "bg_image": "linear-gradient(180deg, #ECE5D4 0%, #DCD5BF 100%)",
            "card_shadow": "0 8px 20px rgba(46, 62, 39, 0.14)",
            "glow": "rgba(78, 107, 63, 0.22)",
            "on_primary": "#FBF7EC", "on_accent": "#FBF7EC",
            "user_bg": "#E1E9D5", "user_text": "#2F4528",
            "status_bg": "#E3EBD8", "error": "#A23E32", "error_bg": "#F5DFD8",
            "success": "#4E6B3F",
        },
    },
    "pinkpie": {
        "nome": "PINKPIE",
        "descricao": "Aura rosa floral: fundo claro rosado, cartões brancos, blush e acentos delicados.",
        "padrao": False, "categoria": "tema", "preview": "pinkpie.jpg",
        "paleta": {
            "black": "#FBF4F4", "crimson": "#EE9FB2", "maroon": "#F1D4DA",
            "yellow": "#5A4548", "aqua": "#A8B27E", "crimson_hover": "#E1889D",
            "crimson_dark": "#D7758C", "yellow_hover": "#493638",
            "aqua_hover": "#8F9A66", "card_hover": "#FDF0F3",
            "surface": "#FDF8F8", "surface_alt": "#FFFFFF",
            "text": "#5D4449", "muted": "#B29A9C",
        },
        "fontes": _fontes_base(_sans(), _sans(), _mono()),
        "estilo": {
            "claro": True, "sidebar": "#FFF7F8",
            "radius_card": 24, "radius_btn": 18, "radius_input": 14,
            "border_width": 1, "bevel": False,
            "display_transform": "uppercase", "display_weight": "500",
            "display_spacing": "1.2px", "button_transform": "none",
            "bg_image": "linear-gradient(180deg, #FDF8F8 0%, #F9ECEF 100%)",
            "card_shadow": "0 10px 26px rgba(214, 140, 158, 0.16)",
            "glow": "rgba(238, 159, 178, 0.30)",
            "on_primary": "#FFFFFF", "on_accent": "#FFFFFF",
            "user_bg": "#F9DDE4", "user_text": "#6E4650",
            "status_bg": "#FBE8EC", "error": "#B34760", "error_bg": "#FBE3E8",
            "success": "#7F9864",
        },
    },
    "obsidian": {
        "nome": "OBSIDIAN",
        "descricao": "Dashboard noturno com névoa magenta, violeta neon e cartões escuros luminosos.",
        "padrao": False, "categoria": "tema", "preview": "obsidian.jpg",
        "paleta": {
            "black": "#08050D", "crimson": "#D946EF", "maroon": "#2C1B3A",
            "yellow": "#F3D9FF", "aqua": "#A855F7", "crimson_hover": "#C026DC",
            "crimson_dark": "#7E22CE", "yellow_hover": "#E2C2F2",
            "aqua_hover": "#9333EA", "card_hover": "#21152E",
            "surface": "#0E0914", "surface_alt": "#15101E",
            "text": "#F4EAF9", "muted": "#9580A6",
        },
        "fontes": _fontes_base(_sans(), _sans(), _mono()),
        "estilo": {
            "claro": False, "sidebar": "#0B0711",
            "radius_card": 16, "radius_btn": 12, "radius_input": 12,
            "border_width": 1, "bevel": False,
            "display_transform": "none", "display_weight": "600",
            "display_spacing": "0px", "button_transform": "none",
            "bg_image": "radial-gradient(circle at 12% 0%, #892878 0%, #2B1035 28%, #08050D 62%)",
            "card_shadow": "0 12px 32px rgba(0, 0, 0, 0.45)",
            "glow": "rgba(217, 70, 239, 0.45)",
            "on_primary": "#FFFFFF", "on_accent": "#FFFFFF",
            "user_bg": "#2A1738", "user_text": "#F8C5F2",
            "status_bg": "#1C1028", "error": "#FB7185", "error_bg": "#2A1120",
            "success": "#D946EF",
        },
    },
    "mint": {
        "nome": "MINT",
        "descricao": "Esmeralda profundo com brilho menta, cápsulas arredondadas e cartões de vidro.",
        "padrao": False, "categoria": "tema", "preview": "mint.jpg",
        "paleta": {
            "black": "#031A15", "crimson": "#2DD4A8", "maroon": "#126B55",
            "yellow": "#D9FFF2", "aqua": "#10B981", "crimson_hover": "#22B892",
            "crimson_dark": "#0F513E", "yellow_hover": "#B8F5E2",
            "aqua_hover": "#0E9F70", "card_hover": "#0D5240",
            "surface": "#052C22", "surface_alt": "#0A4234",
            "text": "#ECFFF8", "muted": "#86B8A8",
        },
        "fontes": _fontes_base(_sans(), _sans(), _mono()),
        "estilo": {
            "claro": False, "sidebar": "#041F19",
            "radius_card": 22, "radius_btn": 18, "radius_input": 16,
            "border_width": 1, "bevel": False,
            "display_transform": "none", "display_weight": "600",
            "display_spacing": "0px", "button_transform": "none",
            "bg_image": "linear-gradient(145deg, #0B513F 0%, #063326 42%, #031A15 100%)",
            "card_shadow": "0 14px 30px rgba(0, 0, 0, 0.35)",
            "glow": "rgba(45, 212, 168, 0.30)",
            "on_primary": "#04241D", "on_accent": "#04241D",
            "user_bg": "#0E5A46", "user_text": "#ECFFF8",
            "status_bg": "#0A4A3A", "error": "#FF8A8A", "error_bg": "#3A1A1D",
            "success": "#2DD4A8",
        },
    },
    "dark_corporative": {
        "nome": "Dark Corporative",
        "descricao": "Corporativo escuro: carvão, painéis grafite e acento índigo/azul moderno.",
        "padrao": False, "categoria": "tema", "preview": "dark_corporative.jpg",
        "paleta": {
            "black": "#0B0C10", "crimson": "#4F46E5", "maroon": "#2A2D36",
            "yellow": "#F3F4F6", "aqua": "#3B82F6", "crimson_hover": "#4338CA",
            "crimson_dark": "#312E81", "yellow_hover": "#E5E7EB",
            "aqua_hover": "#2563EB", "card_hover": "#1F222B",
            "surface": "#101217", "surface_alt": "#17191F",
            "text": "#E5E7EB", "muted": "#9CA3AF",
        },
        "fontes": _fontes_base(_sans(), _sans(), _mono()),
        "estilo": {
            "claro": False, "sidebar": "#0E1014",
            "radius_card": 12, "radius_btn": 10, "radius_input": 10,
            "border_width": 1, "bevel": False,
            "display_transform": "none", "display_weight": "600",
            "display_spacing": "0px", "button_transform": "none",
            "bg_image": "linear-gradient(180deg, #0E0F14 0%, #0B0C10 100%)",
            "card_shadow": "0 8px 22px rgba(0, 0, 0, 0.35)",
            "glow": "rgba(79, 70, 229, 0.30)",
            "on_primary": "#FFFFFF", "on_accent": "#FFFFFF",
            "user_bg": "#1E1F35", "user_text": "#DDE1FF",
            "status_bg": "#15172A", "error": "#F87171", "error_bg": "#2A1418",
            "success": "#60A5FA",
        },
    },
    "light_corporative": {
        "nome": "Light Corporative",
        "descricao": "Claro e limpo: cinza suave, cartões brancos, preto corporativo e detalhe verde.",
        "padrao": False, "categoria": "tema", "preview": "light_corporative.jpg",
        "paleta": {
            "black": "#ECEEF0", "crimson": "#1C1D21", "maroon": "#D5D8DC",
            "yellow": "#1C1D21", "aqua": "#10B981", "crimson_hover": "#2F3137",
            "crimson_dark": "#111214", "yellow_hover": "#2F3137",
            "aqua_hover": "#0D9668", "card_hover": "#F0F2F4",
            "surface": "#F6F7F8", "surface_alt": "#FFFFFF",
            "text": "#1F2126", "muted": "#777B84",
        },
        "fontes": _fontes_base(_sans(), _sans(), _mono()),
        "estilo": {
            "claro": True, "sidebar": "#F4F5F7",
            "radius_card": 20, "radius_btn": 14, "radius_input": 12,
            "border_width": 1, "bevel": False,
            "display_transform": "none", "display_weight": "600",
            "display_spacing": "0px", "button_transform": "none",
            "bg_image": "linear-gradient(180deg, #F3F4F6 0%, #E7E9EC 100%)",
            "card_shadow": "0 10px 26px rgba(28, 29, 33, 0.10)",
            "glow": "rgba(16, 185, 129, 0.22)",
            "on_primary": "#FFFFFF", "on_accent": "#04241D",
            "user_bg": "#E7ECEA", "user_text": "#1C1D21",
            "status_bg": "#EAF2EF", "error": "#B42318", "error_bg": "#F8E3E0",
            "success": "#10B981",
        },
    },
    "retro_internet": {
        "nome": "Retro Internet",
        "descricao": "Kit retrô: cinza #A0A0A0, branco #F0F0F0, azul #0078D7, vermelho #EB1123 e bordas 1px.",
        "padrao": False, "categoria": "tema", "preview": "retro_internet.jpg",
        "paleta": {
            "black": "#F0F0F0", "crimson": "#0078D7", "maroon": "#A0A0A0",
            "yellow": "#0078D7", "aqua": "#EB1123", "crimson_hover": "#0063B1",
            "crimson_dark": "#004578", "yellow_hover": "#0063B1",
            "aqua_hover": "#C80D1C", "card_hover": "#E4E4E4",
            "surface": "#F0F0F0", "surface_alt": "#FFFFFF",
            "text": "#000000", "muted": "#606060",
        },
        "fontes": _fontes_base(_mono(), _mono(), _mono()),
        "estilo": {
            "claro": True, "sidebar": "#D4D0C8",
            "radius_card": 4, "radius_btn": 4, "radius_input": 0,
            "border_width": 1, "bevel": True,
            "display_transform": "uppercase", "display_weight": "700",
            "display_spacing": "0.4px", "button_transform": "none",
            "bg_image": "repeating-linear-gradient(0deg, #F0F0F0 0px, #F0F0F0 3px, #EDEDED 3px, #EDEDED 4px)",
            "card_shadow": "2px 2px 0 #808080",
            "glow": "rgba(0, 120, 215, 0.20)",
            "on_primary": "#FFFFFF", "on_accent": "#FFFFFF",
            "user_bg": "#DCEBFA", "user_text": "#003B6F",
            "status_bg": "#E2E2E2", "error": "#EB1123", "error_bg": "#F3D6D8",
            "success": "#0078D7",
        },
    },
}

_PALETAS = _TEMAS


def _normalizar_id(valor: Any) -> str:
    return "".join(ch for ch in str(valor or "").strip().lower() if ch.isalnum() or ch in "_-")[:32]


def _id_tema(valor: Any) -> str:
    chave = _normalizar_id(valor)
    if chave in _CORES_NETRUNNER:
        return "netrunner"
    return chave if chave in _TEMAS else "netrunner"


def _id_cor(valor: Any) -> str:
    chave = _normalizar_id(valor)
    return chave if chave in _CORES_NETRUNNER else "netrunner"


def listar_cores_netrunner() -> list[dict[str, Any]]:
    """Opcoes de cor exclusivas do tema NETRUNNER (nao sao temas completos)."""
    return [
        {
            "id": chave,
            "nome": dados["nome"],
            "descricao": dados["descricao"],
            "padrao": chave == "netrunner",
            "paleta": dict(dados["paleta"]),
        }
        for chave, dados in _CORES_NETRUNNER.items()
    ]


def listar_temas() -> list[dict[str, Any]]:
    """Lista os temas reais disponiveis com metadados, paleta e preview."""
    itens = []
    for chave, dados in _TEMAS.items():
        item = _descrever(chave)
        if chave == "netrunner":
            item["cores"] = listar_cores_netrunner()
        itens.append(item)
    return itens


def _descrever(chave: str) -> dict[str, Any]:
    dados = _TEMAS[chave]
    return {
        "id": chave,
        "nome": dados["nome"],
        "descricao": dados["descricao"],
        "padrao": bool(dados.get("padrao")),
        "categoria": dados.get("categoria", "tema"),
        "tema_claro": bool((dados.get("estilo") or {}).get("claro")),
        "preview": dados.get("preview") or f"{chave}.jpg",
        "preview_url": f"/temas/{dados.get('preview') or f'{chave}.jpg'}",
        "paleta": dict(dados["paleta"]),
        "fontes": dict(dados.get("fontes") or {}),
        "estilo": dict(dados.get("estilo") or {}),
    }


def obter_tema(tema_id: str) -> dict[str, Any]:
    bruto = _normalizar_id(tema_id)
    if bruto in _CORES_NETRUNNER and bruto != "netrunner":
        item = _descrever("netrunner")
        item["cor_netrunner"] = bruto
        item["paleta"] = dict(_CORES_NETRUNNER[bruto]["paleta"])
        return item
    return _descrever(_id_tema(bruto))


def obter_tema_visual(tema_id: str | None = None, cor_id: str | None = None) -> dict[str, Any]:
    """Tema resolvido (paleta efetiva + estilo + fontes + preview)."""
    if tema_id is None:
        tema_id = tema_ativo_id()
    chave = _id_tema(tema_id)
    if cor_id is None:
        cor_id = tema_cor_ativa() if chave == "netrunner" else "netrunner"
    cor = _id_cor(cor_id)
    dados = _TEMAS[chave]
    paleta = dict(dados["paleta"])
    if chave == "netrunner":
        paleta = dict(_CORES_NETRUNNER[cor]["paleta"])
    visual = _descrever(chave)
    visual["paleta"] = paleta
    visual["tema_base"] = chave
    visual["cor_netrunner"] = cor if chave == "netrunner" else ""
    return visual


def registrar_tema(tema_id: str, nome: str, descricao: str, paleta: dict[str, str], estilo: dict[str, Any] | None = None) -> dict[str, Any]:
    """Registra um novo tema validando a paleta sobre o padrao NETRUNNER."""
    chave = _normalizar_id(tema_id)
    if not chave:
        raise ValueError("Identificador de tema inválido.")
    base = dict(_PADRAO)
    for nome_cor, valor in (paleta or {}).items():
        if nome_cor in base and isinstance(valor, str) and valor.strip().startswith("#") and len(valor.strip()) in {4, 7}:
            base[nome_cor] = valor.strip()
    base_estilo = dict(_TEMAS["netrunner"]["estilo"])
    base_estilo.update(estilo or {})
    _TEMAS[chave] = {
        "nome": str(nome or chave).strip()[:40] or chave,
        "descricao": str(descricao or "").strip()[:160],
        "padrao": False,
        "categoria": "tema",
        "preview": f"{chave}.jpg",
        "paleta": base,
        "fontes": dict(_FONTES_NETRUNNER),
        "estilo": base_estilo,
    }
    return obter_tema(chave)


def _tema_configurado() -> str:
    try:
        try:
            from configuracoes_alfred import tema_ativo
        except Exception:
            from nucleo.configuracoes_alfred import tema_ativo
        return _id_tema(tema_ativo())
    except Exception:
        return "netrunner"


def _cor_configurada() -> str:
    try:
        try:
            from configuracoes_alfred import tema_cor_ativa
        except Exception:
            from nucleo.configuracoes_alfred import tema_cor_ativa
        return _id_cor(tema_cor_ativa())
    except Exception:
        return "netrunner"


def tema_ativo_id() -> str:
    return _tema_configurado()


def tema_cor_ativa() -> str:
    return _cor_configurada()


def cor_netrunner_ativa() -> str:
    """Cor ativa do tema NETRUNNER para o usuario atual."""
    return _cor_configurada()


def definir_tema(tema_id: str, *, cor_netrunner: str | None = None, usuario_id: str | None = None) -> dict[str, Any]:
    """Persiste o tema (e cor do NETRUNNER) para o usuario ativo."""
    bruto = _normalizar_id(tema_id)
    if bruto in _LEGACY_CORES:
        chave, cor = "netrunner", bruto
    elif bruto in _TEMAS:
        chave = bruto
        cor = _id_cor(cor_netrunner) if cor_netrunner else None
    elif bruto in _CORES_NETRUNNER:
        chave, cor = "netrunner", bruto
    else:
        raise ValueError(f"Tema desconhecido: {tema_id}")
    try:
        try:
            from configuracoes_alfred import definir_tema as _definir
        except Exception:
            from nucleo.configuracoes_alfred import definir_tema as _definir
        _definir(chave, usuario_id=usuario_id, tema_cor=cor)
    except Exception:
        pass
    resultado = obter_tema(chave)
    if chave == "netrunner":
        resultado["cor_netrunner"] = _id_cor(cor) if cor else tema_cor_ativa()
    return resultado


def definir_cor_netrunner(cor_id: str, *, usuario_id: str | None = None) -> dict[str, Any]:
    chave_cor = _normalizar_id(cor_id)
    if chave_cor not in _CORES_NETRUNNER:
        raise ValueError(f"Cor do NETRUNNER desconhecida: {cor_id}")
    return definir_tema("netrunner", cor_netrunner=chave_cor, usuario_id=usuario_id)


# --- Paleta ativa -----------------------------------------------------------
CP_SIDEBAR = _PADRAO["surface"]
CP_SIDEBAR_TEXTO = "#F3E600"
CP_SIDEBAR_SUB = "#55EAD4"
CP_TEXTO_DESTAQUE = "#0B0B0F"
CP_TEXTO_AQUA = "#0B0B0F"
CP_TEXTO_CRIMSON = "#0B0B0F"
TEMA_CLARO = False
TEMA_RAIO_CARD = 0
TEMA_RAIO_BOTAO = 0
TEMA_RAIO_INPUT = 0
TEMA_BORDA = 1
TEMA_ESTILO = "netrunner"
TEMA_COR_ATIVA = "netrunner"
TEMA_PREVIEW = "netrunner.jpg"
TEMA_VISUAL: dict[str, Any] = {}


def cor_texto_sobre(cor: str, claro: str = "#FAF7F0", escuro: str = "#0B0B0F") -> str:
    """Escolhe texto legivel (claro/escuro) para um fundo colorido."""
    valor = str(cor or "").strip().lstrip("#")
    if len(valor) == 3:
        valor = "".join(ch * 2 for ch in valor)
    if len(valor) != 6:
        return escuro
    try:
        r, g, b = (int(valor[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    except ValueError:
        return escuro
    def canal(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    lum = 0.2126 * canal(r) + 0.7152 * canal(g) + 0.0722 * canal(b)
    return escuro if lum >= 0.42 else claro


def _aplicar_paleta(tema_id: str, cor_id: str | None = None) -> dict[str, str]:
    global CP_BLACK, CP_CRIMSON, CP_MAROON, CP_YELLOW, CP_AQUA
    global CP_CRIMSON_HOVER, CP_CRIMSON_DARK, CP_YELLOW_HOVER, CP_AQUA_HOVER
    global CP_CARD_HOVER, CP_SURFACE, CP_SURFACE_ALT
    global CP_BG_DARK, CP_PANEL, CP_CARD, CP_BORDER, CP_CYAN, CP_MAGENTA, CP_GREEN
    global CP_TEXT, CP_MUTED, TEMA_ATIVO, TEMA_NOME, CP_SIDEBAR, TEMA_CLARO
    global TEMA_RAIO_CARD, TEMA_RAIO_BOTAO, TEMA_RAIO_INPUT, TEMA_BORDA, TEMA_ESTILO
    global TEMA_COR_ATIVA, TEMA_PREVIEW, TEMA_VISUAL, FONTE_MONO, FONTE_DISPLAY, FONTE_CORPO
    global CP_SIDEBAR_TEXTO, CP_SIDEBAR_SUB
    global CP_TEXTO_DESTAQUE, CP_TEXTO_AQUA, CP_TEXTO_CRIMSON
    chave = _id_tema(tema_id)
    cor = _id_cor(cor_id if cor_id is not None else _cor_configurada())
    visual = obter_tema_visual(chave, cor)
    p = visual["paleta"]
    estilo = visual.get("estilo") or {}
    fontes = visual.get("fontes") or {}
    CP_BLACK = p["black"]
    CP_CRIMSON = p["crimson"]
    CP_MAROON = p["maroon"]
    CP_YELLOW = p["yellow"]
    CP_AQUA = p["aqua"]
    CP_CRIMSON_HOVER = p["crimson_hover"]
    CP_CRIMSON_DARK = p["crimson_dark"]
    CP_YELLOW_HOVER = p["yellow_hover"]
    CP_AQUA_HOVER = p["aqua_hover"]
    CP_CARD_HOVER = p["card_hover"]
    CP_SURFACE = p["surface"]
    CP_SURFACE_ALT = p["surface_alt"]
    CP_BG_DARK = CP_BLACK
    CP_PANEL = CP_SURFACE
    CP_CARD = CP_SURFACE_ALT
    CP_BORDER = CP_MAROON
    CP_CYAN = CP_AQUA
    CP_MAGENTA = CP_CRIMSON
    CP_GREEN = estilo.get("success") or CP_AQUA
    CP_TEXT = p["text"]
    CP_MUTED = p["muted"]
    CP_SIDEBAR = estilo.get("sidebar") or p["surface"]
    CP_SIDEBAR_TEXTO = estilo.get("sidebar_text") or CP_YELLOW
    CP_SIDEBAR_SUB = estilo.get("sidebar_sub") or CP_AQUA
    CP_TEXTO_DESTAQUE = cor_texto_sobre(CP_YELLOW)
    CP_TEXTO_AQUA = cor_texto_sobre(CP_AQUA)
    CP_TEXTO_CRIMSON = cor_texto_sobre(CP_CRIMSON)
    TEMA_CLARO = bool(estilo.get("claro"))
    TEMA_RAIO_CARD = int(estilo.get("radius_card") or 0)
    TEMA_RAIO_BOTAO = int(estilo.get("radius_btn") or 0)
    TEMA_RAIO_INPUT = int(estilo.get("radius_input") or 0)
    TEMA_BORDA = int(estilo.get("border_width") or 1)
    TEMA_ESTILO = str(visual.get("id") or chave)
    TEMA_ATIVO = chave
    TEMA_NOME = visual["nome"]
    TEMA_COR_ATIVA = cor
    TEMA_PREVIEW = str(visual.get("preview") or f"{chave}.jpg")
    TEMA_VISUAL = visual
    FONTE_DISPLAY = str(fontes.get("titulo") or "Faster One")
    FONTE_CORPO = str(fontes.get("corpo") or "Departure Mono")
    FONTE_MONO = FONTE_CORPO
    return p


TEMA_ATIVO = "netrunner"
TEMA_NOME = "NETRUNNER"
FONTE_DISPLAY = "Faster One"
FONTE_CORPO = "Departure Mono"
FONTE_MONO = "Departure Mono"


def recarregar_tema() -> str:
    """Recarrega a paleta a partir da configuracao (constantes ja importadas exigem reinicio)."""
    _aplicar_paleta(_tema_configurado(), _cor_configurada())
    return TEMA_ATIVO


def assinatura_tema_atual() -> tuple[str, str]:
    """Assinatura (tema, cor) para detectar mudancas que exigem reinicio."""
    tema = _tema_configurado()
    return (tema, _cor_configurada() if tema == "netrunner" else "")


# --- Tipografia --------------------------------------------------------------
PASTA_RECURSOS = Path(__file__).resolve().parents[1] / "recursos"
PASTA_FONTES = PASTA_RECURSOS / "fontes"
PASTA_PREVIEWS = PASTA_RECURSOS / "temas"
ARQUIVO_ICONE = PASTA_RECURSOS / "alfred.ico"
ARQUIVO_ICONE_IMAGEM = PASTA_RECURSOS / "alfred_icone.png"
ARQUIVO_AVATAR = ARQUIVO_ICONE_IMAGEM


def _dir_fontes_usuario() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "Microsoft" / "Windows" / "Fonts"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Fonts"
    return Path.home() / ".local" / "share" / "fonts" / "netrunner-os"


_DIR_FONTES_USUARIO = _dir_fontes_usuario()


def fonte_display(tamanho: int) -> tuple[str, int]:
    return (FONTE_DISPLAY, int(tamanho))


def fonte_mono(tamanho: int) -> tuple[str, int]:
    return (FONTE_MONO, int(tamanho))


def fonte_corpo(tamanho: int) -> tuple[str, int]:
    return (FONTE_CORPO, int(tamanho))


def garantir_fontes_instaladas() -> bool:
    """Copia as fontes do projeto para a pasta do usuario do sistema atual."""
    if not PASTA_FONTES.exists():
        return False
    try:
        destino_dir = _dir_fontes_usuario()
        destino_dir.mkdir(parents=True, exist_ok=True)
        alterou = False
        for arq in PASTA_FONTES.iterdir():
            if arq.suffix.lower() not in {".ttf", ".otf"}:
                continue
            destino = destino_dir / arq.name
            if not destino.exists() or destino.stat().st_size != arq.stat().st_size:
                shutil.copy2(arq, destino)
                alterou = True
        if alterou and sys.platform.startswith("linux"):
            fc_cache = shutil.which("fc-cache")
            if fc_cache:
                subprocess.run(
                    [fc_cache, "-f", str(destino_dir)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=20,
                    check=False,
                )
        return True
    except Exception:
        return False


@lru_cache(maxsize=16)
def _icone_pil(tamanho: int):
    from PIL import Image

    img = Image.open(ARQUIVO_ICONE_IMAGEM).convert("RGB")
    return img.resize((int(tamanho), int(tamanho)), Image.LANCZOS)


def avatar_pil(tamanho: int, recortar_moldura: bool = False):
    """Icone/avatar oficial do Alfred em PIL.Image no tamanho pedido."""
    return _icone_pil(int(tamanho))


def icone_pil(tamanho: int):
    return _icone_pil(int(tamanho))


def avatar_ctk(tamanho: int, recortar_moldura: bool = True):
    """Icone oficial como customtkinter.CTkImage."""
    import customtkinter as ctk

    img = _icone_pil(int(tamanho))
    return ctk.CTkImage(light_image=img, dark_image=img, size=(int(tamanho), int(tamanho)))


def avatar_arquivo(tamanho: int) -> str:
    """Gera (uma vez) um PNG do icone em dados/runtime e retorna o caminho."""
    base = Path(__file__).resolve().parents[1] / "dados" / "runtime" / "avatar"
    base.mkdir(parents=True, exist_ok=True)
    destino = base / f"alfred_{int(tamanho)}.png"
    if not destino.exists():
        _icone_pil(int(tamanho)).save(destino)
    return str(destino)


def aplicar_icone_janela(janela) -> bool:
    """Aplica o novo icone do Alfred como icone da janela Tk/CTk."""
    try:
        from PIL import ImageTk

        foto = ImageTk.PhotoImage(icone_pil(128), master=janela)
        janela.iconphoto(True, foto)
        janela._icone_netrunner = foto
        return True
    except Exception:
        pass
    try:
        if ARQUIVO_ICONE.exists():
            janela.iconbitmap(str(ARQUIVO_ICONE))
            return True
    except Exception:
        pass
    return False


_aplicar_paleta(_tema_configurado(), _cor_configurada())
garantir_fontes_instaladas()
