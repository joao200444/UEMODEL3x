from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
EXPORTS = DATA / "exports"
UI = ROOT / "uemodel" / "ui"


def ensure_dirs():
    for folder in (DATA, EXPORTS):
        folder.mkdir(parents=True, exist_ok=True)
