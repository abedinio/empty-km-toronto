from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
INTERIM = ROOT / "data" / "interim"
PROCESSED = ROOT / "data" / "processed"
FIGS = ROOT / "docs" / "figures"
for _p in (RAW, INTERIM, PROCESSED, FIGS):
    _p.mkdir(parents=True, exist_ok=True)
