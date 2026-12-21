from pathlib import Path
import importlib.util

ROOT = Path(__file__).resolve().parents[1]


def load_ptbr():
    p = ROOT / 'servicos' / 'idioma_alfred.py'
    spec = importlib.util.spec_from_file_location('idioma_alfred', p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_locale_ptbr():
    m = load_ptbr()
    assert m.LOCALE == 'pt_BR'
    assert m.STT_LANGUAGE == 'pt'
    assert m.TTS_LOCALE == 'pt_BR'


def test_command_normalization():
    m = load_ptbr()
    assert m.normalizar_comando_ptbr('abra o firefox') == 'abrir o firefox'
    assert m.normalizar_comando_ptbr('leia meus emails') == 'ler meus e-mails'
    assert m.normalizar_comando_ptbr('Olá, Alfred, abra o navegador') == 'abrir o navegador'


def test_operational_phrases():
    m = load_ptbr()
    assert m.parece_comando_operacional_ptbr('estude sobre computação quântica')
    assert m.parece_comando_operacional_ptbr('leia meus e-mails')
    assert not m.parece_comando_operacional_ptbr('como você está?')


def test_system_service_ptbr():
    t = (ROOT/'systemd/alfred-agent.service').read_text(encoding='utf-8')
    assert 'Environment=ALFRED_LANGUAGE=pt-BR' in t
    assert 'Environment=ALFRED_STT_LANGUAGE=pt' in t
    assert 'Environment=ALFRED_LOCALE=pt_BR' in t


def test_training_pack_declares_portuguese_phrase():
    t = (ROOT/'scripts/preparar_wakeword_ptbr.py').read_text(encoding='utf-8')
    assert 'Olá, Alfred' in t
