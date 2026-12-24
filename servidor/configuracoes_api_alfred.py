"""API de configurações, temas e preferências do ALFRED para o HUD web."""
from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel


class ConfigAlfredUpdate(BaseModel):
    tema: str | None = None
    notificar_pc_ao_terminar: bool | None = None
    rotina_monitoramento: bool | None = None
    usar_rotina_no_prompt: bool | None = None
    video_quadros: int | None = None
    calendario_fontes_ics: list[str] | None = None


def criar_router_alfred(validar_token: Callable[..., dict[str, Any] | None]) -> APIRouter:
    router = APIRouter()

    def _autenticar(x_token, x_alfred_token, x_alfred_session) -> None:
        validar_token(
            x_token=x_token,
            x_alfred_token=x_alfred_token,
            x_alfred_session=x_alfred_session,
        )

    @router.get("/api/configuracoes")
    def obter_configuracoes_api(
        x_token: str | None = Header(default=None),
        x_alfred_token: str | None = Header(default=None),
        x_alfred_session: str | None = Header(default=None),
    ):
        _autenticar(x_token, x_alfred_token, x_alfred_session)
        from nucleo import configuracoes_alfred as cfg
        from interface import tema_netrunner as temas

        config = cfg.obter_configuracoes()
        return {
            "ok": True,
            "config": config,
            "tema_ativo": temas.tema_ativo_id(),
            "temas": temas.listar_temas(),
        }

    @router.post("/api/configuracoes")
    def salvar_configuracoes_api(
        req: ConfigAlfredUpdate,
        x_token: str | None = Header(default=None),
        x_alfred_token: str | None = Header(default=None),
        x_alfred_session: str | None = Header(default=None),
    ):
        _autenticar(x_token, x_alfred_token, x_alfred_session)
        from nucleo import configuracoes_alfred as cfg
        from interface import tema_netrunner as temas

        dados = req.model_dump(exclude_unset=True) if hasattr(req, "model_dump") else req.dict(exclude_unset=True)
        alteracoes: dict[str, Any] = {}
        if dados.get("tema") is not None:
            tema_id = str(dados["tema"]).strip().lower()
            ids = {t["id"] for t in temas.listar_temas()}
            if tema_id not in ids:
                raise HTTPException(status_code=400, detail=f"Tema desconhecido: {tema_id}")
            alteracoes["tema"] = tema_id
        for chave in ("notificar_pc_ao_terminar", "rotina_monitoramento", "usar_rotina_no_prompt"):
            if dados.get(chave) is not None:
                alteracoes[chave] = bool(dados[chave])
        if dados.get("video_quadros") is not None:
            alteracoes["video_quadros"] = int(dados["video_quadros"])
        if dados.get("calendario_fontes_ics") is not None:
            alteracoes["calendario_fontes_ics"] = list(dados["calendario_fontes_ics"])
        atualizado = cfg.salvar_configuracoes(**alteracoes)
        return {
            "ok": True,
            "config": atualizado,
            "tema_ativo": temas.tema_ativo_id(),
            "temas": temas.listar_temas(),
            "aviso": "Alterações de tema completas são aplicadas no próximo início do ALFRED.",
        }

    return router
