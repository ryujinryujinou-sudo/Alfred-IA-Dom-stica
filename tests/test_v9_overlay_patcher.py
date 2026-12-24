from pathlib import Path
import tempfile


def test_overlay_files_exist():
    root = Path(__file__).resolve().parents[1]
    assert (root / "servicos" / "pesquisa_web_alfred.py").exists()
    assert (root / "nucleo" / "status_alfred.py").exists()
    assert (root / "scripts" / "instalar_alfred.py").exists()
    assert (root / "scripts" / "instalador_alfred" / "cli.py").exists()
