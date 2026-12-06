"""
Read a web page exactly as scripts/verify_income_research.py will see it (same fetcher, cache and text cleanup), so
research agents quote and cite what the verifier checks.

    backend/.venv/bin/python docs/income-research/read_page.py <url> [<word> ...]

Prints the page's title, outlet and date, whether it could be read, and its text. With words (e.g. the district name),
prints only passages around them.
"""

import asyncio
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "backend"))

import httpx  # noqa: E402

import research_stunting_districts as rs  # noqa: E402

rs.CACHE = os.path.join(ROOT, "docs", "income-research", ".page_cache")


async def main() -> None:
    url, words = sys.argv[1], [w.lower() for w in sys.argv[2:]]
    async with httpx.AsyncClient() as client:
        raw = await rs.fetch(client, url)
    text = rs.page_text(raw) if raw else ""
    if not text:
        print("UNREADABLE: not HTML, blocked, or gone. The verifier cannot check this page; do not cite it.")
        return
    title, date, outlet = rs.page_meta(raw, url)
    print(f"TITLE: {title}\nOUTLET: {outlet}\nDATE: {date or 'unknown'}\nLENGTH: {len(text)} chars\n")
    if not words:
        print(text[:15000])
        return
    low = text.lower()
    hits = sorted({m.start() for w in words for m in re.finditer(re.escape(w), low)})
    if not hits:
        print(f"NONE of {words} appear on this page.")
        return
    last = -10**9
    for h in hits:
        if h - last < 400:
            continue
        print("…", text[max(0, h - 400): h + 600], "…\n")
        last = h


asyncio.run(main())
