"""
Build the hardcoded knowledge pack the dashboard's chat answers from.

    python3 scripts/build_knowledge_pack.py          # write public/data/knowledge-pack.json
    python3 scripts/build_knowledge_pack.py --check  # exit 1 if the pack is stale vs its inputs

The chat model is told to answer ONLY from this pack. It is built by deterministic extraction (no
LLM), so it cannot add errors: every line is a fact already in the research data, written as one
line ending in source ids like [S12][S40] and tagged with its scope:

    (DISTRICT)   a fact about that district      (REGIONAL) / (STATEWIDE)  NOT a district's own figure
    (SYNTHESIS)  model-written summary, not a sourced fact      (PERSONA)  composite, not a real person
    (REASONING)  general reasoning on how an indicator could be linked to dropout: possible reasons, not findings

Inputs : public/data/{districts-research,districts,default-run,news-vs-data,district-income,income-research}.json, src/lib/worldview/personaCards/*.json,
         backend/app/data/karnataka_regions.json
Output : public/data/knowledge-pack.json
         {version, builtAt, sourceHash, tokenEstimate, stats, sources[], index, caveats, digest,
          regions{}, districts{}, uidai, newsVsData, analysis, personas}

Sections the chat always sends: caveats + digest. Everything else is added by the router
(src/lib/worldview/knowledgeRouter.ts) only when the question mentions it, to fit Gemma's 32k window.
"""

from __future__ import annotations

import glob
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATA = os.path.join(ROOT, "public", "data")
OUT = os.path.join(DATA, "knowledge-pack.json")
sys.path.insert(0, os.path.join(ROOT, "docs", "district-research"))
from build_converted import ALIASES  # noqa: E402  (district-name spellings; one source of truth)

CATEGORY_LABEL = {
    "economic": "poverty & child labour",
    "migration": "migration",
    "school-infrastructure": "school infrastructure & staffing",
    "social-norms": "social norms & customs",
    "gender": "child marriage & girls' exits",
    "health": "health",
    "governance": "governance, tracking & exams",
    "other": "other",
}
EVIDENCE_ORDER = {"strong": 0, "moderate": 1, "thin": 2}
EVIDENCE_WEIGHT = {"strong": 3, "moderate": 2, "thin": 1}

CAVEATS = """\
These rules always apply when you answer.
1. SCOPE. This research covers three studies in Karnataka's 30 districts: why students leave or stop attending secondary school (Classes 8-10 and the SSLC exam), under-5 child stunting (STUNTING sections), and the gap in per capita income between districts (INCOME sections). It says nothing about other topics, and about other states only the income figures the INCOME section gives. Never use one study's evidence to answer another study's question.
2. COVERAGE VARIES. Some districts are rated "thin", and even "moderate" districts often have no district-level dropout, out-of-school or SSLC figures. Many sources are old (2013-2019). Say "we found no evidence", never "it is not a factor".
3. SCOPE TAGS. A (DISTRICT) fact is about that district. A (REGIONAL) or (STATEWIDE) fact must NEVER be given as a district's own number. (SYNTHESIS) is a model-written summary, not a sourced fact. (PERSONA) is a composite character, not a real person. (REASONING) is general reasoning about how an indicator could be linked to dropout: give it as possible reasons, with no citation.
4. CASEFILE RATES. Each district has a dropout rate from the LKI-SSM casefile dataset. The very low rates for Udupi and Dakshina Kannada, and the high rate for Uttara Kannada, are not explained by any source we found. Vijayanagara is not covered separately from Ballari; sub-areas (Bengaluru North/South, Chikkodi, Madhugiri, Sirsi) are not separately covered.
5. UIDAI/NITI FACTORS. Two official files name a "dominant factor" per district. The state-level method gives the same factor (household sanitation) to every district and differs only in the value; the district-level method picks a factor per district. What the numeric "value" measures is UNVERIFIED: do not interpret values, compare them across districts, or blend the two methods. A dominant factor is a statistical flag, not a proven cause. When asked why a factor is dominant or how it relates to dropout, explain the possible links: the (REASONING) pathways in the UIDAI section, the district's "how it could work" line, and the district's documented reasons where they connect. The evidence-check results are there too, for when the user asks for proof.
6. SSLC. A pass rate is not a dropout rate. The 2025 and 2026 pass rates in the sources conflict and use different bases; never present them as a trend.
7. PERSONAS AND SYNTHESES. The 12 personas are composites built from public data. Persona replies and "consolidated answers" are model-written, not evidence.
8. Do not give policy advice or opinions beyond what the research states.
9. NITI PRESCRIPTIVE MODEL. A second NITI analysis (UDISE 2023-24 and NFHS-5) fits one straight line per factor across Karnataka's districts and ranks each district's "top three changes": the factors whose 10% improvement the lines link most to lower dropout. It is a correlation, not proof that changing a factor would lower dropout. The dashboard shows the "feasible" ranking (percentages capped at 100%) first; NITI's own published ranking is dominated by factors already near 100% (toilets, libraries). Unlike the dominant-factor files in rule 5, these factor values ARE plain indicator values (for example 86% of classrooms in good condition) and may be quoted. The dropout rates in that file come from the NITI workbook, a different source from the casefile rate: never mix them.
10. STUNTING. The stunting study has: NFHS-6 district stunting rates and the NITI team's PROVISIONAL stunting model (one linear model across Karnataka's districts; for a 20% cut it prescribes how far each of 11 factors would have to move), and media research collected by automated web search; every number in a claim was checked to be on its cited page and attributable to the district, but claims without numbers were not checked word by word. Mandya has no stunting figures. "No local evidence" means our search found none, not that the factor does not matter. NFHS-5 and NFHS-6 figures both appear in sources: always name which.
11. DISTRICT CONTEXT (OUTSIDE). DISTRICT CONTEXT sections are background profiles of each district (economy, population, income, HDI, literacy, strengths, challenges, programmes, goals) from District Mocha, an outside AI-assisted development dashboard by another team. They are not this study's research: their figures have no per-figure sources and were not checked by us, and they may use different years from our sources. Always attribute them ("according to District Mocha, an outside dashboard"). Use them to describe a district's background, never as evidence for why students drop out or children are stunted, and never mix their figures with this study's figures as if they were one dataset. District Mocha's income figures are not the official ones: for income use the INCOME sections.
12. INCOME. The INCOME sections give official per capita income (net district product divided by population: output per person, not what a typical person earns) from the Economic Survey of Karnataka 2025-26; 2024-25 district figures are provisional. Karnataka ranks 3rd of the 14 states the Survey compares, after Delhi and Telangana: never call it the richest state. Rupee figures from different decades are at current prices with different base years: compare districts within a year or as multiples of the state average, never as growth in rupees. Poverty figures are NITI Aayog's multidimensional poverty headcount (2015-16 and 2019-21), a different measure from income. Vijayanagara has its own income figures but shares Ballari's map area and poverty figure. The media research describes local conditions; it mostly does not explain why a district ranks where it does, and it does not prove what causes a district's income."""


def artefact_lines(pres: dict, info: dict) -> list[str]:
    """Why NITI's published ranking puts near-saturated factors (toilets, libraries) first: computed from the data."""
    out = []
    areas = [a for d in pres["districts"].values() for a in d["areas"]]
    for name in ("% Schools with Functional Total Toilets", "% Schools with Library"):
        f = info[name]
        first = sum(1 for a in areas if a["topNiti"][:1] == [name])
        top3 = sum(1 for a in areas if name in a["topNiti"])
        past = sum(1 for a in areas for x in a["factors"] if x["name"] == name and x["pastLimit"])
        out.append(
            f"WHY {f['short'].upper()} RANKS HIGH IN NITI'S PUBLISHED RANKING (a method artefact): Karnataka's rows already have {f['karnataka']['min']}-{f['karnataka']['max']}% "
            f"(median {f['karnataka']['median']}%). The published formula improves a factor by 10% of its own value, which pushes the value past 100% in {past} of "
            f"{len(areas)} rows; with the fitted line's slope of {f['slope']:.2f}, predicted dropout then falls far, often below zero, so the effect hits the 100 cap. "
            f"That is why it is #1 in {first} and in the top three in {top3} of {len(areas)} rows of NITI's published ranking although almost nothing is left to improve. "
            "Capping the value at 100% (the feasible ranking) removes the artefact.")
    return out


# How each Karnataka factor could be linked to dropout. General reasoning about what the indicator measures
# (tagged REASONING), so the chat can explain a flag instead of only reporting that local sources were silent.
# No statistics, places or claims about districts here.
FACTOR_REASONING = [
    "HOW EACH KARNATAKA FACTOR COULD BE LINKED TO DROPOUT (REASONING: general reasoning about what each indicator measures; possible links, not findings of this study). "
    "The workbooks do not say whether more or less of an indicator goes with higher dropout, so a link can run either way.",
    "- Household sanitation (% population in households with improved sanitation), the state-level factor (REASONING): without a toilet at home, "
    "adolescent girls may have to go out in the open, which raises safety worries and can lead families to keep older girls at home; poor sanitation "
    "spreads diarrhoea and other infections, so children miss days and fall behind; girls need privacy and water for menstrual hygiene and may miss "
    "days each month without it; and low household sanitation also marks poorer, more remote households, where pressures such as work, early "
    "marriage and distance are stronger, so it can stand in for household deprivation as much as act directly.",
    "- English-medium schools (% schools with instruction medium English), the district-level factor in most districts (REASONING): a child who "
    "studied in Kannada or another home language can struggle when lessons, textbooks or exams lean on English, fail, and leave; where English-medium "
    "private schools are common, families who can afford them move children out of government schools, which then shrink or close, leaving poorer "
    "children with longer distances; English-medium private schooling usually means fees that strain poorer households; children of migrant "
    "families whose home language differs from the school's can feel shut out; and the share of English-medium schools also tracks how urban and "
    "how well-off an area is, so it may stand in for household means and access to schooling rather than language alone.",
    "- Schools with a functional protected well (% schools), the district-level factor for Bengaluru Urban and Mysuru (REASONING): it indicates "
    "whether a school has a safe, protected drinking-water source; without safe water children may fall ill from unsafe water or leave school "
    "grounds to drink, losing time; girls need water for toilets and menstrual hygiene and may stay home on some days without it; an open or "
    "unprotected well on school grounds is a safety hazard that can worry parents; and depending on wells rather than piped supply can mark "
    "under-served or fast-growing peri-urban schools with weaker facilities and crowded classrooms, so the factor may stand in for overall school "
    "conditions; seasonal water shortages can add to all of these.",
    "- Any other indicator (REASONING): reason the same way: what it measures at home or at school, and how that could stop a child attending, "
    "keeping up, or staying in school.",
]


def r1(x: float) -> str:
    """One decimal, half up, ignoring float noise (29.349999999999998 -> '29.4'), as the dashboard rounds."""
    from decimal import ROUND_HALF_UP, Decimal
    return str(Decimal(repr(round(x, 9))).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def read(path: str):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def toks(text: str) -> int:
    return -(-len(text) // 4)  # conservative: ~4 characters per token


def region_short_name(entry: dict | None, st: dict) -> str:
    """'Raichur 46.3%' for a statewide highest/lowest entry of niti-stunting.json."""
    if not entry:
        return "n/a"
    d = st["districts"].get(entry["districtId"], {})
    return f"{d.get('area', entry['districtId'])} {entry['value']}%"


def input_files() -> list[str]:
    return sorted(
        [
            os.path.join(DATA, "districts-research.json"),
            os.path.join(DATA, "districts.json"),
            os.path.join(DATA, "default-run.json"),
            os.path.join(DATA, "news-vs-data.json"),
            os.path.join(DATA, "niti-prescriptive.json"),
            os.path.join(DATA, "niti-stunting.json"),
            *glob.glob(os.path.join(DATA, "stunting-research.json")),
            *glob.glob(os.path.join(DATA, "district-mocha.json")),
            *glob.glob(os.path.join(DATA, "district-income.json")),
            *glob.glob(os.path.join(DATA, "income-research.json")),
            os.path.join(ROOT, "backend", "app", "data", "karnataka_regions.json"),
            *glob.glob(os.path.join(ROOT, "src", "lib", "worldview", "personaCards", "*.json")),
            *glob.glob(os.path.join(ROOT, "src", "lib", "worldview", "personaCards", "studyLens", "*.json")),
            os.path.abspath(__file__),
        ]
    )


def source_hash() -> str:
    h = hashlib.sha256()
    for f in input_files():
        h.update(os.path.basename(f).encode())
        h.update(open(f, "rb").read())
    return h.hexdigest()[:16]


SSLC_NOTE = " (NOTE: SSLC pass rate/rank, not a dropout rate; never compare across years)"


# Reasoning lines (possible links) mention the SSLC exam and Karnataka ranks without being pass-rate figures; this
# prefix keeps sslc() from tagging them and is stripped before the line is stored.
NO_SSLC_TAG = "\x00"


def sslc(line: str) -> str:
    """Tag lines about SSLC pass rates/ranks so the model cannot read them as dropout or as a trend."""
    return line + SSLC_NOTE if re.search(r"SSLC", line) and re.search(r"pass|rank|result|topper", line, re.I) else line


def scope_tag(label: str) -> str:
    l = label.lower()
    if l.startswith("statewide"):
        return "(STATEWIDE)"
    if any(w in l for w in ("region", "division", "hyderabad-karnataka")):
        return "(REGIONAL)"
    return "(DISTRICT)"


def build() -> dict:
    research = read(os.path.join(DATA, "districts-research.json"))
    profiles = {d["districtId"]: d for d in read(os.path.join(DATA, "districts.json"))["districts"]}
    methods = read(os.path.join(DATA, "districts.json"))["methods"]
    run = read(os.path.join(DATA, "default-run.json"))
    regions = {r["id"]: r for r in read(os.path.join(ROOT, "backend", "app", "data", "karnataka_regions.json"))["regions"]}
    region_short = {rid: r["short_name"] for rid, r in regions.items()}

    # ---- global source ids (S1..) --------------------------------------------------------------
    sources: list[dict] = []
    gid_by_url: dict[str, str] = {}
    local_to_global: dict[str, dict[int, str]] = {}
    why_to_global: dict[str, dict[int, str]] = {}
    for did in sorted(research):
        local_to_global[did] = {}
        for s in research[did]["sources"]:
            if s["url"] not in gid_by_url:
                gid = f"S{len(sources) + 1}"
                gid_by_url[s["url"]] = gid
                sources.append({"id": gid, "title": s["title"][:150], "outlet": s["outlet"], "date": s["date"], "type": s["type"], "url": s["url"]})
            local_to_global[did][s["id"]] = gid_by_url[s["url"]]
        # the "why is this factor dominant" answer carries its own source list (ids local to that block)
        why_to_global[did] = {}
        for s in (research[did].get("dominantFactorWhy") or {}).get("sources", []):
            if s["url"] not in gid_by_url:
                gid = f"S{len(sources) + 1}"
                gid_by_url[s["url"]] = gid
                sources.append({"id": gid, "title": s["title"][:150], "outlet": s["outlet"], "date": s["date"], "type": s["type"], "url": s["url"]})
            why_to_global[did][s["id"]] = gid_by_url[s["url"]]

    pre_to_global: dict[str, dict[int, str]] = {}
    for did in sorted(research):
        pre_to_global[did] = {}
        for s in (research[did].get("prescriptiveEvidence") or {}).get("sources", []):
            if s["url"] not in gid_by_url:
                gid = f"S{len(sources) + 1}"
                gid_by_url[s["url"]] = gid
                sources.append({"id": gid, "title": s["title"][:150], "outlet": s["outlet"], "date": s["date"], "type": s["type"], "url": s["url"]})
            pre_to_global[did][s["id"]] = gid_by_url[s["url"]]
    pres = read(os.path.join(DATA, "niti-prescriptive.json"))
    pres_info = {f["name"]: f for f in pres["factors"]}
    nvd_districts = read(os.path.join(DATA, "news-vs-data.json"))["districts"]

    def cites(did: str, ids: list[int]) -> str:
        return "".join(f"[{local_to_global[did][i]}]" for i in ids if i in local_to_global[did])

    # ---- aggregate stats -----------------------------------------------------------------------
    cat_districts: dict[str, set] = {}
    region_cats: dict[str, dict[str, int]] = {}
    verdicts = {"state": {}, "district": {}}
    why_tally: dict[str, dict[str, int]] = {"state": {}, "district": {}}
    why_districts = 0
    coverage: dict[str, int] = {}
    outlets = set()
    headlines = 0
    for did, d in research.items():
        coverage[d["coverage"]] = coverage.get(d["coverage"], 0) + 1
        headlines += len(d["headlines"])
        outlets |= {s["outlet"] for s in d["sources"]}
        for r in d["reasons"]:
            cat_districts.setdefault(r["category"], set()).add(did)
            rc = region_cats.setdefault(d["regionId"], {})
            rc[r["category"]] = rc.get(r["category"], 0) + EVIDENCE_WEIGHT[r["evidence"]]
        for c in d.get("officialFactorCheck", []):
            verdicts[c["method"]][c["verdict"]] = verdicts[c["method"]].get(c["verdict"], 0) + 1
        why_block = d.get("dominantFactorWhy") or {}
        if why_block.get("entries"):
            why_districts += 1
            for e in why_block["entries"]:
                why_tally[e["method"]][e["verdict"]] = why_tally[e["method"]].get(e["verdict"], 0) + 1
    categories = sorted(cat_districts.items(), key=lambda kv: -len(kv[1]))
    stats = {
        "districts": len(research), "sources": len(sources), "outlets": len(outlets), "headlines": headlines,
        "coverage": coverage, "verdicts": verdicts,
        "categories": {c: len(s) for c, s in categories},
    }

    def rate_text(did: str) -> str:
        p = profiles.get(did, {})
        if p.get("dropoutRate") is not None:
            return f"{p['dropoutRate']}%"
        subs = p.get("subAreas") or []
        return "; ".join(f"{s['name']} {s['dropoutRate']}%" for s in subs) or "n/a"

    def top_cats(rid: str, n: int = 3) -> list[str]:
        best = sorted(((c, v) for c, v in region_cats.get(rid, {}).items() if c != "other"), key=lambda kv: -kv[1])[:n]
        return [CATEGORY_LABEL[c] for c, _ in best]

    # ---- district sections ---------------------------------------------------------------------
    districts: dict[str, str] = {}
    for did, d in sorted(research.items()):
        L = [f"DISTRICT: {d['name']} ({region_short[d['regionId']]} region) | coverage: {d['coverage']} | casefile dropout rate: {rate_text(did)}"]
        if d["coverage"] == "thin":
            L.append(f"COVERAGE NOTE: the evidence on why students leave school in {d['name']} is THIN. Start any answer about dropout reasons here by saying so. "
                     "(The verified sources on the NITI model's top changes further down describe school conditions, not reasons students gave for leaving.)")
        L.append(f"Headline (DISTRICT): {d['headline']}")
        L.append(f"Summary (DISTRICT): {d['summary']}")
        L.append("Reasons students leave, strongest evidence first:")
        for r in sorted(d["reasons"], key=lambda r: EVIDENCE_ORDER[r["evidence"]]):
            L.append(f"- [{r['evidence']} evidence] {r['factor']} (DISTRICT): {r['detail']} {cites(did, r['sources'])}".rstrip())
        if d["keyFacts"]:
            L.append("Key facts:")
            for f in d["keyFacts"]:
                L.append(f"- {f['label']}: {f['value']} {scope_tag(f['label'])} {cites(did, f['sources'])}".rstrip())
        if d.get("responses"):
            L.append("What is being done locally:")
            for r in d["responses"]:
                L.append(f"- {r['text']} {cites(did, r['sources'])}".rstrip())
        # Only what local sources showed goes in; a check that found nothing adds no line (the chat explains possible
        # links instead of reporting what the research did not find).
        shown = [c for c in d.get("officialFactorCheck") or [] if c["verdict"] != "no-evidence"]
        if shown:
            L.append("What local sources say about the UIDAI/NITI factors:")
            for c in shown:
                L.append(f"- {c['method']}-method factor \"{c['factor']}\": {c['verdict']}. {c['note']} {cites(did, c['sources'])}".rstrip())
        why = d.get("dominantFactorWhy") or {}
        if why.get("entries"):
            L.append("How each UIDAI/NITI dominant factor could matter here:")
            for e in why["entries"]:
                def proofs(scope: str) -> str:
                    return " ".join(
                        f"{p['claim']} " + "".join(f"[{why_to_global[did][i]}]" for i in p["sources"] if i in why_to_global[did])
                        for p in e["proof"] if p["scope"] == scope
                    )
                parts = [f"- {e['method']}-method factor \"{e['factor']}\":"]
                if e.get("mechanism"):
                    parts.append(f"how it could work (REASONING): {e['mechanism']}.")
                if e["verdict"] in ("supported", "partly") and e.get("why"):
                    parts.append(f"Model-written reasoning (SYNTHESIS): {e['why']}")
                if proofs("district"):
                    parts.append(f"Proof about this district (DISTRICT): {proofs('district')}")
                if proofs("general"):
                    parts.append(f"General research from elsewhere, not local evidence (GENERAL): {proofs('general')}")
                if len(parts) > 1:
                    L.append(NO_SSLC_TAG + " ".join(parts))
        for a in pres["districts"].get(did, {}).get("areas", []):
            rates = ", ".join(x for x in [
                f"2023-24 {a['dropout2023_24']:.1f}%" if a.get("dropout2023_24") is not None else "",
                f"2024-25 file {a['dropout2024_25']:.1f}%" if a.get("dropout2024_25") is not None else ""] if x)
            byname = {f["name"]: f for f in a["factors"]}
            top = "; ".join(f"{i}. {pres_info[n]['short']} ({byname[n]['value']:.1f}{'' if n == 'Teachers per 100 students' else '%'}, rank {byname[n]['rank']} of 35)"
                            for i, n in enumerate(a["topFeasible"], 1))
            weak = ", ".join(f"{pres_info[f['name']]['short']} (rank {f['rank']})" for f in sorted(a["factors"], key=lambda f: -f["rank"])[:3])
            L.append(f"NITI prescriptive model, {a['area']} (correlation across districts, not proof of cause; NITI workbook dropout rate {rates}, a different source from the casefile rate): "
                     f"top three changes (feasible ranking) {top}. NITI's own published ranking: {', '.join(pres_info[n]['short'] for n in a['topNiti'])}. Where it ranks lowest in Karnataka: {weak}.")
        pre = research[did].get("prescriptiveEvidence") or {}
        with_reports = [c for c in pre.get("changes", []) if c["findings"]]
        if with_reports:
            L.append("Local reports on those top changes (each page checked):")
            for c in with_reports:
                cl = " ".join(f"{k['claim']} ({'statewide' if k['scope'] == 'state' else k['stance']}) " + "".join(
                    f"[{pre_to_global[did][i]}]" for i in k["sources"] if i in pre_to_global[did]) for k in c["findings"])
                L.append(f"- {pres_info[c['factor']]['short']}: {cl}".rstrip())
        for c in nvd_districts.get(did, {}).get("topChanges", []):
            L.append(f"{NO_SSLC_TAG}- {c['short']} (model's #{c['rank']}), how it could connect to the news here (REASONING): {c['line']}")
        nd = nvd_districts.get(did)
        if nd and nd.get("connections"):
            L.append("How the news and the UIDAI/NITI data may connect here (REASONING: possible links, not findings):")
            for c in nd["connections"]:
                L.append(f"{NO_SSLC_TAG}- {c['title']}: {c['text']} {cites(did, c.get('reasonSources', []))}".rstrip())
        if d["headlines"]:
            L.append("Recent coverage:")
            for h in d["headlines"][:3]:
                L.append(f"- {h['outlet']}{(' ' + h['date']) if h['date'] else ''}: {h['title']} - {h['takeaway']}")
        if d["gaps"]:
            L.append(f"Gaps (what we could not find): {d['gaps']}")
        districts[did] = "\n".join(l[len(NO_SSLC_TAG):] if l.startswith(NO_SSLC_TAG) else sslc(l) for l in L)

    # ---- region sections -----------------------------------------------------------------------
    sv = run.get("storyVsOfficial", {})
    ps = run.get("personaSimilarity", {})
    region_sections: dict[str, str] = {}
    for rid, r in regions.items():
        members = [(did, research[did]) for did in r["district_ids"] if did in research]
        rates = [profiles[did]["dropoutRate"] for did, _ in members if profiles.get(did, {}).get("dropoutRate") is not None]
        L = [f"REGION: {r['name']} | {len(members)} districts | average casefile dropout rate: {r1(sum(rates) / len(rates))}%" if rates else f"REGION: {r['name']}"]
        L.append(f"Most-documented reasons across its districts (DISTRICT-level evidence, summed): {', '.join(top_cats(rid)) or 'mixed'}.")
        L.append("Districts:")
        for did, d in sorted(members, key=lambda m: m[1]["name"]):
            L.append(sslc(f"- {d['name']} (casefile rate {rate_text(did)}, {d['coverage']} coverage): {d['headline']}"))
            top = sorted(d["reasons"], key=lambda r: EVIDENCE_ORDER[r["evidence"]])[:3]
            if top:
                L.append("    Top documented reasons here (DISTRICT): " + "; ".join(
                    f"{r['factor']} [{r['evidence']}] {cites(did, r['sources'])}".rstrip() for r in top))
        if rid in ps and ps[rid].get("status") == "ok":
            p = ps[rid]
            L.append(
                f"Persona analysis (SYNTHESIS, from a saved model run): answers in this region's male / female persona voice scored "
                f"{p['maleSimilarity']:.2f} / {p['femaleSimilarity']:.2f} similarity to a generic Karnataka answer (1.00 = identical; lower = the generic answer misses more of this region)."
            )
        if rid in sv and sv[rid].get("consolidatedAnswer"):
            L.append(f"Story Mode vs UIDAI/NITI, consolidated answer for the region (SYNTHESIS, model-written): {sv[rid]['consolidatedAnswer']}")
        region_sections[rid] = "\n".join(L)

    # ---- UIDAI/NITI section --------------------------------------------------------------------
    U = ["UIDAI / NITI AAYOG DOMINANT-FACTOR DATA (official statistics) and our check against local evidence",
         f"State-level method: {methods['state']}",
         f"District-level method: {methods['district']}",
         "Verdicts from checking each district's factor against local media/government/NGO evidence: " +
         "; ".join(f"{m}-method: " + ", ".join(f"{v} {n}" for v, n in sorted(t.items())) for m, t in verdicts.items()) +
         ". 'no-evidence' means the sources were silent, not that the factor is irrelevant.",
         *([f"Deep-research answers to 'why is this district's dominant factor dominant?' (each proof item checked against its page) exist for {why_districts} of {len(research)} districts. Verdicts: " +
            "; ".join(f"{m}-method: " + ", ".join(f"{v} {n}" for v, n in sorted(t.items())) for m, t in why_tally.items() if t) +
            ". 'partly' means only general research from elsewhere supports the mechanism, not local evidence; 'no-evidence' means nothing was found; none was supported by district-specific proof."] if why_districts else []),
         *FACTOR_REASONING,
         "Factor rows per district (value meaning unverified; never blend methods):"]
    for did in sorted(profiles):
        p = profiles[did]
        name = research[did]["name"] if did in research else did
        rows = "; ".join(f"{f['method']}-method{(' ' + f['area']) if f['area'].lower() != name.lower() else ''}: {f['factor']} = {f['value']}" for f in p.get("nitiFactors", []))
        U.append(f"- {name}: {rows or 'no rows'}")
    uidai = "\n".join(U)

    # ---- news vs data (scripts/build_news_vs_data.py: counts + templated sentences, no LLM) -------
    nvd = read(os.path.join(DATA, "news-vs-data.json"))
    s = nvd["statewide"]
    cl = s["news"]["childLabour"]
    hl = s["news"]["headlines"]
    nat = s["data"]["national"]
    N = ["NEWS VS DATA: how the news research and the UIDAI/NITI data, which name different main factors, may connect. Counts come "
         "from the research files and the two workbooks; the links are general reasoning (REASONING), shown as possible links.",
         f"Overview: {s['lead']}",
         "What the news says (districts whose news reports each reason, of " + str(s["districts"]) + "): " +
         "; ".join(f"{c['label']} {c['districts']}" for c in s["news"]["categories"]) + ".",
         f"Child labour is named outright in {len(cl['districts'])} districts ({', '.join(cl['districts'])}). Of {hl['total']} headlines, "
         f"{hl['childMarriage']} are about child marriage, {hl['childLabour']} about child labour and {hl['language']} about the language of instruction.",
         "What the data says: state-level factor " + "; ".join(f"{f['factor']} on {f['rows']} Karnataka rows" for f in s["data"]["stateFactors"]) +
         ". District-level factor " + "; ".join(f"{f['factor']} on {f['rows']} rows" for f in s["data"]["districtFactors"]) +
         f". Across India the district-level factor '{nat['topDistrictFactor']}' is named for {nat['topDistrictFactorRows']} of {nat['rows']} districts. "
         "The workbooks' factors are all school, teacher, inspection, household-amenity or women's-schooling indicators; "
         f"factors that measure child labour, marriage, migration or income: {', '.join(nat['socialFactors']) or 'none'}.",
         "Where they already meet: news reasons about the language of instruction: " +
         ("; ".join(f"{x['name']} \"{x['factor']}\"" for x in s["meet"]["touchingLanguage"]) or "none") +
         (f". Research from elsewhere: {'; '.join(s['meet']['generalClaims'])}." if s["meet"]["generalClaims"] else "."),
         "How they connect (REASONING):"]
    for i, d in enumerate(s["connections"], 1):
        N.append(f"{i}. {d['title']}: {d['text']}")
    N.append("Per district (news: main reason groups | data: district-level factor with its share and rank among Karnataka's 35 rows | first possible link):")
    for did, d in sorted(nvd["districts"].items(), key=lambda kv: kv[1]["name"]):
        drow = next((f for f in d["data"] if f["method"] == "district"), None)
        dfac = (f"{drow['short']} {drow['share']:.1f}% (rank {drow['shareRank']})" if drow and drow.get("share") is not None
                else (drow["short"] if drow else "none"))
        first = next((c for c in d["connections"] if c["title"] != "Where they already meet"), None)
        N.append(f"- {d['name']}: news {', '.join(d['news']['topCategories'][:3])} | data {dfac} | {first['title']}: {first['text'] if first else ''}")
    news_vs_data = "\n".join(N)

    # ---- NITI prescriptive model (public/data/niti-prescriptive.json) ---------------------------
    nvs = read(os.path.join(DATA, "news-vs-data.json"))["statewide"].get("prescriptive", {})
    R = ["NITI PRESCRIPTIVE MODEL (the NITI team's district model; " + pres["source"]["dataset"] + ")",
         f"Model: {pres['method']['model']} Top changes: {pres['method']['sensitivity']} {pres['method']['contribution']}",
         f"Two rankings, never blended. Feasible (shown first): {pres['method']['feasible']} NITI as published: {pres['method']['niti']}",
         pres["method"]["step"], pres["method"]["caveat"],
         "How often each factor is among a row's top three (of " + str(pres["source"]["karnatakaRows"]) + " Karnataka rows). Feasible: " +
         "; ".join(f"{pres_info[n]['short']} {k}" for n, k in list(pres["statewide"]["topFeasible"].items())[:8]) +
         ". NITI as published: " + "; ".join(f"{pres_info[n]['short']} {k}" for n, k in list(pres["statewide"]["topNiti"].items())[:5]) + ".",
         *([f"Model vs sources vs news (statewide): {nvs['text']}"] if nvs else []),
         *artefact_lines(pres, pres_info),
         "The 18 factors: what each measures, and how it could be linked to dropout (REASONING: general reasoning, not a finding):"]
    for f in pres["factors"]:
        R.append(f"- {f['short']} [{f['bucket']}; {f['better']} is linked to lower dropout; Karnataka median {f['karnataka']['median']}]: {f['measures']} (REASONING) {f['why']} What a change looks like: {f['change']}")
    prescriptive = "\n".join(R)

    # ---- analysis (story vs official + persona similarity, from the saved run) -------------------
    A = [f"ANALYSIS FROM A SAVED MODEL RUN (everything here is SYNTHESIS, model-written, not sourced evidence). Question asked: \"{run['query']}\" ({run.get('mode', '?')} mode)."]
    if sv.get("karnataka-statewide"):
        s = sv["karnataka-statewide"]
        if s.get("comparison"):
            A.append(f"Statewide, Story Mode vs UIDAI/NITI comparison: {s['comparison']}")
        if s.get("consolidatedAnswer"):
            A.append(f"Statewide consolidated answer: {s['consolidatedAnswer']}")
    sims = [(rid, p) for rid, p in ps.items() if p.get("status") == "ok"]
    if sims:
        matches = [((p["maleSimilarity"] + p["femaleSimilarity"]) / 2, rid) for rid, p in sims]
        gaps = [abs(p["maleSimilarity"] - p["femaleSimilarity"]) for _, p in sims]
        A.append(
            f"Persona similarity: a generic Karnataka answer matches region-voiced answers {sum(m for m, _ in matches) / len(matches):.2f} on average "
            f"(0-1 scale), ranging from {min(matches)[0]:.2f} ({region_short[min(matches)[1]]}) to {max(matches)[0]:.2f} ({region_short[max(matches)[1]]}). "
            f"Male and female persona voices in the same region differ by {sum(gaps) / len(gaps):.2f} on average, so region matters more than gender in this run."
        )
    analysis = "\n".join(A)

    # ---- personas ------------------------------------------------------------------------------
    P = ["PERSONAS: 12 composite characters (a man and a woman per region) built from public data -- (PERSONA), not real people. Facts about them are regional context, not sourced evidence."]
    for path in sorted(glob.glob(os.path.join(ROOT, "src", "lib", "worldview", "personaCards", "*.json"))):
        rid = os.path.basename(path)[:-5]
        lens_path = os.path.join(os.path.dirname(path), "studyLens", f"{rid}.json")
        lenses = read(lens_path) if os.path.isfile(lens_path) else {}
        for gender, c in read(path).items():
            pressures = "; ".join(f"{p['label']}: {p['detail']}" for p in lenses.get(gender, {}).get("schoolPressures", []))
            P.append(
                f"- {region_short.get(rid, rid)} / {gender}: {c['name']}, {c['ageLabel']}, {c['role']}, {c['place']}"
                f"{', ' + c['community'] if c['community'] else ''}. {c['tagline']} Worries: {', '.join(c['worries'])}."
                + (f" Study lens (the dropout study's reading of this household, not part of the persona): {pressures}." if pressures else "")
            )
    P.append("Beyond these 12, the dashboard's persona library holds district-level personas (a man and a woman per district) that users can generate, fine-tune and ask questions; those are not part of this study's findings.")
    personas = "\n".join(P)

    # ---- digest (always sent) ------------------------------------------------------------------
    strong_total = sum(1 for d in research.values() for r in d["reasons"] if r["evidence"] == "strong")
    D = [f"STUDY: why students leave secondary school (Classes 8-10 / SSLC) across Karnataka. Researched {stats['districts']} districts in {len(regions)} regions "
         f"from {stats['sources']} sources ({stats['outlets']} outlets, {stats['headlines']} news items, plus government and NGO reports). "
         f"Coverage: {coverage.get('moderate', 0)} districts moderate, {coverage.get('thin', 0)} thin. Every figure was checked against its cited page.",
         "Reasons documented, by number of districts: " + "; ".join(f"{CATEGORY_LABEL[c]} {len(s)} of {stats['districts']}" for c, s in categories if c != "other") + ".",
         "Regions: " + "; ".join(f"{region_short[rid]} (avg casefile dropout {r1(sum(profiles[d]['dropoutRate'] for d in r['district_ids'] if profiles.get(d, {}).get('dropoutRate') is not None) / max(1, sum(1 for d in r['district_ids'] if profiles.get(d, {}).get('dropoutRate') is not None)))}%; main reasons: {', '.join(top_cats(rid, 2))})" for rid, r in regions.items()) + ".",
         "UIDAI/NITI factor checks: " + "; ".join(f"{m}-method " + ", ".join(f"{v} {n}" for v, n in sorted(t.items())) for m, t in verdicts.items()) + " (no-evidence = sources silent).",
         "District index (name | region | coverage | casefile dropout rate | headline):"]
    for did, d in sorted(research.items(), key=lambda kv: kv[1]["name"]):
        D.append(sslc(f"- {d['name']} | {region_short[d['regionId']]} | {d['coverage']} | {rate_text(did)} | {d['headline']}"))
    D.append(f"Best-evidenced findings ({strong_total} reasons rated strong):")
    for did, d in sorted(research.items(), key=lambda kv: kv[1]["name"]):
        for r in d["reasons"]:
            if r["evidence"] == "strong":
                D.append(sslc(f"- {d['name']} (DISTRICT): {r['factor']} - {r['detail']} {cites(did, r['sources'])}".rstrip()))
    digest = "\n".join(D)

    # ---- stunting (second study) ---------------------------------------------------------------
    stunting_text, stunting_districts = "", {}
    st_path, sr_path = os.path.join(DATA, "niti-stunting.json"), os.path.join(DATA, "stunting-research.json")
    if os.path.isfile(st_path):
        st = read(st_path)
        sr = read(sr_path) if os.path.isfile(sr_path) else {}
        finfo = {f["name"]: f for f in st["factors"]}
        st_gid: dict[str, dict[int, str]] = {}
        for did in sorted(sr):
            st_gid[did] = {}
            for src in sr[did]["sources"]:
                if src["url"] not in gid_by_url:
                    gid = f"S{len(sources) + 1}"
                    gid_by_url[src["url"]] = gid
                    sources.append({"id": gid, "title": src["title"][:150], "outlet": src["outlet"], "date": src["date"], "type": src["type"], "url": src["url"]})
                st_gid[did][src["id"]] = gid_by_url[src["url"]]
        cite = lambda did, ids: "".join(f" [{st_gid[did][i]}]" for i in ids if i in st_gid.get(did, {}))  # noqa: E731
        T = [
            "STUNTING STUDY: under-5 child stunting in Karnataka (NFHS-6) and the NITI team's PROVISIONAL stunting model.",
            f"Model: {st['method']['model']} {st['method']['target']} {st['method']['allocation']} {st['method']['prescribed']} {st['method']['caveat']}",
            f"Statewide (STATEWIDE): district mean {st['statewide']['mean']}%, highest {region_short_name(st['statewide']['highest'], st)} , lowest {region_short_name(st['statewide']['lowest'], st)}. No figures for: {', '.join(st['source']['missing']) or 'none'}.",
            "Factors (correlation r with stunting across districts; Karnataka range): " + "; ".join(
                f"{f['short']} [{f['bucket']}] r={f['pearson']:.2f}, {f['karnataka']['min']:.0f}-{f['karnataka']['max']:.0f}%, {f['better']} is better" for f in st["factors"]),
            "District stunting, highest first: " + ", ".join(
                f"{d['area']} {d['stunting']}%" for d in sorted((d for d in st["districts"].values() if d["stunting"] is not None), key=lambda d: -d["stunting"])) + ".",
        ]
        if sr:
            cats: dict[str, int] = {}
            verdicts: dict[str, dict[str, int]] = {}
            for f in sr.values():
                for c in {r["category"] for r in f["reasons"]}:
                    cats[c] = cats.get(c, 0) + 1
                for w in f["modelFactorWhy"]:
                    v = verdicts.setdefault(finfo.get(w["factor"], {}).get("short", w["factor"]), {})
                    v[w["verdict"]] = v.get(w["verdict"], 0) + 1
            cov: dict[str, int] = {}
            for f in sr.values():
                cov[f["coverage"]] = cov.get(f["coverage"], 0) + 1
            T.append(f"Media research: {len(sr)} districts, coverage " + ", ".join(f"{v} {k}" for k, v in sorted(cov.items())) + ".")
            T.append("What the news points to, by number of districts: " + "; ".join(f"{k} {v}" for k, v in sorted(cats.items(), key=lambda kv: -kv[1])) + ".")
            T.append("Local evidence for the model's top prescribed factors (districts): " + "; ".join(
                f"{k}: " + ", ".join(f"{n} {v}" for v, n in sorted(t.items())) for k, t in verdicts.items()) + ".")
        stunting_text = "\n".join(T)
        for did, d in st["districts"].items():
            L = [f"STUNTING · {d['area']} (DISTRICT)"]
            if d["stunting"] is None:
                L.append("No stunting figures in the NITI workbook for this district.")
            else:
                L.append(f"Under-5 stunting {d['stunting']}% (NFHS-6), {d.get('rankHighest')} highest of {st['source']['withData']}; model target at a 20% cut {d['target']}%.")
                L.append("Model's largest prescribed changes: " + "; ".join(
                    f"{finfo[f['name']]['short']} {f['value']}% -> {f['prescribed']}% (rank {f['rank']} of {st['source']['withData']})" for f in d["factors"][:3]) + ".")
            r = sr.get(did)
            if r:
                L.append(f"Research ({r['coverage']} coverage, automated web search, page-verified): {r['headline']}")
                if r["summary"]:
                    L.append(f"(SYNTHESIS) {r['summary']}")
                for x in r["reasons"]:
                    L.append(f"- Reason ({x['evidence']}): {x['factor']}: {x['detail']}{cite(did, x['sources'])}")
                for x in r["keyFacts"]:
                    L.append(f"- Fact: {x['label']}: {x['value']}{cite(did, x['sources'])}")
                for x in r["responses"]:
                    L.append(f"- Local action: {x['text']}{cite(did, x['sources'])}")
                for w in r["modelFactorWhy"]:
                    proof = " ".join(f"{p['claim']}{cite(did, p['sources'])}" for p in w["proof"])
                    L.append(f"- Model factor {finfo.get(w['factor'], {}).get('short', w['factor'])}: {w['verdict']}. {w['why']} {proof}".strip())
                if r["gaps"]:
                    L.append(f"Gaps: {r['gaps']}")
            stunting_districts[did] = "\n".join(L)

    # ---- district income (third study; CAVEATS rule 12) ---------------------------------------------------
    income_text, income_districts = "", {}
    inc_path, ir_path = os.path.join(DATA, "district-income.json"), os.path.join(DATA, "income-research.json")
    if os.path.isfile(inc_path):
        inc = read(inc_path)
        ir = read(ir_path) if os.path.isfile(ir_path) else {}

        def official_gid(key: str, title: str, outlet: str, date: str, url: str) -> str:
            if url not in gid_by_url:
                gid = f"S{len(sources) + 1}"
                gid_by_url[url] = gid
                sources.append({"id": gid, "title": title, "outlet": outlet, "date": date, "type": key, "url": url})
            return gid_by_url[url]

        sv, pv = inc["sources"]["survey"], inc["sources"]["poverty"]
        S_ES = f"[{official_gid('official-data', sv['name'] + ' (district per capita income)', sv['publisher'], '2026', sv['url'])}]"
        S_MPI = f"[{official_gid('official-data', pv['name'] + ' (district poverty headcount)', pv['publisher'], '2023', pv['url'])}]"
        ir_gid: dict[str, dict[int, str]] = {}
        for did in sorted(ir):
            ir_gid[did] = {}
            for src in ir[did]["sources"]:
                if src["url"] not in gid_by_url:
                    gid = f"S{len(sources) + 1}"
                    gid_by_url[src["url"]] = gid
                    sources.append({"id": gid, "title": src["title"][:150], "outlet": src["outlet"], "date": src["date"], "type": src["type"], "url": src["url"]})
                ir_gid[did][src["id"]] = gid_by_url[src["url"]]
        icite = lambda did, ids: "".join(f"[{ir_gid[did][i]}]" for i in ids if i in ir_gid.get(did, {}))  # noqa: E731

        def inr(x: float) -> str:
            """Indian digit grouping: 386156 -> '₹3,86,156'."""
            s = str(int(round(x)))
            head, tail = s[:-3], s[-3:]
            while len(head) > 2:
                tail = head[-2:] + "," + tail
                head = head[:-2]
            return "₹" + (head + "," + tail if head else tail)

        st, yr = inc["state"], inc["year"]
        ds = inc["districts"]
        # the dashboard's spelling (Kalaburagi, Yadgir...), not the Survey's (Kalburgi, Yadagiri...); Ballari's map name
        # "Ballari (incl. Vijayanagara)" is not used, because its income figures are Ballari's own
        dname = {did: (r["name"] if did not in research or "(incl." in research[did]["name"] else research[did]["name"]) for did, r in ds.items()}
        # every Survey district with its own figure (Vijayanagara rides on Ballari's map area)
        ranked = [(dname[did], r) for did, r in ds.items()] + [(a["name"], a) for r in ds.values() for a in r.get("also", [])]
        ranked.sort(key=lambda t: t[1]["rank"])
        n_ranked = len(ranked)
        top, bottom = ranked[0][1], ranked[-1][1]
        hist_years = [y for y in ("1970-71", "1990-91", "2011-12") if y in st["history"]]
        INCOME_LABEL = {
            "farm-dependence": "dependence on farming", "drought-irrigation": "drought & irrigation", "industry-jobs": "industry & jobs",
            "migration": "migration for work", "services-it": "services & IT", "infrastructure": "roads, power & infrastructure",
            "education-skills": "education & skills", "mining-resources": "mining & natural resources", "tourism-plantation": "tourism & plantations",
            "governance-funds": "government funds & schemes", "social-structure": "land, caste & social structure", "other": "other",
        }
        T = [
            f"INCOME STUDY: per capita income across Karnataka's districts, {yr}, from the {sv['name']} ({sv['publisher']}) {S_ES}, "
            f"with district poverty from NITI Aayog's {pv['name']} {S_MPI}, and local media research.",
            f"What the measure is: {inc['measure']} District figures for {yr} are provisional {S_ES}.",
            f"Karnataka (STATEWIDE): per capita income {inr(st['pci'])} in {yr}, against {inr(st['india2024']['pci'])} for India {S_ES}. "
            f"{st['latest']['year']} {st['latest']['status']}: Karnataka {inr(st['latest']['karnataka'])}, India {inr(st['latest']['india'])} {S_ES}.",
            f"States compared in the Survey, {yr} per capita income, highest first (STATEWIDE, other states): " + ", ".join(
                f"{s['rank']}. {s['state']} {inr(s['pci'])}" for s in st["states2024"]) + f" {S_ES}. Karnataka is 3rd of these 14 states, not the richest.",
            f"District per capita income {yr}, highest first ({n_ranked} Survey districts; Vijayanagara is shown under Ballari on the map): " + "; ".join(
                f"{r['rank']}. {name} {inr(r['pci'])}" for name, r in ranked) + f" {S_ES}.",
            f"The gap: {ranked[0][0]} ({inr(top['pci'])}) is {top['pci'] / bottom['pci']:.1f} times {ranked[-1][0]} ({inr(bottom['pci'])}), "
            f"and produces {top['shareOfState']}% of the state's district output {S_ES}. "
            f"{sum(1 for _, r in ranked if r['pci'] < st['pci'])} of {n_ranked} districts are below the state average {S_ES}.",
        ]
        if hist_years and "history" in top and "history" in bottom:
            T.append("How the gap opened (per capita income, current prices): " + "; ".join(
                f"{y}: {ranked[0][0]} {inr(top['history'][y])}, {ranked[-1][0]} {inr(bottom['history'][y])}, state {inr(st['history'][y])}"
                for y in hist_years if y in top["history"] and y in bottom["history"]) + f" {S_ES}. Figures in different years are at current prices "
                "and use different base years, so compare districts within a year, not rupee amounts across decades.")
        pov = st.get("poverty") or {}
        if pov:
            T.append(f"Poverty (STATEWIDE): share of people multidimensionally poor, Karnataka {pov['karnataka']['2015-16']}% (2015-16) -> "
                     f"{pov['karnataka']['2019-21']}% (2019-21); India {pov['india']['2015-16']}% -> {pov['india']['2019-21']}% {S_MPI}.")
            prank = sorted((did for did, r in ds.items() if r.get("poverty")), key=lambda did: -ds[did]["poverty"]["2019-21"]["headcount"])
            T.append("District poverty headcount 2019-21, highest first: " + ", ".join(
                f"{dname[did]} {ds[did]['poverty']['2019-21']['headcount']}%" for did in prank) + f" {S_MPI}. "
                "Ballari's figure covers Vijayanagara; Ramanagara is today's Bengaluru South.")
        if ir:
            cov: dict[str, int] = {}
            cats: dict[str, int] = {}
            why: dict[str, int] = {}
            for f in ir.values():
                cov[f["coverage"]] = cov.get(f["coverage"], 0) + 1
                for c in {r["category"] for r in f["reasons"]}:
                    cats[c] = cats.get(c, 0) + 1
                v = (f.get("officialWhy") or {}).get("verdict")
                if v:
                    why[v] = why.get(v, 0) + 1
            T.append(f"Media research: {len(ir)} districts, automated web search with every number checked on its cited page; coverage " +
                     ", ".join(f"{v} {k}" for k, v in sorted(cov.items())) + ".")
            T.append("Reasons local reporting gives for low or high incomes, by number of districts: " + "; ".join(
                f"{INCOME_LABEL.get(k, k)} {v}" for k, v in sorted(cats.items(), key=lambda kv: -kv[1])) + ".")
            T.append("Does local reporting explain a district's official income rank? " + "; ".join(
                f"{k} {v}" for k, v in sorted(why.items())) + " districts. Mostly it describes local problems rather than why a district ranks where it does.")
        income_text = "\n".join(T)

        def numbers(name: str, r: dict) -> list[str]:
            L = [f"{name}: per capita income {inr(r['pci'])} in {yr}, rank {r['rank']} of {n_ranked}, "
                 f"{r['pci'] / st['pci']:.2f} times the state average of {inr(st['pci'])}; {r['shareOfState']}% of the state's district output "
                 f"(gross district product ₹{r['gddpCrore']:,.0f} crore) {S_ES}."]
            sec = r.get("sectors")
            if sec:
                L.append(f"{name} economy by sector: agriculture {sec['agriculture']}%, industry {sec['industry']}%, services {sec['services']}% {S_ES}.")
            h = r.get("history") or {}
            snaps = [y for y in (*hist_years, "2011-12") if y in h and y in st["history"]]
            snaps = list(dict.fromkeys(snaps))
            if snaps:
                L.append(f"{name} over time, as a multiple of the state average: " + "; ".join(
                    f"{y} {inr(h[y])} ({h[y] / st['history'][y]:.2f}x)" for y in snaps) + f" {S_ES}.")
            return L

        for did, r in ds.items():
            name = dname[did]
            L = [f"INCOME · {name} (DISTRICT)" + (f" -- the Survey spells it {r['name']}" if r["name"] != name else "")]
            L += numbers(name, r)
            for a in r.get("also", []):
                L.append(f"{a['name']} is a separate district in the Survey that shares this map area:")
                L += numbers(a["name"], a)
            if r.get("combined"):
                c = r["combined"]
                L.append(f"{' and '.join(c['names'])} together: {inr(c['pci'])} per person, {c['shareOfState']}% of state output. {c['how']}")
            p = r.get("poverty")
            if p:
                L.append(f"Poverty headcount (share multidimensionally poor, NITI Aayog, as '{p['nameInReport']}'): "
                         f"{p['2015-16']['headcount']}% in 2015-16, {p['2019-21']['headcount']}% in 2019-21 {S_MPI}.")
            x = ir.get(did)
            if x:
                L.append(f"Research ({x['coverage']} coverage, automated web search, page-verified): {x['headline']}")
                if x.get("summary"):
                    L.append(f"(SYNTHESIS) {x['summary']}")
                for y in x["reasons"]:
                    L.append(f"- Reason ({y['evidence']}): {y['factor']}: {y['detail']}{icite(did, y['sources'])}")
                for y in x["keyFacts"]:
                    L.append(f"- Fact: {y['label']}: {y['value']}{icite(did, y['sources'])}")
                for y in x["responses"]:
                    L.append(f"- Local action: {y['text']}{icite(did, y['sources'])}")
                w = x.get("officialWhy")
                if w:
                    proof = " ".join(f"{q['claim']}{icite(did, q['sources'])}" for q in w.get("proof", []))
                    L.append(f"- Does local reporting explain the official rank? {w['verdict']}. {w['why']} {proof}".strip())
                if x.get("gaps"):
                    L.append(f"Gaps: {x['gaps']}")
            income_districts[did] = "\n".join(L)

    # ---- District Mocha: outside background profile per district (CAVEATS rule 11) -----------------------
    district_context: dict[str, str] = {}
    mocha_path = os.path.join(DATA, "district-mocha.json")
    if os.path.exists(mocha_path):
        mocha = read(mocha_path)
        stamp = mocha["source"].get("scrapedOn") or mocha["source"].get("importedOn", "")

        def mocha_gid(prof: dict) -> str:
            if prof["url"] not in gid_by_url:
                gid = f"S{len(sources) + 1}"
                gid_by_url[prof["url"]] = gid
                sources.append({"id": gid, "title": f"District Mocha: {prof['name']} district profile", "outlet": "District Mocha (Public A.I.)",
                                "date": stamp, "type": "outside-dashboard", "url": prof["url"]})
            return gid_by_url[prof["url"]]

        def mocha_lines(prof: dict) -> list[str]:
            c = f" [{mocha_gid(prof)}]"
            L = [f"District Mocha profile of {prof['name']} (OUTSIDE): {prof['tagline']}{c}"]
            if prof["baseline"]:
                L.append("Baseline (OUTSIDE): " + "; ".join(
                    f"{b['label']} {b['value']}" + (f" ({b['year']}" + (f", {b['note']}" if b["note"] else "") + ")" if b["year"] else "")
                    for b in prof["baseline"]) + c)
            for key, label in (("challenges", "Challenge"), ("strengths", "Strength"), ("opportunities", "Opportunity")):
                for x in prof[key]:
                    L.append(f"- {label} (OUTSIDE): {x['title']}: {x['detail']}{c}")
            for x in prof["goals"]:
                L.append(f"- Goal (OUTSIDE): {x['target']}: {x['detail']}{c}")
            for x in prof["programmes"]:
                L.append(f"- Programme (OUTSIDE): {x['name']}: {x['status']}{c}")
            for x in prof["industries"]:
                L.append(f"- Industry (OUTSIDE): {x['name']} ({x['priority']} priority): {x['stats']}. {x['note']}{c}")
            for x in prof["roles"]:
                L.append(f"- Suggested action (OUTSIDE): {x['role']}: {x['action']}{c}")
            return L

        for did, prof in sorted(mocha["districts"].items()):
            name = research.get(did, {}).get("name", prof["name"])
            L = [f"DISTRICT CONTEXT · {name} (DISTRICT) -- outside background from District Mocha, not this study's research (CAVEATS rule 11)."]
            L += mocha_lines(prof)
            for extra in prof.get("also", []):
                L.append(f"{extra['name']} shares this district's map area and has its own District Mocha page:")
                L += mocha_lines(extra)
            district_context[did] = "\n".join(L)

    # ---- structured tables for the chat's computed analysis (src/lib/worldview/analysis.ts) -----------------
    # The chat's planner picks operations over these; the browser computes the numbers exactly. Sources are the
    # same global ids the text sections cite (None where a figure has no source id, e.g. the casefile rate).
    stj = read(st_path) if os.path.isfile(st_path) else {"districts": {}}
    incj = read(inc_path) if os.path.isfile(inc_path) else None
    pct = "%"
    S_INC = S_ES.strip("[]") if incj else None
    S_POV = S_MPI.strip("[]") if incj else None
    d_rows = []
    for did, d in sorted(research.items(), key=lambda t: t[1]["name"]):
        p = profiles.get(did, {})
        row = {"id": did, "name": d["name"], "region": region_short[d["regionId"]],
               "dropout_rate": p.get("dropoutRate"), "stunting": (stj["districts"].get(did) or {}).get("stunting")}
        r = (incj or {}).get("districts", {}).get(did) if incj else None
        if r:
            row["pci"] = (r.get("combined") or {}).get("pci") or r["pci"]
            pov = r.get("poverty") or {}
            row["poverty_2019_21"] = (pov.get("2019-21") or {}).get("headcount")
            row["poverty_2015_16"] = (pov.get("2015-16") or {}).get("headcount")
        d_rows.append(row)
    tables = {
        "districts": {
            "label": "Karnataka's 30 map districts (Ballari's area includes Vijayanagara)", "rowsLabel": "districts",
            "columns": [
                {"key": "dropout_rate", "label": "secondary dropout rate (LKI-SSM casefile)", "unit": pct, "source": None,
                 "higherIsWorse": True,
                 "note": "Bengaluru Urban has only sub-area rates (Bengaluru North 7.3%, South 12.5%), so it has no single figure."},
                {"key": "stunting", "label": "under-5 stunting (NFHS-6)", "unit": pct, "source": None, "higherIsWorse": True,
                 "note": "No figure for Mandya."},
                {"key": "pci", "label": "per capita income 2024-25", "unit": "₹", "source": S_INC, "higherIsWorse": False,
                 "note": "Ballari's area is Ballari and Vijayanagara together (computed by the dashboard, not published)."},
                {"key": "poverty_2019_21", "label": "multidimensional poverty headcount 2019-21", "unit": pct, "source": S_POV,
                 "higherIsWorse": True, "note": "Vijayanagara shares Ballari's figure."},
                {"key": "poverty_2015_16", "label": "multidimensional poverty headcount 2015-16", "unit": pct, "source": S_POV,
                 "higherIsWorse": True},
            ],
            "rows": d_rows,
        },
    }
    constants = []
    if incj:
        reg_of = {did: region_short[research[did]["regionId"]] for did in research}
        i_rows = []
        for did, r in incj["districts"].items():
            for rec, name in [(r, dname[did]), *[(a, a["name"]) for a in r.get("also", [])]]:
                pov = rec.get("poverty") or r.get("poverty") or {}
                i_rows.append({
                    "id": did, "name": name, "region": reg_of.get(did, ""), "pci": rec["pci"], "gddp_crore": rec["gddpCrore"],
                    "nddp_crore": rec["nddpCrore"], "population": rec["impliedPopulation"], "share_of_state": rec["shareOfState"],
                    "agriculture_share": rec["sectors"]["agriculture"], "industry_share": rec["sectors"]["industry"],
                    "services_share": rec["sectors"]["services"],
                    "poverty_2019_21": (pov.get("2019-21") or {}).get("headcount"),
                    "history": rec.get("history") or {},
                })
        i_rows.sort(key=lambda x: x["name"])
        tables["income_districts"] = {
            "label": f"Karnataka's {len(i_rows)} Survey districts, income {yr} (Vijayanagara separate from Ballari)", "rowsLabel": "districts",
            "columns": [
                {"key": "pci", "label": f"per capita income {yr}", "unit": "₹", "source": S_INC, "higherIsWorse": False,
                 "weighted": {"num": "nddp_crore", "den": "population", "scale": 10_000_000,
                              "label": "computed as a ratio of totals: total district income divided by total population, the way the state figure is computed",
                              "aggregate": "Karnataka", "aggregateLabel": "Karnataka's per capita income"}},
                {"key": "gddp_crore", "label": f"gross district domestic product {yr}", "unit": "₹ crore", "source": S_INC},
                {"key": "nddp_crore", "label": f"net district domestic product {yr}", "unit": "₹ crore", "source": S_INC},
                {"key": "population", "label": "population implied by the Survey (net product / per capita income)", "unit": "people",
                 "source": S_INC},
                {"key": "share_of_state", "label": "share of the state economy", "unit": pct, "source": S_INC},
                {"key": "agriculture_share", "label": "agriculture's share of district output", "unit": pct, "source": S_INC},
                {"key": "industry_share", "label": "industry's share of district output", "unit": pct, "source": S_INC},
                {"key": "services_share", "label": "services' share of district output", "unit": pct, "source": S_INC},
                {"key": "poverty_2019_21", "label": "multidimensional poverty headcount 2019-21", "unit": pct, "source": S_POV,
                 "higherIsWorse": True, "note": "Vijayanagara shares Ballari's figure."},
            ],
            "historyColumn": {"key": "pci", "label": "per capita income (current prices)", "unit": "₹", "source": S_INC,
                              "state": st["history"]},
            "rows": i_rows,
        }
        tables["states"] = {
            "label": f"the 14 states the Economic Survey of Karnataka compares, {yr}", "rowsLabel": "states",
            "columns": [
                {"key": "pci", "label": f"per capita income {yr}", "unit": "₹", "source": S_INC, "higherIsWorse": False},
                {"key": "income", "label": f"state income {yr}", "unit": "₹ crore", "source": S_INC},
            ],
            "rows": [{"id": x["state"], "name": x["state"], "region": "", "pci": x["pci"], "income": x["income"]} for x in st["states2024"]],
        }
        constants += [
            {"key": "karnataka_pci", "label": f"Karnataka per capita income {yr} (official)", "unit": "₹", "value": st["pci"], "source": S_INC},
            {"key": "india_pci", "label": f"India per capita income {yr}", "unit": "₹", "value": st["india2024"]["pci"], "source": S_INC},
        ]

    # ---- router index --------------------------------------------------------------------------
    index = {
        "districts": [{"id": did, "name": d["name"], "regionId": d["regionId"], "aliases": ALIASES.get(d["name"], [d["name"].lower()])} for did, d in sorted(research.items())],
        "regions": [{"id": rid, "name": region_short[rid], "aliases": sorted({region_short[rid].lower(), *[a.lower() for a in r.get("aliases", [])]})} for rid, r in regions.items()],
    }

    pack = {
        "version": 1,
        "builtAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sourceHash": source_hash(),
        "stats": stats,
        "sources": sources,
        "index": index,
        "caveats": CAVEATS,
        "digest": digest,
        "regions": region_sections,
        "districts": districts,
        "uidai": uidai,
        "newsVsData": news_vs_data,
        "prescriptive": prescriptive,
        "analysis": analysis,
        "personas": personas,
        "stunting": stunting_text,
        "stuntingDistricts": stunting_districts,
        "income": income_text,
        "incomeDistricts": income_districts,
        "districtContext": district_context,
        "tables": tables,
        "constants": constants,
    }
    sections = [CAVEATS, digest, uidai, news_vs_data, prescriptive, analysis, personas, *region_sections.values(), *districts.values(),
                stunting_text, *stunting_districts.values(),
                income_text, *income_districts.values(), *district_context.values()]
    known = {s["id"] for s in sources}
    dangling = sorted({m for t in sections for m in re.findall(r"\[(S\d+)\]", t)} - known)
    if dangling:
        raise SystemExit(f"knowledge pack references unknown source ids: {dangling}")
    pack["tokenEstimate"] = {
        "alwaysSent": toks(CAVEATS) + toks(digest),
        "stunting": toks(stunting_text), "stuntingDistrictMax": max((toks(t) for t in stunting_districts.values()), default=0),
        "income": toks(income_text), "incomeDistrictMax": max((toks(t) for t in income_districts.values()), default=0),
        "districtContextMax": max((toks(t) for t in district_context.values()), default=0),
        "uidai": toks(uidai), "newsVsData": toks(news_vs_data), "prescriptive": toks(prescriptive), "analysis": toks(analysis), "personas": toks(personas),
        "regionMax": max(toks(t) for t in region_sections.values()),
        "districtMax": max(toks(t) for t in districts.values()),
        "wholePack": sum(toks(t) for t in sections),
    }
    return pack


def main() -> int:
    current = source_hash()
    if "--check" in sys.argv:
        if not os.path.isfile(OUT):
            print("knowledge-pack.json is missing -- run: python3 scripts/build_knowledge_pack.py")
            return 1
        built = read(OUT).get("sourceHash")
        if built != current:
            print(f"knowledge-pack.json is STALE (inputs changed). Rebuild: python3 scripts/build_knowledge_pack.py  [{built} != {current}]")
            return 1
        print(f"knowledge pack is up to date ({current})")
        return 0
    pack = build()
    if os.path.isfile(OUT):  # keep builtAt stable when nothing changed, so rebuilds don't churn git
        old = read(OUT)
        if old.get("sourceHash") == pack["sourceHash"]:
            pack["builtAt"] = old["builtAt"]
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(pack, fh, ensure_ascii=False, separators=(",", ":"))
    t = pack["tokenEstimate"]
    print(f"wrote {os.path.relpath(OUT, ROOT)} ({os.path.getsize(OUT) // 1024} KB, hash {pack['sourceHash']})")
    print(f"  always sent (caveats+digest): ~{t['alwaysSent']} tokens | biggest district ~{t['districtMax']} | biggest region ~{t['regionMax']}")
    print(f"  uidai ~{t['uidai']} | news vs data ~{t['newsVsData']} | prescriptive ~{t['prescriptive']} | analysis ~{t['analysis']} | personas ~{t['personas']} | whole pack ~{t['wholePack']} (Gemma window: 32,768)")
    print(f"  {pack['stats']['districts']} districts, {pack['stats']['sources']} global sources")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
