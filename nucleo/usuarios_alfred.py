"""Contas locais, perfis e sessões de usuário do ALFRED.

Os dados ficam em `dados/runtime/usuarios/` (ignorado pelo Git), com senhas
armazenadas apenas como hash PBKDF2. O administrador é provisionado localmente
via bootstrap/env e nunca é listado nas APIs públicas.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any

import caminhos_alfred as _cam

PASTA_USUARIOS = _cam.PASTA_RUNTIME / "usuarios"
ARQUIVO_USUARIOS = PASTA_USUARIOS / "usuarios.json"
ITERACOES_SENHA = 180_000
_TAMANHO_MAX_AVATAR = 350_000

_USUARIO_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,31}$")
_AVATAR_RE = re.compile(r"^data:image/(png|jpeg|jpg|webp|gif);base64,[A-Za-z0-9+/=\s]+$", re.I)
_LOCK = threading.RLock()


def _agora_iso() -> str:
    return datetime.now().strftime("%d/%m/%Y %H:%M:%S")


def _normalizar_texto(valor: str) -> str:
    base = unicodedata.normalize("NFKD", str(valor or ""))
    return "".join(ch for ch in base if not unicodedata.combining(ch))


def normalizar_username(username: str) -> str:
    return re.sub(r"\s+", "", _normalizar_texto(username).lower()).strip()


def _hash_username(username: str) -> str:
    return hashlib.sha256(normalizar_username(username).encode("utf-8")).hexdigest()


def normalizar_token(token: str) -> str:
    base = _normalizar_texto(token).lower().strip()
    base = re.sub(r"^token(?:\s*[:=]\s*|\s+)", "", base)
    return re.sub(r"[^a-z0-9]+", "-", base).strip("-")


def _hash_senha(senha: str, salt_hex: str, iteracoes: int = ITERACOES_SENHA) -> str:
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        str(senha or "").encode("utf-8"),
        bytes.fromhex(salt_hex),
        int(iteracoes),
    )
    return dk.hex()


def verificar_senha(senha: str, usuario: dict[str, Any]) -> bool:
    try:
        esperado = str(usuario.get("password_hash") or "")
        obtido = _hash_senha(senha, str(usuario.get("salt") or ""), int(usuario.get("iteracoes") or ITERACOES_SENHA))
        return bool(esperado) and hmac.compare_digest(esperado, obtido)
    except Exception:
        return False


def _sanitizar_texto(valor: str, limite: int) -> str:
    txt = str(valor or "")
    txt = "".join(ch for ch in txt if ch in "\n\t" or ord(ch) >= 32)
    return txt.strip()[:limite]


def validar_username(username: str) -> str:
    norm = normalizar_username(username)
    if not _USUARIO_RE.fullmatch(norm):
        raise ValueError("Nome de usuário inválido: use 3 a 32 caracteres entre letras minúsculas, números, ponto, hífen ou sublinhado.")
    return norm


def validar_senha(senha: str) -> str:
    txt = str(senha or "")
    if len(txt) < 6:
        raise ValueError("A senha deve ter pelo menos 6 caracteres.")
    if len(txt) > 200:
        raise ValueError("A senha é longa demais.")
    return txt


def validar_display_name(nome: str) -> str:
    txt = _sanitizar_texto(nome, 60)
    if not txt:
        raise ValueError("Informe um nome de exibição.")
    return txt


def validar_avatar(data_url: str) -> str:
    txt = str(data_url or "").strip()
    if not txt:
        return ""
    if len(txt) > _TAMANHO_MAX_AVATAR:
        raise ValueError("A foto de perfil é grande demais (limite ~256 KB).")
    if not _AVATAR_RE.fullmatch(txt):
        raise ValueError("Formato de imagem inválido. Use PNG, JPG, WEBP ou GIF.")
    try:
        bruto = re.sub(r"\s+", "", txt.split(",", 1)[1])
        base64.b64decode(bruto, validate=True)
    except Exception as exc:
        raise ValueError("Imagem de perfil inválida.") from exc
    return txt


def _pasta_segura() -> Path:
    pasta = Path(PASTA_USUARIOS)
    pasta.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(pasta, 0o700)
    except OSError:
        pass
    return pasta


def pasta_usuario(user_id: str) -> Path:
    uid = re.sub(r"[^a-zA-Z0-9_-]", "", str(user_id or ""))
    if not uid:
        raise ValueError("ID de usuário inválido.")
    pasta = _pasta_segura() / uid
    pasta.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(pasta, 0o700)
    except OSError:
        pass
    return pasta


def _ler_json(caminho: Path, padrao: Any) -> Any:
    try:
        if caminho.exists():
            return json.loads(caminho.read_text(encoding="utf-8"))
    except Exception:
        pass
    return padrao


def _escrever_json_privado(caminho: Path, dados: Any) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    tmp = caminho.with_name(f".{caminho.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, caminho)
    try:
        os.chmod(caminho, 0o600)
    except OSError:
        pass


def _token_usuario_valido(token: str) -> bool:
    try:
        from server_controller import _token_parece_palavras

        return bool(_token_parece_palavras(token))
    except Exception:
        partes = normalizar_token(token).split("-")
        return len(partes) == 3 and all(len(parte) >= 3 for parte in partes)


def _carregar_banco() -> dict[str, Any]:
    dados = _ler_json(Path(ARQUIVO_USUARIOS), {"versao": 1, "usuarios": []})
    if not isinstance(dados, dict) or not isinstance(dados.get("usuarios"), list):
        return {"versao": 1, "usuarios": []}
    alterado = False
    for usuario in dados["usuarios"]:
        if isinstance(usuario, dict) and not _token_usuario_valido(str(usuario.get("token") or "")):
            usuario["token"] = gerar_token_usuario()
            usuario["atualizado_em"] = _agora_iso()
            alterado = True
    if alterado:
        try:
            _salvar_banco(dados)
        except Exception:
            pass
    return dados


def _salvar_banco(dados: dict[str, Any]) -> None:
    _pasta_segura()
    _escrever_json_privado(Path(ARQUIVO_USUARIOS), dados)


def gerar_token_usuario() -> str:
    from server_controller import PALAVRAS_TOKEN

    rng = secrets.SystemRandom()
    return "-".join(rng.sample(list(PALAVRAS_TOKEN), 3))


def _publico(usuario: dict[str, Any], *, proprio: bool = False) -> dict[str, Any]:
    admin = usuario.get("role") == "admin"
    dados = {
        "id": usuario.get("id", ""),
        "display_name": usuario.get("display_name", ""),
        "bio": usuario.get("bio", ""),
        "avatar": usuario.get("avatar", ""),
        "role": usuario.get("role", "user"),
        "is_admin": admin,
        "criado_em": usuario.get("criado_em", ""),
        "tour_concluido": bool(usuario.get("tour_concluido", True)),
        "termos_versao": usuario.get("termos_versao", ""),
        "termos_aceitos_em": usuario.get("termos_aceitos_em", ""),
    }
    if not admin:
        dados["username"] = usuario.get("username", "")
    if proprio:
        dados["token_servidor"] = usuario.get("token", "")
    return dados


def listar_usuarios(incluir_admin: bool = False) -> list[dict[str, Any]]:
    with _LOCK:
        usuarios = list(_carregar_banco().get("usuarios", []))
    if not incluir_admin:
        usuarios = [u for u in usuarios if u.get("role") != "admin"]
    return usuarios


def listar_publicos() -> list[dict[str, Any]]:
    return [
        {
            "id": u.get("id", ""),
            "username": u.get("username", ""),
            "display_name": u.get("display_name", ""),
            "avatar": u.get("avatar", ""),
        }
        for u in listar_usuarios(incluir_admin=False)
    ]


def obter_usuario(user_id: str) -> dict[str, Any] | None:
    uid = str(user_id or "")
    if not uid:
        return None
    for usuario in listar_usuarios(incluir_admin=True):
        if usuario.get("id") == uid:
            return dict(usuario)
    return None


def obter_admin() -> dict[str, Any] | None:
    for usuario in listar_usuarios(incluir_admin=True):
        if usuario.get("role") == "admin":
            return dict(usuario)
    return None


def criar_usuario(
    username: str,
    senha: str,
    display_name: str,
    *,
    papel: str = "user",
    bio: str = "",
    avatar: str = "",
    aceite_termos: bool = False,
    versao_termos: str = "",
) -> dict[str, Any]:
    user_norm = validar_username(username)
    senha_ok = validar_senha(senha)
    nome_ok = validar_display_name(display_name)
    avatar_ok = validar_avatar(avatar)
    bio_ok = _sanitizar_texto(bio, 800)
    role = "admin" if str(papel).lower() == "admin" else "user"
    user_hash = _hash_username(user_norm)
    with _LOCK:
        banco = _carregar_banco()
        usuarios = banco.setdefault("usuarios", [])
        if any(u.get("username_hash") == user_hash for u in usuarios):
            raise ValueError("Esse nome de usuário já existe.")
        if role == "admin" and any(u.get("role") == "admin" for u in usuarios):
            raise ValueError("Já existe uma conta de administrador local.")
        salt = secrets.token_hex(16)
        agora = _agora_iso()
        registro: dict[str, Any] = {
            "id": secrets.token_hex(8),
            "username_hash": user_hash,
            "display_name": nome_ok,
            "password_hash": _hash_senha(senha_ok, salt),
            "salt": salt,
            "iteracoes": ITERACOES_SENHA,
            "role": role,
            "bio": bio_ok,
            "avatar": avatar_ok,
            "token": gerar_token_usuario(),
            "criado_em": agora,
            "atualizado_em": agora,
            "tour_concluido": False,
            "termos_versao": str(versao_termos or "") if aceite_termos else "",
            "termos_aceitos_em": agora if aceite_termos else "",
        }
        if role != "admin":
            registro["username"] = user_norm
        usuarios.append(registro)
        _salvar_banco(banco)
        pasta_usuario(registro["id"])
        return dict(registro)


def registrar_aceite_termos(user_id: str, versao: str = "") -> dict[str, Any]:
    uid = str(user_id or "")
    with _LOCK:
        banco = _carregar_banco()
        for usuario in banco.get("usuarios", []):
            if usuario.get("id") == uid:
                agora = _agora_iso()
                usuario["termos_versao"] = str(versao or "")
                usuario["termos_aceitos_em"] = agora
                usuario["atualizado_em"] = agora
                _salvar_banco(banco)
                return dict(usuario)
    raise KeyError("Usuário não encontrado.")


def marcar_tour_concluido(user_id: str) -> dict[str, Any]:
    uid = str(user_id or "")
    with _LOCK:
        banco = _carregar_banco()
        for usuario in banco.get("usuarios", []):
            if usuario.get("id") == uid:
                usuario["tour_concluido"] = True
                usuario["atualizado_em"] = _agora_iso()
                _salvar_banco(banco)
                return dict(usuario)
    raise KeyError("Usuário não encontrado.")


def autenticar(username: str, senha: str) -> dict[str, Any] | None:
    alvo_hash = _hash_username(username)
    usuario = None
    for item in listar_usuarios(incluir_admin=True):
        if hmac.compare_digest(str(item.get("username_hash") or ""), alvo_hash):
            usuario = item
            break
    if usuario is None:
        _hash_senha(senha, "00" * 16)
        return None
    if not verificar_senha(senha, usuario):
        return None
    return usuario


def autenticar_token(token: str) -> dict[str, Any] | None:
    recebido = normalizar_token(token)
    if not recebido:
        return None
    for usuario in listar_usuarios(incluir_admin=True):
        salvo = normalizar_token(str(usuario.get("token") or ""))
        if salvo and hmac.compare_digest(recebido, salvo):
            return usuario
    return None


def obter_token_usuario(user_id: str) -> str:
    usuario = obter_usuario(user_id)
    return str((usuario or {}).get("token") or "")


def regenerar_token(user_id: str) -> str:
    with _LOCK:
        banco = _carregar_banco()
        for usuario in banco.get("usuarios", []):
            if usuario.get("id") == user_id:
                usuario["token"] = gerar_token_usuario()
                usuario["atualizado_em"] = _agora_iso()
                _salvar_banco(banco)
                return str(usuario["token"])
    raise KeyError("Usuário não encontrado.")


def atualizar_perfil(
    user_id: str,
    *,
    username: str | None = None,
    display_name: str | None = None,
    bio: str | None = None,
    avatar: str | None = None,
    nova_senha: str | None = None,
) -> dict[str, Any]:
    with _LOCK:
        banco = _carregar_banco()
        usuarios = banco.get("usuarios", [])
        for usuario in usuarios:
            if usuario.get("id") != user_id:
                continue
            if username is not None:
                login_ok = validar_username(username)
                login_hash = _hash_username(login_ok)
                for outro in usuarios:
                    if outro is usuario:
                        continue
                    if hmac.compare_digest(str(outro.get("username_hash") or ""), login_hash):
                        raise ValueError("Esse nome de usuário já existe.")
                usuario["username_hash"] = login_hash
                if usuario.get("role") == "admin":
                    usuario.pop("username", None)
                else:
                    usuario["username"] = login_ok
            if display_name is not None:
                usuario["display_name"] = validar_display_name(display_name)
            if bio is not None:
                usuario["bio"] = _sanitizar_texto(bio, 800)
            if avatar is not None:
                usuario["avatar"] = validar_avatar(avatar)
            if nova_senha:
                senha_ok = validar_senha(nova_senha)
                salt = secrets.token_hex(16)
                usuario["salt"] = salt
                usuario["iteracoes"] = ITERACOES_SENHA
                usuario["password_hash"] = _hash_senha(senha_ok, salt)
            usuario["atualizado_em"] = _agora_iso()
            _salvar_banco(banco)
            return dict(usuario)
    raise KeyError("Usuário não encontrado.")


def remover_usuario(user_id: str) -> bool:
    with _LOCK:
        banco = _carregar_banco()
        antes = len(banco.get("usuarios", []))
        restantes = [
            u for u in banco.get("usuarios", [])
            if u.get("id") != user_id or u.get("role") == "admin"
        ]
        if len(restantes) == antes:
            return False
        banco["usuarios"] = restantes
        _salvar_banco(banco)
    try:
        import shutil
        alvo = pasta_usuario(user_id)
        if alvo.exists():
            shutil.rmtree(alvo)
    except Exception:
        pass
    return True


def dados_publicos(usuario: dict[str, Any] | None, *, proprio: bool = False) -> dict[str, Any] | None:
    if not usuario:
        return None
    return _publico(usuario, proprio=proprio)


def _arquivo_registros(user_id: str) -> Path:
    return pasta_usuario(user_id) / "registros.json"


def carregar_registros(user_id: str) -> dict[str, Any]:
    padrao = {"interacoes": 0, "topicos": [], "ultima_interacao": "", "preferencias": []}
    dados = _ler_json(_arquivo_registros(user_id), padrao)
    if not isinstance(dados, dict):
        return padrao
    dados.setdefault("interacoes", 0)
    dados.setdefault("topicos", [])
    dados.setdefault("ultima_interacao", "")
    dados.setdefault("preferencias", [])
    return dados


def registrar_interacao_usuario(user_id: str, mensagem: str) -> dict[str, Any]:
    if not user_id:
        return {}
    with _LOCK:
        dados = carregar_registros(user_id)
        dados["interacoes"] = int(dados.get("interacoes") or 0) + 1
        dados["ultima_interacao"] = _agora_iso()
        topico = re.sub(r"\s+", " ", str(mensagem or "").strip())[:120]
        if topico:
            topicos = [t for t in dados.get("topicos", []) if t != topico]
            topicos.append(topico)
            dados["topicos"] = topicos[-12:]
        _escrever_json_privado(_arquivo_registros(user_id), dados)
        return dados


def salvar_preferencia_usuario(user_id: str, preferencia: str) -> dict[str, Any]:
    pref = _sanitizar_texto(preferencia, 200)
    if not pref:
        raise ValueError("Preferência vazia.")
    with _LOCK:
        dados = carregar_registros(user_id)
        prefs = [p for p in dados.get("preferencias", []) if p != pref]
        prefs.append(pref)
        dados["preferencias"] = prefs[-15:]
        _escrever_json_privado(_arquivo_registros(user_id), dados)
        return dados


def _arquivo_anotacoes(user_id: str) -> Path:
    return pasta_usuario(user_id) / "anotacoes.json"


def _arquivo_pensamentos(user_id: str) -> Path:
    return pasta_usuario(user_id) / "pensamentos.json"


def _arquivo_fatos(user_id: str) -> Path:
    return pasta_usuario(user_id) / "fatos.json"


def _arquivo_legado(tipo: str) -> Path:
    dados = Path(PASTA_USUARIOS).resolve().parent.parent
    if tipo == "anotacoes":
        nomes = ("alfred_anotacoes.json", "anotacoes_alfred.json")
    else:
        nomes = ("alfred_pensamentos.json", "pensamentos_alfred.json")
    for nome in nomes:
        caminho = dados / nome
        if caminho.exists():
            return caminho
    return dados / nomes[0]


def _marcador_migracao(user_id: str, tipo: str) -> Path:
    return pasta_usuario(user_id) / f"migracao_legado_{tipo}.json"


def _chave_item(item: dict[str, Any]) -> tuple[str, str, str]:
    corpo = item.get("conteudo") if "conteudo" in item else item.get("detalhes")
    return (str(item.get("data") or ""), str(item.get("titulo") or ""), str(corpo or ""))


def _mesclar_legado(itens_usuario: list[Any], itens_legado: list[Any]) -> list[dict[str, Any]]:
    resultado = [dict(item) for item in itens_usuario if isinstance(item, dict)]
    vistos = {_chave_item(item) for item in resultado}
    ids = {int(item["id"]) for item in resultado if str(item.get("id", "")).isdigit()}
    proximo_id = max(ids, default=0) + 1
    for item in itens_legado:
        if not isinstance(item, dict):
            continue
        chave = _chave_item(item)
        if chave in vistos:
            continue
        novo = dict(item)
        bruto_id = str(novo.get("id", ""))
        if bruto_id.isdigit() and int(bruto_id) not in ids:
            identificador = int(bruto_id)
        else:
            identificador = proximo_id
        ids.add(identificador)
        proximo_id = max(proximo_id, identificador + 1)
        novo["id"] = identificador
        resultado.append(novo)
        vistos.add(chave)
    return resultado


def _migrar_legado_usuario(user_id: str, tipo: str) -> None:
    """Importa uma única vez os dados anteriores às contas para o perfil administrador."""
    uid = str(user_id or "")
    if not uid:
        return
    usuario = obter_usuario(uid)
    if not usuario or usuario.get("role") != "admin":
        return
    with _LOCK:
        marcador = _marcador_migracao(uid, tipo)
        if marcador.exists():
            return
        origem = _arquivo_legado(tipo)
        legado = _ler_json(origem, []) if origem.exists() else []
        if not isinstance(legado, list):
            legado = []
        if tipo == "anotacoes":
            alvo = _arquivo_anotacoes(uid)
            atual = _ler_json(alvo, [])
            atual = atual if isinstance(atual, list) else []
            combinado = _mesclar_legado(atual, legado)
            _escrever_json_privado(alvo, combinado[-500:])
        else:
            alvo = _arquivo_pensamentos(uid)
            atual = _ler_json(alvo, [])
            atual = atual if isinstance(atual, list) else []
            combinado = _mesclar_legado(atual, legado)
            _escrever_json_privado(alvo, combinado[-200:])
        _escrever_json_privado(
            marcador,
            {
                "concluida_em": _agora_iso(),
                "origem": origem.name,
                "itens_importados": max(0, len(combinado) - len(atual)),
                "total": len(combinado),
            },
        )


def carregar_anotacoes_usuario(user_id: str) -> list[dict[str, Any]]:
    _migrar_legado_usuario(user_id, "anotacoes")
    dados = _ler_json(_arquivo_anotacoes(user_id), [])
    return dados if isinstance(dados, list) else []


def salvar_anotacao_usuario(user_id: str, titulo: str, conteudo: str, categoria: str = "Geral") -> dict[str, Any]:
    with _LOCK:
        anotacoes = carregar_anotacoes_usuario(user_id)
        novo_id = max([int(a.get("id", 0)) for a in anotacoes if str(a.get("id", "")).isdigit()] + [0]) + 1
        item = {
            "id": novo_id,
            "data": _agora_iso(),
            "categoria": _sanitizar_texto(categoria, 60) or "Geral",
            "titulo": _sanitizar_texto(titulo, 160),
            "conteudo": _sanitizar_texto(conteudo, 4000),
        }
        anotacoes.append(item)
        _escrever_json_privado(_arquivo_anotacoes(user_id), anotacoes[-500:])
        return item


def carregar_pensamentos_usuario(user_id: str) -> list[dict[str, Any]]:
    _migrar_legado_usuario(user_id, "pensamentos")
    dados = _ler_json(_arquivo_pensamentos(user_id), [])
    return dados if isinstance(dados, list) else []


def salvar_pensamento_usuario(user_id: str, titulo: str, detalhes: str) -> dict[str, Any]:
    with _LOCK:
        pensamentos = carregar_pensamentos_usuario(user_id)
        ids = [int(p.get("id", 0)) for p in pensamentos if str(p.get("id", "")).isdigit()]
        item = {
            "id": max(ids + [0]) + 1,
            "data": _agora_iso(),
            "titulo": _sanitizar_texto(titulo, 160),
            "detalhes": _sanitizar_texto(detalhes, 6000),
        }
        pensamentos.append(item)
        _escrever_json_privado(_arquivo_pensamentos(user_id), pensamentos[-200:])
        return item


def carregar_fatos_usuario(user_id: str) -> list[Any]:
    dados = _ler_json(_arquivo_fatos(user_id), [])
    return dados if isinstance(dados, list) else []


def diretriz_perfil_usuario(user_id: str) -> str:
    usuario = obter_usuario(user_id)
    if not usuario:
        return ""
    nome = _sanitizar_texto(usuario.get("display_name", ""), 60) or "Usuário"
    bio = _sanitizar_texto(usuario.get("bio", ""), 800)
    linhas = [
        "PERFIL DO USUÁRIO LOGADO (use para adaptar tom, tratamento e contexto):",
        f"- Nome de exibição: {nome}.",
    ]
    if bio:
        linhas.append(f"- Como o usuário pediu para ser tratado / informações adicionais: {bio}")
    registros = carregar_registros(user_id)
    topicos = [str(t).strip() for t in registros.get("topicos", []) if str(t).strip()][-5:]
    if topicos:
        linhas.append("- Assuntos recentes deste usuário: " + " | ".join(topicos))
    prefs = [str(p).strip() for p in registros.get("preferencias", []) if str(p).strip()][-5:]
    if prefs:
        linhas.append("- Preferências registradas: " + " | ".join(prefs))
    linhas.append("- Este perfil é individual: não misture preferências, memórias ou histórico de outros usuários.")
    return "\n".join(linhas)


def garantir_admin_inicial() -> None:
    username = os.environ.get("ALFRED_ADMIN_USER", "").strip()
    senha = os.environ.get("ALFRED_ADMIN_PASSWORD", "")
    if not username or not senha:
        return
    if obter_admin() is not None:
        return
    try:
        criar_usuario(
            username,
            senha,
            os.environ.get("ALFRED_ADMIN_NAME", "").strip() or username,
            papel="admin",
        )
    except Exception:
        pass


try:
    garantir_admin_inicial()
except Exception:
    pass
