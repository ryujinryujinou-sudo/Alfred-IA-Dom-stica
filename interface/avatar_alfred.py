"""Utilitários de avatar do operador compartilhados pela autenticação e configurações."""
from __future__ import annotations

import base64
import io

_LIMITE_DATA_URL = 300_000
_FUNDO_AVATAR = (11, 15, 18)
_HEIF_REGISTRADO: bool | None = None


def _registrar_heif() -> None:
    global _HEIF_REGISTRADO
    if _HEIF_REGISTRADO is not None:
        return
    _HEIF_REGISTRADO = False
    try:
        from pillow_heif import register_heif_opener

        register_heif_opener()
        _HEIF_REGISTRADO = True
    except Exception:
        pass


def _para_rgb(img):
    from PIL import Image

    if img.mode in {"RGBA", "LA"} or "transparency" in img.info:
        rgba = img.convert("RGBA")
        fundo = Image.new("RGB", rgba.size, _FUNDO_AVATAR)
        fundo.paste(rgba, mask=rgba.getchannel("A"))
        return fundo
    return img.convert("RGB")


def _resample_lanczos():
    from PIL import Image

    return Image.Resampling.LANCZOS if hasattr(Image, "Resampling") else Image.LANCZOS


def _codificar_avatar(img, lado: int = 256) -> str:
    from PIL import ImageOps

    lado = max(32, min(512, int(lado or 256)))
    quadrada = ImageOps.fit(_para_rgb(img), (lado, lado), method=_resample_lanczos())
    for qualidade in (86, 82, 78, 74, 70, 64, 58, 52, 46):
        buffer = io.BytesIO()
        quadrada.save(buffer, format="JPEG", quality=qualidade, optimize=True, progressive=True)
        codificado = base64.b64encode(buffer.getvalue()).decode("ascii")
        data_url = f"data:image/jpeg;base64,{codificado}"
        if len(data_url) <= _LIMITE_DATA_URL:
            return data_url
    raise ValueError("Não foi possível compactar a imagem para o limite do avatar.")


def avatar_img_de_data_url(data_url: str, tamanho: int):
    texto = str(data_url or "").strip()
    if not texto:
        return None
    try:
        import customtkinter as ctk
        from PIL import Image, ImageOps

        bruto = texto.split(",", 1)[1] if "," in texto else texto
        img = Image.open(io.BytesIO(base64.b64decode(bruto)))
        img.seek(0)
        img = ImageOps.exif_transpose(img)
        img = ImageOps.fit(_para_rgb(img), (int(tamanho), int(tamanho)), method=_resample_lanczos())
        return ctk.CTkImage(light_image=img, dark_image=img, size=(int(tamanho), int(tamanho)))
    except Exception:
        return None


def processar_avatar_arquivo(caminho: str, lado: int = 256) -> str:
    from PIL import Image, ImageOps, UnidentifiedImageError

    _registrar_heif()
    try:
        with Image.open(caminho) as bruta:
            bruta.seek(0)
            if bruta.format == "JPEG" and max(bruta.size) > int(lado or 256) * 4:
                try:
                    bruta.draft("RGB", (int(lado or 256) * 2, int(lado or 256) * 2))
                except Exception:
                    pass
            img = ImageOps.exif_transpose(bruta)
            return _codificar_avatar(img, lado)
    except UnidentifiedImageError as exc:
        raise ValueError(
            "Formato de imagem não suportado. Use PNG, JPG, WEBP, GIF, AVIF ou HEIC."
        ) from exc
    except Image.DecompressionBombError as exc:
        raise ValueError("A imagem é grande demais para ser usada como foto de perfil.") from exc
    except ValueError:
        raise
    except OSError as exc:
        raise ValueError(f"Não foi possível ler a imagem: {exc}") from exc


def processar_avatar_imagem(img, lado: int = 256) -> str:
    """Converte uma imagem já aberta (por exemplo, da área de transferência) em avatar."""
    from PIL import ImageOps

    if img is None:
        raise ValueError("Nenhuma imagem informada.")
    return _codificar_avatar(ImageOps.exif_transpose(img), lado)


def inicial(nome: str) -> str:
    texto = str(nome or "").strip()
    return texto[:1].upper() if texto else "?"


def _inicial(nome: str) -> str:
    return inicial(nome)
