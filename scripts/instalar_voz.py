"""Instala dependências do pipeline de voz e baixa a voz Piper pt-BR.
Execute com o Python do ambiente virtual do ALFRED.
"""
from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path
from urllib.request import urlretrieve

ROOT = Path(__file__).resolve().parent.parent
VOICE_DIR = ROOT / "dados" / "voz"
VOICE_DIR.mkdir(parents=True, exist_ok=True)
VOICE = "pt_BR-faber-medium"
BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main/pt/pt_BR/faber/medium"
EXPECTED_MD5 = {
    f"{VOICE}.onnx": "9bf6f0670e3651512a786434bd0a6efe",
    f"{VOICE}.onnx.json": "ab7990a354da6eca95f2f259f8f6464a",
}


def pip(*packages: str) -> None:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-U", *packages])


def md5(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


pip("numpy", "sounddevice==0.5.6", "webrtcvad-wheels==2.0.14.post1", "av==18.1.1", "faster-whisper==1.2.1", "piper-tts==1.9.2")

for nome in EXPECTED_MD5:
    destino = VOICE_DIR / nome
    if not destino.exists():
        print(f"Baixando {nome}...")
        urlretrieve(f"{BASE}/{nome}", destino)
    digest = md5(destino)
    if digest != EXPECTED_MD5[nome]:
        destino.unlink(missing_ok=True)
        raise RuntimeError(f"Checksum MD5 inesperado para {nome}: {digest}")

print("Voz pt-BR instalada e verificada.")
try:
    import av
    print(f"PyAV compatível instalado: {av.__version__}")
except Exception as exc:
    raise RuntimeError(f"PyAV não pôde ser importado após a instalação: {exc}") from exc
print("O modelo faster-whisper será baixado no primeiro uso.")
