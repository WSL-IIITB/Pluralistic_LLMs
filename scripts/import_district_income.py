"""
Import the official figures behind the "District Income Gap" use case:

  * Economic Survey of Karnataka 2025-26 (Directorate of Economics and Statistics, Government of Karnataka):
      Table 1.7    per capita income of 14 states and all India, 2024-25
      Table 1.8    each district's economy by sector (agriculture / industry / services), 2024-25
      Appendix 1.6 GDDP, NDDP and per capita income of all 31 districts, 2024-25
      Appendix 1.7 district per capita income, 1960-61 to 2024-25
      Table 1.6 and the summary: the state's per capita income for 2025-26 against all India
  * National Multidimensional Poverty Index: A Progress Review 2023 (NITI Aayog): each Karnataka district's share
    of people in multidimensional poverty (headcount ratio), NFHS-4 (2015-16) and NFHS-5 (2019-21).

    python3 scripts/import_district_income.py <economic-survey.pdf> <niti-mpi-2023.pdf>

Sources (both official PDFs):
    https://des.karnataka.gov.in/uploads/Economic_Survey_2025-26_English_FinalMpdf_1772796504.pdf
    https://www.niti.gov.in/sites/default/files/2023-08/India-National-Multidimentional-Poverty-Index-2023.pdf

Needs `pypdf` (only for this import; not a backend dependency). Output: backend/app/data/district_income/
karnataka.json, keyed by our district ids. Every table is cross-checked against the others and the script stops on
any mismatch. Vijayanagara (its own district since 2022-23) shares Ballari's map polygon, so it is attached to Ballari
under `also`, and the polygon also gets a combined figure computed from the two districts' NDDP and per capita income.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "backend", "app", "data", "district_income", "karnataka.json")
IDS = os.path.join(ROOT, "backend", "app", "data", "niti", "stunting", "district_ids.json")

SURVEY_URL = "https://des.karnataka.gov.in/uploads/Economic_Survey_2025-26_English_FinalMpdf_1772796504.pdf"
MPI_URL = "https://www.niti.gov.in/sites/default/files/2023-08/India-National-Multidimentional-Poverty-Index-2023.pdf"

# Every spelling the two PDFs use -> our name (district_ids.json). "Bangalore South" is Ramanagara, renamed in 2025.
ALIAS = {
    "bagalkote": "Bagalkot", "bagalkot": "Bagalkot",
    "bangalore urban": "Bengaluru Urban", "bengaluru urban": "Bengaluru Urban", "bangalore": "Bengaluru Urban",
    "bangalore rural": "Bengaluru Rural", "bengaluru rural": "Bengaluru Rural",
    "belagavi": "Belagavi", "belgavi": "Belagavi",
    "ballari": "Ballari", "bellary": "Ballari",
    "bidar": "Bidar",
    "vijayapura": "Vijayapura", "bijapur": "Vijayapura",
    "chamarajanagar": "Chamarajanagara", "chamarajanagara": "Chamarajanagara",
    "chickballapur": "Chikkaballapura", "chikkaballapur": "Chikkaballapura", "chikkaballapura": "Chikkaballapura",
    "chikkamagaluru": "Chikkamangaluru", "chickmagalur": "Chikkamangaluru",
    "chitradurga": "Chitradurga",
    "dakshina kannada": "Dakshina Kannada",
    "davangere": "Davanagere", "davanagere": "Davanagere",
    "dharwad": "Dharwad",
    "gadag": "Gadag",
    "kalaburagi": "Kalburgi", "kalaburgi": "Kalburgi", "gulbarga": "Kalburgi",
    "hassan": "Hassan",
    "haveri": "Haveri",
    "kodagu": "Kodagu",
    "kolar": "Kolar",
    "koppal": "Koppal",
    "mandya": "Mandya",
    "mysuru": "Mysuru",
    "raichur": "Raichur",
    "bangalore south": "Ramanagara", "ramanagara": "Ramanagara",
    "shivamogga": "Shivamogga",
    "tumakuru": "Tumakuru", "tumkuru": "Tumakuru",
    "udupi": "Udupi",
    "uttara kannada": "Uttara Kannada",
    "vijayanagar": "Vijayanagara", "vijayanagara": "Vijayanagara",
    "yadagiri": "Yadagiri", "yadgir": "Yadagiri",
}

NUM = r"[\d,]+(?:\.\d+)?%?"


def canon(raw: str) -> str:
    key = re.sub(r"\s*\(.*$", "", raw).replace("*", "").strip().lower()
    key = re.sub(r"\s+", " ", key)
    if key not in ALIAS:
        sys.exit(f"unknown district spelling: {raw!r}")
    return ALIAS[key]


def num(s: str) -> float:
    return float(s.replace(",", "").rstrip("%"))


def pages(path: str) -> list[str]:
    from pypdf import PdfReader  # import-time only

    return [p.extract_text(extraction_mode="layout") or "" for p in PdfReader(path).pages]


def page_with(pp: list[str], *needles: str) -> int:
    hits = [i for i, t in enumerate(pp) if all(n in t for n in needles)]
    if not hits:
        sys.exit(f"no page contains {needles}")
    return hits[0]


def rows(text: str, ncols: int) -> list[tuple[str, list[str]]]:
    """Lines '<sl> <district> <ncols numbers>' (the serial number is optional)."""
    out = []
    for line in text.splitlines():
        m = re.match(rf"^\s*(?:\d+\s+)?([A-Za-z][A-Za-z .*()]+?)\s+((?:{NUM}\s+){{{ncols - 1}}}{NUM})\s*$", line)
        if m:
            out.append((m[1].strip(), m[2].split()))
    return out


def survey(pp: list[str]) -> dict:
    res: dict = {"pages": {}}

    # Appendix 1.6 -- GDDP / NDDP / per capita income, 2024-25.
    i = page_with(pp, "Appendix 1.6", "GROSS / NET DISTRICT DOMESTIC PRODUCT")
    res["pages"]["appendix1.6"] = i + 1
    a16: dict[str, dict] = {}
    for name, v in rows(pp[i], 5):
        if name.upper() == "KARNATAKA":
            res["state"] = dict(zip(("gddp", "gddpConst", "nddp", "nddpConst", "pci"), map(num, v)))
            continue
        a16[canon(name)] = dict(zip(("gddp", "gddpConst", "nddp", "nddpConst", "pci"), map(num, v)))
    if len(a16) != 31:
        sys.exit(f"Appendix 1.6: {len(a16)} districts, expected 31")

    # Table 1.9 -- share of the state's GDDP (and per capita income again, to cross-check).
    i = page_with(pp, "Table 1.9", "District wise and Sector wise contribution")
    res["pages"]["table1.9"] = i + 1
    t19: dict[str, dict] = {}
    for name, v in rows(pp[i], 5):
        if name.lower() == "state":
            continue
        t19[canon(name)] = {"share": num(v[3]), "pci": num(v[4])}
    if len(t19) != 31:
        sys.exit(f"Table 1.9: {len(t19)} districts, expected 31")

    # Table 1.8 -- the district's own economy by sector, 2024-25 (spans two pages).
    i = page_with(pp, "Table 1.8", "Sector wise contributions to Gross District Domestic Product")
    res["pages"]["table1.8"] = i + 1
    t18: dict[str, dict] = {}
    for text in (pp[i], pp[i + 1]):
        for name, v in rows(text, 8):
            t18[canon(name)] = {"agriculture": num(v[0]), "industry": num(v[2]), "services": num(v[4]),
                                "gddp": num(v[6]), "gddpRank": int(num(v[7]))}
    if len(t18) != 31:
        sys.exit(f"Table 1.8: {len(t18)} districts, expected 31")

    # Appendix 1.7 -- per capita income history. Districts formed later have fewer values on a row; they belong to
    # the right-most years of that page.
    i = page_with(pp, "Appendix 1.7", "1960-61")
    res["pages"]["appendix1.7"] = [i + 1]
    hist: dict[str, dict[str, float]] = {}
    state_hist: dict[str, float] = {}
    j = i
    while j < len(pp) and "DISTRICT WISE PER CAPITA INCOME" in pp[j]:
        header = next(ln for ln in pp[j].splitlines() if re.search(r"\bDistrict\s+(?:19|20)\d\d-\d\d", ln))
        years = re.findall(r"\b(?:19|20)\d\d-\d\d\b", header)  # the header row only, not the footnotes
        for line in pp[j].splitlines():
            m = re.match(r"^\s*(?:\d+\s+)?([A-Za-z][A-Za-z .*()]+?)((?:\s+[\d,]+)*)\s*$", line)
            if not m or not m[2].strip():
                continue
            vals = [num(x) for x in m[2].split()]
            if len(vals) > len(years):
                sys.exit(f"Appendix 1.7 p{j + 1}: too many values for {m[1]!r}")
            ys = years[len(years) - len(vals):]
            target = state_hist if m[1].strip() == "State" else hist.setdefault(canon(m[1]), {})
            target.update(dict(zip(ys, vals)))
        if j != i:
            res["pages"]["appendix1.7"].append(j + 1)
        j += 1
        if "2024-25" in years:
            break

    # Cross-checks: the three tables must agree.
    for d, v in a16.items():
        if v["pci"] != t19[d]["pci"] or v["pci"] != hist[d]["2024-25"] or v["gddp"] != t18[d]["gddp"]:
            sys.exit(f"tables disagree for {d}: A1.6 {v['pci']}, T1.9 {t19[d]['pci']}, "
                     f"A1.7 {hist[d].get('2024-25')}, GDDP {v['gddp']} vs {t18[d]['gddp']}")
    if state_hist["2024-25"] != res["state"]["pci"]:
        sys.exit("state per capita income differs between Appendix 1.6 and 1.7")

    # Table 1.7 -- states, 2024-25 (two pages).
    i = page_with(pp, "Table 1.7", "Comparison of State Income and Per Capita Income")
    res["pages"]["table1.7"] = i + 1
    states = []
    for text in (pp[i], pp[i + 1]):
        for line in text.splitlines():
            m = re.match(r"^\s*(\d+)\s+([A-Za-z ]+?)\s+([\d,.]+)\s+([\d,]+)\s+(\d+)\s*$", line)
            if m:
                states.append({"state": m[2].strip(), "income": num(m[3].replace(".", ",")), "pci": num(m[4]),
                               "rank": int(m[5])})
            m = re.match(r"^\s*All India\s+([\d,]+)\s+([\d,]+)\s*$", line)
            if m:
                res["india2024"] = {"income": num(m[1]), "pci": num(m[2])}
        if len(states) == 14:
            break
    if len(states) != 14 or "india2024" not in res:
        sys.exit(f"Table 1.7: parsed {len(states)} states")
    ka = next(s for s in states if s["state"] == "Karnataka")
    if ka["pci"] != res["state"]["pci"]:
        sys.exit("Karnataka's per capita income in Table 1.7 differs from Appendix 1.6")
    res["states"] = states

    # 2025-26 advance estimate and the all-India figure for the same year (summary / section 1.8.2).
    text = "\n".join(pp)
    m = re.search(r"per capita income is estimated at Rs\.([\d,]+) at current prices.*?all-India average of\s+Rs\.([\d,]+)",
                  re.sub(r"\s+", " ", text))
    if not m:
        sys.exit("could not find the 2025-26 per capita income sentence (section 1.8.2)")
    res["latest"] = {"year": "2025-26", "karnataka": num(m[1]), "india": num(m[2]), "status": "advance estimate"}
    res["pages"]["section1.8"] = page_with(pp, "1.8.2 For 2025") + 1

    res["a16"], res["t19"], res["t18"], res["hist"], res["stateHist"] = a16, t19, t18, hist, state_hist
    return res


def mpi(pp: list[str]) -> dict:
    i = page_with(pp, "Karnataka: Overview of Districts")
    out: dict = {"page": i + 1, "districts": {}}
    for line in pp[i].splitlines():
        m = re.match(rf"^\s*([A-Za-z][A-Za-z ()]+?)\s+((?:{NUM}\s+){{5}}{NUM})\s*$", line)
        if not m:
            continue
        v = [num(x) for x in m[2].split()]
        out["districts"][canon(m[1])] = {
            "nameInReport": m[1].strip(),
            "2015-16": {"headcount": v[0], "intensity": v[1], "mpi": v[2]},
            "2019-21": {"headcount": v[3], "intensity": v[4], "mpi": v[5]},
        }
    if len(out["districts"]) != 30:
        sys.exit(f"NITI MPI: {len(out['districts'])} Karnataka districts, expected 30")
    flat = re.sub(r"\s+", " ", "\n".join(pp))
    m = re.search(r"Karnataka ([\d.]+)% ([\d.]+)% ([\d.]+) ([\d.]+)% ([\d.]+)% ([\d.]+)", flat)
    m2 = re.search(r"2019-21 ([\d.]+)% ([\d.]+)% ([\d.]+) 2015-16 ([\d.]+)% ([\d.]+)% ([\d.]+)", flat)
    if not m or not m2:
        sys.exit("NITI MPI: state / India headline rows not found")
    out["karnataka"] = {"2015-16": float(m[1]), "2019-21": float(m[4])}
    out["india"] = {"2015-16": float(m2[4]), "2019-21": float(m2[1])}
    return out


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    s = survey(pages(sys.argv[1]))
    p = mpi(pages(sys.argv[2]))
    with open(IDS, encoding="utf-8") as fh:
        ids: dict[str, str] = json.load(fh)["districts"]

    ranked = sorted(s["a16"], key=lambda d: -s["a16"][d]["pci"])

    def record(d: str) -> dict:
        a = s["a16"][d]
        return {
            "name": d,
            "pci": a["pci"],
            "rank": ranked.index(d) + 1,
            "gddpCrore": a["gddp"],
            "nddpCrore": a["nddp"],
            "shareOfState": s["t19"][d]["share"],
            "sectors": {k: s["t18"][d][k] for k in ("agriculture", "industry", "services")},
            # population implied by the Survey's own figures (NDDP / per capita NDDP), used only to combine districts
            "impliedPopulation": round(a["nddp"] * 1e7 / a["pci"]),
            "history": s["hist"][d],
        }

    districts: dict[str, dict] = {}
    for d in s["a16"]:
        if d == "Vijayanagara":
            continue
        rec = {"districtId": ids[d], **record(d)}
        if d in p["districts"]:
            rec["poverty"] = p["districts"][d]
        districts[ids[d]] = rec
    # Vijayanagara shares Ballari's polygon: attach it, and give the polygon a combined figure.
    ballari = districts[ids["Ballari"]]
    vij = record("Vijayanagara")
    ballari["also"] = [vij]
    pop = ballari["impliedPopulation"] + vij["impliedPopulation"]
    ballari["combined"] = {
        "names": ["Ballari", "Vijayanagara"],
        "pci": round((ballari["nddpCrore"] + vij["nddpCrore"]) * 1e7 / pop),
        "shareOfState": round(ballari["shareOfState"] + vij["shareOfState"], 1),
        "how": "Computed here from the Survey's NDDP and per capita income for the two districts "
               "(population = NDDP / per capita NDDP); not a published figure.",
    }
    missing = sorted(set(ids.values()) - set(districts))
    if missing:
        sys.exit(f"no income figures for {missing}")

    out = {
        "version": 1,
        "topic": "income",
        "measure": "Per capita income = Net District (or State) Domestic Product at current prices divided by the "
                   "projected mid-year population: output per person, not what a typical person earns.",
        "sources": {
            "survey": {
                "name": "Economic Survey of Karnataka 2025-26",
                "publisher": "Directorate of Economics and Statistics, Government of Karnataka",
                "url": SURVEY_URL,
                "pages": s["pages"],
                "note": "District estimates for 2024-25 are provisional; the Survey says sector-wise district figures "
                        "across years are still stabilising.",
            },
            "poverty": {
                "name": "National Multidimensional Poverty Index: A Progress Review 2023",
                "publisher": "NITI Aayog",
                "url": MPI_URL,
                "page": p["page"],
                "note": "Headcount ratio: share of people who are multidimensionally poor (NFHS-4 2015-16, NFHS-5 "
                        "2019-21). Ballari's figure covers Vijayanagara, and Ramanagara is today's Bengaluru South.",
            },
            "importedOn": datetime.date.today().isoformat(),
        },
        "year": "2024-25",
        "state": {
            "pci": s["state"]["pci"],
            "gddpCrore": s["state"]["gddp"],
            "history": s["stateHist"],
            "latest": s["latest"],
            "india2024": s["india2024"],
            "states2024": s["states"],
            "poverty": {"karnataka": p["karnataka"], "india": p["india"]},
        },
        "districts": dict(sorted(districts.items())),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print(f"wrote {len(districts)} districts (+ Vijayanagara under Ballari) to {os.path.relpath(OUT, ROOT)}")


if __name__ == "__main__":
    main()
