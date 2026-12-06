"""
Verify the income media research written by research agents (docs/income-research/candidates/<districtId>.json, see
docs/income-research/BRIEF.md) and publish what survives to backend/app/data/district_research_income/<districtId>.json.

    cd backend
    .venv/bin/python ../scripts/verify_income_research.py              # every candidate file
    .venv/bin/python ../scripts/verify_income_research.py 29-579       # some districts

The agents' reading is not trusted. This script fetches every cited page itself (same fetcher and cache style as the
stunting research) and keeps a claim only if:
  1. every cited page could be fetched as HTML, names the district (or an alias), and is about the economy / income /
     jobs / poverty / migration;
  2. every number in the claim appears on a cited page, and is attributable to the district: the page is about the
     district (named in its title or URL) or the number sits near a mention of it. For Bengaluru Urban, whose aliases
     appear in most Karnataka URLs, only nearness counts. Statewide key facts (label starts "Statewide:") skip the
     attribution test but not the on-page test.
Years, fiscal years ("2024-25"), and code-like tokens ("Article 371J", "NH-48") are not treated as figures. Titles,
outlets and dates come from the live page. Agents' verbatim quotes are only used to note whether the passage was
found; they are never published. Everything dropped is listed in `verificationNotes`, and pages that could not be
re-fetched are counted apart from claims that failed the check.
"""

from __future__ import annotations

import asyncio
import datetime
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "backend"))

import httpx  # noqa: E402

import research_stunting_districts as rs  # noqa: E402  (fetch / page parsing / number checks)

rs.CACHE = os.path.join(ROOT, "docs", "income-research", ".page_cache")
CAND = os.path.join(ROOT, "docs", "income-research", "candidates")
CONTEXT = os.path.join(ROOT, "docs", "income-research", "districts.json")
OUT = os.path.join(ROOT, "backend", "app", "data", "district_research_income")

TOPIC = re.compile(
    r"income|econom|poverty|poor\b|migrat|industr|\bjobs?\b|employ|wage|gdp|gddp|per capita|invest|irrigat|drought|"
    r"backward|371|kkrdb|livelihood|farmer|agricultur|mgnrega|nrega|factory|factories|unemploy|development|growth",
    re.I,
)
CATEGORIES = ("farm-dependence", "drought-irrigation", "industry-jobs", "migration", "services-it", "infrastructure",
              "education-skills", "mining-resources", "tourism-plantation", "governance-funds", "social-structure",
              "other")
NOT_FIGURES = re.compile(
    r"\b(?:19|20)\d\d\s*[-–/]\s*\d{2,4}\b"  # fiscal years 2024-25, 2023-2024
    r"|\barticle\s+\d+\s*[a-z]?\b"  # Article 371J
    r"|\b(?:nh|sh|nh-|sh-)\s*-?\s*\d+[a-z]?\b"  # NH-48, SH 20
    r"|\b\d+[a-z]\b(?!\s*(?:lakh|crore|%))"  # 371J, 4G
    r"|\bclass(?:es)?\s+\d+(?:\s*(?:-|to|and)\s*\d+)?\b",  # Class 10, Classes 9-10
    re.I,
)
STRICT_PROXIMITY = {"29-572"}  # Bengaluru Urban: "bengaluru" is in most Karnataka URLs and titles


def figures(s: str) -> list[str]:
    s = NOT_FIGURES.sub(" ", s or "")
    return [n for n in rs.numbers(s) if not re.fullmatch(r"(?:19|20)\d\d", n)]


def norm(s: str) -> str:
    s = re.sub(r"(?<=\d),(?=\d)", "", s or "")
    return re.sub(r"[^a-z0-9%.]+", " ", s.lower()).strip()


def official_allowed(ctx: dict) -> set[str]:
    o = ctx["official"]
    vals = [o["perCapitaIncome2024_25_rs"], o["rankOf31"], 31, o["timesStateAverage"], o["shareOfStateEconomyPct"],
            386156, 205324, *o["economyBySectorPct"].values(), *(o.get("multidimensionallyPoorPct") or {}).values()]
    for a in o.get("alsoOnThisMapArea") or []:
        vals += [a["perCapitaIncome2024_25_rs"], a["rankOf31"]]
    out = set()
    for v in vals:
        f = float(v)
        out |= {str(v), str(int(f)) if f.is_integer() else str(f), f"{f:g}"}
    return out


async def verify(did: str, ctx: dict, client: httpx.AsyncClient) -> dict | None:
    path = os.path.join(CAND, f"{did}.json")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as fh:
        cand = json.load(fh)
    aliases = [a.lower() for a in ctx["searchNames"]]
    name = ctx["name"]
    notes: list[str] = []
    stats = {"pagesCited": 0, "pagesUnreachable": 0, "pagesOffTopic": 0, "claimsKept": 0, "claimsDropped": 0,
             "quotesFound": 0, "quotesMissing": 0}

    # 1. fetch every page the agent listed
    pages: dict[int, dict] = {}
    texts: dict[int, str] = {}
    sem = asyncio.Semaphore(6)

    async def one(p: dict) -> None:
        url = str(p.get("url", "")).split("#")[0]
        if not url.startswith("http") or any(b in url for b in rs.BLOCKED_HOSTS):
            return
        async with sem:
            raw = await rs.fetch(client, url)
        text = rs.page_text(raw) if raw else ""
        if not text:
            stats["pagesUnreachable"] += 1
            notes.append(f"page not re-fetchable (PDF, blocked or gone): {url[:100]}")
            return
        low = text.lower()
        if not any(a in low for a in aliases) or not TOPIC.search(text):
            stats["pagesOffTopic"] += 1
            notes.append(f"page does not name {name} or is off-topic: {url[:100]}")
            return
        title, date, outlet = rs.page_meta(raw, url)
        if title == url and p.get("title"):
            title = str(p["title"])[:200]
        pid = p.get("id")
        if isinstance(pid, int):
            pages[pid] = {"url": url, "title": title, "date": date or str(p.get("date") or "")[:10], "outlet": outlet}
            texts[pid] = text

    listed = [p for p in cand.get("pages") or [] if isinstance(p, dict)]
    stats["pagesCited"] = len(listed)
    await asyncio.gather(*(one(p) for p in listed))

    def check(ids, claim: str, label: str, quote: str = "", statewide: bool = False) -> list[int]:
        ids = [i for i in ids or [] if isinstance(i, int) and i in pages]
        if not ids:
            notes.append(f"dropped {label} (no verifiable source): {claim[:90]}")
            stats["claimsDropped"] += 1
            return []
        figs = figures(claim)
        missing = [n for n in figs if not any(rs.number_on_page(n, texts[i]) for i in ids)]
        if missing:
            notes.append(f"dropped {label} (figure {', '.join(missing)} not on cited page): {claim[:90]}")
            stats["claimsDropped"] += 1
            return []
        if not statewide:
            loose = []
            for n in figs:
                ok = False
                for i in ids:
                    page = pages[i] if did not in STRICT_PROXIMITY else {"title": "", "url": ""}
                    if rs.attributed(n, page, texts[i], aliases):
                        ok = True
                        break
                if not ok:
                    loose.append(n)
            if loose:
                notes.append(f"dropped {label} (figure {', '.join(loose)} not attributable to {name}): {claim[:90]}")
                stats["claimsDropped"] += 1
                return []
        if quote:
            q = norm(quote)
            if q and any(q[:60] in norm(texts[i]) for i in ids):
                stats["quotesFound"] += 1
            else:
                stats["quotesMissing"] += 1
        stats["claimsKept"] += 1
        return ids

    reasons = []
    for r in cand.get("reasons") or []:
        ids = check(r.get("sources"), f"{r.get('factor', '')}: {r.get('detail', '')}", "reason", str(r.get("quote", "")))
        if ids:
            reasons.append({
                "factor": str(r.get("factor", ""))[:80],
                "category": r.get("category") if r.get("category") in CATEGORIES else "other",
                "detail": str(r.get("detail", "")),
                "sources": ids,
                "evidence": r.get("evidence") if r.get("evidence") in ("strong", "moderate", "thin") else "thin",
            })
    facts = []
    for f in cand.get("keyFacts") or []:
        label = str(f.get("label", ""))
        ids = check(f.get("sources"), f"{label} {f.get('value', '')}", "fact", str(f.get("quote", "")),
                    statewide=label.lower().startswith("statewide"))
        if ids:
            facts.append({"label": label, "value": str(f.get("value", "")), "sources": ids})
    responses = []
    for r in cand.get("responses") or []:
        ids = check(r.get("sources"), str(r.get("text", "")), "response", str(r.get("quote", "")))
        if ids:
            responses.append({"text": str(r.get("text", "")), "sources": ids})
    headlines = []
    for h in cand.get("headlines") or []:
        src = h.get("source")
        if check([src], str(h.get("takeaway", "")), "headline", str(h.get("quote", ""))):
            p = pages[src]
            headlines.append({"title": p["title"], "outlet": p["outlet"], "date": p["date"], "url": p["url"],
                              "takeaway": str(h.get("takeaway", ""))})
    headlines.sort(key=lambda h: h["date"] or "", reverse=True)

    ow = cand.get("officialWhy") or {}
    proof = []
    for pr in ow.get("proof") or []:
        ids = check(pr.get("sources"), str(pr.get("claim", "")), "official-why proof", str(pr.get("quote", "")))
        if ids:
            proof.append({"claim": str(pr.get("claim", "")), "sources": ids})
    verdict = ow.get("verdict") if ow.get("verdict") in ("supported", "partly", "no-evidence") else "no-evidence"
    if verdict != "no-evidence" and not proof:
        notes.append(f"official-why verdict {verdict} -> no-evidence (no proof survived)")
        verdict = "no-evidence"

    # renumber to the pages actually cited
    used = sorted({i for x in (*reasons, *facts, *responses) for i in x["sources"]}
                  | {i for i, p in pages.items() if any(h["url"] == p["url"] for h in headlines)}
                  | {i for pr in proof for i in pr["sources"]})
    remap = {old: new for new, old in enumerate(used, start=1)}
    for x in (*reasons, *facts, *responses, *proof):
        x["sources"] = [remap[i] for i in x["sources"]]
    sources = [{"id": remap[i], **pages[i], "type": rs.source_type(pages[i]["url"])} for i in used]

    # headline / summary: figures must be on an accepted page or be one of the district's official figures
    allowed = official_allowed(ctx)
    all_text = " ".join(texts.values())

    def ok_fig(n: str) -> bool:
        return n in allowed or rs.number_on_page(n, all_text)

    summary_kept = []
    for sent in re.split(r"(?<=[.!?])\s+", str(cand.get("summary", ""))):
        if all(ok_fig(n) for n in figures(sent)):
            summary_kept.append(sent)
        else:
            notes.append(f"dropped summary sentence (unverified figure): {sent[:90]}")
    headline = str(cand.get("headline", ""))
    if not all(ok_fig(n) for n in figures(headline)):
        notes.append(f"headline replaced (unverified figure): {headline[:90]}")
        headline = (reasons[0]["detail"] if reasons else " ".join(summary_kept))[:180]

    coverage = cand.get("coverage") if cand.get("coverage") in ("rich", "moderate", "thin") else "thin"
    if len(reasons) < 2 or len(sources) < 3:
        coverage = "thin"
    if coverage == "rich" and (len(reasons) < 4 or len(sources) < 6):
        coverage = "moderate"
    return {
        "districtId": did, "name": name, "regionId": ctx["regionId"], "topic": "income",
        "researchedOn": datetime.date.today().isoformat(),
        "method": "research agents (web search, pages read) + page verification (scripts/verify_income_research.py)",
        "headline": headline, "summary": " ".join(summary_kept),
        "reasons": reasons, "keyFacts": facts, "headlines": headlines, "responses": responses, "sources": sources,
        "officialWhy": {"verdict": verdict, "why": str(ow.get("why", "")) if verdict != "no-evidence" else "",
                        "proof": proof},
        "coverage": coverage, "gaps": str(cand.get("gaps", "")),
        "verificationNotes": notes, "verification": stats,
        "searches": len(cand.get("searches") or []),
    }


async def main() -> None:
    with open(CONTEXT, encoding="utf-8") as fh:
        ctx = {d["districtId"]: d for d in json.load(fh)["districts"]}
    ids = sys.argv[1:] or sorted(os.path.basename(p)[:-5] for p in glob.glob(os.path.join(CAND, "29-*.json")))
    os.makedirs(OUT, exist_ok=True)
    total = {"kept": 0, "dropped": 0, "unreachable": 0, "offTopic": 0}
    async with httpx.AsyncClient() as client:
        for did in ids:
            try:
                rec = await verify(did, ctx[did], client)
            except (json.JSONDecodeError, KeyError) as exc:
                print(f"  bad  {did}: {exc}")
                continue
            if rec is None:
                print(f"  none {did}: no candidate file")
                continue
            with open(os.path.join(OUT, f"{did}.json"), "w", encoding="utf-8") as fh:
                json.dump(rec, fh, ensure_ascii=False, indent=2)
                fh.write("\n")
            v = rec["verification"]
            total["kept"] += v["claimsKept"]
            total["dropped"] += v["claimsDropped"]
            total["unreachable"] += v["pagesUnreachable"]
            total["offTopic"] += v["pagesOffTopic"]
            print(f"  ok   {did} {rec['name']}: {rec['coverage']}, {len(rec['sources'])} sources kept of {v['pagesCited']} "
                  f"({v['pagesUnreachable']} not re-fetchable, {v['pagesOffTopic']} off-topic); claims kept "
                  f"{v['claimsKept']}, dropped {v['claimsDropped']}; quotes found {v['quotesFound']}/"
                  f"{v['quotesFound'] + v['quotesMissing']}", flush=True)
    print(f"total: {total}")


if __name__ == "__main__":
    asyncio.run(main())
