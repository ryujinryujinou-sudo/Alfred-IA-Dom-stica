"""Sessões e contas da GUI desktop do ALFRED.

Reutiliza a base de usuários (`usuarios_alfred`) e mantém, em armazenamento
local ignorado pelo Git, as sessões persistentes do Terminal Neural, as contas
salvas neste dispositivo e preferências locais da interface.
"""
from __future__ import annotations

import json
import secrets
import threading
import time
from pathlib import Path
from typing import Any

import usuarios_alfred as usuarios

TTL_SESSAO_S = 365 * 24 * 3600
_LOCK = threading.RLock()
_MANTER = object()


def _arquivo() -> Path:
    return Path(usuarios.PASTA_USUARIOS) / "sessoes_desktop.json"


def _estado_vazio() -> dict[str, Any]:
    return {"versao": 1, "ativa": "", "sessoes": {}, "contas": [], "config": {}}


def _normalizar_estado(bruto: Any) -> dict[str, Any]:
    if not isinstance(bruto, dict):
        return _estado_vazio()
    estado = _estado_vazio()
    agora = time.time()
    sessoes_brutas = bruto.get("sessoes")
    if isinstance(sessoes_brutas, dict):
        for token, meta in sessoes_brutas.items():
            if not isinstance(meta, dict):
                continue
            uid = str(meta.get("user_id") or "")
            try:
                expira = float(meta.get("expira_em") or 0)
                criada = float(meta.get("criada_em") or agora)
            except (TypeError, ValueError):
                continue
            if token and uid and expira > agora:
                estado["sessoes"][str(token)] = {
                    "user_id": uid,
                    "criada_em": criada,
                    "expira_em": expira,
                }
    estado["ativa"] = str(bruto.get("ativa") or "")
    if estado["ativa"] not in estado["sessoes"]:
        estado["ativa"] = ""
    config = bruto.get("config")
    if isinstance(config, dict):
        estado["config"] = {
            "notificar_pc_ao_terminar": bool(config.get("notificar_pc_ao_terminar", True)),
        }
    contas_brutas = bruto.get("contas")
    vistos: set[str] = set()
    if isinstance(contas_brutas, list):
        for conta in contas_brutas:
            if not isinstance(conta, dict):
                continue
            uid = str(conta.get("user_id") or "")
            if not uid or uid in vistos:
                continue
            if usuarios.obter_usuario(uid) is None:
                continue
            vistos.add(uid)
            is_admin = bool(conta.get("is_admin"))
            item: dict[str, Any] = {
                "user_id": uid,
                "username": "" if is_admin else str(conta.get("username") or ""),
                "display_name": str(conta.get("display_name") or "Perfil"),
                "avatar": str(conta.get("avatar") or ""),
                "is_admin": is_admin,
            }
            token = str(conta.get("session") or "")
            if token and token in estado["sessoes"] and estado["sessoes"][token].get("user_id") == uid:
                item["session"] = token
            estado["contas"].append(item)
    for token, meta in list(estado["sessoes"].items()):
        if usuarios.obter_usuario(str(meta.get("user_id") or "")) is None:
            estado["sessoes"].pop(token, None)
    if estado["ativa"] not in estado["sessoes"]:
        estado["ativa"] = ""
    return estado


def _carregar() -> dict[str, Any]:
    caminho = _arquivo()
    bruto: Any = None
    try:
        if caminho.exists():
            bruto = json.loads(caminho.read_text(encoding="utf-8"))
    except Exception:
        bruto = None
    return _normalizar_estado(bruto)


def _salvar(estado: dict[str, Any]) -> None:
    usuarios._pasta_segura()
    usuarios._escrever_json_privado(_arquivo(), estado)


def _payload(usuario: dict[str, Any], sessao: str, *, novo_usuario: bool = False) -> dict[str, Any]:
    payload = {
        "session": str(sessao or ""),
        "usuario": usuarios.dados_publicos(usuario, proprio=True) or {},
    }
    if novo_usuario:
        payload["novo_usuario"] = True
    return payload


def _sincronizar_personalidade(usuario: dict[str, Any]) -> None:
    try:
        from personalidade import sincronizar_perfil_usuario

        uid = str(usuario.get("id") or "")
        if uid:
            sincronizar_perfil_usuario(uid, str(usuario.get("display_name") or ""))
    except Exception:
        pass


def _upsert_conta(estado: dict[str, Any], usuario: dict[str, Any], sessao: Any = _MANTER) -> None:
    uid = str(usuario.get("id") or "")
    if not uid:
        return
    conta = next((c for c in estado["contas"] if c.get("user_id") == uid), None)
    if conta is None:
        conta = {"user_id": uid}
        estado["contas"].append(conta)
    is_admin = usuario.get("role") == "admin"
    conta["is_admin"] = is_admin
    conta["username"] = "" if is_admin else str(usuario.get("username") or "")
    conta["display_name"] = str(usuario.get("display_name") or "Perfil")
    conta["avatar"] = str(usuario.get("avatar") or "")
    if sessao is None:
        conta.pop("session", None)
    elif sessao is not _MANTER:
        texto_sessao = str(sessao or "")
        if texto_sessao:
            conta["session"] = texto_sessao
        else:
            conta.pop("session", None)


def _remover_sessao_interna(estado: dict[str, Any], token: str) -> dict[str, Any] | None:
    meta = estado["sessoes"].pop(token, None)
    if not isinstance(meta, dict):
        return None
    uid = str(meta.get("user_id") or "")
    for conta in estado["contas"]:
        if conta.get("user_id") == uid and conta.get("session") == token:
            conta.pop("session", None)
    if estado.get("ativa") == token:
        estado["ativa"] = ""
    return meta


def _criar_sessao_interna(estado: dict[str, Any], usuario: dict[str, Any]) -> str:
    agora = time.time()
    token = secrets.token_urlsafe(32)
    estado["sessoes"][token] = {
        "user_id": str(usuario.get("id") or ""),
        "criada_em": agora,
        "expira_em": agora + TTL_SESSAO_S,
    }
    estado["ativa"] = token
    _upsert_conta(estado, usuario, token)
    return token


def obter_config() -> dict[str, Any]:
    with _LOCK:
        estado = _carregar()
        return dict(estado.get("config") or {})


def salvar_config(valores: dict[str, Any]) -> dict[str, Any]:
    with _LOCK:
        estado = _carregar()
        config = dict(estado.get("config") or {})
        if "notificar_pc_ao_terminar" in valores:
            config["notificar_pc_ao_terminar"] = bool(valores["notificar_pc_ao_terminar"])
        estado["config"] = config
        _salvar(estado)
        return dict(config)


def autenticar_e_entrar(
    username: str,
    senha: str,
    *,
    aceite_termos: bool = False,
    versao_termos: str = "",
) -> dict[str, Any]:
    usuario = usuarios.autenticar(username, senha)
    if not usuario:
        raise ValueError("Usuário ou senha inválidos.")
    if aceite_termos:
        usuario = usuarios.registrar_aceite_termos(str(usuario["id"]), versao_termos)
    with _LOCK:
        estado = _carregar()
        token = _criar_sessao_interna(estado, usuario)
        _salvar(estado)
    _sincronizar_personalidade(usuario)
    return _payload(usuario, token)


def criar_conta_e_entrar(
    username: str,
    senha: str,
    display_name: str,
    *,
    bio: str = "",
    avatar: str = "",
    aceite_termos: bool = False,
    versao_termos: str = "",
) -> dict[str, Any]:
    usuario = usuarios.criar_usuario(
        username,
        senha,
        display_name,
        bio=bio,
        avatar=avatar,
        aceite_termos=aceite_termos,
        versao_termos=versao_termos,
    )
    with _LOCK:
        estado = _carregar()
        token = _criar_sessao_interna(estado, usuario)
        _salvar(estado)
    _sincronizar_personalidade(usuario)
    return _payload(usuario, token, novo_usuario=True)


def marcar_tour_concluido(user_id: str = "") -> dict[str, Any]:
    uid = str(user_id or "")
    if not uid:
        ativo = sessao_ativa()
        uid = str(((ativo or {}).get("usuario") or {}).get("id") or "")
    if not uid:
        raise ValueError("Nenhum usuário informado para concluir o tour.")
    atualizado = usuarios.marcar_tour_concluido(uid)
    return {"ok": True, "usuario": usuarios.dados_publicos(atualizado, proprio=True) or {}}


def sessao_ativa() -> dict[str, Any] | None:
    with _LOCK:
        estado = _carregar()
        token = str(estado.get("ativa") or "")
        if not token:
            return None
        meta = estado["sessoes"].get(token)
        usuario = usuarios.obter_usuario(str((meta or {}).get("user_id") or ""))
        if not usuario:
            if meta:
                _remover_sessao_interna(estado, token)
                _salvar(estado)
            return None
        _upsert_conta(estado, usuario, token)
        _salvar(estado)
    _sincronizar_personalidade(usuario)
    return _payload(usuario, token)


def listar_contas_salvas() -> list[dict[str, Any]]:
    with _LOCK:
        estado = _carregar()
        ativa = str(estado.get("ativa") or "")
        resultado: list[dict[str, Any]] = []
        for conta in estado["contas"]:
            item = {k: v for k, v in conta.items() if k != "session"}
            item["tem_sessao"] = bool(conta.get("session"))
            item["ativa"] = bool(ativa and conta.get("session") == ativa)
            resultado.append(item)
        return resultado


def listar_perfis_publicos() -> list[dict[str, Any]]:
    with _LOCK:
        estado = _carregar()
        ids_salvos = {c.get("user_id") for c in estado["contas"]}
        logins_salvos = {c.get("username") for c in estado["contas"] if c.get("username")}
    return [
        p for p in usuarios.listar_publicos()
        if p.get("id") not in ids_salvos and p.get("username") not in logins_salvos
    ]


def trocar_conta(user_id: str) -> dict[str, Any]:
    uid = str(user_id or "")
    with _LOCK:
        estado = _carregar()
        conta = next((c for c in estado["contas"] if c.get("user_id") == uid), None)
        if conta is None:
            raise KeyError("Conta não encontrada neste dispositivo.")
        token = str(conta.get("session") or "")
        meta = estado["sessoes"].get(token) if token else None
        if not token or not meta or meta.get("user_id") != uid:
            if token:
                _remover_sessao_interna(estado, token)
                _salvar(estado)
            raise ValueError("A sessão desta conta expirou. Digite a senha novamente.")
        usuario = usuarios.obter_usuario(uid)
        if not usuario:
            _remover_sessao_interna(estado, token)
            _salvar(estado)
            raise KeyError("Conta não encontrada.")
        estado["ativa"] = token
        _upsert_conta(estado, usuario, token)
        _salvar(estado)
    _sincronizar_personalidade(usuario)
    return _payload(usuario, token)


def sair_conta_atual() -> bool:
    with _LOCK:
        estado = _carregar()
        token = str(estado.get("ativa") or "")
        if not token:
            return False
        meta = _remover_sessao_interna(estado, token)
        if meta:
            usuario = usuarios.obter_usuario(str(meta.get("user_id") or ""))
            if usuario:
                _upsert_conta(estado, usuario, _MANTER)
        estado["ativa"] = ""
        _salvar(estado)
        return bool(meta)


def atualizar_perfil_conta(
    user_id: str,
    *,
    username: str | None = None,
    display_name: str | None = None,
    bio: str | None = None,
    avatar: str | None = None,
    senha_atual: str = "",
    nova_senha: str | None = None,
) -> dict[str, Any]:
    uid = str(user_id or "")
    novo_login = str(username or "").strip()
    nova_senha_txt = str(nova_senha or "").strip()
    with _LOCK:
        estado = _carregar()
        usuario = usuarios.obter_usuario(uid)
        if not usuario:
            raise KeyError("Usuário não encontrado.")
        if novo_login or nova_senha_txt:
            if not usuarios.verificar_senha(str(senha_atual or ""), usuario):
                raise ValueError("Senha atual incorreta.")
        atualizado = usuarios.atualizar_perfil(
            uid,
            username=novo_login or None,
            display_name=display_name,
            bio=bio,
            avatar=avatar,
            nova_senha=nova_senha_txt or None,
        )
        if nova_senha_txt:
            token_atual = str(estado.get("ativa") or "")
            for token, meta in list(estado["sessoes"].items()):
                if token == token_atual:
                    continue
                if meta.get("user_id") == uid:
                    _remover_sessao_interna(estado, token)
        _upsert_conta(estado, atualizado, _MANTER)
        _salvar(estado)
        sessao = str(estado.get("ativa") or "")
    _sincronizar_personalidade(atualizado)
    return _payload(atualizado, sessao)


def excluir_conta_atual(senha: str) -> bool:
    with _LOCK:
        estado = _carregar()
        token = str(estado.get("ativa") or "")
        meta = estado["sessoes"].get(token) if token else None
        if not meta:
            raise ValueError("Nenhuma sessão ativa.")
        uid = str(meta.get("user_id") or "")
        usuario = usuarios.obter_usuario(uid)
        if not usuario:
            raise KeyError("Usuário não encontrado.")
        if usuario.get("role") == "admin":
            raise ValueError("A conta administrativa não pode ser excluída.")
        if not usuarios.verificar_senha(str(senha or ""), usuario):
            raise ValueError("Senha atual incorreta.")
        for outro_token, outra_meta in list(estado["sessoes"].items()):
            if outra_meta.get("user_id") == uid:
                estado["sessoes"].pop(outro_token, None)
        estado["contas"] = [c for c in estado["contas"] if c.get("user_id") != uid]
        estado["ativa"] = ""
        _salvar(estado)
    usuarios.remover_usuario(uid)
    return True


def regenerar_token_atual() -> str:
    with _LOCK:
        estado = _carregar()
        token_sessao = str(estado.get("ativa") or "")
        meta = estado["sessoes"].get(token_sessao) if token_sessao else None
        if not meta:
            raise ValueError("Nenhuma sessão ativa.")
        uid = str(meta.get("user_id") or "")
    return usuarios.regenerar_token(uid)


def usuario_ativo_id() -> str:
    with _LOCK:
        estado = _carregar()
        token = str(estado.get("ativa") or "")
        meta = estado.get("sessoes", {}).get(token)
        return str((meta or {}).get("user_id") or "")


def usuario_da_sessao_atual() -> dict[str, Any] | None:
    resultado = sessao_ativa()
    if not resultado:
        return None
    return dict(resultado.get("usuario") or {}) or None
