import os
os.environ["ALFRED_SUBPROCESSO_REMOTO"] = "1"

import hmac
import importlib
import json
import re
import secrets
import sqlite3
import subprocess
import sys
import threading
import time
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Header, Query, Request, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

_RAIZ_PROJETO = Path(__file__).resolve().parent.parent
if str(_RAIZ_PROJETO) not in sys.path:
    sys.path.insert(0, str(_RAIZ_PROJETO))

import caminhos_alfred  # noqa: E402

PASTA_BASE = caminhos_alfred.PASTA_BASE
PASTA_WEB = caminhos_alfred.PASTA_WEB
PASTA_RECURSOS = caminhos_alfred.PASTA_RECURSOS
PASTA_ICONES_WEB = PASTA_WEB / "icons"
DB_PRINCIPAL = caminhos_alfred.ARQUIVO_DB_PRINCIPAL
DB_MEMORIA = caminhos_alfred.ARQUIVO_DB_MEMORIA
ARQUIVO_ANOTACOES_1 = caminhos_alfred.ARQUIVO_ALFRED_ANOTACOES
ARQUIVO_ANOTACOES_2 = caminhos_alfred.ARQUIVO_ANOTACOES_ALFRED
ARQUIVO_PENSAMENTOS = caminhos_alfred.ARQUIVO_ALFRED_PENSAMENTOS
ARQUIVO_MEMORIA = caminhos_alfred.ARQUIVO_MEMORIA
ESTADO_PC_FILE = caminhos_alfred.ESTADO_PC_FILE

import banco_alfred
import ferramentas_alfred
import usuarios_alfred as usuarios
import termos_alfred as termos
from personalidade import (
    contexto_usuario,
    obter_prompt_personalidade,
    registrar_interacao_personalidade,
)
from tool_registry import ToolRegistry
from sandbox_alfred import capacidades_sandbox

try:
    import alfred as mod_alfred
except Exception:
    mod_alfred = None

try:
    import tempo_alfred
except Exception:
    tempo_alfred = None

try:
    banco_alfred.inicializar_banco(str(DB_PRINCIPAL))
    banco_alfred.db_sincronizar_aprendizados_legados(str(PASTA_BASE))
except Exception:
    pass

SERVER_HOST = os.environ.get("ALFRED_HOST", "127.0.0.1").strip() or "127.0.0.1"
SERVER_PORT = int(os.environ.get("ALFRED_PORT", "8000"))


def _normalizar_token(valor: str) -> str:
    base = unicodedata.normalize("NFKD", str(valor or ""))
    base = "".join(ch for ch in base if not unicodedata.combining(ch)).lower().strip()
    base = re.sub(r"^token(?:\s*[:=]\s*|\s+)", "", base)
    return re.sub(r"[^a-z0-9]+", "-", base).strip("-")


API_TOKEN = _normalizar_token(os.environ.get("ALFRED_API_TOKEN", ""))
TOOL_REGISTRY = ToolRegistry(ferramentas_alfred.MAPA_FERRAMENTAS)

def _is_loopback_host(host: str) -> bool:
    return host in {"127.0.0.1", "localhost", "::1"}

def _token_remoto_valido(valor: str) -> bool:
    try:
        from server_controller import _token_parece_palavras

        return _token_parece_palavras(valor)
    except Exception:
        partes = _normalizar_token(valor).split("-")
        return len(partes) == 3 and all(len(parte) >= 3 for parte in partes)


if not _is_loopback_host(SERVER_HOST) and not _token_remoto_valido(API_TOKEN):
    raise RuntimeError(
        "ALFRED_API_TOKEN deve conter exatamente 3 palavras aleatórias quando ALFRED_HOST não é localhost."
    )

_cors_raw = os.environ.get("ALFRED_CORS_ORIGINS", "").strip()
_CORS_ORIGINS = [x.strip() for x in _cors_raw.split(",") if x.strip()] if _cors_raw else []
if not _CORS_ORIGINS:
    _CORS_ORIGINS = [
        f"http://127.0.0.1:{SERVER_PORT}",
        f"http://localhost:{SERVER_PORT}",
    ]

app = FastAPI(title="A.L.F.R.E.D. // Assistant Runtime", version="13.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Token", "X-Alfred-Token", "X-Alfred-Session"],
)

BOOT_ID = f"{int(time.time())}"

ARQUIVOS_VIGIADOS = [
    "alfred.py",
    "alfred_3.py",
    "ferramentas_alfred.py",
    "tempo_alfred.py",
    "banco_alfred.py",
    "multitarefa_alfred.py",
    "multitarefa_alfred_2.py",
    "personalidade.py",
    "server_alfred.py",
    "index.html",
    "web/index.html",
]


def _snapshot_mtimes() -> dict[str, float]:
    snap: dict[str, float] = {}
    for rel in ARQUIVOS_VIGIADOS:
        p = caminhos_alfred.localizar_arquivo_codigo(rel)
        if p is not None and p.is_file():
            try:
                snap[rel] = p.stat().st_mtime
            except Exception:
                pass
    return snap


ULTIMA_ATUALIZACAO_PC = datetime.now().strftime("%H:%M:%S")
ARQUIVO_ALTERADO_RECENTE = ""


def _recarregar_modulos_pc(arquivo_rel: str) -> None:
    try:
        if arquivo_rel in ("banco_alfred.py",):
            importlib.reload(banco_alfred)
            banco_alfred.inicializar_banco(str(DB_PRINCIPAL))
            banco_alfred.db_sincronizar_aprendizados_legados(str(PASTA_BASE))
        elif arquivo_rel in ("ferramentas_alfred.py",):
            importlib.reload(ferramentas_alfred)
        elif arquivo_rel in ("tempo_alfred.py",) and tempo_alfred is not None:
            importlib.reload(tempo_alfred)
        elif arquivo_rel in ("alfred.py", "alfred_3.py") and mod_alfred is not None:
            importlib.reload(mod_alfred)
    except Exception:
        pass


def _watcher_arquivos_pc() -> None:
    global ULTIMA_ATUALIZACAO_PC, ARQUIVO_ALTERADO_RECENTE
    anterior = _snapshot_mtimes()
    while True:
        time.sleep(2.0)
        atual = _snapshot_mtimes()
        for k, mt in atual.items():
            if k not in anterior or mt > anterior[k] + 0.05:
                ULTIMA_ATUALIZACAO_PC = datetime.now().strftime("%H:%M:%S")
                ARQUIVO_ALTERADO_RECENTE = k
                _recarregar_modulos_pc(k)
        anterior = atual


threading.Thread(target=_watcher_arquivos_pc, daemon=True).start()


class ComandoRequest(BaseModel):
    mensagem: str
    timeout: float = 90.0


class AtividadeRequest(BaseModel):
    mensagem: str = ""


class AnotacaoRequest(BaseModel):
    titulo: str
    conteudo: str
    categoria: str = "Sync"


class PrazoRequest(BaseModel):
    titulo: str
    minutos: int = 60
    prioridade: str = "Normal"
    observacao: str = ""
    prompt: str = ""
    tipo: str = "missao"


class DatabaseRegistroRequest(BaseModel):
    titulo: str
    categoria: str = "Geral"
    conteudo: str


class LoginRequest(BaseModel):
    username: str
    password: str
    aceite_termos: bool = False
    versao_termos: str = ""


class UsuarioCreateRequest(BaseModel):
    username: str
    password: str
    display_name: str
    bio: str = ""
    avatar: str = ""


class PerfilUpdateRequest(BaseModel):
    username: str | None = None
    display_name: str | None = None
    bio: str | None = None
    avatar: str | None = None
    senha_atual: str = ""
    nova_senha: str | None = None


class ExcluirContaRequest(BaseModel):
    senha: str = ""


class RegistroContaRequest(BaseModel):
    username: str
    password: str
    display_name: str
    bio: str = ""
    avatar: str = ""
    token_servidor: str = ""
    aceite_termos: bool = False
    versao_termos: str = ""


class TrocarPerfilRequest(BaseModel):
    usuario_id: str = ""


SESSOES: dict[str, dict[str, Any]] = {}
_SESSOES_LOCK = threading.RLock()
_SESSAO_TTL_S = 365 * 24 * 3600
_SESSOES_ARQUIVO_ATUAL: str | None = None


def _agora_ts() -> float:
    return time.time()


def _arquivo_sessoes() -> Path:
    return Path(usuarios.PASTA_USUARIOS) / "sessoes.json"


def _garantir_sessoes_carregadas() -> None:
    global _SESSOES_ARQUIVO_ATUAL
    caminho = _arquivo_sessoes()
    chave = str(caminho)
    if _SESSOES_ARQUIVO_ATUAL == chave:
        return
    SESSOES.clear()
    _SESSOES_ARQUIVO_ATUAL = chave
    if not caminho.exists():
        return
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except Exception:
        return
    if not isinstance(dados, dict) or not isinstance(dados.get("sessoes"), dict):
        return
    agora = _agora_ts()
    for token, meta in dados["sessoes"].items():
        if isinstance(meta, dict) and float(meta.get("expira_em", 0) or 0) > agora:
            SESSOES[str(token)] = dict(meta)


def _salvar_sessoes() -> None:
    try:
        usuarios._pasta_segura()
        usuarios._escrever_json_privado(_arquivo_sessoes(), {"versao": 1, "sessoes": dict(SESSOES)})
    except Exception:
        pass


def _limpar_sessoes() -> bool:
    agora = _agora_ts()
    removeu = False
    for token in list(SESSOES.keys()):
        if float(SESSOES.get(token, {}).get("expira_em", 0) or 0) <= agora:
            SESSOES.pop(token, None)
            removeu = True
    return removeu


def _criar_sessao(user_id: str, retorno_admin: str = "") -> str:
    token = secrets.token_urlsafe(32)
    with _SESSOES_LOCK:
        _garantir_sessoes_carregadas()
        _limpar_sessoes()
        SESSOES[token] = {
            "user_id": user_id,
            "criada_em": _agora_ts(),
            "expira_em": _agora_ts() + _SESSAO_TTL_S,
            "retorno_admin": retorno_admin,
        }
        _salvar_sessoes()
    return token


def _meta_sessao(token: str) -> dict[str, Any] | None:
    if not token:
        return None
    with _SESSOES_LOCK:
        _garantir_sessoes_carregadas()
        if _limpar_sessoes():
            _salvar_sessoes()
        return SESSOES.get(token)


def _remover_sessao(token: str) -> None:
    if not token:
        return
    with _SESSOES_LOCK:
        _garantir_sessoes_carregadas()
        if SESSOES.pop(token, None) is not None:
            _salvar_sessoes()


def _invalidar_sessoes_usuario(user_id: str, *, exceto: str = "") -> int:
    uid = str(user_id or "")
    if not uid:
        return 0
    with _SESSOES_LOCK:
        _garantir_sessoes_carregadas()
        removidos = 0
        for token, meta in list(SESSOES.items()):
            if token == exceto:
                continue
            if str(meta.get("user_id") or "") == uid or str(meta.get("retorno_admin") or "") == uid:
                SESSOES.pop(token, None)
                removidos += 1
        if removidos:
            _salvar_sessoes()
        return removidos


def _autenticar_headers(
    x_token: str | None = None,
    x_alfred_token: str | None = None,
    x_alfred_session: str | None = None,
) -> dict[str, Any] | None:
    sessao = str(x_alfred_session or "").strip()
    if sessao:
        meta = _meta_sessao(sessao)
        if not meta:
            raise HTTPException(status_code=401, detail="Sessão inválida ou expirada.")
        usuario = usuarios.obter_usuario(str(meta.get("user_id") or ""))
        if not usuario:
            _remover_sessao(sessao)
            raise HTTPException(status_code=401, detail="Sessão inválida ou expirada.")
        return usuario

    recebido = _normalizar_token(x_token or "") or _normalizar_token(x_alfred_token or "")
    if API_TOKEN and recebido and hmac.compare_digest(recebido, API_TOKEN):
        return None
    if recebido:
        usuario = usuarios.autenticar_token(recebido)
        if usuario:
            return usuario
    if not API_TOKEN:
        # Sem token global, o servidor só deve estar exposto em loopback.
        if not _is_loopback_host(SERVER_HOST):
            raise HTTPException(status_code=503, detail="Servidor remoto sem ALFRED_API_TOKEN configurado.")
        return None
    raise HTTPException(status_code=401, detail="Token inválido ou ausente.")


def _validar_token(
    x_token: str | None = None,
    x_alfred_token: str | None = None,
    x_alfred_session: str | None = None,
) -> dict[str, Any] | None:
    return _autenticar_headers(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)


def _exigir_login(usuario: dict[str, Any] | None) -> dict[str, Any]:
    if not usuario:
        raise HTTPException(status_code=401, detail="Faça login para continuar.")
    return usuario


try:
    from configuracoes_api_alfred import criar_router_alfred
except Exception:
    from servidor.configuracoes_api_alfred import criar_router_alfred

app.include_router(criar_router_alfred(_validar_token))


def _cliente_local(host: str) -> bool:
    valor = str(host or "").strip().lower()
    return valor in {"127.0.0.1", "::1", "localhost", "testclient"} or valor.startswith("127.")


def _registro_autorizado(request: Request, token_informado: str, x_token: str | None, x_alfred_token: str | None) -> bool:
    host = request.client.host if request.client else ""
    if _cliente_local(host):
        return True
    recebido = (
        _normalizar_token(token_informado)
        or _normalizar_token(x_token or "")
        or _normalizar_token(x_alfred_token or "")
    )
    return bool(API_TOKEN and recebido and hmac.compare_digest(recebido, API_TOKEN))


def _exigir_admin(usuario: dict[str, Any] | None) -> None:
    if usuario is None:
        return
    if usuario.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Apenas o administrador pode executar esta ação.")


def _payload_usuario(usuario: dict[str, Any] | None, *, proprio: bool = False, sessao: str = "") -> dict[str, Any] | None:
    if not usuario:
        return None
    dados = usuarios.dados_publicos(usuario, proprio=proprio) or {}
    meta = _meta_sessao(sessao) if sessao else None
    dados["pode_retornar"] = bool(meta and meta.get("retorno_admin"))
    return dados


def _anotacoes_do_usuario(usuario: dict[str, Any] | None) -> list[dict[str, Any]]:
    if usuario:
        return usuarios.carregar_anotacoes_usuario(str(usuario["id"]))
    with contexto_usuario(None):
        anotacoes = ferramentas_alfred.carregar_anotacoes()
    if not anotacoes:
        anotacoes = _ler_json_seguro(ARQUIVO_ANOTACOES_2, [])
    return anotacoes


def _pensamentos_do_usuario(usuario: dict[str, Any] | None) -> list[dict[str, Any]]:
    if usuario:
        return usuarios.carregar_pensamentos_usuario(str(usuario["id"]))
    with contexto_usuario(None):
        return ferramentas_alfred.carregar_pensamentos()


def _fatos_do_usuario(usuario: dict[str, Any] | None) -> list[Any]:
    if usuario:
        return usuarios.carregar_fatos_usuario(str(usuario["id"]))
    fatos = _ler_json_seguro(ARQUIVO_MEMORIA, [])
    return fatos if isinstance(fatos, list) else []


def _salvar_anotacao_do_usuario(usuario: dict[str, Any] | None, titulo: str, conteudo: str, categoria: str) -> dict[str, Any]:
    if usuario:
        return usuarios.salvar_anotacao_usuario(str(usuario["id"]), titulo, conteudo, categoria)
    with contexto_usuario(None):
        item = ferramentas_alfred.salvar_anotacao(titulo, conteudo, categoria)
    if ARQUIVO_ANOTACOES_2.exists():
        lista2 = _ler_json_seguro(ARQUIVO_ANOTACOES_2, [])
        if isinstance(lista2, list):
            lista2.append(item)
            ARQUIVO_ANOTACOES_2.write_text(json.dumps(lista2, ensure_ascii=False, indent=2), encoding="utf-8")
    return item


def _encontrar_index_html() -> Path | None:
    for c in [PASTA_WEB / "index.html", PASTA_BASE / "index.html"]:
        if c.exists() and c.is_file():
            return c
    return None


def _conectar(caminho: Path) -> sqlite3.Connection | None:
    if not caminho.exists():
        return None
    conn = sqlite3.connect(str(caminho), timeout=10.0)
    conn.row_factory = sqlite3.Row
    return conn


def _ler_json_seguro(caminho: Path, padrao: Any):
    if not caminho.exists():
        return padrao
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except Exception:
        return padrao


def _registrar_acao_live(origem: str, acao: str, detalhe: str = "") -> None:
    payload = {
        "origem": origem,
        "acao": acao,
        "detalhe": detalhe,
        "hora": datetime.now().strftime("%H:%M:%S"),
        "ts": time.time(),
    }
    try:
        ESTADO_PC_FILE.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _chamar_responder_alfred(
    mensagem: str,
    timeout: float = 90.0,
    usuario: dict[str, Any] | None = None,
) -> str:
    user_id = str(usuario.get("id") or "") if usuario else ""
    with contexto_usuario(user_id or None):
        if mod_alfred is not None and hasattr(mod_alfred, "responder_alfred"):
            resposta = mod_alfred.responder_alfred(mensagem, timeout_segundos=timeout)
        else:
            base = ferramentas_alfred.montar_prompt_sistema(modo_rapido=True)
            base_txt = str(base.get("content", "")) if isinstance(base, dict) else str(base)
            system_text = f"{base_txt}\n\n{obter_prompt_personalidade()}".strip()
            try:
                if user_id:
                    from memoria_conversa_alfred import contexto_para_prompt
                    contexto_memoria = contexto_para_prompt(mensagem, user_id)
                    if contexto_memoria:
                        system_text = f"{system_text}\n\n{contexto_memoria}"
                    from rotina_alfred import contexto_rotina_para_prompt
                    contexto_rotina = contexto_rotina_para_prompt(user_id)
                    if contexto_rotina:
                        system_text = f"{system_text}\n\n{contexto_rotina}"
            except Exception:
                pass
            resp = ferramentas_alfred.chat_ollama_seguro(
                modelo=ferramentas_alfred.MODELO_TEXTO,
                messages=[
                    {"role": "system", "content": system_text},
                    {"role": "user", "content": mensagem},
                ],
                options=ferramentas_alfred.OPCOES_ULTRA_RAPIDAS,
                keep_alive=ferramentas_alfred.KEEP_ALIVE_PADRAO,
            )
            resposta = resp.message.content if hasattr(resp, "message") else resp["message"]["content"]
            try:
                from memoria_conversa_alfred import registrar_turno
                registrar_turno(user_id or None, mensagem, resposta, origem="servidor_fallback")
            except Exception:
                pass
            try:
                from personalidade import processar_mensagem_personalidade
                processar_mensagem_personalidade(mensagem, user_id or None)
            except Exception:
                pass
            try:
                registrar_interacao_personalidade(mensagem)
            except Exception:
                pass
        if user_id:
            try:
                usuarios.registrar_interacao_usuario(user_id, mensagem)
            except Exception:
                pass
        return resposta


@app.get("/api/termos")
def obter_termos():
    return {"ok": True, "versao": termos.VERSAO_TERMOS, "documentos": termos.DOCUMENTOS}


@app.post("/api/auth/login")
def auth_login(req: LoginRequest):
    usuario = usuarios.autenticar(req.username, req.password)
    if not usuario:
        raise HTTPException(status_code=401, detail="Usuário ou senha inválidos.")
    if req.aceite_termos:
        usuario = usuarios.registrar_aceite_termos(
            str(usuario["id"]), req.versao_termos or termos.VERSAO_TERMOS
        )
    sessao = _criar_sessao(str(usuario["id"]))
    return {"ok": True, "session": sessao, "usuario": _payload_usuario(usuario, proprio=True, sessao=sessao)}


@app.post("/api/auth/registrar")
def auth_registrar(
    req: RegistroContaRequest,
    request: Request,
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
):
    if not _registro_autorizado(request, req.token_servidor, x_token, x_alfred_token):
        raise HTTPException(status_code=401, detail="Criar conta fora deste computador exige o token do servidor.")
    try:
        criado = usuarios.criar_usuario(
            req.username,
            req.password,
            req.display_name,
            papel="user",
            bio=req.bio,
            avatar=req.avatar,
            aceite_termos=req.aceite_termos,
            versao_termos=req.versao_termos or termos.VERSAO_TERMOS,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    sessao = _criar_sessao(str(criado["id"]))
    return {"ok": True, "session": sessao, "usuario": _payload_usuario(criado, proprio=True, sessao=sessao)}


@app.post("/api/auth/logout")
def auth_logout(x_alfred_session: str | None = Header(default=None)):
    _remover_sessao(str(x_alfred_session or "").strip())
    return {"ok": True}


@app.get("/api/auth/sessao")
def auth_sessao(
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    usuario = _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    if not usuario:
        if x_alfred_session:
            raise HTTPException(status_code=401, detail="Sessão inválida ou expirada.")
        return {"ok": True, "usuario": None, "legado": True}
    return {
        "ok": True,
        "usuario": _payload_usuario(usuario, proprio=True, sessao=str(x_alfred_session or "")),
    }


@app.get("/api/auth/perfis")
def auth_perfis():
    return {"ok": True, "perfis": usuarios.listar_publicos()}


@app.post("/api/auth/retornar")
def auth_retornar(x_alfred_session: str | None = Header(default=None)):
    sessao = str(x_alfred_session or "").strip()
    meta = _meta_sessao(sessao)
    if not meta:
        raise HTTPException(status_code=401, detail="Sessão inválida ou expirada.")
    admin_id = str(meta.get("retorno_admin") or "")
    if not admin_id:
        raise HTTPException(status_code=400, detail="Nenhum perfil administrativo para retornar.")
    admin = usuarios.obter_usuario(admin_id)
    if not admin or admin.get("role") != "admin":
        raise HTTPException(status_code=401, detail="Perfil administrativo indisponível.")
    with _SESSOES_LOCK:
        _garantir_sessoes_carregadas()
        meta["user_id"] = admin_id
        meta["retorno_admin"] = ""
        meta["expira_em"] = _agora_ts() + _SESSAO_TTL_S
        _salvar_sessoes()
    return {"ok": True, "usuario": _payload_usuario(admin, proprio=True, sessao=sessao)}


@app.get("/api/usuarios/me")
def usuario_me(
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    usuario = _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    if not usuario:
        raise HTTPException(status_code=401, detail="Faça login para acessar o perfil.")
    return {"ok": True, "usuario": _payload_usuario(usuario, proprio=True, sessao=str(x_alfred_session or ""))}


@app.post("/api/usuarios/me/perfil")
def atualizar_meu_perfil(
    req: PerfilUpdateRequest,
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    usuario = _exigir_login(_validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session))
    nova_senha = (req.nova_senha or "").strip()
    novo_username = (req.username or "").strip()
    if nova_senha or novo_username:
        if not usuarios.verificar_senha(req.senha_atual or "", usuario):
            raise HTTPException(status_code=400, detail="Senha atual incorreta.")
    try:
        atualizado = usuarios.atualizar_perfil(
            str(usuario["id"]),
            username=novo_username or None,
            display_name=req.display_name,
            bio=req.bio,
            avatar=req.avatar,
            nova_senha=nova_senha or None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if req.display_name is not None:
        try:
            from personalidade import sincronizar_perfil_usuario
            sincronizar_perfil_usuario(str(atualizado["id"]), str(atualizado.get("display_name") or ""))
        except Exception:
            pass
    if nova_senha:
        _invalidar_sessoes_usuario(str(atualizado["id"]), exceto=str(x_alfred_session or "").strip())
    return {"ok": True, "usuario": _payload_usuario(atualizado, proprio=True, sessao=str(x_alfred_session or ""))}


@app.post("/api/usuarios/me/tour")
def concluir_tour_usuario(
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    usuario = _exigir_login(_validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session))
    atualizado = usuarios.marcar_tour_concluido(str(usuario["id"]))
    return {"ok": True, "usuario": _payload_usuario(atualizado, proprio=True, sessao=str(x_alfred_session or ""))}


@app.post("/api/usuarios/me/token")
def regenerar_meu_token(
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    usuario = _exigir_login(_validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session))
    token = usuarios.regenerar_token(str(usuario["id"]))
    return {"ok": True, "token": token}


@app.post("/api/usuarios/me/excluir")
def excluir_minha_conta(
    req: ExcluirContaRequest,
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    usuario = _exigir_login(_validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session))
    if usuario.get("role") == "admin":
        raise HTTPException(status_code=400, detail="A conta administrativa não pode ser excluída.")
    if not usuarios.verificar_senha(req.senha or "", usuario):
        raise HTTPException(status_code=400, detail="Senha atual incorreta.")
    uid = str(usuario["id"])
    if not usuarios.remover_usuario(uid):
        raise HTTPException(status_code=404, detail="Usuário não encontrado.")
    _invalidar_sessoes_usuario(uid)
    return {"ok": True}


@app.get("/api/usuarios")
def listar_usuarios_api(
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    usuario = _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    _exigir_admin(usuario)
    lista = [usuarios.dados_publicos(u) for u in usuarios.listar_usuarios(incluir_admin=False)]
    return {"ok": True, "usuarios": [u for u in lista if u]}


@app.post("/api/usuarios")
def criar_usuario_api(
    req: UsuarioCreateRequest,
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    usuario = _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    _exigir_admin(usuario)
    try:
        criado = usuarios.criar_usuario(
            req.username,
            req.password,
            req.display_name,
            papel="user",
            bio=req.bio,
            avatar=req.avatar,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "usuario": usuarios.dados_publicos(criado)}


@app.post("/api/usuarios/{user_id}/entrar")
def trocar_perfil_admin(
    user_id: str,
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    usuario = _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    _exigir_admin(usuario)
    alvo = usuarios.obter_usuario(user_id)
    if not alvo:
        raise HTTPException(status_code=404, detail="Usuário não encontrado.")
    if alvo.get("role") == "admin":
        raise HTTPException(status_code=400, detail="Não é possível alternar para esta conta.")
    admin_id = str(usuario.get("id") or "") if usuario else ""
    sessao = _criar_sessao(str(alvo["id"]), retorno_admin=admin_id)
    return {"ok": True, "session": sessao, "usuario": _payload_usuario(alvo, proprio=True, sessao=sessao)}


@app.post("/api/usuarios/{user_id}/remover")
def remover_usuario_api(
    user_id: str,
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    usuario = _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    _exigir_admin(usuario)
    alvo = usuarios.obter_usuario(user_id)
    if not alvo:
        raise HTTPException(status_code=404, detail="Usuário não encontrado.")
    if alvo.get("role") == "admin":
        raise HTTPException(status_code=400, detail="A conta administrativa não pode ser removida.")
    if not usuarios.remover_usuario(user_id):
        raise HTTPException(status_code=404, detail="Usuário não encontrado.")
    _invalidar_sessoes_usuario(user_id)
    return {"ok": True}


NO_CACHE_HEADERS = {
    "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
    "Pragma": "no-cache",
    "Expires": "0",
}


@app.get("/", response_class=HTMLResponse)
@app.get("/app", response_class=HTMLResponse)
@app.get("/hud", response_class=HTMLResponse)
def index():
    idx = _encontrar_index_html()
    if idx is not None:
        return FileResponse(str(idx), media_type="text/html", headers=NO_CACHE_HEADERS)
    return HTMLResponse("<h1>NETRUNNER OS v13.0 // index.html não encontrado</h1>", status_code=404, headers=NO_CACHE_HEADERS)


@app.get("/sw.js")
@app.get("/web/sw.js")
def service_worker():
    return HTMLResponse(
        "self.addEventListener('install', () => self.skipWaiting()); "
        "self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));",
        media_type="application/javascript",
        headers=NO_CACHE_HEADERS,
    )


def _servir_icone(caminho: Path, media_type: str):
    if not caminho.exists() or not caminho.is_file():
        raise HTTPException(status_code=404, detail="Ícone não encontrado.")
    return FileResponse(str(caminho), media_type=media_type, headers=NO_CACHE_HEADERS)


@app.get("/manifest.json")
@app.get("/web/manifest.json")
def web_manifest():
    return _servir_icone(PASTA_WEB / "manifest.json", "application/manifest+json")


@app.get("/favicon.ico")
def favicon_ico():
    return _servir_icone(PASTA_RECURSOS / "alfred.ico", "image/x-icon")


@app.get("/favicon.png")
def favicon_png():
    return _servir_icone(PASTA_ICONES_WEB / "icon-192.png", "image/png")


@app.get("/apple-touch-icon.png")
@app.get("/apple-touch-icon-precomposed.png")
def apple_touch_icon():
    return _servir_icone(PASTA_ICONES_WEB / "apple-touch-icon.png", "image/png")


@app.get("/icons/icon-192.png")
def icon_192():
    return _servir_icone(PASTA_ICONES_WEB / "icon-192.png", "image/png")


@app.get("/icons/icon-512.png")
def icon_512():
    return _servir_icone(PASTA_ICONES_WEB / "icon-512.png", "image/png")


@app.get("/temas/{arquivo}")
def tema_preview(arquivo: str):
    nome = str(arquivo or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9_]+\.jpg", nome):
        raise HTTPException(status_code=404, detail="Prévia de tema não encontrada.")
    for base in (PASTA_RECURSOS / "temas", PASTA_WEB / "temas"):
        caminho = base / nome
        if caminho.exists() and caminho.is_file():
            return _servir_icone(caminho, "image/jpeg")
    raise HTTPException(status_code=404, detail="Prévia de tema não encontrada.")


@app.get("/health")
@app.get("/api/ping")
def health(
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    return {
        "status": "online",
        "agente": "ALFRED",
        "versao": "A.L.F.R.E.D. v13.0",
        "autenticacao": bool(API_TOKEN),
        "boot_id": BOOT_ID,
        "ultima_atualizacao_pc": ULTIMA_ATUALIZACAO_PC,
        "hora_host": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
    }




@app.get("/api/tools")
def listar_ferramentas(
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    return {"ok": True, "total": len(TOOL_REGISTRY.names()), "ferramentas": TOOL_REGISTRY.all_descriptions()}


@app.get("/api/observabilidade")
def obter_observabilidade(
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    instancia = getattr(mod_alfred, "_INSTANCIA_APP", None) if mod_alfred else None
    if instancia is not None and hasattr(instancia, "runtime"):
        snap = instancia.runtime.snapshot()
    else:
        snap = {"state": "server_only"}
    snap["sandbox"] = capacidades_sandbox()
    return {"ok": True, "runtime": snap}

@app.get("/api/estado-vivo")
def estado_vivo(
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    usuario = _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    instancia = getattr(mod_alfred, "_INSTANCIA_APP", None) if mod_alfred else None
    pc_ui_ativa = False
    if instancia is not None:
        try:
            pc_ui_ativa = bool(instancia.winfo_exists())
        except Exception:
            pc_ui_ativa = False

    fila_contadores = {"total": 0, "chat_rapido": 0, "programacao": 0, "pesquisa": 0}
    if instancia is not None and hasattr(instancia, "orquestrador"):
        try:
            fila_contadores = instancia.orquestrador.contar_ativas()
        except Exception:
            pass

    prazos = banco_alfred.db_listar_prazos()
    db_itens = banco_alfred.db_listar_aprendizados_ia(limite=200)
    notas = _anotacoes_do_usuario(usuario)
    evento_pc = _ler_json_seguro(ESTADO_PC_FILE, {})

    return {
        "ok": True,
        "boot_id": BOOT_ID,
        "pc_ui_ativa": pc_ui_ativa,
        "ultima_atualizacao_pc": ULTIMA_ATUALIZACAO_PC,
        "arquivo_alterado": ARQUIVO_ALTERADO_RECENTE,
        "fila": fila_contadores,
        "contagens": {
            "prazos": len(prazos),
            "database": len(db_itens),
            "anotacoes": len(notas),
        },
        "evento_pc": evento_pc,
        "usuario": _payload_usuario(usuario, sessao=str(x_alfred_session or "")),
        "hora_host": datetime.now().strftime("%H:%M:%S"),
    }


@app.post("/comando")
@app.post("/api/chat")
def executar_comando(
    req: ComandoRequest,
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    usuario = _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    _registrar_acao_live("CELULAR", "CHAT", req.mensagem[:120])
    try:
        resposta = _chamar_responder_alfred(req.mensagem, timeout=req.timeout, usuario=usuario)
        return {"ok": True, "resposta": resposta}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/atividade")
def atividade_alfred(
    req: AtividadeRequest,
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    from nucleo.status_alfred import classificar_solicitacao, detalhe_atividade, sequencia_atividade
    mensagem = (req.mensagem or "")[:500]
    return {
        "ok": True,
        "categoria": classificar_solicitacao(mensagem),
        "detalhe": detalhe_atividade(mensagem),
        "frases": sequencia_atividade(mensagem),
    }


@app.post("/api/atalho/{acao}")
def executar_atalho(
    acao: str,
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    usuario = _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    cmd = acao.strip().lower()
    _registrar_acao_live("CELULAR", "ATALHO", cmd.upper())
    instancia = getattr(mod_alfred, "_INSTANCIA_APP", None) if mod_alfred else None
    try:
        if cmd == "status":
            resp = _chamar_responder_alfred("Relatório rápido de status do sistema e tarefas ativas.", timeout=35.0, usuario=usuario)
            return {"ok": True, "resposta": resp}
        if cmd == "estudar":
            if instancia is not None and getattr(instancia, "motor", None):
                instancia.motor.disparar_agora()
                return {"ok": True, "resposta": "[PESQUISA AUTÔNOMA] Ciclo disparado no PC."}
            resp = _chamar_responder_alfred("Faça uma pesquisa autônoma rápida sobre Python e salve resumo.", timeout=45.0, usuario=usuario)
            return {"ok": True, "resposta": resp}
        if cmd == "spotify":
            if os.name == "nt":
                os.system("start spotify:")
            else:
                subprocess.Popen(["spotify"])
            return {"ok": True, "resposta": "[SPOTIFY] Aberto no PC."}
        if cmd == "vscode":
            if os.name == "nt":
                os.system("start code")
            else:
                subprocess.Popen(["code"])
            return {"ok": True, "resposta": "[VS CODE] Aberto no PC."}
        raise HTTPException(status_code=404, detail=f"Atalho '{acao}' não reconhecido.")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/prazos")
def listar_prazos(
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    return {"ok": True, "prazos": banco_alfred.db_listar_prazos()}


@app.post("/api/prazos")
def criar_prazo(
    req: PrazoRequest,
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    _registrar_acao_live("CELULAR", "PRAZO", req.titulo)
    instancia = getattr(mod_alfred, "_INSTANCIA_APP", None) if mod_alfred else None
    if tempo_alfred is not None and hasattr(tempo_alfred, "registrar_pedido_com_prazo"):
        tempo_alfred.registrar_pedido_com_prazo(
            titulo=req.titulo,
            minutos_prazo=req.minutos,
            prioridade=req.prioridade,
            observacao=req.observacao,
            prompt=req.prompt or req.titulo,
            tipo=req.tipo or "missao",
        )
    else:
        from datetime import timedelta
        alvo = datetime.now() + timedelta(minutes=req.minutos)
        banco_alfred.db_inserir_prazo(
            titulo=req.titulo,
            prazo_alvo_iso=alvo.isoformat(),
            prazo_formatado=alvo.strftime("%d/%m/%Y %H:%M"),
            prioridade=req.prioridade,
            observacao=req.observacao,
        )
    if instancia is not None:
        try:
            instancia.after(0, instancia.atualizar_prazos_ui)
        except Exception:
            pass
    return {"ok": True, "mensagem": f"Missão '{req.titulo}' registrada no PC."}


@app.post("/api/prazos/{prazo_id}/cancelar")
def cancelar_prazo(
    prazo_id: int,
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    ok = banco_alfred.db_cancelar_prazo(prazo_id)
    return {"ok": ok, "mensagem": "Missão cancelada." if ok else "Missão não encontrada ou já finalizada."}


@app.post("/api/prazos/{prazo_id}/concluir")
def concluir_prazo_manual(
    prazo_id: int,
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    ok = banco_alfred.db_concluir_prazo(prazo_id, resultado_final="Concluída manualmente pelo usuário.", no_prazo=True)
    return {"ok": ok, "mensagem": "Missão concluída." if ok else "Missão não encontrada."}


@app.get("/api/multitarefa")
def status_multitarefa(
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    instancia = getattr(mod_alfred, "_INSTANCIA_APP", None) if mod_alfred else None
    if instancia is not None and hasattr(instancia, "orquestrador"):
        orq = instancia.orquestrador
        return {
            "ok": True,
            "contadores": orq.contar_ativas(),
            "tarefas": orq.listar_tarefas(),
        }
    return {
        "ok": True,
        "contadores": {"total": 0, "chat_rapido": 0, "programacao": 0, "pesquisa": 0},
        "tarefas": [],
    }


@app.get("/api/patches")
def listar_patches(
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    patches = []
    for db_file in (DB_MEMORIA, DB_PRINCIPAL):
        conn = _conectar(db_file)
        if not conn:
            continue
        try:
            tabelas = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "sugestoes_atualizacao" in tabelas:
                rows = conn.execute("SELECT * FROM sugestoes_atualizacao ORDER BY id DESC LIMIT 40").fetchall()
                patches.extend([dict(r) for r in rows])
        finally:
            conn.close()
    return {"ok": True, "patches": patches}


@app.post("/api/patches/{patch_id}/{acao}")
def acao_patch(
    patch_id: int,
    acao: str,
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    _registrar_acao_live("CELULAR", f"PATCH_{acao.upper()}", f"#{patch_id}")
    if acao == "aplicar":
        return ferramentas_alfred.implementar_sugestao_aceita(patch_id)
    if acao == "rejeitar":
        ok = ferramentas_alfred.atualizar_status_sugestao(patch_id, "rejeitada")
        return {"ok": ok, "mensagem": f"Patch #{patch_id} rejeitado." if ok else "Patch não encontrado."}
    raise HTTPException(status_code=400, detail="Ação inválida.")


@app.get("/api/database")
def consultar_database(
    busca: str = Query(default=""),
    categoria: str = Query(default="Todas"),
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    try:
        banco_alfred.db_sincronizar_aprendizados_legados(str(PASTA_BASE))
    except Exception:
        pass
    itens = banco_alfred.db_listar_aprendizados_ia(categoria=categoria, busca=busca, limite=80)
    return {"ok": True, "itens": itens}


@app.post("/api/database")
def inserir_database(
    req: DatabaseRegistroRequest,
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    _registrar_acao_live("CELULAR", "DB_INSERT", req.titulo)
    banco_alfred.inicializar_banco(str(DB_PRINCIPAL))
    banco_alfred.db_inserir_aprendizado_ia(
        titulo=req.titulo,
        resumo_ia=req.conteudo[:220],
        conteudo_completo=req.conteudo,
        origem="Celular Live Sync",
        categoria_ia=req.categoria or "Geral",
    )
    return {"ok": True, "mensagem": "Salvo no SQLite do PC (alfred.db)."}


@app.get("/api/memoria")
def obter_memoria(
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    usuario = _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    anotacoes = _anotacoes_do_usuario(usuario)
    pensamentos = _pensamentos_do_usuario(usuario)
    fatos = _fatos_do_usuario(usuario)
    item_usuario = _payload_usuario(usuario)
    return {
        "ok": True,
        "usuario_id": item_usuario.get("id") if item_usuario else None,
        "anotacoes": list(reversed(anotacoes[-30:])),
        "pensamentos": list(reversed(pensamentos[-30:])),
        "fatos": list(reversed(fatos[-25:])) if isinstance(fatos, list) else [],
    }


@app.post("/api/anotacoes")
def criar_anotacao_remota(
    req: AnotacaoRequest,
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    usuario = _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    _registrar_acao_live("CELULAR", "NOTA", req.titulo)
    item = _salvar_anotacao_do_usuario(usuario, req.titulo, req.conteudo, req.categoria)
    if usuario is None:
        instancia = getattr(mod_alfred, "_INSTANCIA_APP", None) if mod_alfred else None
        if instancia is not None:
            try:
                instancia.after(0, instancia.atualizar_memoria_ui)
            except Exception:
                pass
    return {"ok": True, "item": item}


@app.get("/api/notificacoes")
def obter_notificacoes_e_logs(
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    notifs = banco_alfred.db_listar_notificacoes(limite=35)
    logs = ferramentas_alfred.carregar_log(40)
    return {"ok": True, "notificacoes": notifs, "logs": logs}




_VOICE_ENGINE = None

def _voice_engine():
    global _VOICE_ENGINE
    if _VOICE_ENGINE is None:
        from voz_alfred import AlfredVoice
        _VOICE_ENGINE = AlfredVoice()
    return _VOICE_ENGINE


@app.post("/api/voice/chat")
def voice_chat(
    audio: UploadFile = File(...),
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    usuario = _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    content_type = (audio.content_type or "").lower()
    if content_type and not (content_type.startswith("audio/") or "webm" in content_type):
        raise HTTPException(status_code=415, detail="Formato de áudio não suportado.")
    dados = audio.file.read(8 * 1024 * 1024 + 1)
    if len(dados) > 8 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Áudio excede o limite de 8 MB.")
    try:
        suffix = ".webm" if "webm" in content_type else ".wav"
        engine = _voice_engine()
        stt = engine.transcrever_audio(dados, suffix=suffix)
        texto = (stt.get("texto") or "").strip()
        if not texto:
            return {"ok": True, "texto": "", "resposta": "Não consegui identificar fala no áudio.", "audio_base64": ""}
        t0 = time.perf_counter()
        resposta = _chamar_responder_alfred(texto, timeout=90.0, usuario=usuario)
        audio_out = engine.sintetizar_base64(resposta)
        return {
            "ok": True,
            "texto": texto,
            "resposta": resposta,
            "audio_base64": audio_out,
            "tempo_resposta": round(time.perf_counter() - t0, 3),
            "stt": stt,
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Falha no pipeline de voz: {exc}") from exc


@app.get("/api/voice/status")
def status_voice_call(
    x_token: str | None = Header(default=None),
    x_alfred_token: str | None = Header(default=None),
    x_alfred_session: str | None = Header(default=None),
):
    _validar_token(x_token=x_token, x_alfred_token=x_alfred_token, x_alfred_session=x_alfred_session)
    return ferramentas_alfred.preparar_voice_call_sessao(canal="api_voice_call", idioma="pt-BR")

if __name__ == "__main__":
    uvicorn.run(app, host=SERVER_HOST, port=SERVER_PORT, reload=False, log_level="warning")
