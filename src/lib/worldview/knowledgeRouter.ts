/**
 * Decides which parts of the knowledge pack go into one chat request.
 *
 * Gemma's window is 32k tokens and the whole pack is ~44k, so every request carries the always-on
 * caveats + digest plus only the sections the question touches (districts / regions / UIDAI-NITI /
 * persona analysis). This is deterministic context fitting, not a search feature: it matches names
 * and a few keywords, nothing else. Kept dependency-free (type imports only) so the eval script can
 * run the exact same code under Node.
 */

import type { KnowledgePack } from "./knowledgePack.ts";

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
}

export interface RouteResult {
  /** Text to send as `context`. */
  context: string;
  /** Source ids ("S12") that appear in the context -- the only ids an answer may cite. */
  sourceIds: string[];
  /** Section names included, in order (for debugging / the eval report). */
  included: string[];
  tokenEstimate: number;
}

export interface RouteOptions {
  /** What the user is looking at on the map right now. */
  focus?: { districtId?: string | null; regionId?: string | null };
  /** Token budget for the context (default 12,000). */
  maxTokens?: number;
  /** The use case the dashboard is showing; on "income", a question that names no other study gets the income sections. */
  topic?: "dropout" | "stunting" | "income" | undefined;
}

const UIDAI =
  /\b(uidai|niti|aayog|dominant factors?|sanitation|english[- ]medium|protected well|official (data|statistics)|statistical)\b/;
// "news vs data": the question sets what the news reports against what the official data shows.
const NEWS = /\b(news|media|articles?|stories|story|headlines?|reports?|reported|reporting)\b/;
const DATA =
  /\b(data|uidai|niti|dominant|statistics?|statistical|official|english[- ]medium|medium of instruction)\b/;
const RECONCILE = /\b(reconcil\w*|differ\w*|mismatch\w*|contradict\w*|versus|vs)\b/;
// The NITI prescriptive model: its method, the 18 factors, "top changes", what could be improved.
const PRESCRIPTIVE =
  /\b(prescripti\w*|top (three|3 )?changes?|toilets?|changes? (to make|needed)|niti model|sensitivity|contribution|feasible|improv\w*|interventions?|18 factors|factors? (mean|explained)|classrooms?|librar(y|ies)|furniture|female teachers?|women teachers?|playgrounds?|computer labs?|smart class\w*|boundary walls?|sdmc|cce|continuous evaluation|teachers? per|ict)\b/;
// The second study: under-5 stunting and child nutrition.
const STUNTING =
  /\b(stunt\w*|malnutri\w*|malnourish\w*|undernutri\w*|undernourish\w*|underweight|wasting|wasted|anaemi\w*|anemi\w*|nutrition\w*|anganwadi\w*|poshan|iron[- ]folic|ifa|low bmi|hepatitis|iodi[sz]ed|institutional deliver\w*|nfhs[- ]?6)\b/;
// The third study: per capita income and poverty across districts.
const INCOME =
  /\b(income\w*|per[- ]capita|gddp|nddp|gdp|domestic product|wealth\w*|rich|richer|richest|poorer|poorest|poverty|mpi|multidimensional\w*|inequalit\w*|unequal|economic (gap|divide|disparit\w*)|regional (gap|divide|imbalance)|sdg ?10)\b/;
// Words that point a question at the dropout study, so the income use case does not swallow it.
const DROPOUT =
  /\b(drop[- ]?outs?|dropping out|school\w*|students?|sslc|class(es)? \d+|out[- ]of[- ]school|enrol\w*|attendance|teachers?|kgbv|samagra)\b/;
// A district's background (District Mocha's outside profile): economy, income, development, programmes.
const CONTEXT =
  /\b(econom\w*|gddp|gdp|per[- ]capita|hdi|human development|population|industr\w*|tourism|airport|background|profile|overview|known for|strengths?|opportunit\w*|district mocha)\b/;
const ANALYSIS =
  /\b(persona|personas|generic answer|similarity|divergen\w*|story mode|consolidated|region[- ]first|composite)\b/;
const PERSONAS = /\b(persona|personas|composite|puttaswamy|manjula|character|characters)\b/;
const REGIONAL_FOLLOWUP =
  /\b(region|regional|neighbou?rs?|neighbou?ring|nearby|other districts|compare|comparison|similar|across)\b/;
const DEICTIC = /\b(this district|this region|here|there|this one|the selected|it)\b/;
const MAX_DISTRICTS = 6;
const MAX_REGIONS = 3;

const tokens = (s: string) => Math.ceil(s.length / 4);
const norm = (s: string) =>
  ` ${s
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .trim()} `;

interface Mention {
  kind: "district" | "region";
  id: string;
  pos: number;
}

/** Longest-match-first scan so "Bengaluru Rural" is not also read as "Bengaluru". */
export function findMentions(pack: KnowledgePack, text: string): Mention[] {
  let masked = norm(text);
  const aliases: { kind: Mention["kind"]; id: string; alias: string }[] = [];
  for (const d of pack.index.districts)
    for (const a of d.aliases) aliases.push({ kind: "district", id: d.id, alias: norm(a).trim() });
  for (const r of pack.index.regions)
    for (const a of r.aliases) aliases.push({ kind: "region", id: r.id, alias: norm(a).trim() });
  aliases.sort((a, b) => b.alias.length - a.alias.length);

  const found: Mention[] = [];
  for (const { kind, id, alias } of aliases) {
    if (!alias) continue;
    const needle = ` ${alias} `;
    let from = 0;
    for (;;) {
      const at = masked.indexOf(needle, from);
      if (at < 0) break;
      found.push({ kind, id, pos: at });
      masked = masked.slice(0, at) + " ".repeat(needle.length) + masked.slice(at + needle.length);
      from = at + needle.length;
    }
  }
  return found.sort((a, b) => a.pos - b.pos);
}

export function routeContext(
  pack: KnowledgePack,
  messages: ChatTurn[],
  opts: RouteOptions = {},
): RouteResult {
  const budget = opts.maxTokens ?? 12_000;
  const userTurns = messages.filter((m) => m.role === "user");
  const text = userTurns
    .slice(-2)
    .map((m) => m.content)
    .join(" \n ");
  const lower = text.toLowerCase();

  let mentions = findMentions(pack, text);
  // A follow-up that names nothing ("why do you think so?") keeps talking about the place discussed most recently.
  if (!mentions.length) {
    for (const turn of userTurns.slice(-8, -2).reverse()) {
      mentions = findMentions(pack, turn.content);
      if (mentions.length) break;
    }
  }
  const districtIds: string[] = [];
  const regionIds: string[] = [];
  for (const m of mentions) {
    const list = m.kind === "district" ? districtIds : regionIds;
    if (!list.includes(m.id)) list.push(m.id);
  }
  // Nothing named: fall back to what the user is looking at, if the question points at it.
  const focus = opts.focus ?? {};
  if (!districtIds.length && !regionIds.length && DEICTIC.test(lower)) {
    if (focus.districtId) districtIds.push(focus.districtId);
    else if (focus.regionId) regionIds.push(focus.regionId);
  }

  // Priority order: earlier entries are kept when the budget is tight.
  const parts: { name: string; text: string }[] = [
    { name: "CAVEATS", text: pack.caveats },
    { name: "DIGEST", text: pack.digest },
  ];
  const optional: { name: string; text: string }[] = [];
  const stunting = STUNTING.test(lower) && !!pack.stunting;
  const dropout = DROPOUT.test(lower);
  const income =
    !!pack.income && !stunting && (INCOME.test(lower) || (opts.topic === "income" && !dropout));
  // An income question gets the official income figures and the income media research per district. When it is
  // also about school ("is poverty why students leave?"), the dropout casefiles come first and these after.
  const incomeParts: { name: string; text: string }[] = [];
  if (income) {
    for (const id of districtIds.slice(0, MAX_DISTRICTS)) {
      const t = pack.incomeDistricts?.[id];
      if (t) incomeParts.push({ name: `INCOME DISTRICT ${id}`, text: t });
    }
    incomeParts.push({ name: "INCOME", text: pack.income! });
  }
  if (!dropout) optional.push(...incomeParts);
  if (stunting) {
    // A stunting question gets the stunting sections, not the dropout district casefiles.
    for (const id of districtIds.slice(0, MAX_DISTRICTS)) {
      const t = pack.stuntingDistricts?.[id];
      if (t) optional.push({ name: `STUNTING DISTRICT ${id}`, text: t });
    }
    optional.push({ name: "STUNTING", text: pack.stunting! });
  }
  // The dropout casefiles: not for a stunting question, nor for an income question that does not mention school.
  for (const id of stunting || (income && !dropout) ? [] : districtIds.slice(0, MAX_DISTRICTS)) {
    const t = pack.districts[id];
    if (t) optional.push({ name: `DISTRICT ${id}`, text: t });
  }
  if (dropout) optional.push(...incomeParts);
  if (pack.newsVsData && DATA.test(lower) && (NEWS.test(lower) || RECONCILE.test(lower)))
    optional.push({ name: "NEWS VS DATA", text: pack.newsVsData });
  // "…the other districts in its region" after a district question: bring in that district's region section.
  if (REGIONAL_FOLLOWUP.test(lower)) {
    for (const id of districtIds.slice(0, 2)) {
      const rid = pack.index.districts.find((d) => d.id === id)?.regionId;
      if (rid && !regionIds.includes(rid)) regionIds.push(rid);
    }
  }
  for (const id of regionIds.slice(0, MAX_REGIONS)) {
    const t = pack.regions[id];
    if (t) optional.push({ name: `REGION ${id}`, text: t });
  }
  if (UIDAI.test(lower)) optional.push({ name: "UIDAI", text: pack.uidai });
  if (pack.prescriptive && PRESCRIPTIVE.test(lower))
    optional.push({ name: "NITI PRESCRIPTIVE", text: pack.prescriptive });
  if (ANALYSIS.test(lower)) optional.push({ name: "ANALYSIS", text: pack.analysis });
  if (PERSONAS.test(lower)) optional.push({ name: "PERSONAS", text: pack.personas });
  // Outside background (CAVEATS rule 11), last so it is the first thing dropped when the budget is tight; only when
  // the question asks about a named district's background (economy, HDI, industries, profile...).
  // On an income question the INCOME sections carry the official figures; District Mocha's income figures would
  // conflict, so its profile comes in only when asked for by name.
  if (pack.districtContext && CONTEXT.test(lower) && (!income || /district mocha/.test(lower))) {
    for (const id of districtIds.slice(0, 3)) {
      const t = pack.districtContext[id];
      if (t) optional.push({ name: `DISTRICT CONTEXT ${id}`, text: t });
    }
  }

  let used = parts.reduce((s, p) => s + tokens(p.text), 0);
  const kept: typeof optional = [];
  for (const p of optional) {
    const t = tokens(p.text);
    if (used + t > budget && kept.length) continue; // always keep the first requested section
    kept.push(p);
    used += t;
  }
  parts.push(...kept);

  const body = parts.map((p) => `=== ${p.name} ===\n${p.text}`).join("\n\n");
  const ids = [...new Set([...body.matchAll(/\[(S\d+)\]/g)].map((m) => m[1]!))].sort(
    (a, b) => Number(a.slice(1)) - Number(b.slice(1)),
  );
  const byId = new Map(pack.sources.map((s) => [s.id, s]));
  const sourceLines = ids.map((id) => {
    const s = byId.get(id);
    return s ? `${id}: ${s.title} — ${s.outlet}${s.date ? `, ${s.date}` : ""}` : id;
  });
  const context = `${body}\n\n=== SOURCES (cite only these ids) ===\n${sourceLines.join("\n")}`;
  return {
    context,
    sourceIds: ids,
    included: parts.map((p) => p.name),
    tokenEstimate: tokens(context),
  };
}
