"""
Use-case enrichment: given a persona and a use case's documents for the persona's district, which key-value pairs
should the persona gain?

    cd backend
    export AZURE_ANTHROPIC_DEPLOYMENT=claude-sonnet-4-6
    .venv/bin/python ../scripts/enrich_personas.py schema --use-case stunting    # stage A: propose the keys
    .venv/bin/python ../scripts/enrich_personas.py fill --use-case stunting      # stage B: values per persona
    .venv/bin/python ../scripts/enrich_personas.py fill --use-case all --persona 29-579-male

Stage A (schema, once per use case). The model reads a digest of every district's research for the use case and
proposes at most 12 HOUSEHOLD-level attributes that would bear on the outcome (not district statistics). The result
is written to docs/persona-enrichment/<use-case>.schema.json with "status": "draft" for a person to review; stage B
refuses to run on a draft (pass --allow-draft to override). One fixed schema per use case keeps the values
comparable across personas.

Stage B (fill, per persona). Input: the persona's own text and base attributes, and its district's evidence for the
use case (research reasons and key facts, plus official figures), each item numbered. Output, for each schema key:
    {"value": str, "basis": "persona" | "district-evidence" | "conditional" | "unknown", ...}
Checks (deterministic; a value that fails is moved to "dropped"):
    persona            a "quote" found word for word in the persona's text (or, for a researched persona, on its card)
    district-evidence  "evidence" item ids that exist, and every number in the value appears in those items' text
    conditional        the value is phrased conditionally ("If ...", "would", "could") and cites nothing as fact
    unknown            empty value
Writes backend/app/data/persona_library/enrichment/<personaId>.json -> {"useCases": {<use case>: {...}}}.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
from datetime import datetime, timezone

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "backend"))

from app import persona_library as lib  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.connectors.llm import get_llm_client  # noqa: E402

DATA = os.path.join(ROOT, "backend", "app", "data")
PUB = os.path.join(ROOT, "public", "data")
SCHEMA_DIR = os.path.join(ROOT, "docs", "persona-enrichment")
OUT_DIR = os.path.join(DATA, "persona_library", "enrichment")
CARDS = os.path.join(ROOT, "src", "lib", "worldview", "personaCards")
USE_CASES = {
    "dropout": {"label": "Secondary school dropouts (SDG 4)", "dir": "district_research",
                "outcome": "whether the household's children stay in secondary school (Classes 8-10) and finish the SSLC exam"},
    "stunting": {"label": "Children stunting (SDG 2)", "dir": "district_research_stunting",
                 "outcome": "whether the household's children under five grow to a healthy height for their age (stunting)"},
    "income": {"label": "District income gap (SDG 10)", "dir": "district_research_income",
               "outcome": "the household's income, livelihood security and exposure to poverty"},
}
NUM = re.compile(r"\d+(?:,\d+)*(?:\.\d+)?")


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def research(use_case: str, district_id: str) -> dict | None:
    path = os.path.join(DATA, USE_CASES[use_case]["dir"], f"{district_id}.json")
    return json.load(open(path, encoding="utf-8")) if os.path.isfile(path) else None


# ── evidence items for one district ─────────────────────────────────────────


def official_items(use_case: str, district_id: str) -> list[dict]:
    """Official figures for the district, as evidence items with their source."""
    items: list[dict] = []
    if use_case == "stunting":
        st = json.load(open(os.path.join(PUB, "niti-stunting.json"), encoding="utf-8"))
        d = st["districts"].get(district_id)
        if d and d.get("stunting") is not None:
            finfo = {f["name"]: f for f in st["factors"]}
            text = f"Under-5 stunting in {d['area']}: {d['stunting']}% (NFHS-6). NITI model's largest prescribed changes: " + "; ".join(
                f"{finfo[f['name']]['short']} now {f['value']}%" for f in d["factors"][:3]) + "."
            items.append({"text": text, "sources": [{"title": "NITI Aayog stunting model workbook (NFHS-6)", "outlet": "NITI Aayog", "url": "", "date": ""}]})
    elif use_case == "income":
        inc = json.load(open(os.path.join(PUB, "district-income.json"), encoding="utf-8"))
        r = inc["districts"].get(district_id)
        if r:
            sv, pv = inc["sources"]["survey"], inc["sources"]["poverty"]
            sec = r.get("sectors") or {}
            items.append({"text": f"Per capita income {r['name']} {inc['year']}: Rs {int(r['pci']):,}, rank {r['rank']} of 31 districts; "
                                  f"state average Rs {int(inc['state']['pci']):,}. Economy: agriculture {sec.get('agriculture')}%, industry {sec.get('industry')}%, services {sec.get('services')}%.",
                          "sources": [{"title": sv["name"], "outlet": sv["publisher"], "url": sv["url"], "date": "2026"}]})
            p = r.get("poverty")
            if p:
                items.append({"text": f"Share of people multidimensionally poor in {p['nameInReport']}: {p['2015-16']['headcount']}% (2015-16), {p['2019-21']['headcount']}% (2019-21).",
                              "sources": [{"title": pv["name"], "outlet": pv["publisher"], "url": pv["url"], "date": "2023"}]})
    return items


def evidence(use_case: str, district_id: str) -> list[dict]:
    """Numbered evidence items: E1.. Each {id, text, sources[]}."""
    r = research(use_case, district_id)
    items: list[dict] = []
    if r:
        src = {s["id"]: {k: s.get(k, "") for k in ("title", "outlet", "url", "date")} for s in r.get("sources", [])}
        for x in r.get("reasons", []):
            items.append({"text": f"{x['factor']}: {x['detail']}", "sources": [src[i] for i in x.get("sources", []) if i in src]})
        for x in r.get("keyFacts", []):
            items.append({"text": f"{x['label']}: {x['value']}", "sources": [src[i] for i in x.get("sources", []) if i in src]})
    items += official_items(use_case, district_id)
    return [{"id": f"E{i}", **it} for i, it in enumerate(items, 1)]


# ── stage A: schema ──────────────────────────────────────────────────────────

SCHEMA_SYSTEM = """You design the fields that describe ONE HOUSEHOLD for a public-policy study in Karnataka, India.
You get the study's outcome and a digest of the reasons local research documented in each of its districts.

Propose at most 12 household-level attributes that would most help explain this outcome for a given family: things
that could be true or false of one household (who is in it, what they do, what they can reach, what pressures
they face), NOT district statistics. Cover the main kinds of reason in the digest; merge near-duplicates; prefer
attributes that differ between households in the same district. Each attribute must be answerable from a written
profile of a person or from evidence about their district.

Respond with JSON only: {"attributes": [{"key": "snake_case", "label": "<= 4 words", "definition": "one sentence: what to record",
"values": "the kind of value expected, e.g. 'yes / no / not stated' or 'distance in km'", "why": "one sentence: how it bears on the outcome",
"reasonCategories": ["category names from the digest it covers"]}]}"""


async def schema(llm, use_case: str, force: bool) -> None:
    path = os.path.join(SCHEMA_DIR, f"{use_case}.schema.json")
    if os.path.isfile(path) and not force:
        cur = json.load(open(path, encoding="utf-8"))
        if cur.get("status") == "reviewed":
            print(f"{use_case}: schema already reviewed; pass --force to redo")
            return
    lines, cats = [], {}
    for d in lib.districts():
        r = research(use_case, d["districtId"])
        if not r:
            continue
        reasons = "; ".join(f"[{x['category']}] {x['factor']}" for x in r.get("reasons", []))
        lines.append(f"- {d['name']}: {reasons}")
        for x in r.get("reasons", []):
            cats[x["category"]] = cats.get(x["category"], 0) + 1
    user = (f"Outcome: {USE_CASES[use_case]['outcome']}\n\nReason categories (number of documented reasons): "
            + ", ".join(f"{k} {v}" for k, v in sorted(cats.items(), key=lambda kv: -kv[1])) + "\n\nDigest by district:\n" + "\n".join(lines))
    out = await lib._chat(llm, SCHEMA_SYSTEM, user, timeout=300)
    attrs = []
    for a in (out.get("attributes") or [])[:12]:
        key = re.sub(r"[^a-z0-9_]", "_", str(a.get("key", "")).lower()).strip("_")
        if key and key not in {x["key"] for x in attrs}:
            attrs.append({"key": key, "label": str(a.get("label", key)), "definition": str(a.get("definition", "")),
                          "values": str(a.get("values", "")), "why": str(a.get("why", "")), "reasonCategories": a.get("reasonCategories") or []})
    doc = {"useCase": use_case, "label": USE_CASES[use_case]["label"], "outcome": USE_CASES[use_case]["outcome"],
           "status": "draft", "note": "Proposed by the model from the district research digest. Review, edit or delete keys, then set status to \"reviewed\".",
           "proposedAt": now(), "districtsRead": len(lines), "reasonCategories": cats, "attributes": attrs}
    os.makedirs(SCHEMA_DIR, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    print(f"{use_case}: {len(attrs)} attributes -> {os.path.relpath(path, ROOT)}")
    for a in attrs:
        print(f"   {a['key']:28} {a['definition'][:110]}")


# ── stage B: fill ────────────────────────────────────────────────────────────

FILL_SYSTEM = """You add use-case fields to a persona: a composite resident of a Karnataka district.
You get the use case, its fields, the PERSONA (their own profile), and EVIDENCE: numbered items (E1, E2, ...) of
documented local research and official figures for their district.

For each field give one value (<= 25 words, informative, not just "yes") and its basis:
- "persona": the persona's own text states it. Give "quote": ONE passage copied character for character from the
  persona (<= 30 words; no "..." joining separate passages). The value must say what the quote says, no more.
- "district-evidence": the persona does not say, but the district evidence describes it. Give "evidence": the item
  ids you used. The value MUST begin "In their district," and say what the evidence documents; it is never a
  claim about this family (never "yes"/"no"). Every number in the value must appear in those items.
- "conditional": neither says, but it would follow for this family if a stated fact held. Begin with "If".
- "unknown": nothing supports a value, or the persona only says it is not known. Leave value "".
Never invent facts, names or numbers. Prefer "persona" when the persona states it; a value like "not stated" is
"unknown", not "persona".

Respond with JSON only: {"<field key>": {"value": str, "basis": str, "quote": str (persona only), "evidence": [ids] (district-evidence only)}, ...}"""


def card_lines(rec: dict) -> str:
    ref = rec.get("curatedRef")
    if not ref:
        return ""
    card = json.load(open(os.path.join(CARDS, f"{ref['regionId']}.json"), encoding="utf-8"))[ref["personaId"]]
    return "\n".join([card["tagline"], *card["worries"], *[f"{v['label']}: {v['value']}" for v in card["vitals"]]])


def check(rec: dict, ev: dict[str, dict], key: str, v: dict) -> tuple[dict | None, str]:
    basis = str(v.get("basis") or "").strip()
    value = str(v.get("value") or "").strip()
    if basis == "unknown" or not value or re.search(r"\bnot (stated|mentioned|specified|known)\b", value, re.I):
        return {"value": "", "basis": "unknown"}, ""
    if basis == "persona":
        quote = str(v.get("quote") or "").strip().strip('"')
        hay = lib._norm(lib.persona_text(rec) + "\n" + card_lines(rec))
        if quote and lib._quote_found(quote, hay):
            return {"value": value, "basis": "persona", "quote": quote}, ""
        return None, "quote not found in the persona"
    if basis == "district-evidence":
        ids = [i for i in (v.get("evidence") or []) if isinstance(i, str) and i in ev]
        if not ids:
            return None, "no valid evidence ids"
        if not re.match(r"^\s*in (their|the|this) district\b", value, re.I):
            return None, "district-evidence value is not worded at district level"
        text = " ".join(ev[i]["text"] for i in ids).replace(",", "")
        missing = [n for n in NUM.findall(value) if n.replace(",", "") not in text]
        if missing:
            return None, f"numbers not in the evidence: {missing}"
        sources = []
        for i in ids:
            for s in ev[i]["sources"]:
                if s not in sources:
                    sources.append(s)
        return {"value": value, "basis": "district-evidence", "evidence": ids, "claims": [ev[i]["text"] for i in ids], "sources": sources}, ""
    if basis == "conditional":
        if not re.match(r"^\s*if\b", value, re.I):
            return None, "conditional value does not start with 'If'"
        hay = lib._norm(lib.persona_text(rec) + " " + " ".join(e["text"] for e in ev.values()))
        missing = [n for n in NUM.findall(value) if lib._norm(n) not in hay]
        if missing:
            return None, f"numbers not in persona or evidence: {missing}"
        return {"value": value, "basis": "conditional"}, ""
    return None, f"unknown basis {basis!r}"


async def fill_one(llm, rec: dict, use_case: str, spec: dict) -> dict:
    items = evidence(use_case, rec["districtId"])
    ev = {e["id"]: e for e in items}
    base = lib.attributes(rec["id"]) or {}
    fields = "\n".join(f"- {a['key']}: {a['definition']} (values: {a['values']})" for a in spec["attributes"])
    user = (f"USE CASE: {spec['label']} -- {spec['outcome']}\n\nFIELDS\n{fields}\n\n"
            f"PERSONA ({rec['districtName']} district)\n{lib.persona_text(rec)}\n"
            + (f"\nCard notes: {card_lines(rec)}\n" if rec.get("curatedRef") else "")
            + (f"\nBase attributes: {json.dumps({k: v['value'] for k, v in (base.get('attributes') or {}).items()}, ensure_ascii=False)}\n" if base else "")
            + "\nEVIDENCE\n" + ("\n".join(f"{e['id']}: {e['text']}" for e in items) or "(none for this district)"))
    out = await lib._chat(llm, FILL_SYSTEM, user, timeout=300)
    values, dropped = {}, []
    for a in spec["attributes"]:
        v = out.get(a["key"])
        if not isinstance(v, dict):
            values[a["key"]] = {"value": "", "basis": "unknown"}
            continue
        ok, why = check(rec, ev, a["key"], v)
        if ok:
            values[a["key"]] = ok
        else:
            values[a["key"]] = {"value": "", "basis": "unknown"}
            dropped.append({"key": a["key"], "value": v.get("value"), "basis": v.get("basis"), "reason": why,
                            "quote": v.get("quote"), "evidence": v.get("evidence")})
    return {"useCase": use_case, "schemaProposedAt": spec.get("proposedAt"), "schemaStatus": spec.get("status"),
            "personaVersion": rec.get("version"), "evidenceItems": len(items), "values": values, "dropped": dropped, "filledAt": now()}


async def fill(llm, use_cases: list[str], persona_ids: list[str], allow_draft: bool, concurrency: int, reverify: bool = False) -> int:
    specs = {}
    for uc in use_cases:
        path = os.path.join(SCHEMA_DIR, f"{uc}.schema.json")
        if not os.path.isfile(path):
            raise SystemExit(f"{uc}: no schema yet -- run the schema stage first")
        spec = json.load(open(path, encoding="utf-8"))
        if spec.get("status") != "reviewed" and not allow_draft:
            raise SystemExit(f"{uc}: schema is still a draft -- review {os.path.relpath(path, ROOT)} and set status to \"reviewed\" (or pass --allow-draft)")
        specs[uc] = spec
    recs = [r for r in lib.all_personas() if r["source"] in ("curated", "generated") and (not persona_ids or r["id"] in persona_ids)]
    unknown = set(persona_ids) - {r["id"] for r in recs}
    if unknown:
        raise SystemExit(f"no such persona(s): {sorted(unknown)}")
    if reverify:  # re-check dropped values under the current rules, no model calls
        for rec in recs:
            path = os.path.join(OUT_DIR, f"{rec['id']}.json")
            if not os.path.isfile(path):
                continue
            doc = json.load(open(path, encoding="utf-8"))
            for uc in use_cases:
                res = doc["useCases"].get(uc)
                if not res:
                    continue
                ev = {e["id"]: e for e in evidence(uc, rec["districtId"])}
                still = []
                for x in res["dropped"]:
                    ok, why = check(rec, ev, x["key"], x)
                    if ok and ok["basis"] != "unknown":
                        res["values"][x["key"]] = ok
                    else:
                        still.append({**x, "reason": why or x["reason"]})
                print(f"  {rec['id']:16} {uc:8} recovered {len(res['dropped']) - len(still)}, still dropped {len(still)}")
                res["dropped"] = still
            lib._write(path, doc)
        return 0
    sem = asyncio.Semaphore(concurrency)
    failed = []

    async def one(rec: dict, uc: str) -> None:
        async with sem:
            for attempt in range(3):
                try:
                    res = await fill_one(llm, rec, uc, specs[uc])
                    break
                except Exception as exc:  # noqa: BLE001
                    print(f"  {rec['id']} {uc} attempt {attempt + 1}: {type(exc).__name__}: {str(exc)[:140]}", flush=True)
                    await asyncio.sleep(5)
            else:
                failed.append(f"{rec['id']}/{uc}")
                return
        path = os.path.join(OUT_DIR, f"{rec['id']}.json")
        doc = json.load(open(path, encoding="utf-8")) if os.path.isfile(path) else {"personaId": rec["id"], "useCases": {}}
        doc["useCases"][uc] = res
        lib._write(path, doc)
        counts = {}
        for v in res["values"].values():
            counts[v["basis"]] = counts.get(v["basis"], 0) + 1
        print(f"  {rec['id']:16} {uc:8} {counts} dropped {len(res['dropped'])}", flush=True)

    await asyncio.gather(*(one(r, uc) for r in recs for uc in use_cases))
    if failed:
        print("failed:", ", ".join(failed))
    return 1 if failed else 0


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["schema", "fill"])
    ap.add_argument("--use-case", choices=[*USE_CASES, "all"], default="all")
    ap.add_argument("--persona", action="append", default=[])
    ap.add_argument("--source", choices=["curated", "generated", "all"], default="all", help="fill: which personas")
    ap.add_argument("--provider", default="azure_anthropic")
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--allow-draft", action="store_true")
    ap.add_argument("--reverify", action="store_true", help="fill: re-check dropped values in saved files, no model calls")
    args = ap.parse_args()
    llm = get_llm_client(get_settings(), args.provider)
    ucs = list(USE_CASES) if args.use_case == "all" else [args.use_case]
    if args.stage == "schema":
        for uc in ucs:
            await schema(llm, uc, args.force)
        return 0
    ids = args.persona or ([] if args.source == "all" else [r["id"] for r in lib.all_personas() if r["source"] == args.source])
    return await fill(llm, ucs, ids, args.allow_draft, args.concurrency, args.reverify)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
