import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NUCLEO = ROOT / "nucleo"
SERVICOS = ROOT / "servicos"
for p in (ROOT, NUCLEO, SERVICOS):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
