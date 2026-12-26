"""Copy the reviewed historical selection into the runtime directory."""
import argparse, json
from pathlib import Path
from config import P, PROJECT

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, default=PROJECT / "sources.json")
    args = parser.parse_args()
    rows = json.loads(args.sources.read_text(encoding="utf-8"))
    required = {"station", "url", "method", "topic"}
    for row in rows:
        if required - row.keys():
            raise ValueError(f"Missing source fields: {required - row.keys()}")
    P.mkdir(parents=True, exist_ok=True)
    (P / "selected.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Prepared {len(rows)} source entries in {P / 'selected.json'}")
if __name__ == "__main__":
    main()
