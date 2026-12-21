from __future__ import annotations
import argparse
from pathlib import Path
import os

DEFAULTS = {
    "ALFRED_LOCALE": "pt_BR",
    "ALFRED_LANGUAGE": "pt-BR",
    "ALFRED_STT_LANGUAGE": "pt",
    "ALFRED_STT_BEAM_SIZE": "3",
    "ALFRED_STT_HOTWORDS": "Alfred,A.L.F.R.E.D.,abrir,pesquisar,estudar,e-mail,aplicativo,sistema,modo jogo",
    "ALFRED_PIPER_MODEL": "dados/voz/pt_BR-faber-medium.onnx",
}

def main():
    ap = argparse.ArgumentParser(description='Configura ALFRED para português brasileiro')
    ap.add_argument('--root', required=True)
    args = ap.parse_args()
    root = Path(args.root).expanduser().resolve()
    env = root/'.env'
    current = env.read_text(encoding='utf-8') if env.exists() else ''
    lines = current.splitlines()
    out=[]; seen=set()
    for line in lines:
        if '=' in line and not line.lstrip().startswith('#'):
            key=line.split('=',1)[0].strip()
            if key in DEFAULTS:
                out.append(f'{key}={DEFAULTS[key]}'); seen.add(key); continue
        out.append(line)
    if out and out[-1].strip(): out.append('')
    for k,v in DEFAULTS.items():
        if k not in seen: out.append(f'{k}={v}')
    env.write_text('\n'.join(out).rstrip()+'\n', encoding='utf-8')
    print('Configuração pt-BR gravada em', env)
    print('Modelo TTS esperado:', root/DEFAULTS['ALFRED_PIPER_MODEL'])

if __name__ == '__main__': main()
