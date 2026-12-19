import os
import tempfile
import cv2
import ollama

MODELO_VISAO = "moondream"


def _preparar_imagem_otimizada(caminho_origem: str, max_lado: int = 768) -> tuple[str, bool]:
    """Redimensiona imagens grandes para acelerar drasticamente a inferencia no modelo visual."""
    img = cv2.imread(caminho_origem)
    if img is None:
        return caminho_origem, False

    h, w = img.shape[:2]
    if max(h, w) <= max_lado:
        return caminho_origem, False

    escala = max_lado / float(max(h, w))
    nova_w, nova_h = int(w * escala), int(h * escala)
    redim = cv2.resize(img, (nova_w, nova_h), interpolation=cv2.INTER_AREA)

    fd, temp_path = tempfile.mkstemp(suffix=".jpg", prefix="alfred_vis_")
    os.close(fd)
    cv2.imwrite(temp_path, redim, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
    return temp_path, True


def analisar_imagem(
    caminho_imagem: str,
    pergunta: str = "Descreva detalhadamente esta imagem, objetos, contexto e qualquer texto visivel.",
) -> str:
    """Analisa uma imagem rapidamente usando pre-processamento OpenCV e modelo visual local."""
    caminho = os.path.abspath(os.path.expanduser(caminho_imagem))
    if not os.path.exists(caminho):
        return f"Erro: imagem nao encontrada em '{caminho}'."

    img_proc, eh_temp = _preparar_imagem_otimizada(caminho)
    try:
        resposta = ollama.chat(
            model=MODELO_VISAO,
            messages=[{"role": "user", "content": pergunta, "images": [img_proc]}],
            options={"num_ctx": 1024, "temperature": 0.2},
            keep_alive="5m",
        )
        return f"Analise visual de '{os.path.basename(caminho)}':\n{resposta.message.content}"
    except Exception as e:
        return f"Erro ao analisar imagem (verifique 'ollama pull {MODELO_VISAO}'): {e}"
    finally:
        if eh_temp and os.path.exists(img_proc):
            os.remove(img_proc)


def analisar_video(
    caminho_video: str,
    pergunta: str = "Descreva o que esta acontecendo nesta cena e elementos importantes.",
    num_quadros: int = 4,
) -> str:
    """Extrai quadros-chave inteligentes e analisa o video."""
    caminho = os.path.abspath(os.path.expanduser(caminho_video))
    if not os.path.exists(caminho):
        return f"Erro: video nao encontrado em '{caminho}'."

    temp_img = None
    cap = cv2.VideoCapture(caminho)
    try:
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        duracao = total_frames / fps if total_frames > 0 else 0

        if total_frames <= 0:
            return "Nao foi possivel ler os quadros deste video."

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
                model=MODELO_VISAO,
                messages=[{"role": "user", "content": pergunta, "images": [temp_img]}],
                options={"num_ctx": 1024, "temperature": 0.2},
                keep_alive="5m",
            )
            descricoes.append(f"[{tempo_seg}s • Quadro {idx}/{len(pontos)}]: {resp.message.content}")

        return (
            f"Analise de '{os.path.basename(caminho)}' (Duracao ~{duracao:.1f}s):\n"
            + "\n".join(descricoes)
        )
    except Exception as e:
        return f"Erro ao analisar video: {e}"
    finally:
        cap.release()
        if temp_img and os.path.exists(temp_img):
            os.remove(temp_img)
