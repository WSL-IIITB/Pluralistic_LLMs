// Deterministic half of the analysis eval (run_analysis_eval.py calls this): the REAL router, planner context
// and executor from src/lib/worldview. Reads one JSON command on stdin, writes JSON on stdout.
//   {"cmd": "contexts", "questions": [...]}  -> [{id, plannerContext, routed, sourceIds}]
//   {"cmd": "run", "planText": "..."}         -> {plan, block, sourceIds, charts, skipped} or {plan: null}
import { readFileSync } from "node:fs";
import { routeContext } from "../../src/lib/worldview/knowledgeRouter.ts";
import { parsePlan, plannerContext, runAnalysis, wantsAnalysis } from "../../src/lib/worldview/analysis.ts";

const pack = JSON.parse(readFileSync(new URL("../../public/data/knowledge-pack.json", import.meta.url), "utf8"));
const data = { tables: pack.tables, constants: pack.constants ?? [], aliases: pack.index.districts };
const input = JSON.parse(readFileSync(0, "utf8"));

if (input.cmd === "gate") {
  // the same test chatStore.send uses to decide whether to plan
  const out = input.questions.filter((q) => {
    const lastUser = [...(q.history ?? [])].reverse().find((t) => t.role === "user")?.content ?? "";
    return wantsAnalysis(q.question, lastUser);
  }).map((q) => q.id);
  process.stdout.write(JSON.stringify(out));
} else if (input.cmd === "contexts") {
  const out = input.questions.map((q) => {
    const turns = [...(q.history ?? []), { role: "user", content: q.question }];
    const r = routeContext(pack, turns, { focus: q.focus ?? {}, topic: q.topic });
    return { id: q.id, plannerContext: plannerContext(data, q.topic, null), routed: r.context, sourceIds: r.sourceIds };
  });
  process.stdout.write(JSON.stringify(out));
} else {
  const plan = parsePlan(input.planText ?? "");
  const res = plan ? runAnalysis(plan, data) : null;
  process.stdout.write(JSON.stringify(res ? {
    plan, block: res.block, sourceIds: res.sourceIds, skipped: res.skipped,
    charts: res.steps.map((s) => s.chart?.kind ?? null),
  } : { plan: null }));
}
