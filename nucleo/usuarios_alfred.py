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


def nome_exibicao_usuario(user_id: str) -> str:
    usuario = obter_usuario(user_id)
    if not usuario:
        return ""
    return re.sub(r"\s+", " ", _sanitizar_texto(usuario.get("display_name", ""), 60)).strip()


def diretriz_perfil_usuario(user_id: str) -> str:
    usuario = obter_usuario(user_id)
    if not usuario:
        return ""
    nome = nome_exibicao_usuario(user_id) or "Usuário"
    bio = _sanitizar_texto(usuario.get("bio", ""), 800)
    linhas = [
        "PERFIL DO USUÁRIO LOGADO (use para adaptar tom, tratamento e contexto):",
        f"- Nome de exibição: {nome}.",
    ]
    if bio:
        linhas.append(f"- Descrição do perfil (bio): {bio}")
    else:
        linhas.append("- Descrição do perfil (bio): não registrada.")
    registros = carregar_registros(user_id)
    topicos = [str(t).strip() for t in registros.get("topicos", []) if str(t).strip()][-5:]
    if topicos:
        linhas.append("- Assuntos recentes deste usuário: " + " | ".join(topicos))
    prefs = [str(p).strip() for p in registros.get("preferencias", []) if str(p).strip()][-5:]
    if prefs:
        linhas.append("- Preferências registradas: " + " | ".join(prefs))
    linhas.append(
        "- Sempre que o usuário fizer uma pergunta pessoal (quem sou eu, meu nome, minha descrição, "
        "idade, preferências, interesses, rotina ou outros dados sobre si), consulte e interprete o "
        "nome de exibição e a descrição do perfil acima para responder. Não invente dados ausentes: "
        "se a informação não estiver registrada no perfil, diga isso com clareza."
    )
    linhas.append("- Este perfil é individual: não misture preferências, memórias ou histórico de outros usuários.")
    return "\n".join(linhas)


def contexto_pessoal_usuario(user_id: str) -> str:
    usuario = obter_usuario(user_id)
    if not usuario:
        return ""
    nome = nome_exibicao_usuario(user_id) or "Usuário"
    bio = _sanitizar_texto(usuario.get("bio", ""), 800)
    linhas = [
        "PERGUNTA PESSOAL DETECTADA — RESPONDA COM BASE NO PERFIL LOCAL DO USUÁRIO:",
        f"- Nome de exibição: {nome}.",
    ]
    if bio:
        linhas.append(f"- Descrição do perfil (bio): {bio}")
    else:
        linhas.append("- Descrição do perfil (bio): não registrada.")
    linhas.append(
        "- Interprete esses dados com naturalidade para responder à pergunta pessoal do usuário. "
        "Não invente informações: use somente o que está registrado no perfil; se a informação não "
        "constar, diga com clareza que não há esse dado no perfil."
    )
    return "\n".join(linhas)


_RE_DATA_NASCIMENTO = re.compile(
    r"(?:nascid[oa]\s+em|nasci\s+em|nascimento\s*[:=]?)\s*(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4})",
    re.I,
)

_VERBOS_PRIMEIRA_PARA_SEGUNDA = {
    "possuo": "tem",
    "possui": "tem",
    "tenho": "tem",
    "gosto": "gosta",
    "curto": "curte",
    "estudo": "estuda",
    "trabalho": "trabalha",
    "moro": "mora",
    "vivo": "vive",
    "criei": "criou",
    "desenvolvi": "desenvolveu",
    "faço": "faz",
    "faco": "faz",
    "jogo": "joga",
    "leio": "lê",
    "escrevo": "escreve",
    "prefiro": "prefere",
    "penso": "pensa",
    "acredito": "acredita",
    "busco": "busca",
    "quero": "quer",
    "pretendo": "pretende",
    "aprendo": "aprende",
    "uso": "usa",
    "atuo": "atua",
    "adoro": "adora",
    "pratico": "pratica",
    "coleciono": "coleciona",
    "participo": "participa",
    "ajudo": "ajuda",
    "mantenho": "mantém",
    "comecei": "começou",
    "sou": "é",
    "era": "era",
    "fui": "foi",
}

_VERBOS_ACIONAIS_SEGUNDA = (
    "gosta", "curte", "estuda", "trabalha", "mora", "vive", "criou", "desenvolveu",
    "tem", "possui", "atua", "usa", "prefere", "adora", "joga", "pratica", "pensa",
    "acredita", "busca", "quer", "pretende", "aprende", "coleciona", "participa",
    "ajuda", "mantém", "começou", "é",
)


def _minuscula_inicial(texto: str) -> str:
    txt = str(texto or "").strip()
    return txt[:1].lower() + txt[1:] if txt else ""


def _capitalizar(texto: str) -> str:
    txt = str(texto or "").strip()
    return txt[:1].upper() + txt[1:] if txt else ""


def _limpar_bio(bio: str) -> str:
    txt = _sanitizar_texto(bio, 800)
    txt = re.sub(r"https?://\S+", " ", txt)
    txt = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", " ", txt)
    txt = re.sub(r"(?<!\w)(?::\)|:\(|;\)|<3)(?!\w)", " ", txt)
    txt = re.sub(r"\([^)]*\)", " ", txt)
    txt = re.sub(r"\s+", " ", txt)
    txt = re.sub(r"\s+([,.;:!?])", r"\1", txt)
    return txt.strip(" .;:-–—")


def _frases_bio(bio: str) -> list[str]:
    texto = re.sub(r"\n+", ". ", str(bio or ""))
    texto = re.sub(r"(?m)^\s*[-•*]\s*", "", texto)
    saida: list[str] = []
    for parte in re.split(r"(?<=[.!?;])\s+", texto):
        limpa = parte.strip(" .;:-–—")
        if len(limpa) >= 2:
            saida.append(limpa)
    return saida


def _formatar_data_nascimento(valor: str) -> str:
    m = re.match(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})$", str(valor or "").strip())
    if not m:
        return ""
    dia, mes, ano_txt = m.groups()
    ano = int(ano_txt)
    if len(ano_txt) == 2:
        ano = 2000 + ano if ano <= 30 else 1900 + ano
    try:
        data = datetime(ano, int(mes), int(dia))
    except ValueError:
        return ""
    if data > datetime.now() or data.year < 1900:
        return ""
    return f"{int(dia):02d}/{int(mes):02d}/{ano:04d}"


def _idade_por_nascimento(data_txt: str) -> int | None:
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", str(data_txt or "").strip())
    if not m:
        return None
    dia, mes, ano = int(m.group(1)), int(m.group(2)), int(m.group(3))
    hoje = datetime.now()
    idade = hoje.year - ano - ((hoje.month, hoje.day) < (mes, dia))
    return idade if 0 <= idade <= 120 else None


def _extrair_nascimento(bio: str) -> str:
    m = _RE_DATA_NASCIMENTO.search(str(bio or ""))
    return _formatar_data_nascimento(m.group(1)) if m else ""


def _extrair_idade(bio: str) -> int | None:
    for padrao in (
        r"\b(?:tenho|possui|possuo|tem)\s+(\d{1,3})\s+anos\b",
        r"\b(\d{1,3})\s+anos\b(?!\s+de\s+experi)",
    ):
        m = re.search(padrao, str(bio or ""), re.I)
        if m:
            idade = int(m.group(1))
            if 0 < idade <= 120:
                return idade
    nascimento = _extrair_nascimento(bio)
    return _idade_por_nascimento(nascimento) if nascimento else None


def _extrair_pronomes(bio: str) -> str:
    texto = str(bio or "")
    for padrao in (
        r"\b(?:meus\s+)?pronomes?\s*(?:são|sao|:|=|-|–)?\s*([^.;\n()]+)",
        r"\b(?:uso|usa|usar)\s+(?:os\s+)?pronomes?\s+([^.;\n()]+)",
        r"\b(?:atendo|atende)\s+por\s+([^.;\n()]+)",
    ):
        m = re.search(padrao, texto, re.I)
        if m:
            valor = m.group(1).strip(" ,")
            if padrao.startswith(r"\b(?:atendo") and not re.search(
                r"pronome|ele/|ela/|elu/|qualquer|todos|todas", valor, re.I
            ):
                continue
            return _sanitizar_texto(valor, 60).strip(" .;,")
    m = re.search(r"\b(ele/dele|ela/dela|elu/delu|ele/ela|qualquer pronome)\b", texto, re.I)
    return m.group(1) if m else ""


def _para_segunda_pessoa(frase: str, nome: str = "") -> str:
    t = str(frase or "").strip().rstrip(" .;!?")
    if not t:
        return ""
    t = re.sub(r"^(?:eu\s+)?me\s+chamo\s+", "Seu nome é ", t, flags=re.I)
    t = re.sub(r"^(?:eu\s+)?meu\s+nome\s+[ée]\s+", "Seu nome é ", t, flags=re.I)
    t = re.sub(r"^(?:eu\s+)?sou\s+", "Você é ", t, flags=re.I)
    nome_limpo = str(nome or "").strip()
    if nome_limpo:
        t = re.sub(
            rf"^{re.escape(nome_limpo)}\s+(?=(?:é|tem|gosta|curte|estuda|trabalha|mora|vive|criou|desenvolveu|atua|usa|prefere|adora|joga|pratica)\b)",
            "Você ",
            t,
            flags=re.I,
        )
        t = re.sub(rf"\b{re.escape(nome_limpo)}\b", "você", t, flags=re.I)
    verbos = sorted(_VERBOS_PRIMEIRA_PARA_SEGUNDA, key=len, reverse=True)
    mapa = _VERBOS_PRIMEIRA_PARA_SEGUNDA

    def _trocar(m: re.Match[str]) -> str:
        palavra = m.group(0)
        alvo = mapa[palavra.lower()]
        return alvo[:1].upper() + alvo[1:] if palavra[:1].isupper() else alvo

    t = re.sub(r"\b(" + "|".join(re.escape(v) for v in verbos) + r")\b", _trocar, t, flags=re.I)
    for singular, plural in (
        (r"\bmeu\b", "seu"),
        (r"\bminha\b", "sua"),
        (r"\bmeus\b", "seus"),
        (r"\bminhas\b", "suas"),
        (r"\bcomigo\b", "com você"),
        (r"\bmim\b", "você"),
        (r"\beu\b", "você"),
    ):
        t = re.sub(singular, plural, t, flags=re.I)
    if re.match(r"^(?:" + "|".join(re.escape(v) for v in _VERBOS_ACIONAIS_SEGUNDA if v != "é") + r")\b", t, re.I):
        t = "Você " + _minuscula_inicial(t)
    t = re.sub(r"\s+", " ", t).strip(" ,;")
    return t


def _limpar_descricao_identidade(descricao: str) -> str:
    t = str(descricao or "").strip(" ,.;:-–—")
    if not t:
        return ""
    t = re.split(
        r"(?:,\s*|\s+e\s+)(?=(?:tenho|possuo|gosto|curto|estudo|trabalho|moro|vivo|criei|desenvolvi|faço|faco|jogo|leio|escrevo|prefiro|quero|pretendo|aprendo|uso|atuo|adoro|pratico)\b)",
        t,
        maxsplit=1,
        flags=re.I,
    )[0]
    t = _para_segunda_pessoa(t)
    t = re.sub(r"^Você\s+", "", t, flags=re.I) if re.match(r"^Você\s+(?:é|tem)\b", t, re.I) else t
    t = re.sub(r"\s+", " ", t).strip(" ,.;")
    return t[:160].strip()


def _extrair_descricao_identidade(bio: str, nome: str) -> str:
    frases = _frases_bio(bio)
    if not frases:
        return ""
    primeira = frases[0]
    nome_limpo = str(nome or "").strip()

    m = re.match(r"^(?:eu\s+)?(?:me\s+chamo|meu\s+nome\s+[ée])\s+(.+)$", primeira, re.I)
    if m:
        resto = m.group(1).strip()
        if nome_limpo:
            norm_resto = _normalizar_texto(resto).lower()
            norm_nome = _normalizar_texto(nome_limpo).lower()
            if norm_resto.startswith(norm_nome):
                sobra = resto[len(nome_limpo):]
                if sobra[:1] in {",", " ", "-"}:
                    resto = sobra.lstrip(" ,-")
            if "," in resto:
                antes, depois = resto.split(",", 1)
                if norm_nome and norm_nome in _normalizar_texto(antes).lower():
                    resto = depois.strip()
        return _limpar_descricao_identidade(resto)

    m = re.match(r"^(?:eu\s+)?sou\s+(.+)$", primeira, re.I)
    if m:
        return _limpar_descricao_identidade(m.group(1))

    if nome_limpo:
        m = re.match(rf"^{re.escape(nome_limpo)}\s+[ée]\s+(.+)$", primeira, re.I)
        if m:
            return _limpar_descricao_identidade(m.group(1))
    return ""


def _extrair_local(bio: str) -> str:
    m = re.search(r"\b(?:moro|mora|vivo|vive|resido|reside|baseado|baseada)\s+em\s+([^,;.()]+)", bio, re.I)
    if not m:
        return ""
    local = re.split(
        r"\s+e\s+(?=(?:gosto|gosta|estudo|estuda|trabalho|trabalha|curto|curte|tenho|tem|sou|é|adoro|adora|jogo|joga)\b)",
        m.group(1),
        maxsplit=1,
        flags=re.I,
    )[0]
    return _sanitizar_texto(local.strip(" .,;"), 80).strip()


_OCUPACOES = (
    "criador(?:a)?", "desenvolvedor(?:a)?", "programador(?:a)?", "engenheiro(?:a)?",
    "estudante", "professor(?:a)?", "pesquisador(?:a)?", "analista", "designer",
    "escritor(?:a)?", "artista", "músico|musico|musicista", "empreendedor(?:a)?",
)


def _extrair_ocupacao(bio: str) -> str:
    m = re.search(
        r"\b(?:sou|é|atuo como|atua como|trabalho como|trabalha como)\s+(?:o\s+|a\s+)?((?:"
        + "|".join(_OCUPACOES)
        + r")[^,.;()]*)",
        bio,
        re.I,
    )
    if not m:
        return ""
    valor = re.split(
        r"\s+e\s+(?=(?:gosto|gosta|estudo|estuda|trabalho|trabalha|moro|mora|criei|criou|tenho|tem|faço|faz)\b)",
        m.group(1),
        maxsplit=1,
        flags=re.I,
    )[0]
    return _sanitizar_texto(valor.strip(" .,;"), 90).strip()


def _ocupacao_em_descricao(descricao: str) -> str:
    if not descricao:
        return ""
    m = re.search(r"\b((?:" + "|".join(_OCUPACOES) + r")[^,.;()]*)", descricao, re.I)
    if not m:
        return ""
    return _sanitizar_texto(m.group(1).strip(" .,;"), 90).strip()


def _extrair_criacoes(bio: str) -> str:
    for frase in _frases_bio(bio):
        m = re.search(
            r"\b(?:criei|criou|desenvolvi|desenvolveu|construí|construiu|idealizei|idealizou|lancei|lançou)\s+(.+)$",
            frase,
            re.I,
        )
        if not m:
            continue
        trecho = m.group(1).strip()
        trecho = re.split(
            r"\s+e\s+(?=(?:pensei|penso|planejei|planejo|faço|faco|fiz|tenho|gosto|estudo|trabalho|moro|sou|curto|jogo|uso|pretendo|quero|desenvolvi|criei)\b)",
            trecho,
            maxsplit=1,
            flags=re.I,
        )[0]
        return _sanitizar_texto(trecho.strip(" .,;"), 140).strip()
    return ""


def _extrair_interesses(bio: str, nome: str) -> list[str]:
    selecionadas: list[str] = []
    padrao_interesse = r"\b(?:gosto|gosta|curto|curte|adoro|adora|interesso|interessa|interesse|hobby|hobbies|pratico|pratica|jogo|joga|coleciono|coleciona|aprecio|aprecia|estudo|estuda)\b"
    for frase in _frases_bio(bio):
        if not re.search(padrao_interesse, frase, re.I):
            continue
        transformada = _para_segunda_pessoa(frase, nome)
        partes = [p.strip(" ,;.") for p in re.split(r",\s*", transformada) if p.strip(" ,;.")]
        escolhida = next((p for p in reversed(partes) if re.search(padrao_interesse, p, re.I)), transformada)
        m = re.search(padrao_interesse, escolhida, re.I)
        trecho = escolhida[m.start():] if m else re.sub(r"^Você\s+", "", escolhida, flags=re.I)
        trecho = re.sub(r"^Você\s+", "", trecho.strip(" ,;."), flags=re.I).strip(" ,;.")
        if trecho:
            selecionadas.append(_minuscula_inicial(trecho))
        if len(selecionadas) >= 2:
            break
    return selecionadas


def _filtrar_frases_tema(bio: str, palavras: tuple[str, ...], nome: str) -> list[str]:
    achadas: list[str] = []
    for frase in _frases_bio(bio):
        norm = _normalizar_texto(frase).lower()
        if any(p in norm for p in palavras):
            transformada = _para_segunda_pessoa(frase, nome)
            if transformada:
                achadas.append(transformada)
            if len(achadas) >= 2:
                break
    return achadas


def _resumo_pessoal(nome: str, bio_raw: str, bio_limpa: str, *, idade: int | None, criacoes: str) -> str:
    identidade = _extrair_descricao_identidade(bio_limpa, nome)
    base = f"Você é {nome}, {identidade}." if identidade else f"Você é {nome}."
    extras: list[str] = []
    veio_da_bio = False
    if idade and not re.search(rf"\b{idade}\s+anos\b", identidade or ""):
        extras.append(f"tem {idade} anos")
    if criacoes and _normalizar_texto(criacoes).lower() not in _normalizar_texto(identidade).lower():
        extras.append(f"criou {criacoes}")
    if len(extras) < 2:
        interesses = _extrair_interesses(bio_limpa, nome)
        for interesse in interesses[:1]:
            if _normalizar_texto(interesse).lower() not in _normalizar_texto(" ".join(extras) + " " + identidade).lower():
                extras.append(interesse)
                veio_da_bio = not bool(idade or criacoes)
                break
    if not extras and bio_limpa:
        frases = _frases_bio(bio_limpa)
        inicio = 1 if identidade else 0
        for frase in frases[inicio:]:
            transformada = _para_segunda_pessoa(frase, nome)
            transformada = re.sub(r"^Você\s+", "", transformada, flags=re.I).strip(" ,;.")
            if transformada:
                extras.append(_minuscula_inicial(transformada))
                veio_da_bio = True
                break
    if extras:
        junto = " e ".join(extras[:2])
        if veio_da_bio:
            segunda = f"Pelo que está no seu perfil, {_minuscula_inicial(junto)}."
        else:
            segunda = f"{_capitalizar(junto)}."
        resposta = f"{base} {segunda}".replace("..", ".")
    else:
        resposta = base
    resposta = re.sub(r"\s+", " ", resposta).strip()
    if len(resposta) > 340:
        resposta = resposta[:337].rsplit(" ", 1)[0].rstrip(",;:") + "..."
    return resposta


def responder_pergunta_pessoal(user_id: str, texto: str, intencao: str = "") -> str:
    usuario = obter_usuario(user_id)
    if not usuario:
        return ""
    if not intencao:
        try:
            from personalidade import classificar_pergunta_pessoal

            intencao = classificar_pergunta_pessoal(texto)
        except Exception:
            intencao = "quem_sou"
    intencao = str(intencao or "quem_sou").strip().lower() or "quem_sou"
    nome = nome_exibicao_usuario(user_id) or "Usuário"
    bio_raw = _sanitizar_texto(usuario.get("bio", ""), 800)
    bio = _limpar_bio(bio_raw)
    idade = _extrair_idade(bio_raw)
    nascimento = _extrair_nascimento(bio_raw)
    pronomes = _extrair_pronomes(bio_raw)
    local = _extrair_local(bio)
    ocupacao = _extrair_ocupacao(bio)
    criacoes = _extrair_criacoes(bio)
    identidade = _extrair_descricao_identidade(bio, nome)
    if not ocupacao and identidade:
        ocupacao = _ocupacao_em_descricao(identidade)

    if intencao == "nome":
        return f"Seu nome é {nome}."
    if intencao == "nascimento":
        if nascimento:
            return f"Você nasceu em {nascimento}."
        if idade:
            return f"Seu perfil não registra sua data de nascimento, mas você tem {idade} anos."
        return "Seu perfil não registra sua data de nascimento."
    if intencao == "idade":
        if idade:
            return f"Você tem {idade} anos."
        return "Seu perfil não registra sua idade."
    if intencao == "pronomes":
        if pronomes:
            if re.search(r"pronome|qualquer|todos|todas", pronomes, re.I):
                return f"Seu perfil indica que você atende por {pronomes}."
            return f"Seus pronomes são {pronomes}."
        return "Seu perfil não registra seus pronomes."
    if intencao == "local":
        if local:
            return f"Pelo seu perfil, você mora em {local}."
        return "Seu perfil não diz onde você mora."
    if intencao == "trabalho":
        if ocupacao:
            return f"Pelo seu perfil, você é {ocupacao}."
        if criacoes:
            return f"Pelo que está no seu perfil, você criou {criacoes}."
        return "Seu perfil não registra sua profissão ou local de trabalho."
    if intencao == "interesses":
        interesses = _extrair_interesses(bio, nome)
        if interesses:
            return f"Pelo que está no seu perfil, você {interesses[0]}."
        return "Seu perfil não registra interesses ou hobbies específicos."
    if intencao in {"rotina", "metas", "personalidade", "historia"}:
        mapa_temas = {
            "rotina": ("rotina", "dia a dia", "costumo", "acordo", "manha", "manhã", "tarde", "noite"),
            "metas": ("meta", "objetivo", "sonho", "pretendo", "quero", "plano", "futuro"),
            "personalidade": ("personalidade", "pessoa", "calm", "introvert", "extrovert", "otimist", "curios", "empatic", "determinad", "criativ"),
            "historia": ("historia", "nasc", "cresci", "comecei", "criei", "criou", "formei", "trajetoria"),
        }
        frases = _filtrar_frases_tema(bio, mapa_temas[intencao], nome)
        if frases:
            frase = _minuscula_inicial(frases[0])
            if not frase.startswith(("você ", "seu ", "sua ")):
                frase = "você " + frase
            return f"Pelo seu perfil, {frase}."
        if intencao in {"personalidade", "historia"} and bio:
            return _resumo_pessoal(nome, bio_raw, bio, idade=idade, criacoes=criacoes)
        return "Seu perfil não traz detalhes sobre isso."
    if not bio:
        return f"Pelo seu perfil, você é {nome}, mas ainda não há uma descrição para eu resumir."
    return _resumo_pessoal(nome, bio_raw, bio, idade=idade, criacoes=criacoes)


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
