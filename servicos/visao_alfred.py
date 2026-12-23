"""Visão local opcional do ALFRED (modelo multimodal via Ollama).

Não assume OpenCV nem um modelo específico instalado: reduz imagens com Pillow
quando disponível, detecta o modelo de visão configurado/instalado e devolve
mensagens claras de indisponibilidade em vez de quebrar a inicialização.
"""
from __future__ import annotations

import os
import tempfile
from typing import Any

try:
    import cv2  # type: ignore
except Exception:
    cv2 = None

try:
    from PIL import Image  # type: ignore
except Exception:
    Image = None

try:
    import ollama  # type: ignore
except Exception:
    ollama = None

MODELO_VISAO = "moondream"


def _modelos_ollama_instalados() -> list[str]:
    if ollama is None:
        return []
    nomes: list[str] = []
    try:
        resp = ollama.list()
        lista = resp.get("models") if isinstance(resp, dict) else getattr(resp, "models", None)
        for item in lista or []:
            if isinstance(item, dict):
                nome = item.get("model") or item.get("name")
            else:
                nome = getattr(item, "model", None) or getattr(item, "name", None)
            if nome:
                nomes.append(str(nome))
    except Exception:
        return []
    return nomes


def modelo_visao_disponivel() -> str:
    """Retorna o nome do modelo de visão utilizável, ou string vazia."""
    configurado = (os.environ.get("ALFRED_VISION_MODEL") or MODELO_VISAO).strip()
    instalados = _modelos_ollama_instalados()
    if not instalados:
        return ""
    base_cfg = configurado.split(":", 1)[0].lower()
    for nome in instalados:
        if nome.lower() == configurado.lower():
            return nome
    for nome in instalados:
        if nome.split(":", 1)[0].lower() == base_cfg:
            return nome
    return ""


def _preparar_imagem_otimizada(caminho_origem: str, max_lado: int = 768) -> tuple[str, bool]:
    """Redimensiona imagens grandes para acelerar a inferência no modelo visual."""
    if Image is not None:
        try:
            with Image.open(caminho_origem) as img:
                img = img.convert("RGB")
                w, h = img.size
                if max(w, h) <= max_lado:
                    return caminho_origem, False
                escala = max_lado / float(max(w, h))
                redim = img.resize((max(1, int(w * escala)), max(1, int(h * escala))), Image.LANCZOS)
                fd, temp_path = tempfile.mkstemp(suffix=".jpg", prefix="alfred_vis_")
                os.close(fd)
                redim.save(temp_path, format="JPEG", quality=85)
                return temp_path, True
        except Exception:
            return caminho_origem, False
    if cv2 is not None:
        img = cv2.imread(caminho_origem)
        if img is None:
            return caminho_origem, False
        h, w = img.shape[:2]
        if max(h, w) <= max_lado:
            return caminho_origem, False
        escala = max_lado / float(max(h, w))
        redim = cv2.resize(img, (int(w * escala), int(h * escala)), interpolation=cv2.INTER_AREA)
        fd, temp_path = tempfile.mkstemp(suffix=".jpg", prefix="alfred_vis_")
        os.close(fd)
        cv2.imwrite(temp_path, redim, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
        return temp_path, True
    return caminho_origem, False


def _conteudo_resposta(resposta: Any) -> str:
    if isinstance(resposta, dict):
        msg = resposta.get("message") or {}
        if isinstance(msg, dict):
            return str(msg.get("content") or "")
        return str(getattr(msg, "content", "") or "")
    msg = getattr(resposta, "message", None)
    return str(getattr(msg, "content", "") or "")


def _chat_com_timeout(timeout: float | None, **kwargs: Any) -> Any:
    if timeout is not None and hasattr(ollama, "Client"):
        try:
            return ollama.Client(timeout=timeout).chat(**kwargs)
        except TypeError:
            pass
    return ollama.chat(**kwargs)


def analisar_imagem(
    caminho_imagem: str,
    pergunta: str = "Descreva detalhadamente esta imagem, objetos, contexto e qualquer texto visível.",
    timeout: float | None = None,
) -> str:
    """Analisa uma imagem usando o modelo visual local, se houver um instalado."""
    caminho = os.path.abspath(os.path.expanduser(caminho_imagem))
    if not os.path.exists(caminho):
        return f"Erro: imagem não encontrada em '{caminho}'."
    if ollama is None:
        return "Erro ao analisar imagem: a biblioteca 'ollama' não está instalada."
    modelo = modelo_visao_disponivel()
    if not modelo:
        return (
            "Erro ao analisar imagem: nenhum modelo de visão instalado no Ollama "
            f"(instale com 'ollama pull {MODELO_VISAO}' ou defina ALFRED_VISION_MODEL)."
        )

    img_proc, eh_temp = _preparar_imagem_otimizada(caminho)
    if timeout is None:
        try:
            timeout = max(0.5, min(float(os.environ.get("ALFRED_VISION_TIMEOUT_S", "2.5")), 15.0))
        except Exception:
            timeout = 2.5
    try:
        resposta = _chat_com_timeout(
            timeout,
            model=modelo,
            messages=[{"role": "user", "content": pergunta, "images": [img_proc]}],
            options={"num_ctx": int(os.environ.get("ALFRED_NUM_CTX", "4096")), "temperature": 0.2},
            keep_alive="5m",
        )
        return f"Análise visual de '{os.path.basename(caminho)}':\n{_conteudo_resposta(resposta)}"
    except Exception as exc:
        return f"Erro ao analisar imagem (verifique 'ollama pull {modelo}'): {exc}"
    finally:
        if eh_temp and os.path.exists(img_proc):
            os.remove(img_proc)


def analisar_video(
    caminho_video: str,
    pergunta: str = "Descreva o que está acontecendo nesta cena e elementos importantes.",
    num_quadros: int = 4,
) -> str:
    """Extrai quadros-chave e analisa o vídeo quando OpenCV e visão estão disponíveis."""
    caminho = os.path.abspath(os.path.expanduser(caminho_video))
    if not os.path.exists(caminho):
        return f"Erro: vídeo não encontrado em '{caminho}'."
    if cv2 is None:
        return "Erro ao analisar vídeo: OpenCV (cv2) não está instalado."
    if ollama is None:
        return "Erro ao analisar vídeo: a biblioteca 'ollama' não está instalada."
    modelo = modelo_visao_disponivel()
    if not modelo:
        return (
            "Erro ao analisar vídeo: nenhum modelo de visão instalado no Ollama "
            f"(instale com 'ollama pull {MODELO_VISAO}')."
        )

    temp_img = None
    cap = cv2.VideoCapture(caminho)
    try:
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        duracao = total_frames / fps if total_frames > 0 else 0

        if total_frames <= 0:
            return "Não foi possível ler os quadros deste vídeo."

        qtd = max(2, min(6, num_quadros))
        pontos = [int(total_frames * (i / (qtd + 1))) for i in range(1, qtd + 1)]

        fd, temp_img = tempfile.mkstemp(suffix=".jpg", prefix="alfred_vframe_")
        os.close(fd)

        descricoes = []
        for idx, frame_num in enumerate(pontos, start=1):
            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_num)
            sucesso, frame = cap.read()
            if not sucesso:
                continue

            h, w = frame.shape[:2]
            if max(h, w) > 768:
                escala = 768.0 / max(h, w)
                frame = cv2.resize(frame, (int(w * escala), int(h * escala)), interpolation=cv2.INTER_AREA)

            cv2.imwrite(temp_img, frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
            tempo_seg = round(frame_num / fps, 1)
            resp = ollama.chat(
                model=modelo,
                messages=[{"role": "user", "content": pergunta, "images": [temp_img]}],
                options={"num_ctx": int(os.environ.get("ALFRED_NUM_CTX", "4096")), "temperature": 0.2},
                keep_alive="5m",
            )
            descricoes.append(f"[{tempo_seg}s - Quadro {idx}/{len(pontos)}]: {_conteudo_resposta(resp)}")

        return (
            f"Análise de '{os.path.basename(caminho)}' (Duração ~{duracao:.1f}s):\n"
            + "\n".join(descricoes)
        )
    except Exception as exc:
        return f"Erro ao analisar vídeo: {exc}"
    finally:
        cap.release()
        if temp_img and os.path.exists(temp_img):
            os.remove(temp_img)
