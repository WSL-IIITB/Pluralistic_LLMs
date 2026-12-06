"""
The "District Income Gap" use case: official district income (Economic Survey of Karnataka 2025-26, Directorate of
Economics and Statistics) and district poverty (NITI Aayog, National MPI 2023), imported by
scripts/import_district_income.py into data/district_income/karnataka.json.

This module never touches the persona library: it is the data side, handed to personas only as evidence.
"""

from __future__ import annotations

import json
import os
from functools import lru_cache

from .config import DATA_DIR

PATH = os.path.join(DATA_DIR, "district_income", "karnataka.json")


@lru_cache(maxsize=1)
def data() -> dict:
    with open(PATH, encoding="utf-8") as fh:
        return json.load(fh)


def district_evidence(district_id: str) -> dict | None:
    """Evidence for a persona's answer: the district's income and poverty figures, plainly labelled."""
    d = data()
    rec = d["districts"].get(district_id)
    if not rec:
        return None
    state = d["state"]
    out = {
        "about": "Official district income (Economic Survey of Karnataka 2025-26, Directorate of Economics and "
                 "Statistics) and multidimensional poverty (NITI Aayog, National MPI 2023).",
        "measure": d["measure"],
        "district": rec["name"],
        "per_capita_income_2024_25_rs": rec["pci"],
        "rank_among_31_districts": rec["rank"],
        "karnataka_average_2024_25_rs": state["pci"],
        "all_india_average_2024_25_rs": state["india2024"]["pci"],
        "share_of_state_economy_pct": rec["shareOfState"],
        "economy_by_sector_pct": rec["sectors"],
        "per_capita_income_history_rs": {y: rec["history"][y] for y in list(rec["history"])[-6:]},
    }
    if rec.get("poverty"):
        out["share_of_people_multidimensionally_poor_pct"] = {
            "2015-16": rec["poverty"]["2015-16"]["headcount"],
            "2019-21": rec["poverty"]["2019-21"]["headcount"],
        }
        out["karnataka_share_poor_pct_2019_21"] = state["poverty"]["karnataka"]["2019-21"]
    for other in rec.get("also", []):
        out.setdefault("also_on_this_map_area", []).append(
            {"district": other["name"], "per_capita_income_2024_25_rs": other["pci"], "rank_among_31_districts": other["rank"]})
    research = os.path.join(DATA_DIR, "district_research_income", f"{district_id}.json")
    if os.path.isfile(research):
        with open(research, encoding="utf-8") as fh:
            r = json.load(fh)
        if r.get("reasons") or r.get("summary"):
            out["media_research"] = {
                "about": "What verified news and official sources say about this district's economy (page-checked).",
                "headline": r.get("headline"),
                "summary": r.get("summary"),
                "reasons": [{"factor": x["factor"], "detail": x["detail"]} for x in r.get("reasons", [])],
                "key_facts": [{"label": x["label"], "value": x["value"]} for x in r.get("keyFacts", [])],
                "responses": [x["text"] for x in r.get("responses", [])],
            }
    out["caveat"] = ("District income is output per person, not what a typical household earns; 2024-25 district "
                     "estimates are provisional.")
    return out
