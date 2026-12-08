"""
The encyclopedia corpus (English Wikipedia, fetched and pinned to a revision by scripts/fetch_encyclopedia.py):
one article per district (two for Ballari's map area, which holds Vijayanagara), a few region articles, and
Wikipedia's list of Karnataka's taluks.

Used to ground the district personas (persona_library.generate), to check that a persona's taluk or town lies in
its district, and to describe places to the judge in the persona evaluation.
"""

from __future__ import annotations

import json
import os
import re
from functools import lru_cache

from .config import DATA_DIR

ENC_DIR = os.path.join(DATA_DIR, "encyclopedia")

# Section headings worth reading about a place's people and livelihoods (not history of dynasties, politics lists).
KEEP_SECTION = re.compile(
    r"geograph|climate|rainfall|river|forest|econom|agricultur|crop|industr|irrigat|demograph|population|language|"
    r"religion|people|communit|culture|cuisine|festival|tourism|occupation|livelihood|mining|plantation|coffee",
    re.I,
)
_GENERIC = {"taluk", "taluka", "town", "village", "near", "outskirts", "rural", "urban", "city", "district", "hobli", "the", "of", "and", "in",
            "kannada", "karnataka", "region", "north", "south", "east", "west", "uttara", "dakshina"}


@lru_cache(maxsize=64)
def district(district_id: str) -> dict | None:
    path = os.path.join(ENC_DIR, "districts", f"{district_id}.json")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


@lru_cache(maxsize=1)
def _taluks() -> dict[str, list[str]]:
    path = os.path.join(ENC_DIR, "taluks.json")
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)["districts"]


def taluks(district_id: str) -> list[str]:
    return list(_taluks().get(district_id, []))


def excerpt(article: dict, words: int) -> str:
    """The lead plus the livelihood/people sections, cut to `words` words."""
    secs = article.get("sections") or {}
    parts = [secs.get("Lead", "")] + [t for h, t in secs.items() if h != "Lead" and KEEP_SECTION.search(h)]
    text = re.sub(r"\s+", " ", " ".join(p for p in parts if p)).strip()
    w = text.split()
    return " ".join(w[:words]) + (" ..." if len(w) > words else "")


def district_text(district_id: str, words: int = 1800) -> str:
    """The district's article(s) as one excerpt; '' if the corpus has none."""
    d = district(district_id)
    if not d:
        return ""
    per = words // len(d["articles"])
    return "\n\n".join(f"{a['title']}: {excerpt(a, per)}" for a in d["articles"])


def sources(district_id: str) -> list[dict]:
    d = district(district_id) or {"articles": []}
    return [{"title": a["title"], "url": a["url"], "revid": a["revid"]} for a in d["articles"]]


def place_in_district(place: str, district_id: str, aliases: list[str] | None = None) -> bool | None:
    """Is the persona's taluk/town in this district? True if the place names one of the district's taluks, or a
    place its article names; False if it names none; None if the corpus has nothing for the district."""
    d = district(district_id)
    if not d:
        return None
    place = re.sub(r"\([^)]*\)", " ", place)  # "(Old Mysuru region)" names a region, not the place
    low = place.lower()
    has = lambda names: any(re.search(rf"\b{re.escape(n.lower())}\b", low) for n in names)  # noqa: E731
    title = lambda a: re.sub(r"\s+district.*$|,.*$", "", a["title"], flags=re.I)  # noqa: E731
    own_names = set(taluks(district_id)) | {title(a) for a in d["articles"]} | set(aliases or [])
    if has(own_names):  # names its own district or taluk: in, even if a locality shares another district's name
        return True
    for other, names in _taluks().items():
        if other != district_id and has(set(names) | {title(a) for a in (district(other) or {"articles": []})["articles"]}):
            return False
    text = " ".join(a["text"] for a in d["articles"]).lower()
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z'-]{2,}", place) if w.lower() not in _GENERIC]
    own = {w.lower() for a in d["articles"] for w in re.findall(r"[A-Za-z]+", a["title"])}
    specific = [w for w in words if w.lower() not in own]
    if not specific:  # only the district's own name ("Mysuru"): fine
        return True
    return any(re.search(rf"\b{re.escape(w.lower())}\b", text) for w in specific)
