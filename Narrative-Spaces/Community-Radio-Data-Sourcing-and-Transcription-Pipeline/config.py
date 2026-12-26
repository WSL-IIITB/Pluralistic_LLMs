"""Portable runtime locations. No network requests or model loading on import."""
import json
import os
from pathlib import Path
PROJECT = Path(__file__).resolve().parent
P = Path(os.environ.get("RADIO_DATA_DIR", PROJECT / "data")).expanduser().resolve()

def load_manifest():
    rows = json.loads((P / "manifest.json").read_text(encoding="utf-8"))
    for row in rows:
        for key in ("file", "playback_file"):
            if row.get(key) and not Path(row[key]).is_absolute():
                row[key] = str(P / row[key])
    return rows
