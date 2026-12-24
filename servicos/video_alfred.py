"""Extração multiplataforma de quadros de vídeo para análise visual local.

Ordem de tentativa: OpenCV (cv2), PyAV (pacote `av`) e ffmpeg/ffprobe CLI.
Cada backend é opcional; a função pública sempre devolve um dicionário claro.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

_EXTENSOES_VIDEO = {
    ".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".mpg", ".mpeg",
    ".wmv", ".flv", ".3gp", ".ogv", ".ts", ".mts", ".m2ts",
}

_MAX_LADO = 768


def extensoes_video() -> set[str]:
    return set(_EXTENSOES_VIDEO)


def _salvar_jpeg(frame_rgb: Any, destino: str, lado_max: int = _MAX_LADO) -> bool:
    try:
        from PIL import Image
        img = frame_rgb if isinstance(frame_rgb, Image.Image) else Image.fromarray(frame_rgb)
        img = img.convert("RGB")
        w, h = img.size
        if max(w, h) > lado_max:
            escala = lado_max / float(max(w, h))
            img = img.resize((max(1, int(w * escala)), max(1, int(h * escala))), Image.LANCZOS)
        img.save(destino, "JPEG", quality=85)
        return os.path.exists(destino) and os.path.getsize(destino) > 0
    except Exception:
        return False


def _extrair_cv2(caminho: str, qtd: int, pasta: str) -> tuple[list[dict[str, Any]], float]:
    import cv2  # type: ignore

    cap = cv2.VideoCapture(caminho)
    quadros: list[dict[str, Any]] = []
    try:
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        if fps <= 0:
            fps = 30.0
        duracao = total_frames / fps if total_frames > 0 else 0.0
        if total_frames <= 0:
            raise RuntimeError("não foi possível ler a contagem de quadros")
        pontos = [int(total_frames * (i / (qtd + 1))) for i in range(1, qtd + 1)]
        for idx, frame_num in enumerate(pontos, start=1):
            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_num)
            sucesso, frame = cap.read()
            if not sucesso or frame is None:
                continue
            h, w = frame.shape[:2]
            if max(h, w) > _MAX_LADO:
                escala = _MAX_LADO / float(max(h, w))
                frame = cv2.resize(frame, (max(1, int(w * escala)), max(1, int(h * escala))), interpolation=cv2.INTER_AREA)
            destino = os.path.join(pasta, f"quadro_{idx}.jpg")
            if not cv2.imwrite(destino, frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85]):
                continue
            if not os.path.exists(destino) or os.path.getsize(destino) == 0:
                continue
            quadros.append({
                "indice": idx,
                "tempo": round(frame_num / fps, 1),
                "caminho": destino,
            })
    finally:
        cap.release()
    return quadros, duracao


def _extrair_pyav(caminho: str, qtd: int, pasta: str) -> tuple[list[dict[str, Any]], float]:
    import av  # type: ignore

    quadros: list[dict[str, Any]] = []
    duracao = 0.0
    container = av.open(caminho)
    try:
        if not container.streams.video:
            raise RuntimeError("o arquivo não contém trilha de vídeo")
        stream = container.streams.video[0]
        if container.duration:
            duracao = float(container.duration) / float(av.time_base)
        elif stream.duration and stream.time_base:
            duracao = float(stream.duration * stream.time_base)
        if duracao <= 0 and stream.frames and stream.average_rate:
            duracao = float(stream.frames) / float(stream.average_rate)
        if duracao <= 0:
            raise RuntimeError("duração do vídeo indisponível")

        alvos = [duracao * (i / (qtd + 1)) for i in range(1, qtd + 1)]
        for idx, alvo in enumerate(alvos, start=1):
            destino = os.path.join(pasta, f"quadro_{idx}.jpg")
            try:
                container.seek(int(alvo / float(av.time_base)), backward=True)
            except Exception:
                try:
                    container.seek(int(alvo / float(av.time_base)), backward=True, any_frame=True)
                except Exception:
                    continue
            escolhido = None
            try:
                for frame in container.decode(stream):
                    escolhido = frame
                    if frame.time is not None and float(frame.time) >= alvo:
                        break
            except Exception:
                escolhido = None
            if escolhido is None:
                continue
            try:
                img = escolhido.to_image()
            except Exception:
                continue
            if not _salvar_jpeg(img, destino):
                continue
            tempo = float(escolhido.time) if escolhido.time is not None else alvo
            quadros.append({"indice": idx, "tempo": round(tempo, 1), "caminho": destino})
    finally:
        try:
            container.close()
        except Exception:
            pass
    return quadros, duracao


def _duracao_ffprobe(ffprobe: str, caminho: str) -> float:
    try:
        r = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", caminho],
            capture_output=True, text=True, timeout=15,
        )
        if r.returncode == 0:
            return max(0.0, float((r.stdout or "").strip().splitlines()[0]))
    except Exception:
        pass
    return 0.0


def _duracao_ffmpeg_erro(ffmpeg: str, caminho: str) -> float:
    try:
        r = subprocess.run([ffmpeg, "-hide_banner", "-i", caminho], capture_output=True, text=True, timeout=15)
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", (r.stderr or "") + (r.stdout or ""))
        if m:
            return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    except Exception:
        pass
    return 0.0


def _extrair_ffmpeg(caminho: str, qtd: int, pasta: str) -> tuple[list[dict[str, Any]], float]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg não encontrado no PATH")
    ffprobe = shutil.which("ffprobe")
    duracao = _duracao_ffprobe(ffprobe, caminho) if ffprobe else 0.0
    if duracao <= 0:
        duracao = _duracao_ffmpeg_erro(ffmpeg, caminho)
    if duracao <= 0:
        raise RuntimeError("duração do vídeo indisponível via ffmpeg")
    quadros: list[dict[str, Any]] = []
    for idx, i in enumerate(range(1, qtd + 1), start=1):
        alvo = duracao * (i / (qtd + 1))
        destino = os.path.join(pasta, f"quadro_{idx}.jpg")
        try:
            r = subprocess.run(
                [
                    ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                    "-ss", f"{alvo:.3f}", "-i", caminho, "-frames:v", "1",
                    "-vf", "scale=min(768\\,iw):-2",
                    "-q:v", "4", destino,
                ],
                capture_output=True, text=True, timeout=30,
            )
        except Exception:
            continue
        if r.returncode != 0:
            continue
        if not os.path.exists(destino) or os.path.getsize(destino) == 0:
            continue
        quadros.append({"indice": idx, "tempo": round(alvo, 1), "caminho": destino})
    return quadros, duracao


def _tentar_backend(nome: str, funcao: Any, caminho: str, qtd: int, pasta: str) -> dict[str, Any] | None:
    try:
        quadros, duracao = funcao(caminho, qtd, pasta)
    except Exception as exc:
        return {"ok": False, "metodo": nome, "erro": str(exc)}
    if not quadros:
        return {"ok": False, "metodo": nome, "erro": "nenhum quadro extraído"}
    return {"ok": True, "metodo": nome, "quadros": quadros, "duracao": duracao}


def extrair_quadros_video(caminho_video: str, qtd: int = 4) -> dict[str, Any]:
    """Extrai quadros distribuídos ao longo do vídeo, com fallback entre backends."""
    caminho = os.path.abspath(os.path.expanduser(caminho_video))
    if not os.path.isfile(caminho):
        return {"ok": False, "erro": f"vídeo não encontrado em '{caminho}'"}
    if os.path.getsize(caminho) <= 0:
        return {"ok": False, "erro": "o arquivo de vídeo está vazio"}
    qtd = max(2, min(6, int(qtd or 4)))
    pasta = tempfile.mkdtemp(prefix="alfred_video_")
    erros: list[str] = []
    backends: list[tuple[str, Any]] = []
    try:
        import cv2  # type: ignore  # noqa: F401
        backends.append(("opencv", _extrair_cv2))
    except Exception:
        erros.append("opencv: não instalado")
    try:
        import av  # type: ignore  # noqa: F401
        backends.append(("pyav", _extrair_pyav))
    except Exception:
        erros.append("pyav: não instalado")
    if shutil.which("ffmpeg"):
        backends.append(("ffmpeg", _extrair_ffmpeg))
    else:
        erros.append("ffmpeg: não encontrado no PATH")

    for nome, funcao in backends:
        resultado = _tentar_backend(nome, funcao, caminho, qtd, pasta)
        if resultado and resultado.get("ok"):
            resultado["pasta_temp"] = pasta
            return resultado
        if resultado:
            erros.append(f"{nome}: {resultado.get('erro')}")

    shutil.rmtree(pasta, ignore_errors=True)
    detalhe = "; ".join(erros) if erros else "nenhum backend disponível"
    return {
        "ok": False,
        "erro": (
            "não foi possível extrair quadros do vídeo "
            f"(instale OpenCV 'opencv-python', PyAV 'av' ou ffmpeg no PATH). Detalhes: {detalhe}"
        ),
    }


def limpar_quadros(resultado: dict[str, Any]) -> None:
    """Remove a pasta temporária criada por extrair_quadros_video."""
    if not isinstance(resultado, dict):
        return
    pasta = resultado.get("pasta_temp")
    if pasta and os.path.isdir(pasta):
        shutil.rmtree(pasta, ignore_errors=True)
