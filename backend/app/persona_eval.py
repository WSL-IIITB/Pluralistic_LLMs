"""
Results of the persona-place evaluation (scripts/eval_persona_region_match.py) for the dashboard: a summary of each
run (baseline = the personas before the encyclopedia grounding, after = now) and each persona's own scores.
"""

from __future__ import annotations

import json
import os
from functools import lru_cache

from .config import DATA_DIR

EVAL_DIR = os.path.join(DATA_DIR, "persona_eval")
RUNS = ("baseline", "after")

# The earlier TF-IDF evaluation of the 12 researched personas (karnataka_region_persona_evaluation-v4.xlsx), as
# reported in that workbook: similarity rescaled so the strongest match is 100; place names were not hidden.
EARLIER_TFIDF = {
    "label": "Earlier TF-IDF evaluation (v4 workbook)",
    "method": "TF-IDF similarity between persona and region text, rescaled so the strongest match = 100; place names not hidden",
    "pairs": 72, "matched": 12, "mismatched": 60,
    "meanMatched": 59.7, "meanMismatched": 20.0, "top1": 0.917, "top2": 1.0,
}


@lru_cache(maxsize=4)
def _run(label: str) -> dict | None:
    path = os.path.join(EVAL_DIR, f"{label}.json")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _metrics(m: dict | None) -> dict | None:
    if not m:
        return None
    keep = ("pairs", "matched", "mismatched", "meanMatched", "meanMismatched", "auc", "top1", "meanMargin",
            "meanHard", "aucHard", "meanEasy", "aucEasy")
    return {k: m[k] for k in keep if k in m} | {"review": len(m.get("review", []))}


def summary() -> dict:
    """Both runs' headline metrics per level and condition, plus the earlier TF-IDF figures."""
    out: dict = {"runs": {}, "earlier": EARLIER_TFIDF}
    for label in RUNS:
        run = _run(label)
        if not run:
            continue
        levels = {}
        for key, e in run["summary"].items():
            levels[key] = {"judge": _metrics(e.get("judge")), "tfidf": _metrics(e.get("tfidf")), "ranking": e.get("ranking"),
                           **{k: _metrics(v) for k, v in e.items() if k.startswith("judge_")}}
        out["runs"][label] = {"judge": run.get("judge"), "scale": run.get("scale"), "personas": len(run["personas"]),
                              "pairs": len(run["pairs"]), "levels": levels,
                              "review": {k: e["judge"]["review"] for k, e in run["summary"].items() if e.get("judge")}}
    return out


def for_persona(persona_id: str) -> dict | None:
    """This persona's masked scores in the latest run: its own district (and region, for researched personas)
    against the other places it was paired with, and where it came in the ranking tests."""
    run = _run("after") or _run("baseline")
    if not run:
        return None
    label = "after" if _run("after") else "baseline"
    pairs = [p for p in run["pairs"] if p["personaId"] == persona_id and p["condition"] == "masked" and p.get("judge") is not None]
    if not pairs:
        return None
    out: dict = {"run": label}
    for level in ("district", "regional"):
        ps = [p for p in pairs if p["level"] == level]
        own = next((p for p in ps if p["type"] == "matched"), None)
        others = [p for p in ps if p["type"] != "matched"]
        if not own or not others:
            continue
        best = max(others, key=lambda p: p["judge"])
        out[level] = {"place": own["placeName"], "own": own["judge"], "matches": own.get("matches", []),
                      "othersMean": round(sum(p["judge"] for p in others) / len(others), 2), "others": len(others),
                      "bestOther": best["placeName"], "bestOtherScore": best["judge"]}
    for key, rows in (("districtRank", run.get("districtRanking") or []), ("regionRank", run.get("ranking") or [])):
        r = next((x for x in rows if x["personaId"] == persona_id and x["condition"] == "masked"), None)
        if r and r.get("position"):
            out[key] = {"position": r["position"], "of": r.get("candidates") or 6, "reason": r.get("reason", "")}
    return out
