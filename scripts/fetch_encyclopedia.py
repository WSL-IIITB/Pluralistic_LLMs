"""
Fetch the encyclopedia corpus the base personas and the persona evaluation are grounded in: the English
Wikipedia article for each of Karnataka's 30 study districts (Ballari's map area also gets Vijayanagara's) and
for each of the 6 regions.

    python3 scripts/fetch_encyclopedia.py            # fetch what is missing
    python3 scripts/fetch_encyclopedia.py --refresh  # re-fetch everything (new revisions)

Writes backend/app/data/encyclopedia/{districts,regions}/<id>.json:
    {id, name, articles: [{title, url, revid, fetchedOn, text, sections: {heading: text}, facts: {...}}]}
`revid` pins the exact revision, so a later run can tell whether the article changed. `facts` holds a few infobox
figures (population, area, density, literacy, sex ratio, official language) read from the wikitext, best effort.
Wikipedia is read for orientation and description only; the personas' own sources stay the research dossiers.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "backend", "app", "data", "encyclopedia")
API = "https://en.wikipedia.org/w/api.php"
UA = "PluralisticWorldviewExplorer/1.0 (research dashboard; python-urllib)"

# district id -> Wikipedia titles (redirects are followed). Ballari's map area holds two districts.
DISTRICTS: dict[str, list[str]] = {
    "29-583": ["Bangalore Rural district"],
    "29-572": ["Bangalore Urban district"],
    "29-578": ["Chamarajanagar district"],
    "29-573": ["Mandya district"],
    "29-577": ["Mysore district"],
    "29-584": ["Ramanagara district"],
    "29-582": ["Chikkaballapur district"],
    "29-566": ["Chitradurga district"],
    "29-567": ["Davanagere district"],
    "29-581": ["Kolar district"],
    "29-571": ["Tumkur district"],
    "29-575": ["Dakshina Kannada"],
    "29-569": ["Udupi district"],
    "29-563": ["Uttara Kannada"],
    "29-570": ["Chikkamagaluru district"],
    "29-574": ["Hassan district"],
    "29-576": ["Kodagu district"],
    "29-568": ["Shimoga district"],
    "29-556": ["Bagalkot district"],
    "29-555": ["Belagavi district"],
    "29-562": ["Dharwad district"],
    "29-561": ["Gadag district"],
    "29-564": ["Haveri district"],
    "29-557": ["Bijapur district, Karnataka"],
    "29-565": ["Bellary district", "Vijayanagara district"],
    "29-558": ["Bidar district"],
    "29-579": ["Kalaburagi district"],
    "29-560": ["Koppal district"],
    "29-559": ["Raichur district"],
    "29-580": ["Yadgir district"],
}
# Region articles, where Wikipedia has one. Old Mysuru and Kitturu Karnataka have none (the nearest, "Mysore
# division" and "North Karnataka", cover different districts), and the others are short, so region descriptions for
# the persona evaluation are built from the member districts' articles; these are background only.
REGIONS: dict[str, list[str]] = {
    "bayaluseeme": ["Bayaluseeme"],
    "karavali": ["Karavali"],
    "malnad": ["Malenadu"],
    "kalyana-karnataka": ["Kalyana-Karnataka"],
}

# infobox field -> fact key (first one present wins)
FACT_FIELDS = {
    "population": ["population_total"],
    "areaKm2": ["area_total_km2"],
    "densityPerKm2": ["population_density_km2"],
    "literacy": ["demographics1_info1", "literacy", "literacy_rate"],
    "sexRatio": ["demographics1_info2", "sex_ratio"],
    "officialLanguage": ["demographics1_info3", "official_languages", "languages"],
}


def get(params: dict) -> dict:
    url = API + "?" + urllib.parse.urlencode({**params, "format": "json", "formatversion": "2"})
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if attempt == 5 or e.code not in (429, 500, 502, 503, 504):
                raise
            wait = e.headers.get("Retry-After")
            time.sleep(int(wait) if wait and wait.isdigit() else 10 * 2**attempt)
        except OSError:
            if attempt == 5:
                raise
            time.sleep(5 * (attempt + 1))
    return {}


def sections(text: str) -> dict[str, str]:
    """Split a plain-text extract on its '== Heading ==' lines (top-level and sub-sections)."""
    out: dict[str, str] = {}
    head, buf = "Lead", []
    for line in text.splitlines():
        m = re.match(r"^(=+)\s*(.+?)\s*\1\s*$", line)
        if m:
            if "".join(buf).strip():
                out[head] = "\n".join(buf).strip()
            head, buf = m.group(2), []
        else:
            buf.append(line)
    if "".join(buf).strip():
        out[head] = "\n".join(buf).strip()
    return out


def clean_wiki(v: str) -> str:
    v = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", v, flags=re.S)
    v = re.sub(r"\{\{[^{}]*\}\}", "", v)
    v = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", v)
    v = re.sub(r"<[^>]+>|'''?", "", v)
    return re.sub(r"\s+", " ", v).strip(" ,;")


def facts(wikitext: str) -> dict:
    fields: dict[str, str] = {}
    for m in re.finditer(r"^\s*\|\s*([A-Za-z0-9_]+)\s*=\s*(.*)$", wikitext, flags=re.M):
        fields.setdefault(m.group(1).lower(), m.group(2))
    title_of = {m.group(1).lower(): clean_wiki(m.group(2)).lower()
                for m in re.finditer(r"^\s*\|\s*(demographics1_title\d)\s*=\s*(.*)$", wikitext, flags=re.M)}
    out: dict[str, str] = {}
    for key, names in FACT_FIELDS.items():
        for n in names:
            v = clean_wiki(fields.get(n, ""))
            if not v:
                continue
            if n.startswith("demographics1_info"):  # only if its title says what it is
                t = title_of.get(n.replace("info", "title"), "")
                want = {"literacy": "litera", "sexRatio": "sex", "officialLanguage": "language"}[key]
                if want not in t:
                    continue
            out[key] = v
            break
    return out


def fetch_article(title: str) -> dict | None:
    q = get({"action": "query", "prop": "extracts|revisions|info", "explaintext": 1, "redirects": 1,
             "titles": title, "rvprop": "ids|content", "rvslots": "main", "inprop": "url"})
    pages = q.get("query", {}).get("pages", [])
    if not pages or pages[0].get("missing"):
        return None
    p = pages[0]
    rev = (p.get("revisions") or [{}])[0]
    wikitext = rev.get("slots", {}).get("main", {}).get("content", "")
    text = p.get("extract", "")
    return {
        "title": p["title"],
        "requested": title,
        "url": p.get("fullurl", f"https://en.wikipedia.org/wiki/{urllib.parse.quote(p['title'].replace(' ', '_'))}"),
        "revid": rev.get("revid"),
        "fetchedOn": date.today().isoformat(),
        "text": text,
        "sections": sections(text),
        "facts": facts(wikitext),
    }


def link_names(cell: str) -> list[str]:
    """Every spelling a [[Target|Shown]] link offers: 'Shown', 'Target' minus disambiguation ('Sandur, India')."""
    out = []
    for target, shown in re.findall(r"\[\[([^|\]]+)(?:\|([^\]]+))?\]\]", cell):
        for n in (shown, re.sub(r",.*$|\s*\(.*\)$|\s+taluka?$", "", target, flags=re.I)):
            n = (n or "").strip()
            if n and n not in out:
                out.append(n)
    return out


def fetch_taluks(district_ids: dict[str, str]) -> dict:
    """Wikipedia's 'List of taluks of Karnataka' -> {district id: [taluk names and spellings]}. Used to mask place
    names in the persona evaluation and to check that a persona's taluk lies in its district."""
    d = get({"action": "parse", "page": "List of taluks of Karnataka", "prop": "wikitext|revid", "redirects": 1})["parse"]
    rows = d["wikitext"].split("\n|-")
    by_district: dict[str, list[str]] = {}
    unknown: set[str] = set()
    current = None
    for row in rows:
        row = " ".join(row.split("\n"))
        if "rowspan" in row:
            head, _, rest = row[row.index("rowspan"):].partition("||")
            names = link_names(head)
            current = next((district_ids[n.lower()] for n in names if n.lower() in district_ids), None)
            if current is None:
                unknown.add(names[0] if names else head.strip()[:40])
            row = rest
        if current is None:
            continue
        cell = row.split("||")[0]
        names = link_names(cell)
        if names:
            lst = by_district.setdefault(current, [])
            lst += [n for n in names if n not in lst]
    if unknown:
        print("taluk list: districts not mapped:", sorted(unknown))
    return {"source": f"https://en.wikipedia.org/wiki/{d['title'].replace(' ', '_')}", "revid": d["revid"],
            "fetchedOn": date.today().isoformat(), "districts": by_district}


def main() -> int:
    refresh = "--refresh" in sys.argv
    regions = json.load(open(os.path.join(ROOT, "backend", "app", "data", "karnataka_regions.json"), encoding="utf-8"))["regions"]
    region_name = {r["id"]: r["short_name"] for r in regions}
    sys.path.insert(0, os.path.join(ROOT, "backend"))
    from app.persona_library import districts  # noqa: E402

    district_name = {d["districtId"]: d["name"] for d in districts()}
    missing = set(district_name) - set(DISTRICTS)
    if missing:
        raise SystemExit(f"no Wikipedia title for districts {sorted(missing)}")
    jobs = [("districts", did, district_name[did], t) for did, t in DISTRICTS.items()] + \
           [("regions", rid, region_name[rid], t) for rid, t in REGIONS.items()]
    failed = []
    for kind, ident, name, titles in jobs:
        path = os.path.join(OUT, kind, f"{ident}.json")
        if os.path.isfile(path) and not refresh:
            continue
        arts = []
        for t in titles:
            a = fetch_article(t)
            if a is None or len(a["text"]) < 500:
                failed.append(f"{kind}/{ident}: {t!r}")
                continue
            arts.append(a)
            time.sleep(2)
        if not arts:
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"id": ident, "name": name, "articles": arts}, fh, ensure_ascii=False, indent=1)
        words = sum(len(a["text"].split()) for a in arts)
        print(f"{kind}/{ident} {name}: " + ", ".join(f"{a['title']} (rev {a['revid']})" for a in arts) + f" -- {words} words, facts {arts[0]['facts']}")
    taluk_path = os.path.join(OUT, "taluks.json")
    if refresh or not os.path.isfile(taluk_path):
        sys.path.insert(0, os.path.join(ROOT, "docs", "district-research"))
        from build_converted import ALIASES  # noqa: E402

        ids: dict[str, str] = {}
        for did, name in district_name.items():
            for n in (name, *ALIASES.get(name, []), *[t.split(" district")[0] for t in DISTRICTS[did]]):
                ids.setdefault(n.lower(), did)
        ids.update({"vijayanagara": "29-565", "bellary": "29-565", "chamarajanagar": "29-578", "bengaluru urban": "29-572",
                    "bengaluru rural": "29-583", "bengaluru north": "29-583", "bengaluru south": "29-584",
                    "chikkmagaluru": "29-570", "koppala": "29-560", "raichuru": "29-559"})
        tk = fetch_taluks(ids)
        with open(taluk_path, "w", encoding="utf-8") as fh:
            json.dump(tk, fh, ensure_ascii=False, indent=1)
        n = sum(len(v) for v in tk["districts"].values())
        print(f"taluks: {len(tk['districts'])} districts, {n} names; missing {sorted(set(district_name) - set(tk['districts']))}")
    if failed:
        print("\nNOT FOUND or too short:\n  " + "\n  ".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
