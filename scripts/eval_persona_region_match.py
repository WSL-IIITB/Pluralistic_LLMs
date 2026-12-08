"""
Does a persona fit its place? Give an LLM judge (Gemma) a description of a place and a persona, and ask how well
the persona fits. A persona paired with its own place (matched) should score higher than with any other
(mismatched).

    cd backend
    .venv/bin/python ../scripts/eval_persona_region_match.py --label baseline              # everything
    .venv/bin/python ../scripts/eval_persona_region_match.py --label baseline --level regional --limit 2   # pilot
    .venv/bin/python ../scripts/eval_persona_region_match.py --label after --manual-sample  # also write the CSV

Levels
  regional  the 12 researched personas x the 6 regions (12 matched, 60 mismatched pairs), plus a ranking test: the
            persona and all 6 region descriptions in a shuffled order, "which region is this person from?"
  district  every library persona (researched + district) x its own district, every other district in its region
            (hard negatives) and 5 random districts from other regions (easy negatives)

Conditions
  unmasked  the persona as written
  masked    every Karnataka district, taluk and region name (and their spellings) in the persona replaced by [PLACE],
            so the judge must match on livelihoods, crops, communities, language and landscape, not on names

Descriptions are built from the encyclopedia corpus (scripts/fetch_encyclopedia.py), never from the persona research,
so the judge cannot match on shared wording. A region's description is made from its member districts' articles.

Scorers: the Gemma judge (score 1-10, temperature 0, cached in backend/app/data/persona_eval/judge_cache.jsonl so a
rerun only asks new pairs), and TF-IDF cosine similarity on the same pairs, for comparison with the earlier
TF-IDF evaluation.

Writes backend/app/data/persona_eval/<label>.json (every pair and the metrics) and prints the summary.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import glob
import hashlib
import json
import math
import os
import random
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "backend"))
sys.path.insert(0, os.path.join(ROOT, "docs", "district-research"))

from app import persona_library as lib  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.connectors.llm import RemoteGemmaLLMClient  # noqa: E402
from build_converted import ALIASES  # noqa: E402

ENC = os.path.join(ROOT, "backend", "app", "data", "encyclopedia")
OUT = os.path.join(ROOT, "backend", "app", "data", "persona_eval")
CACHE = os.path.join(OUT, "judge_cache.jsonl")
MANUAL = os.path.join(ROOT, "docs", "persona-eval", "manual_sample.csv")
DESC_WORDS = 900
EASY_NEGATIVES = 5
JUDGE_VERSION = "v2"

KEEP_SECTION = re.compile(
    r"geograph|climate|rainfall|river|forest|econom|agricultur|crop|industr|irrigat|demograph|population|language|"
    r"religion|people|communit|culture|cuisine|festival|tourism|occupation|livelihood|mining|plantation|coffee",
    re.I,
)

JUDGE_SYSTEM = """You check whether a persona fits a place.
You get a DESCRIPTION of a place in Karnataka, India (taken from an encyclopedia) and a PERSONA: a composite
resident written by someone else. Some place names in the persona may be hidden as [PLACE].

Judge only whether the persona's livelihood, crops, industries, landscape and climate, communities, languages,
religion, institutions and way of life are consistent with, and typical of, THIS place as described. Things true of
all of Karnataka or all of rural India (Kannada, paddy somewhere, government schemes, mobile phones) are not
evidence either way. If the persona names a town, district or region that is not part of the described place, that
is a contradiction.

First list what matches and what conflicts, then give a verdict, then a score that agrees with the verdict.
Score from 1 to 10 (higher = fits better):
10    clearly from this place: several specific details match the description and none conflict
7-9   consistent, with some specific matches
4-6   plausible but generic: could be from many parts of Karnataka
2-3   mostly inconsistent with this place
1     contradicts the description (landscape, livelihood or community that does not belong there)

Respond with JSON only: {"matches": [up to 4 short phrases], "contradictions": [up to 4 short phrases],
"verdict": "fits" | "partly fits" | "does not fit", "score": integer 1-10}"""

RANK_DISTRICT_SYSTEM = """You get a PERSONA: a composite resident of Karnataka, India, written by someone else. Some place
names in it may be hidden as [PLACE]. You also get encyclopedia descriptions of several neighbouring districts,
labelled with letters. Decide which district the persona most likely lives in, from their livelihood, crops,
landscape, communities, institutions and way of life.

Respond with JSON only: {"reason": "one sentence", "ranking": ["<letter>", ... every letter, most likely first]}"""

RANK_SYSTEM = """You get a PERSONA: a composite resident of Karnataka, India, written by someone else. Some place
names in it may be hidden as [PLACE]. You also get descriptions of six regions of Karnataka, labelled A to F, taken
from an encyclopedia. Decide which region the persona most likely lives in, from their livelihood, crops,
landscape, climate, communities, language and way of life.

Respond with JSON only: {"reason": "one sentence", "ranking": ["<letter>", ... all six letters, most likely first]}"""


# ── texts ────────────────────────────────────────────────────────────────────


def article_excerpt(article: dict, words: int) -> str:
    secs = article.get("sections") or {}
    parts = [secs.get("Lead", "")] + [t for h, t in secs.items() if h != "Lead" and KEEP_SECTION.search(h)]
    text = re.sub(r"\s+", " ", " ".join(p for p in parts if p)).strip()
    w = text.split()
    return " ".join(w[:words]) + (" ..." if len(w) > words else "")


def district_description(did: str) -> str:
    d = json.load(open(os.path.join(ENC, "districts", f"{did}.json"), encoding="utf-8"))
    arts = d["articles"]
    per = DESC_WORDS // len(arts)
    return "\n\n".join(f"{a['title']}: {article_excerpt(a, per)}" for a in arts)


def region_description(region: dict, district_ids: list[str]) -> str:
    per = max(120, DESC_WORDS // len(district_ids))
    parts = []
    for did in district_ids:
        d = json.load(open(os.path.join(ENC, "districts", f"{did}.json"), encoding="utf-8"))
        parts.append(f"{d['articles'][0]['title']}: {article_excerpt(d['articles'][0], per)}")
    return f"A region of Karnataka made up of these districts.\n\n" + "\n\n".join(parts)


def persona_text(rec: dict) -> str:
    topics = "\n\n".join(f"{t.get('label') or t['key']}: {t['profile'].strip()}" for t in rec.get("topics") or [] if (t.get("profile") or "").strip())
    return f"{rec.get('name', '')}\n{rec.get('definition', '')}\n\n{topics}".strip()


def place_names() -> list[str]:
    names: set[str] = set()
    for d in lib.districts():
        names.add(re.sub(r"\s*\(.*\)", "", d["name"]))
        names.update(ALIASES.get(d["name"], []))
    for f in glob.glob(os.path.join(ENC, "districts", "*.json")):
        for a in json.load(open(f, encoding="utf-8"))["articles"]:
            names.add(re.sub(r"\s+district.*$|,.*$", "", a["title"], flags=re.I))
    for lst in json.load(open(os.path.join(ENC, "taluks.json"), encoding="utf-8"))["districts"].values():
        names.update(lst)
    regions = json.load(open(os.path.join(ROOT, "backend", "app", "data", "karnataka_regions.json"), encoding="utf-8"))["regions"]
    for r in regions:
        names.add(r["short_name"])
        names.update(a for a in r.get("aliases", []) if a not in ("central plains",))
    names.update(["Kalyana-Karnataka", "Kitturu", "Kittur", "Mysore State", "Hyderabad State", "Bombay Presidency",
                  "Mangaluru", "Mangalore", "Hubballi", "Hubli", "Kalburgi", "Gulbarga", "Malenadu", "Uttara Karnataka"])
    return sorted({n.strip() for n in names if len(n.strip()) >= 3}, key=len, reverse=True)


_MASK_RE: re.Pattern | None = None


def mask(text: str) -> str:
    global _MASK_RE
    if _MASK_RE is None:
        _MASK_RE = re.compile(r"\b(?:" + "|".join(re.escape(n) for n in place_names()) + r")(?:'s)?\b", re.I)
    out = _MASK_RE.sub("[PLACE]", text)
    return re.sub(r"(\[PLACE\][\s,/-]*){2,}", "[PLACE] ", out)


# ── judge ────────────────────────────────────────────────────────────────────


class Judge:
    def __init__(self, concurrency: int) -> None:
        self.llm = RemoteGemmaLLMClient(get_settings())
        self.sem = asyncio.Semaphore(concurrency)
        self.cache: dict[str, dict] = {}
        if os.path.isfile(CACHE):
            for line in open(CACHE, encoding="utf-8"):
                try:
                    row = json.loads(line)
                    self.cache[row["key"]] = row["out"]
                except (json.JSONDecodeError, KeyError):
                    pass
        self.calls = 0

    async def ask(self, system: str, user: str, max_tokens: int = 500) -> dict:
        key = hashlib.sha256(f"{JUDGE_VERSION}\n{system}\n{user}".encode()).hexdigest()
        if key in self.cache:
            return self.cache[key]
        async with self.sem:
            out: dict = {}
            for attempt in range(3):
                try:
                    resp = await self.llm.client.chat.completions.create(
                        model=self.llm._model, temperature=0.0, max_tokens=max_tokens,
                        response_format={"type": "json_object"},
                        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}], timeout=180)
                    raw = (resp.choices[0].message.content or "").strip()
                    out = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
                    break
                except Exception as exc:  # noqa: BLE001
                    out = {"error": type(exc).__name__}
                    await asyncio.sleep(3 * (attempt + 1))
            self.calls += 1
        if "error" not in out:
            self.cache[key] = out
            with open(CACHE, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"key": key, "out": out}, ensure_ascii=False) + "\n")
        return out

    async def score(self, description: str, persona: str) -> dict:
        out = await self.ask(JUDGE_SYSTEM, f"DESCRIPTION\n{description}\n\nPERSONA\n{persona}")
        try:
            s = int(out.get("score"))
        except (TypeError, ValueError):
            s = None
        return {"score": s if s is not None and 1 <= s <= 10 else None, "verdict": out.get("verdict"), "matches": out.get("matches") or [],
                "contradictions": out.get("contradictions") or [], "error": out.get("error")}


def parse_ranking(raw, order: list[str], letters: str, names: dict[str, list[str]]) -> list[str]:
    """The judge's ranking as ids. Accepts letters ("C", "C:", "Region C") or the place's own name."""
    out: list[str] = []
    for x in raw or []:
        if not isinstance(x, str):
            continue
        t = x.strip()
        m = re.match(r"^(?:region|district)?\s*([A-H])(?:\b|[:.)])", t, re.I)
        pick = None
        if m and m.group(1).upper() in letters[: len(order)] and (len(t) <= 3 or not t[1:2].isalpha()):
            pick = order[letters.index(m.group(1).upper())]
        else:
            low = t.lower()
            pick = next((i for i in order if any(n.lower().split(" (")[0] in low for n in names[i])), None)
        if pick and pick not in out:
            out.append(pick)
    return out


# ── TF-IDF ───────────────────────────────────────────────────────────────────


def tfidf_scores(pairs: list[dict], texts: dict[str, str]) -> None:
    from sklearn.feature_extraction.text import TfidfVectorizer

    keys = sorted(texts)
    vec = TfidfVectorizer(stop_words="english", sublinear_tf=True, min_df=1).fit([texts[k] for k in keys])
    mat = {k: v for k, v in zip(keys, vec.transform([texts[k] for k in keys]))}
    for p in pairs:
        a, b = mat[p["personaKey"]], mat[p["placeKey"]]
        p["tfidf"] = round(float((a @ b.T).toarray()[0][0]), 4)


# ── metrics ──────────────────────────────────────────────────────────────────


def auc(pos: list[float], neg: list[float]) -> float | None:
    if not pos or not neg:
        return None
    wins = sum(1.0 if p > n else 0.5 if p == n else 0.0 for p in pos for n in neg)
    return round(wins / (len(pos) * len(neg)), 3)


def metrics(pairs: list[dict], field: str) -> dict:
    ok = [p for p in pairs if p.get(field) is not None]
    pos = [p[field] for p in ok if p["type"] == "matched"]
    neg = [p[field] for p in ok if p["type"] != "matched"]
    by_persona: dict[str, list[dict]] = {}
    for p in ok:
        by_persona.setdefault(p["personaId"], []).append(p)
    top1, margins, review = 0.0, [], []
    for pid, ps in by_persona.items():
        own = [p[field] for p in ps if p["type"] == "matched"]
        other = [p for p in ps if p["type"] != "matched"]
        if not own or not other:
            continue
        best_other = max(other, key=lambda p: p[field])
        m = own[0] - best_other[field]
        margins.append(m)
        ties = sum(1 for p in other if p[field] == own[0])
        top1 += 1.0 / (ties + 1) if m >= 0 else 0.0
        if m <= 0:
            review.append({"personaId": pid, "own": own[0], "bestOther": best_other["placeName"], "bestOtherScore": best_other[field], "margin": round(m, 3)})
    n = len(margins)
    out = {
        "pairs": len(ok), "failed": len(pairs) - len(ok), "matched": len(pos), "mismatched": len(neg),
        "meanMatched": round(sum(pos) / len(pos), 3) if pos else None,
        "meanMismatched": round(sum(neg) / len(neg), 3) if neg else None,
        "auc": auc(pos, neg),
        "top1": round(top1 / n, 3) if n else None,
        "meanMargin": round(sum(margins) / n, 3) if n else None,
        "review": sorted(review, key=lambda r: r["margin"]),
    }
    hard = [p[field] for p in ok if p["type"] == "hard"]
    easy = [p[field] for p in ok if p["type"] == "easy"]
    if hard:
        out["meanHard"], out["aucHard"] = round(sum(hard) / len(hard), 3), auc(pos, hard)
    if easy:
        out["meanEasy"], out["aucEasy"] = round(sum(easy) / len(easy), 3), auc(pos, easy)
    return out


# ── main ─────────────────────────────────────────────────────────────────────


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True, help="run name, e.g. baseline or after")
    ap.add_argument("--level", choices=["regional", "district", "both"], default="both")
    ap.add_argument("--condition", choices=["masked", "unmasked", "both"], default="both")
    ap.add_argument("--limit", type=int, default=0, help="only the first N personas (pilot)")
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--no-judge", action="store_true", help="TF-IDF only")
    ap.add_argument("--manual-sample", action="store_true", help="also write docs/persona-eval/manual_sample.csv")
    args = ap.parse_args()

    os.makedirs(OUT, exist_ok=True)
    regions = {r["id"]: r for r in json.load(open(os.path.join(ROOT, "backend", "app", "data", "karnataka_regions.json"), encoding="utf-8"))["regions"]}
    dists = {d["districtId"]: d for d in lib.districts()}
    region_districts = {rid: [d for d in dists if dists[d]["regionId"] == rid] for rid in regions}
    personas = [r for r in lib.all_personas() if r["source"] in ("curated", "generated")]
    if args.limit:
        personas = personas[: args.limit] if args.level != "regional" else [p for p in personas if p["source"] == "curated"][: args.limit]
    conditions = ["masked", "unmasked"] if args.condition == "both" else [args.condition]

    place_text = {f"region:{rid}": region_description(regions[rid], region_districts[rid]) for rid in regions}
    place_text |= {f"district:{did}": district_description(did) for did in dists}
    place_name = {f"region:{rid}": regions[rid]["short_name"] for rid in regions} | {f"district:{did}": dists[did]["name"] for did in dists}

    pairs: list[dict] = []
    for rec in personas:
        rng = random.Random(rec["id"])
        if args.level in ("regional", "both") and rec["source"] == "curated":
            for rid in regions:
                pairs.append({"level": "regional", "personaId": rec["id"], "regionId": rec["regionId"], "placeKey": f"region:{rid}",
                              "type": "matched" if rid == rec["regionId"] else "mismatched"})
        if args.level in ("district", "both"):
            own = rec["districtId"]
            hard = [d for d in region_districts[rec["regionId"]] if d != own]
            others = sorted(d for d in dists if dists[d]["regionId"] != rec["regionId"])
            easy = rng.sample(others, EASY_NEGATIVES)
            for did, typ in [(own, "matched"), *[(d, "hard") for d in hard], *[(d, "easy") for d in easy]]:
                pairs.append({"level": "district", "personaId": rec["id"], "regionId": rec["regionId"], "placeKey": f"district:{did}", "type": typ})
    by_id = {r["id"]: r for r in personas}
    ptext = {(r["id"], c): (mask(persona_text(r)) if c == "masked" else persona_text(r)) for r in personas for c in conditions}

    rows = [{**p, "condition": c, "placeName": place_name[p["placeKey"]], "personaKey": f"persona:{p['personaId']}:{c}",
             "personaSource": by_id[p["personaId"]]["source"]} for p in pairs for c in conditions]
    texts = {**{f"persona:{pid}:{c}": t for (pid, c), t in ptext.items()}, **place_text}
    tfidf_scores(rows, texts)

    rank_rows: list[dict] = []
    drank_rows: list[dict] = []
    if not args.no_judge:
        judge = Judge(args.concurrency)
        total = len(rows)
        done = 0

        async def one(r: dict) -> None:
            nonlocal done
            res = await judge.score(place_text[r["placeKey"]], ptext[(r["personaId"], r["condition"])])
            r["judge"], r["verdict"] = res["score"], res["verdict"]
            r["matches"], r["contradictions"] = res["matches"][:4], res["contradictions"][:4]
            if res.get("error"):
                r["error"] = res["error"]
            done += 1
            if done % 50 == 0 or done == total:
                print(f"  judged {done}/{total} ({judge.calls} new calls)", flush=True)

        await asyncio.gather(*[one(r) for r in rows])

        # ranking test: the persona against all six regions at once
        if args.level in ("regional", "both"):
            letters = "ABCDEF"

            async def rank(rec: dict, cond: str) -> None:
                order = list(regions)
                random.Random(f"rank:{rec['id']}").shuffle(order)
                body = "\n\n".join(f"REGION {letters[i]}\n{place_text['region:' + rid]}" for i, rid in enumerate(order))
                out = await judge.ask(RANK_SYSTEM, f"PERSONA\n{ptext[(rec['id'], cond)]}\n\n{body}", max_tokens=300)
                ranked = parse_ranking(out.get("ranking"), order, letters, {rid: [regions[rid]["short_name"], *regions[rid].get("aliases", [])] for rid in order})
                pos = ranked.index(rec["regionId"]) + 1 if rec["regionId"] in ranked else None
                rank_rows.append({"personaId": rec["id"], "condition": cond, "regionId": rec["regionId"], "ranked": ranked,
                                  "position": pos, "reason": out.get("reason", ""), "error": out.get("error")})

            await asyncio.gather(*[rank(r, c) for r in personas if r["source"] == "curated" for c in conditions])

        # district ranking: the persona against every district of its own region at once (forces a choice
        # between neighbours that a 1-10 rating can score as a tie)
        if args.level in ("district", "both"):
            letters = "ABCDEFGH"

            async def rank_district(rec: dict, cond: str) -> None:
                order = sorted(region_districts[rec["regionId"]])
                random.Random(f"drank:{rec['id']}").shuffle(order)
                body = "\n\n".join(f"DISTRICT {letters[i]}\n{place_text['district:' + did]}" for i, did in enumerate(order))
                out = await judge.ask(RANK_DISTRICT_SYSTEM, f"PERSONA\n{ptext[(rec['id'], cond)]}\n\n{body}", max_tokens=300)
                ranked = parse_ranking(out.get("ranking"), order, letters, {d: [place_name["district:" + d], *[a["title"] for a in json.load(open(os.path.join(ENC, "districts", f"{d}.json"), encoding="utf-8"))["articles"]]] for d in order})
                pos = ranked.index(rec["districtId"]) + 1 if rec["districtId"] in ranked else None
                drank_rows.append({"personaId": rec["id"], "condition": cond, "districtId": rec["districtId"], "candidates": len(order),
                                   "ranked": ranked, "position": pos, "reason": out.get("reason", ""), "error": out.get("error")})

            await asyncio.gather(*[rank_district(r, c) for r in personas for c in conditions])

    summary: dict = {}
    for level in ("regional", "district"):
        for c in conditions:
            sub = [r for r in rows if r["level"] == level and r["condition"] == c]
            if not sub:
                continue
            entry = {"tfidf": metrics(sub, "tfidf")}
            if not args.no_judge:
                entry["judge"] = metrics(sub, "judge")
                if level == "district":
                    for src in ("curated", "generated"):
                        s2 = [r for r in sub if r["personaSource"] == src]
                        if s2:
                            entry[f"judge_{src}"] = {k: v for k, v in metrics(s2, "judge").items() if k != "review"}
            if level == "regional" and rank_rows:
                rr = [x for x in rank_rows if x["condition"] == c and x["position"]]
                entry["ranking"] = {"personas": len(rr), "top1": round(sum(x["position"] == 1 for x in rr) / len(rr), 3) if rr else None,
                                    "top2": round(sum(x["position"] <= 2 for x in rr) / len(rr), 3) if rr else None}
            if level == "district" and drank_rows:
                rr = [x for x in drank_rows if x["condition"] == c and x["position"]]
                chance = sum(1 / x["candidates"] for x in rr) / len(rr) if rr else None
                entry["ranking"] = {"personas": len(rr), "top1": round(sum(x["position"] == 1 for x in rr) / len(rr), 3) if rr else None,
                                    "top2": round(sum(x["position"] <= 2 for x in rr) / len(rr), 3) if rr else None,
                                    "chanceTop1": round(chance, 3) if chance else None}
                for src in ("curated", "generated"):
                    ids = {p["id"] for p in personas if p["source"] == src}
                    r2 = [x for x in rr if x["personaId"] in ids]
                    if r2:
                        entry["ranking"][f"top1_{src}"] = round(sum(x["position"] == 1 for x in r2) / len(r2), 3)
            summary[f"{level}/{c}"] = entry

    result = {
        "label": args.label, "judge": "gemma_remote", "judgeVersion": JUDGE_VERSION, "scale": "judge 1-10; tfidf cosine 0-1",
        "descriptionWords": DESC_WORDS, "easyNegatives": EASY_NEGATIVES,
        "personas": [{"id": r["id"], "source": r["source"], "regionId": r["regionId"], "districtId": r["districtId"],
                      "name": (r.get("card") or {}).get("name") or r.get("name"), "version": r.get("version")} for r in personas],
        "summary": summary,
        "pairs": [{k: v for k, v in r.items() if k not in ("personaKey",)} for r in rows],
        "ranking": rank_rows,
        "districtRanking": drank_rows,
    }
    path = os.path.join(OUT, f"{args.label}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1)

    for key, e in summary.items():
        print(f"\n{key}")
        for scorer in ("judge", "tfidf"):
            m = e.get(scorer)
            if m:
                extra = f" | hard {m.get('meanHard')} (AUC {m.get('aucHard')}) easy {m.get('meanEasy')} (AUC {m.get('aucEasy')})" if "meanHard" in m else ""
                print(f"  {scorer:6} matched {m['meanMatched']} vs mismatched {m['meanMismatched']} | AUC {m['auc']} | top-1 {m['top1']} | "
                      f"margin {m['meanMargin']} | review {len(m['review'])} | failed {m['failed']}{extra}")
        if e.get("ranking"):
            ch = f" (chance {e['ranking']['chanceTop1']})" if e["ranking"].get("chanceTop1") else ""
            print(f"  ranking test: top-1 {e['ranking']['top1']}{ch}, top-2 {e['ranking']['top2']} of {e['ranking']['personas']}")
    print(f"\nwrote {os.path.relpath(path, ROOT)}")

    if args.manual_sample:
        write_manual_sample(rows, ptext, place_text)
    return 0


def write_manual_sample(rows: list[dict], ptext: dict, place_text: dict) -> None:
    """30 masked pairs for people to rate on the same rubric: per level, 6 matched + 9 mismatched."""
    rng = random.Random("manual-sample")
    chosen = []
    for level, hard_type in (("regional", "mismatched"), ("district", "hard")):
        sub = [r for r in rows if r["level"] == level and r["condition"] == "masked"]
        m = [r for r in sub if r["type"] == "matched"]
        n = [r for r in sub if r["type"] == hard_type]
        chosen += rng.sample(m, min(6, len(m))) + rng.sample(n, min(9, len(n)))
    rng.shuffle(chosen)
    os.makedirs(os.path.dirname(MANUAL), exist_ok=True)
    with open(MANUAL, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["pair_id", "level", "persona_id", "place", "pair_type_hidden", "gemma_score", "human_score_1_10", "human_notes",
                    "place_description", "persona_masked"])
        for i, r in enumerate(chosen, 1):
            w.writerow([f"P{i:02d}", r["level"], r["personaId"], r["placeName"], r["type"], r.get("judge"), "", "",
                        place_text[r["placeKey"]], ptext[(r["personaId"], "masked")]])
    print(f"wrote {os.path.relpath(MANUAL, ROOT)} ({len(chosen)} pairs; hide columns pair_type_hidden and gemma_score from raters)")


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
