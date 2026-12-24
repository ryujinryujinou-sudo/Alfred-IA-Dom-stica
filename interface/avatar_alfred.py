"""Utilitários de avatar do operador compartilhados pela autenticação e configurações."""
from __future__ import annotations

import base64
import io


def avatar_img_de_data_url(data_url: str, tamanho: int):
    texto = str(data_url or "").strip()
    if not texto:
        return None
    try:
        import customtkinter as ctk
        from PIL import Image

        bruto = texto.split(",", 1)[1] if "," in texto else texto
        img = Image.open(io.BytesIO(base64.b64decode(bruto))).convert("RGB")
        img = img.resize((int(tamanho), int(tamanho)), Image.LANCZOS)
        return ctk.CTkImage(light_image=img, dark_image=img, size=(int(tamanho), int(tamanho)))
    except Exception:
        return None


def processar_avatar_arquivo(caminho: str, lado: int = 256) -> str:
    from PIL import Image, ImageOps

    img = Image.open(caminho).convert("RGB")
    img = ImageOps.fit(img, (int(lado), int(lado)), Image.LANCZOS)
    buffer = io.BytesIO()
    img.save(buffer, format="JPEG", quality=84, optimize=True)
    codificado = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{codificado}"


def inicial(nome: str) -> str:
    texto = str(nome or "").strip()
    return texto[:1].upper() if texto else "?"


def _inicial(nome: str) -> str:
    return inicial(nome)
