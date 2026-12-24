"""API de configurações, temas e preferências do ALFRED para o HUD web."""
from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel


class ConfigAlfredUpdate(BaseModel):
    tema: str | None = None
    tema_cor: str | None = None
    notificar_pc_ao_terminar: bool | None = None
    rotina_monitoramento: bool | None = None
    usar_rotina_no_prompt: bool | None = None
    video_quadros: int | None = None
    calendario_fontes_ics: list[str] | None = None


def _uid_de(usuario: Any) -> str:
    if isinstance(usuario, dict):
        return str(usuario.get("id") or usuario.get("user_id") or "").strip()[:96]
    return ""


def criar_router_alfred(validar_token: Callable[..., dict[str, Any] | None]) -> APIRouter:
    router = APIRouter()

    def _autenticar(x_token, x_alfred_token, x_alfred_session) -> Any:
        return validar_token(
            x_token=x_token,
            x_alfred_token=x_alfred_token,
            x_alfred_session=x_alfred_session,
        )

    def _opcoes_tema(temas) -> dict[str, Any]:
        return {
            "temas": temas.listar_temas(),
            "cores_netrunner": temas.listar_cores_netrunner(),
        }

    def _estado_tema(cfg, temas, uid: str) -> dict[str, Any]:
        tema = cfg.tema_ativo(uid)
        cor = cfg.tema_cor_ativa(uid) if tema == "netrunner" else "netrunner"
        config = cfg.obter_configuracoes()
        config["tema"] = tema
        config["tema_cor"] = cor
        return {
            "config": config,
            "tema_ativo": tema,
            "tema_cor_ativo": cor,
            "tema_visual": temas.obter_tema_visual(tema, cor),
            **_opcoes_tema(temas),
        }

    @router.get("/api/configuracoes")
    def obter_configuracoes_api(
        x_token: str | None = Header(default=None),
        x_alfred_token: str | None = Header(default=None),
        x_alfred_session: str | None = Header(default=None),
    ):
        usuario = _autenticar(x_token, x_alfred_token, x_alfred_session)
        from nucleo import configuracoes_alfred as cfg
        from interface import tema_netrunner as temas

        uid = _uid_de(usuario)
        estado = _estado_tema(cfg, temas, uid)
        return {"ok": True, **estado}

    @router.post("/api/configuracoes")
    def salvar_configuracoes_api(
        req: ConfigAlfredUpdate,
        x_token: str | None = Header(default=None),
        x_alfred_token: str | None = Header(default=None),
        x_alfred_session: str | None = Header(default=None),
    ):
        usuario = _autenticar(x_token, x_alfred_token, x_alfred_session)
        from nucleo import configuracoes_alfred as cfg
        from interface import tema_netrunner as temas

        uid = _uid_de(usuario)
        dados = req.model_dump(exclude_unset=True) if hasattr(req, "model_dump") else req.dict(exclude_unset=True)
        alteracoes: dict[str, Any] = {}
        ids_temas = {t["id"] for t in temas.listar_temas()}
        ids_cores = {c["id"] for c in temas.listar_cores_netrunner()}
        legado_cores = {"abissal", "matrix", "ambar", "violeta"}
        tema_pedido: str | None = None
        cor_pedida: str | None = None

        if dados.get("tema") is not None:
            bruto = str(dados["tema"]).strip().lower()
            if bruto in legado_cores:
                tema_pedido, cor_pedida = "netrunner", bruto
            elif bruto in ids_temas:
                tema_pedido = bruto
            else:
                raise HTTPException(status_code=400, detail=f"Tema desconhecido: {bruto}")
        if dados.get("tema_cor") is not None:
            cor = str(dados["tema_cor"]).strip().lower()
            if cor not in ids_cores:
                raise HTTPException(status_code=400, detail=f"Cor do NETRUNNER desconhecida: {cor}")
            cor_pedida = cor
            if tema_pedido is None:
                tema_pedido = "netrunner"
            elif tema_pedido != "netrunner":
                raise HTTPException(status_code=400, detail="As opções de cor pertencem somente ao tema NETRUNNER.")

        for chave in ("notificar_pc_ao_terminar", "rotina_monitoramento", "usar_rotina_no_prompt"):
            if dados.get(chave) is not None:
                alteracoes[chave] = bool(dados[chave])
        if dados.get("video_quadros") is not None:
            alteracoes["video_quadros"] = int(dados["video_quadros"])
        if dados.get("calendario_fontes_ics") is not None:
            alteracoes["calendario_fontes_ics"] = list(dados["calendario_fontes_ics"])
        if alteracoes:
            cfg.salvar_configuracoes(**alteracoes)
        if tema_pedido is not None:
            cfg.definir_tema(tema_pedido, usuario_id=uid, tema_cor=cor_pedida)

        estado = _estado_tema(cfg, temas, uid)
        return {
            "ok": True,
            **estado,
            "aviso": "Tema salvo para este usuário. O Terminal Neural será reiniciado automaticamente para aplicar o tema.",
        }

    return router
