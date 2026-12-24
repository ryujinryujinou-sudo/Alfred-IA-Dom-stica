import os
import json
import urllib.request
import urllib.parse
import subprocess
import datetime
from typing import Optional, Dict, Any, List

import caminhos_alfred as _cam

PASTA_BASE = str(_cam.PASTA_BASE)
ARQUIVO_NOTIFICACOES = str(_cam.ARQUIVO_NOTIFICACOES)

TELEGRAM_TOKEN_PADRAO = os.getenv("TELEGRAM_TOKEN", "").strip()


def _chat_id_padrao() -> int:
    try:
        return int((os.getenv("MEU_ID_TELEGRAM", "0") or "0").strip())
    except (TypeError, ValueError):
        return 0


MEU_ID_TELEGRAM_PADRAO = _chat_id_padrao()


def _agora_str() -> str:
    return datetime.datetime.now().strftime("%d/%m/%Y %H:%M:%S")


def _ler_historico_notificacoes() -> List[Dict[str, Any]]:
    if not os.path.exists(ARQUIVO_NOTIFICACOES):
        return []
    try:
        with open(ARQUIVO_NOTIFICACOES, "r", encoding="utf-8") as f:
            dados = json.load(f)
            return dados if isinstance(dados, list) else []
    except Exception:
        return []


def _salvar_historico_notificacoes(dados: List[Dict[str, Any]]) -> None:
    pasta = os.path.dirname(ARQUIVO_NOTIFICACOES)
    if pasta:
        os.makedirs(pasta, exist_ok=True)
    with open(ARQUIVO_NOTIFICACOES, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)


def registrar_notificacao(
    categoria: str,
    titulo: str,
    mensagem: str,
    canal: str = "ambos",
    entregue_telegram: bool = False,
    entregue_pc: bool = False,
) -> Dict[str, Any]:
    """Salva o registro da notificacao disparada pelo ALFRED."""
    logs = _ler_historico_notificacoes()
    entrada = {
        "id": (logs[-1]["id"] + 1) if logs else 1,
        "data_hora": _agora_str(),
        "categoria": (categoria or "geral").strip(),
        "titulo": (titulo or "Notificacao ALFRED").strip(),
        "mensagem": (mensagem or "").strip()[:1000],
        "canal": canal,
        "entregue_telegram": bool(entregue_telegram),
        "entregue_pc": bool(entregue_pc),
    }
    logs.append(entrada)
    _salvar_historico_notificacoes(logs[-400:])
    return entrada


def enviar_notificacao_pc(titulo: str, mensagem: str) -> bool:
    """Exibe notificacao nativa silenciosa no computador."""
    titulo_limpo = (titulo or "ALFRED").replace('"', "'").replace("'", " ").replace("\n", " ")[:120]
    msg_limpa = (mensagem or "").replace('"', "'").replace("'", " ").replace("\n", " ")[:320]

    if os.name == "nt":
        ps_script = (
            "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null; "
            "$template = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02); "
            "$textNodes = $template.GetElementsByTagName('text'); "
            f"$textNodes.Item(0).AppendChild($template.CreateTextNode('{titulo_limpo}')) | Out-Null; "
            f"$textNodes.Item(1).AppendChild($template.CreateTextNode('{msg_limpa}')) | Out-Null; "
            "$toast = [Windows.UI.Notifications.ToastNotification]::new($template); "
            "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('ALFRED').Show($toast);"
        )
        try:
            res = subprocess.run(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
                capture_output=True,
                text=True,
                timeout=8,
                creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
            )
            return res.returncode == 0
        except Exception:
            return False

    elif hasattr(os, "uname") and os.uname().sysname == "Darwin":
        try:
            subprocess.run(
                ["osascript", "-e", f'display notification "{msg_limpa}" with title "{titulo_limpo}"'],
                capture_output=True,
                timeout=6,
            )
            return True
        except Exception:
            return False
    else:
        try:
            subprocess.run(
                ["notify-send", titulo_limpo, msg_limpa],
                capture_output=True,
                timeout=6,
            )
            return True
        except Exception:
            return False


def enviar_notificacao_telegram(
    mensagem: str,
    token: Optional[str] = None,
    chat_id: Optional[int] = None,
) -> bool:
    """Envia uma mensagem diretamente para o Telegram do usuário via Bot API."""
    tok = (token or TELEGRAM_TOKEN_PADRAO or "").strip()
    cid = chat_id if chat_id is not None else MEU_ID_TELEGRAM_PADRAO
    if not tok or tok == "COLE_SEU_TOKEN_AQUI" or not cid:
        return False

    texto_final = (mensagem or "")[:4000]
    url = f"https://api.telegram.org/bot{tok}/sendMessage"
    payload = urllib.parse.urlencode({
        "chat_id": str(cid),
        "text": texto_final,
    }).encode("utf-8")

    try:
        req = urllib.request.Request(url, data=payload, method="POST")
        with urllib.request.urlopen(req, timeout=10) as resp:
            corpo = json.loads(resp.read().decode("utf-8", errors="ignore"))
            return bool(corpo.get("ok"))
    except Exception:
        return False


def notificar(
    categoria: str,
    titulo: str,
    mensagem: str,
    canal: str = "telegram",
    token: Optional[str] = None,
    chat_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Dispara notificacao pelo canal solicitado ('telegram', 'pc' ou 'ambos') e salva historico."""
    canal_limpo = (canal or "telegram").lower().strip()
    cabecalho = f"[ALFRED - {categoria.upper()}]\n{titulo}\n{_agora_str()}\n\n{mensagem}"

    ok_tg = False
    ok_pc = False

    if canal_limpo in ("telegram", "ambos"):
        ok_tg = enviar_notificacao_telegram(cabecalho, token=token, chat_id=chat_id)

    if canal_limpo in ("pc", "computador", "ambos"):
        ok_pc = enviar_notificacao_pc(f"ALFRED - {titulo}", mensagem)

    return registrar_notificacao(
        categoria=categoria,
        titulo=titulo,
        mensagem=mensagem,
        canal=canal_limpo,
        entregue_telegram=ok_tg,
        entregue_pc=ok_pc,
    )


def notificar_resposta_concluida_pc(resumo_resposta: str, duracao_segundos: Optional[float] = None) -> Dict[str, Any]:
    trecho = (resumo_resposta or "Resposta finalizada.").strip().replace("\n", " ")[:180]
    tempo_str = f" ({duracao_segundos:.2f}s)" if isinstance(duracao_segundos, (int, float)) else ""
    return notificar(
        categoria="Resposta Concluida",
        titulo=f"Resposta finalizada{tempo_str}",
        mensagem=trecho,
        canal="pc",
    )


def notificar_atualizacao_ou_patch_telegram(titulo: str, detalhes: str, canal: str = "telegram") -> Dict[str, Any]:
    return notificar("Atualizacao / Patch", titulo, detalhes, canal=canal)


def notificar_prazo_cumprido_telegram(titulo: str, detalhes: str, canal: str = "telegram") -> Dict[str, Any]:
    return notificar("Prazo Cumprido", titulo, detalhes, canal=canal)


def notificar_servico_realizado_telegram(titulo: str, detalhes: str, canal: str = "telegram") -> Dict[str, Any]:
    return notificar("Servico Realizado", titulo, detalhes, canal=canal)


def notificar_estudo_concluido_telegram(tema: str, resumo: str, canal: str = "telegram") -> Dict[str, Any]:
    return notificar("Estudo Concluido", f"Estudo finalizado: {tema}", resumo, canal=canal)


def notificar_evento_sistema(
    tipo_evento: str,
    titulo: str,
    detalhes: str,
    notificar_pc_tambem: bool = False,
) -> Dict[str, Any]:
    tipo = (tipo_evento or "atualizacao").lower().strip()
    canal = "ambos" if notificar_pc_tambem else "telegram"

    if tipo in ("atualizacao", "atualização", "mudanca", "mudança", "patch"):
        return notificar_atualizacao_ou_patch_telegram(titulo, detalhes, canal=canal)
    if tipo in ("prazo", "prazo_cumprido", "prazo cumprido"):
        return notificar_prazo_cumprido_telegram(titulo, detalhes, canal=canal)
    if tipo in ("servico", "serviço", "servico_realizado", "serviço realizado"):
        return notificar_servico_realizado_telegram(titulo, detalhes, canal=canal)
    if tipo in ("estudo", "estudo_concluido", "estudo concluido", "estudo concluído"):
        return notificar_estudo_concluido_telegram(titulo, detalhes, canal=canal)
    return notificar(
        categoria=tipo_evento or "Atualizacao do Sistema",
        titulo=titulo,
        mensagem=detalhes,
        canal=canal,
        token=TELEGRAM_TOKEN_PADRAO,
        chat_id=MEU_ID_TELEGRAM_PADRAO,
    )


def listar_notificacoes_recentes(limite: int = 15) -> str:
    logs = _ler_historico_notificacoes()
    if not logs:
        return "Nenhuma notificacao registrada ate o momento."
    linhas = ["Ultimas notificacoes do ALFRED:"]
    for n in logs[-max(1, limite):]:
        tg = "TG:OK" if n.get("entregue_telegram") else "TG:-"
        pc = "PC:OK" if n.get("entregue_pc") else "PC:-"
        linhas.append(
            f"- [{n.get('data_hora')}] ({n.get('categoria')}) {n.get('titulo')} [{tg} | {pc}]"
        )
    return "\n".join(linhas)
