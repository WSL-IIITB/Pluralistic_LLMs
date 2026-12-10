"""
Pilot for the static site's persona tools: sends the EXACT request the chat Worker makes for each persona mode
(server-held prompt from proxy/src/chatRules.json, the mode's temperature / max_tokens / JSON mode, streamed) to
Gemma, and runs the browser's own checks (persona_helper.mjs -> src/lib/worldview/personaGen.ts) on the replies.

    cd backend && .venv/bin/python ../scripts/chat_eval/persona_pilot.py [--n 6]
Writes scripts/chat_eval/persona_pilot.json.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "backend"))

from app.config import get_settings  # noqa: E402
from app.connectors.llm import RemoteGemmaLLMClient  # noqa: E402

RULES = json.load(open(os.path.join(ROOT, "proxy", "src", "chatRules.json"), encoding="utf-8"))
# must match MODES in proxy/src/chat.ts
MODES = {
    "persona_profile": (RULES["persona_profile"], 3600, 0.7),
    "persona_card": (RULES["persona_card"], 2000, 0.0),
    "persona_answer": (RULES["persona_answer"], 900, 0.0),
}
HELPER = os.path.join(HERE, "persona_helper.mjs")
PILOT = [("29-565", "female"), ("29-569", "male"), ("29-570", "female"), ("29-556", "male"), ("29-582", "male"), ("29-575", "female"),
         ("29-579", "female"), ("29-563", "female")]
QUESTION = "What makes it hard for families here to keep their children in school, and what should the government do?"


def helper(cmd: dict) -> dict:
    return json.loads(subprocess.run(["node", HELPER], input=json.dumps(cmd), capture_output=True, text=True, check=True).stdout)


async def worker_call(llm, mode: str, context: str, user: str) -> tuple[str, float, str | None]:
    system, max_tokens, temperature = MODES[mode]
    t = time.time()
    stream = await llm.client.chat.completions.create(
        model=llm._model, temperature=temperature, max_tokens=max_tokens, stream=True,
        response_format={"type": "json_object"},
        messages=[{"role": "system", "content": f"{system}\n\n<CONTEXT>\n{context}\n</CONTEXT>"}, {"role": "user", "content": user}],
        timeout=300,
    )
    parts, finish = [], None
    async for chunk in stream:
        if chunk.choices:
            parts.append(chunk.choices[0].delta.content or "")
            finish = chunk.choices[0].finish_reason or finish
    return "".join(parts), time.time() - t, finish


async def main() -> int:
    n = int(sys.argv[sys.argv.index("--n") + 1]) if "--n" in sys.argv else 6
    llm = RemoteGemmaLLMClient(get_settings())
    sem = asyncio.Semaphore(3)
    results = []

    async def one(did: str, gender: str) -> None:
        r = {"districtId": did, "gender": gender}
        async with sem:
            try:
                ctx = helper({"cmd": "profile", "districtId": did, "gender": gender, "traits": {}})["context"]
                r["contextChars"] = len(ctx)
                text, secs, fin = await worker_call(llm, "persona_profile", ctx, "Write the persona described in the context.")
                r["profile"] = {"secs": round(secs, 1), "finish": fin, "chars": len(text)}
                rec = helper({"cmd": "record", "districtId": did, "gender": gender, "traits": {}, "text": text})
                if "error" in rec:
                    r["error"] = f"profile: {rec['error']}"
                    return
                text, secs, fin = await worker_call(llm, "persona_card", rec["cardContext"], "Distil the display card for this profile.")
                r["card"] = {"secs": round(secs, 1), "finish": fin}
                done = helper({"cmd": "card", "districtId": did, "record": rec["record"], "text": text})
                if "error" in done:
                    r["error"] = f"card: {done['error']}"
                    return
                record = done["record"]
                r["persona"] = {"name": record["name"], "place": record["place"], "role": record["card"]["role"],
                                "words": sum(len(t["profile"].split()) for t in record["topics"]), "version": done["version"]}
                asks = helper({"cmd": "ask", "districtId": did, "record": record, "topic": "dropout"})
                (pa, ps, _), (ga, gs, _) = await asyncio.gather(
                    worker_call(llm, "persona_answer", asks["persona"], QUESTION),
                    worker_call(llm, "persona_answer", asks["generic"], QUESTION),
                )
                r["ask"] = {"secs": round(max(ps, gs), 1), "persona": json.loads(pa).get("answer", "")[:400], "generic": json.loads(ga).get("answer", "")[:300]}
            except Exception as exc:  # noqa: BLE001
                r["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
            finally:
                results.append(r)

    await asyncio.gather(*(one(d, g) for d, g in PILOT[:n]))
    ok = [r for r in results if "error" not in r]
    for r in results:
        print(f"{'OK  ' if 'error' not in r else 'FAIL'} {r['districtId']} {r['gender']:6} ctx {r.get('contextChars', 0):6} chars | "
              + (f"{r['persona']['name']} -- {r['persona']['role']} -- {r['persona']['place']} ({r['persona']['words']} words); "
                 f"profile {r['profile']['secs']}s {r['profile']['finish']}, card {r['card']['secs']}s, ask {r['ask']['secs']}s"
                 if 'error' not in r else r['error']))
    print(f"\n{len(ok)}/{len(results)} personas written and passed the browser's checks")
    json.dump(results, open(os.path.join(HERE, "persona_pilot.json"), "w"), indent=1, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
