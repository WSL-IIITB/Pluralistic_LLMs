"""
Eval for the chat's computed analysis: Gemma plans under the Worker's PLANNER rules, the REAL executor
(src/lib/worldview/analysis.ts, via analysis_helper.mjs) computes, Gemma answers under the normal rules with the
COMPUTED ANALYSIS block appended. Checks per question:
  * a plan is made when expected (and none for a non-numeric question)                    (hard)
  * the expected figures appear in the answer, written as the block gives them           (hard)
  * every cited [S#] was in the context sent                                             (hard)
  * at least the expected number of charts                                               (hard)
  * 3+-digit numbers in the answer that are in neither the context nor the block         (soft warning)

    cd backend && .venv/bin/python ../scripts/chat_eval/run_analysis_eval.py [--only id,id] [--show]
    ... run_analysis_eval.py --main     # every questions.json question the planner gate fires on, with its own
                                        # include / exclude / refuse checks (the planner must not break them)
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "backend"))

from app.config import get_settings  # noqa: E402
from app.connectors.llm import RemoteGemmaLLMClient  # noqa: E402

RULES = json.load(open(os.path.join(ROOT, "proxy", "src", "chatRules.json"), encoding="utf-8"))
REFUSAL = RULES["refusal"]
SYSTEM = RULES["system"].replace("{{REFUSAL}}", f'"{REFUSAL}"')
PLANNER = RULES["planner"]
HELPER = os.path.join(HERE, "analysis_helper.mjs")


def helper(cmd: dict) -> dict | list:
    out = subprocess.run(["node", HELPER], input=json.dumps(cmd), capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


async def main() -> int:
    main_mode = "--main" in sys.argv
    if main_mode:
        allq = json.load(open(os.path.join(HERE, "questions.json"), encoding="utf-8"))
        gated = set(helper({"cmd": "gate", "questions": allq}))
        qs = [q for q in allq if q["id"] in gated]
        print(f"{len(qs)} of {len(allq)} questions.json questions go through the planner")
    else:
        qs = json.load(open(os.path.join(HERE, "analysis_questions.json"), encoding="utf-8"))
    if "--only" in sys.argv:
        only = set(sys.argv[sys.argv.index("--only") + 1].split(","))
        qs = [q for q in qs if q["id"] in only]
    ctxs = {c["id"]: c for c in helper({"cmd": "contexts", "questions": qs})}
    llm = RemoteGemmaLLMClient(get_settings())
    sem = asyncio.Semaphore(3)

    async def chat(system: str, context: str, messages: list[dict], max_tokens: int) -> str:
        resp = await llm.client.chat.completions.create(
            model=llm._model, temperature=0.0, max_tokens=max_tokens, timeout=120,
            messages=[{"role": "system", "content": f"{system}\n\n<CONTEXT>\n{context}\n</CONTEXT>"}, *messages])
        return (resp.choices[0].message.content or "").strip()

    async def one(q: dict) -> dict:
        c = ctxs[q["id"]]
        turns = [*q.get("history", []), {"role": "user", "content": q["question"]}]
        fails, warns = [], []
        async with sem:
            plan_text = await chat(PLANNER, c["plannerContext"], [t for t in turns if t["role"] == "user"][-2:], 600)
            res = helper({"cmd": "run", "planText": plan_text})
            block = res.get("block") or ""
            context = c["routed"] + ("\n\n" + block if block else "")
            answer = await chat(SYSTEM, context, turns, 700)
        planned = res.get("plan") is not None and bool(block)
        refused = answer.strip().strip('"') == REFUSAL
        if refused:
            res["charts"] = []  # the chat drops figures and charts under a refusal
        if q.get("expectRefusal") and not refused:
            fails.append("should have refused")
        if main_mode:  # the original question's own checks
            if q.get("refuse") and not refused:
                fails.append("should have refused (out of scope) but answered")
            if not q.get("refuse") and refused and not q.get("allowRefusal"):
                fails.append("refused an answerable question")
            if not refused:
                for pat in q.get("include", []):
                    if not re.search(pat, answer, re.I):
                        fails.append(f"missing /{pat}/")
            for pat in q.get("exclude", []):
                if re.search(pat, answer, re.I):
                    fails.append(f"contains forbidden /{pat}/")
        if q.get("expectPlan") and not planned:
            fails.append("no analysis was computed")
        if q.get("expectPlan") is False and planned:
            fails.append("computed an analysis for a non-numeric question")
        for alt in q.get("expectNumbers", []):
            if not any(a in answer for a in alt.split("|")):
                fails.append(f"answer lacks {alt}")
        if len([k for k in res.get("charts", []) if k]) < q.get("expectCharts", 0):
            fails.append("no chart")
        ids = set(c["sourceIds"]) | set(res.get("sourceIds", []))
        bad = sorted(set(re.findall(r"\[(S\d+)\]", answer)) - ids)
        if bad:
            fails.append(f"cites ids not in context: {bad}")
        seen = set(re.findall(r"\d[\d.]*\d|\d", context.replace(",", "")))
        for n in re.findall(r"\d[\d,]*\.?\d*", re.sub(r"\[S\d+\]", " ", answer)):
            p = n.replace(",", "").rstrip(".")
            if (len(p.replace(".", "")) >= 3 or "." in p) and p not in seen:
                warns.append(f"number {n} not in context or block")
        if res.get("skipped"):
            warns.append(f"skipped steps: {res['skipped']}")
        return {"id": q["id"], "question": q["question"], "plan": plan_text, "block": block, "answer": answer,
                "charts": res.get("charts", []), "fails": fails, "warns": warns}

    results = await asyncio.gather(*[one(q) for q in qs])
    show = "--show" in sys.argv
    for r in results:
        print(f"{'PASS' if not r['fails'] else 'FAIL'}  {r['id']:<28} charts={r['charts']}")
        for f in r["fails"]:
            print(f"        x {f}")
        for w in r["warns"]:
            print(f"        ! {w}")
        if show or r["fails"]:
            print("        plan> " + r["plan"].replace("\n", " ")[:500])
            print("        > " + r["answer"].replace("\n", "\n          ")[:900])
    passed = sum(1 for r in results if not r["fails"])
    print(f"\n{passed}/{len(results)} passed")
    out = "analysis_results_main.json" if main_mode else "analysis_results.json"
    json.dump(results, open(os.path.join(HERE, out), "w"), indent=1, ensure_ascii=False)
    if main_mode:  # same bar as run_eval.py
        ok = passed >= len(results) - 2 and not any("cites ids" in f or "refus" in f for r in results for f in r["fails"])
        print("EVAL " + ("PASSED" if ok else "NOT PASSED") + " (bar: all but 2 pass, valid citations, correct refusals)")
        return 0 if ok else 1
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
