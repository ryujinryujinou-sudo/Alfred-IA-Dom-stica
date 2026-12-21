from __future__ import annotations
import argparse
from pathlib import Path

CONFIG = {'model_name': 'alfred_ptbr', 'target_phrase': ['Olá, Alfred', 'Alfred'], 'custom_negative_phrases': ['Olá, amigo', 'Olá, Alfredo', 'Alberto', 'Alfredo', 'olá, ali'], 'n_samples': 20000}

def main():
    ap=argparse.ArgumentParser(description='Prepara um projeto de wake-word pt-BR para ALFRED')
    ap.add_argument('--root', required=True)
    args=ap.parse_args()
    root=Path(args.root).expanduser().resolve()
    out=root/'dados/voz/wakeword/treino_ptbr'
    out.mkdir(parents=True, exist_ok=True)
    (out/'custom_model.yml').write_text('model_name: "alfred_ptbr"\ntarget_phrase:\n  - "Olá, Alfred"\n  - "Alfred"\ncustom_negative_phrases:\n  - "Olá, Alfredo"\n  - "Alfredo"\n  - "Alberto"\n  - "Olá, amigo"\nn_samples: 20000\nn_samples_val: 3000\n', encoding='utf-8')
    (out/'README.md').write_text('# Wake-word pt-BR do A.L.F.R.E.D.\n\nObjetivo: modelo acústico para “Olá, Alfred” / “Alfred” adaptado ao português brasileiro e, idealmente, à voz do usuário.\n\nO openWakeWord atualmente distribui modelos pré-treinados somente em inglês; por isso este pacote prepara o caminho para um modelo customizado, em vez de fingir que o modelo genérico é pt-BR.\n\nUse amostras da sua própria voz e negativos do ambiente real. Faça validação separada antes de habilitar no listener residente.\n', encoding='utf-8')
    print('Projeto de treinamento criado em:', out)

if __name__=='__main__': main()
