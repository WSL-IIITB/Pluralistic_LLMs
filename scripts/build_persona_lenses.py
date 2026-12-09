"""
Give the district (generated) personas what the 12 researched personas have beside their card: the dropout study
lens, the stunting lens, and an animated self-introduction script.

    cd backend
    export AZURE_ANTHROPIC_DEPLOYMENT=claude-sonnet-4-6
    .venv/bin/python ../scripts/build_persona_lenses.py                       # every generated persona, all parts
    .venv/bin/python ../scripts/build_persona_lenses.py --persona 29-577-female --part intro

Written into the persona's own file (backend/app/data/persona_library/generated/<id>.json):
  lenses.dropout   the shape of personaCards/studyLens/<region>.json: schoolPressures, factorEffects, dataLens
  lenses.stunting  the shape of personaCards/stuntingLens/<region>.json: underFive, changes
  card.intro       the persona-only scenes (hello, household, day, world, worries, outro), checked by
                   scripts/check_persona_intros.py's rules; played with the browser's voice (no recorded audio)

The numbers come from the data, not the model: the dropout lens's area, its top three changes (NITI's feasible
ranking) and its lag factor (lowest rank in Karnataka, other than those three and the district's dominant factor),
and the stunting lens's top three prescribed factors. The model only writes how each could reach THIS household,
from the card and the persona's dropout use-case attributes, conditionally where the card does not show it.
"""

from __future__ import annotations

import argparse
import asyncio
import glob
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "backend"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from app import persona_library as lib  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.connectors.llm import get_llm_client  # noqa: E402
from app.stunting import model as stunting_model  # noqa: E402
from check_persona_intros import check as check_intro  # noqa: E402

PUB = os.path.join(ROOT, "public", "data")
ENRICH = os.path.join(ROOT, "backend", "app", "data", "persona_library", "enrichment")
BACKDROP = {"old-mysuru": "fields", "bayaluseeme": "dry-plains", "karavali": "coast", "malnad": "hills-forest",
            "kitturu-karnataka": "fields", "kalyana-karnataka": "dry-plains"}
# Districts whose personas live in a city rather than the region's countryside.
DISTRICT_BACKDROP = {"29-572": "city"}
CARD_KEYS = ("name", "ageLabel", "role", "place", "community", "tagline", "household", "vitals", "dayInLife", "worries")


def card_facts(card: dict) -> dict:
    return {k: card.get(k) for k in CARD_KEYS} | {"topics": [{"key": t["key"], "headline": t["headline"], "points": t["points"], "stat": t.get("stat")} for t in card.get("topics", [])]}


def dropout_values(pid: str) -> dict:
    path = os.path.join(ENRICH, f"{pid}.json")
    if not os.path.isfile(path):
        return {}
    res = json.load(open(path, encoding="utf-8"))["useCases"].get("dropout") or {}
    return {k: v["value"] for k, v in (res.get("values") or {}).items() if v["basis"] in ("persona", "district-evidence")}


# ── dropout lens ─────────────────────────────────────────────────────────────

_PRES = json.load(open(os.path.join(PUB, "niti-prescriptive.json"), encoding="utf-8"))
_DOM = {r["district"]: r for r in json.load(open(os.path.join(PUB, "niti-factors.json"), encoding="utf-8"))["rows"] if r["state"].lower() == "karnataka"}
ENGLISH = "% Schools with instruction medium 1 (English)"


def niti_area(district_id: str, place: str) -> dict | None:
    """The NITI workbook row the persona lives in: a sub-area (Chikkodi, Madhugiri, Sirsi, Bengaluru South) when the
    persona's place names it, otherwise the district's main row."""
    d = _PRES["districts"].get(district_id)
    if not d:
        return None
    low = place.lower()
    for a in d["areas"]:
        extra = a["area"].lower().replace(d["areas"][0]["area"].lower(), "").strip()
        if extra and extra.split()[-1] in low:
            return a
    if district_id == "29-572" and any(w in low for w in ("south", "jayanagar", "bommanahalli", "anekal", "kengeri")):
        return next((a for a in d["areas"] if a["area"].endswith("South")), d["areas"][0])
    return d["areas"][0]


def data_numbers(area: dict) -> tuple[list[dict], dict, str | None]:
    top = sorted(area["factors"], key=lambda f: -f["feasible"]["contribution"])[:3]
    dom = (_DOM.get(area["area"]) or {}).get("districtFactor")
    rest = [f for f in area["factors"] if f not in top and f["name"] not in (dom, ENGLISH)]
    lag = max(rest, key=lambda f: f["rank"])
    return top, lag, dom


DROPOUT_SYSTEM = """You write the school-dropout study's reading of ONE composite persona's household, for a dashboard
section labelled as an interpretation and kept apart from the persona. Use ONLY facts on the persona's card and in
`dropout_attributes` (values stated by the persona or documented for their district); never invent family members,
ages, names, numbers or places. Where the card does not show something, write conditionally ("If ...").
No numbers except those on the card. Plain text, no markdown.

Respond with JSON only:
{"schoolPressures": [{"emoji": one emoji, "label": "<= 3 words", "detail": "<= 20 words"}] (3 or 4: what could pull or
   push THIS household's children out of secondary school),
 "pressureEffects": ["<= 35 words", ...] (exactly one per pressure, same order: what it does to this household's schooling),
 "sanitation": "<= 30 words, beginning 'If ... lacked a proper toilet', built only from the card",
 "district": "<= 40 words: the district-level factor named in `dominant_factor`; say what the card shows instead, without claiming research findings",
 "changes": ["<= 36 words", "<= 36 words", "<= 36 words"] (one per `top_changes` factor, same order: how that change would reach this household),
 "lag": "<= 36 words: how the `lag_factor` reaches this household"}"""


async def dropout_lens(llm, rec: dict) -> dict | None:
    card = rec["card"]
    area = niti_area(rec["districtId"], f"{card.get('place', '')} {rec.get('place', '')}")
    if not area:
        return None
    top, lag, dom = data_numbers(area)
    user = {"card": card_facts(card), "dropout_attributes": dropout_values(rec["id"]), "district": rec["districtName"],
            "niti_area": area["area"], "dominant_factor": dom or "none named",
            "top_changes": [{"factor": f["name"], "area_value": f["value"], "rank_in_karnataka_of_35": f["rank"]} for f in top],
            "lag_factor": {"factor": lag["name"], "area_value": lag["value"], "rank_in_karnataka_of_35": lag["rank"]}}
    out = await lib._chat(llm, DROPOUT_SYSTEM, json.dumps(user, ensure_ascii=False), timeout=240)
    pressures = [{"emoji": str(p.get("emoji", "•")), "label": str(p.get("label", "")), "detail": str(p.get("detail", ""))}
                 for p in (out.get("schoolPressures") or [])[:4] if isinstance(p, dict)]
    effects = [str(x) for x in (out.get("pressureEffects") or [])][: len(pressures)]
    changes = [str(x) for x in (out.get("changes") or [])][:3]
    if len(pressures) < 3 or len(effects) != len(pressures) or len(changes) != 3:
        raise ValueError(f"incomplete dropout lens: {len(pressures)} pressures, {len(effects)} effects, {len(changes)} changes")
    return {
        "schoolPressures": pressures,
        "factorEffects": {"districtId": rec["districtId"], "pressures": effects, "sanitation": str(out.get("sanitation", "")),
                          "district": str(out.get("district", ""))},
        "dataLens": {"area": area["area"], "changes": [{"factor": f["name"], "effect": e} for f, e in zip(top, changes)],
                     "lag": {"factor": lag["name"], "effect": str(out.get("lag", ""))}},
    }


# ── stunting lens ────────────────────────────────────────────────────────────

STUNTING_SYSTEM = (
    "You write the stunting study's reading of ONE composite persona's household, for a dashboard section labelled "
    "as an interpretation. Use ONLY facts on the persona card; never invent family members, ages, numbers or places. "
    "If the household has no child under five, say so plainly and write about how the factor could reach the "
    "household's young relatives, a future pregnancy, or neighbours' children, conditionally ('if...'). No numbers "
    "except those on the card. Plain text.\n"
    'Respond with JSON: {"underFive": str (<= 25 words: whether the card shows a child under five in this household), '
    '"effects": [{"factor": str (exact factor name given), "effect": str (<= 35 words)}] (one per factor, same order)}'
)


async def stunting_lens(llm, rec: dict, m: dict) -> dict:
    d = m["districts"].get(rec["districtId"]) or {}
    if d.get("stunting") is None:
        return {"districtId": rec["districtId"], "noData": True}
    info = {f["name"]: f for f in m["factors"]}
    top = d["factors"][:3]
    user = {"card": card_facts(rec["card"]), "district": d["area"], "district_stunting_pct": d["stunting"],
            "factors": [{"name": f["name"], "short": info[f["name"]]["short"], "measures": info[f["name"]]["measures"],
                         "district_value_pct": f["value"], "model_needs_pct": f["prescribed"]} for f in top]}
    out = await lib._chat(llm, STUNTING_SYSTEM, json.dumps(user, ensure_ascii=False), timeout=180)
    got = [e for e in out.get("effects") or [] if isinstance(e, dict)]
    key = lambda s: re.sub(r"[^a-z0-9]+", "", str(s).lower())  # noqa: E731  (the model may re-dash or shorten a name)
    by_name = {key(e.get("factor")): str(e.get("effect", "")) for e in got}
    changes = []
    for i, f in enumerate(top):
        eff = by_name.get(key(f["name"])) or (str(got[i].get("effect", "")) if i < len(got) and len(got) == len(top) else "")
        changes.append({"factor": f["name"], "effect": eff})
    if not all(c["effect"] for c in changes):
        raise ValueError("stunting lens is missing an effect")
    return {"districtId": rec["districtId"], "underFive": str(out.get("underFive", "")), "changes": changes}


# ── intro script ─────────────────────────────────────────────────────────────


async def chat_json(llm, system: str, user: str) -> dict:
    """Like the client's JSON call, but tolerant of a sentence before or after the object: parse the outermost {...}."""
    client = getattr(llm, "client", None)
    if client is None or not hasattr(client, "messages"):
        return await lib._chat(llm, system, user, timeout=180)
    resp = await client.with_options(timeout=180).messages.create(
        model=llm.settings.azure_anthropic_deployment, max_tokens=4096,
        system=system + " Respond with ONLY the JSON object.", messages=[{"role": "user", "content": user}])
    raw = "".join(getattr(b, "text", "") for b in resp.content or [])
    i, j = raw.find("{"), raw.rfind("}")
    if i < 0 or j <= i:
        raise ValueError(f"no JSON object in the reply (stop_reason={resp.stop_reason!r})")
    return json.loads(raw[i: j + 1])

INTRO_SYSTEM = """You write the narration for a one-minute animated self-introduction of ONE composite persona, from
their display card only. First person, present tense, warm and plain. Every fact must be on the card; every number
in a caption must appear on the card; do not add greetings in other languages, names, places or culture that the
card does not have.

Scenes, in this order, one or more lines each: "hello" (who and where), "household" (family; `show` = indices into
card.household brought on screen), "day" (a day in their life; `show` = indices into card.dayInLife), "world" (one
topic; `topic` MUST be one of `topics_with_stat`; if that list is empty, leave the "world" scene out), "worries" (`show` = indices into card.worries), "outro"
(ends by saying they are a composite persona built from public data, not a real person).
Each caption <= 22 words (count them). The whole script 140-200 words. `say` is optional: the spoken form when it differs from
the caption (numbers or abbreviations written out).

Respond with JSON only: {"lines": [{"scene": str, "text": str, "say": str (optional), "show": [int] (optional), "topic": str (optional)}]}"""


async def intro(llm, rec: dict) -> dict:
    card = rec["card"]
    feedback = ""
    for attempt in range(3):
        stats = [t["key"] for t in card.get("topics", []) if t.get("stat")]
        payload = {"card": card_facts(card), "topics_with_stat": stats}
        out = await chat_json(llm, INTRO_SYSTEM, json.dumps(payload, ensure_ascii=False) + feedback)
        lines = []
        for ln in out.get("lines") or []:
            if not isinstance(ln, dict) or not ln.get("scene") or not ln.get("text"):
                continue
            x = {"scene": str(ln["scene"]), "text": str(ln["text"]).strip()}
            if ln.get("say"):
                x["say"] = str(ln["say"]).strip()
            if isinstance(ln.get("show"), list):
                x["show"] = [int(i) for i in ln["show"] if isinstance(i, (int, float))]
            if ln.get("topic"):
                x["topic"] = str(ln["topic"])
            lines.append(x)
        script = {"backdrop": DISTRICT_BACKDROP.get(rec["districtId"], BACKDROP.get(rec["regionId"], "fields")), "lines": lines}
        errs, _ = check_intro(rec["regionId"], rec["id"], {**card, "intro": script})
        if not errs:
            return script
        feedback = "\n\nYour previous script failed these checks; fix them:\n- " + "\n- ".join(errs)
    raise ValueError("intro failed checks: " + "; ".join(errs))


# ── main ─────────────────────────────────────────────────────────────────────


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--persona", action="append", default=[])
    ap.add_argument("--part", choices=["dropout", "stunting", "intro", "all"], default="all")
    ap.add_argument("--provider", default="azure_anthropic")
    ap.add_argument("--concurrency", type=int, default=4)
    args = ap.parse_args()
    llm = get_llm_client(get_settings(), args.provider)
    m = stunting_model()
    paths = sorted(glob.glob(os.path.join(lib.GENERATED_DIR, "*.json")))
    sem = asyncio.Semaphore(args.concurrency)
    failed: list[str] = []

    async def one(path: str) -> None:
        raw = json.load(open(path, encoding="utf-8"))
        if args.persona and raw["id"] not in args.persona:
            return
        rec = {**raw, "districtName": raw.get("districtName") or lib.district_by_id()[raw["districtId"]]["name"]}
        async with sem:
            done = []
            for part in (["dropout", "stunting", "intro"] if args.part == "all" else [args.part]):
                for attempt in range(3):
                    try:
                        if part == "dropout":
                            lens = await dropout_lens(llm, rec)
                            if lens:
                                raw.setdefault("lenses", {})["dropout"] = lens
                        elif part == "stunting":
                            raw.setdefault("lenses", {})["stunting"] = await stunting_lens(llm, rec, m)
                        else:
                            raw["card"]["intro"] = await intro(llm, rec)
                        done.append(part)
                        break
                    except Exception as exc:  # noqa: BLE001
                        print(f"  {raw['id']} {part} attempt {attempt + 1}: {type(exc).__name__}: {str(exc)[:160]}", flush=True)
                else:
                    failed.append(f"{raw['id']}/{part}")
            lib._write(path, raw)
            print(f"  {raw['id']:16} {', '.join(done)}", flush=True)

    await asyncio.gather(*(one(p) for p in paths))
    if failed:
        print("failed:", ", ".join(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
