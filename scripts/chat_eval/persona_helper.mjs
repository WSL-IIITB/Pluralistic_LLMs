// Deterministic half of the persona pilot (persona_pilot.py calls this): the REAL browser code in
// src/lib/worldview/personaGen.ts builds each Worker context and checks each reply. JSON in on stdin, JSON out.
//   {"cmd": "profile", "districtId", "gender", "traits"}           -> {context}
//   {"cmd": "record", "districtId", "gender", "traits", "text"}    -> {record, cardContext} or {error}
//   {"cmd": "card", "districtId", "record", "text"}                -> {record (with card), version} or {error}
//   {"cmd": "ask", "districtId", "record", "topic"}                -> {persona, generic} Worker contexts
import { readFileSync } from "node:fs";
import {
  answerContext, askEvidence, buildPrompt, cardInput, cleanCard, misplaced, parseModelJson,
  personaVersion, profileInput, recordFromProfile,
} from "../../src/lib/worldview/personaGen.ts";

const DATA = new URL("../../public/data/", import.meta.url);
const ctxOf = (id) => JSON.parse(readFileSync(new URL(`persona-gen/${id}.json`, DATA), "utf8"));
const lib = JSON.parse(readFileSync(new URL("persona-library.json", DATA), "utf8")).personas;
const input = JSON.parse(readFileSync(0, "utf8"));
const ctx = ctxOf(input.districtId);
const out = (v) => process.stdout.write(JSON.stringify(v));
try {
  if (input.cmd === "profile") {
    out({ context: JSON.stringify(profileInput(ctx, input.gender, input.traits ?? {}, lib)) });
  } else if (input.cmd === "record") {
    const record = recordFromProfile(parseModelJson(input.text), ctx, input.gender, input.traits ?? {}, "gemma (chat Worker)");
    out({ record, cardContext: JSON.stringify(cardInput(record)) });
  } else if (input.cmd === "card") {
    const record = { ...input.record, card: cleanCard(parseModelJson(input.text)) };
    const wrong = misplaced(record, ctx);
    if (wrong) throw new Error(`card places them in ${wrong}`);
    out({ record, version: await personaVersion(record, ctx.regionName) });
  } else if (input.cmd === "ask") {
    const ev = askEvidence(ctx, input.topic, input.record);
    out({ persona: answerContext(buildPrompt(input.record, ctx.regionName), ev), generic: answerContext(null, ev) });
  }
} catch (e) {
  out({ error: e instanceof Error ? e.message : String(e) });
}
