/**
 * Writing, checking and asking personas without the Python backend -- the static site's version of
 * backend/app/persona_library.py (generate, _clean_record, _clean_card, _misplaced, build_prompt, ask) and
 * backend/app/encyclopedia.py (place_in_district). The model calls go through the chat Worker's persona modes
 * (proxy/src/chat.ts), whose prompts are copied from the backend; this module builds their inputs and checks
 * their outputs. Pure TypeScript with no React or store imports, so scripts can run it under Node and compare it
 * with the Python it mirrors.
 */

import type { PersonaCard } from "./personaCards";

// ── Inputs published per district (GET /api/persona-library/gen-context/<id>) ──

export interface GenContext {
  districtId: string;
  districtName: string;
  regionId: string;
  regionName: string;
  regionDefinition: string;
  regionBrief: string;
  encyclopedia: string;
  taluks: string[];
  sources: { title: string; url: string; revid: number }[];
  placeCheck: {
    hasCorpus: boolean;
    ownNames: string[];
    otherNames: Record<string, string[]>;
    articleWords: string[];
    titleWords: string[];
    generic: string[];
  };
  districtNames: { id: string; name: string }[];
  evidence: Record<"dropout" | "stunting" | "income", Record<string, unknown> | null>;
}

/** The seven parts of a person (persona_library.TOPICS), in order. */
export const PERSONA_TOPICS: { key: string; label: string }[] = [
  { key: "daily_life_and_work", label: "Daily Life and Work" },
  { key: "family_and_household", label: "Family and Household" },
  { key: "education_and_schooling", label: "Education and Schooling" },
  { key: "health_and_wellbeing", label: "Health and Wellbeing" },
  { key: "community_and_belief", label: "Community and Belief" },
  { key: "civic_life_and_government", label: "Civic Life and Government" },
  { key: "worldview_and_concerns", label: "Worldview and Concerns" },
];
const TOPIC_LABEL = Object.fromEntries(PERSONA_TOPICS.map((t) => [t.key, t.label]));

/** The fields of a persona record these functions read and write (a subset of LibraryPersona). */
export interface GenRecord {
  id?: string;
  source?: string;
  districtId: string;
  districtName: string;
  regionId: string;
  gender: "male" | "female";
  name: string;
  place?: string;
  definition: string;
  topics: { key: string; label: string; profile: string }[];
  card: PersonaCard | null;
  curatedRef?: { regionId: string; personaId: string } | null;
  traits?: Record<string, string>;
  basedOn?: string | null;
  provider?: string | null;
  groundedIn?: {
    encyclopedia: { title: string; url: string; revid: number }[];
    regionBrief?: boolean;
  };
  version?: string;
}

export interface PersonaLike {
  id: string;
  name: string;
  place?: string | null;
  districtName: string;
  regionId: string;
  card?: { name?: string; role?: string } | null;
  role?: string | null;
}

/** The user turn the profile input goes with (the input itself is the Worker `context`). */
export const PROFILE_REQUEST = "Write the persona described in the context.";
export const CARD_REQUEST = "Distil the display card for this profile.";

/** persona_library.generate's model input, built from the published context and the library in the browser. */
export function profileInput(
  ctx: GenContext,
  gender: "male" | "female",
  traits: Record<string, string>,
  library: PersonaLike[],
  replacingId?: string,
): Record<string, unknown> {
  const fixed = Object.fromEntries(
    Object.entries(traits)
      .map(([k, v]) => [k, String(v ?? "").trim()])
      .filter(([, v]) => v),
  );
  const names = new Set<string>();
  const jobs = new Set<string>();
  for (const p of library) {
    if (p.id === replacingId) continue;
    const n = p.card?.name ?? null;
    const r = p.card?.role ?? p.role ?? null;
    if (n) names.add(n);
    if (r) jobs.add(r);
  }
  return {
    district: ctx.districtName,
    region: ctx.regionName,
    region_definition: ctx.regionDefinition,
    gender,
    fixed_traits: fixed,
    avoid_duplicating: library
      .filter((p) => p.regionId === ctx.regionId && p.name)
      .map((p) => `${p.name} (${p.place || p.districtName})`),
    names_in_use: [...names].sort(),
    occupations_in_use: [...jobs].sort(),
    occupations_not_allowed: [],
    region_brief: ctx.regionBrief,
    district_encyclopedia: ctx.encyclopedia,
    taluks_in_district: ctx.taluks,
  };
}

// ── Model replies ───────────────────────────────────────────────────────────

/** The JSON object in a model reply; throws (never returns a partial object) if it is cut off or invalid. */
export function parseModelJson(text: string): Record<string, unknown> {
  const start = text.indexOf("{");
  const end = text.lastIndexOf("}");
  if (start < 0 || end <= start)
    throw new Error("the model's reply had no JSON (it may have been cut off)");
  try {
    const v = JSON.parse(text.slice(start, end + 1)) as unknown;
    if (!v || typeof v !== "object" || Array.isArray(v)) throw new Error("not an object");
    return v as Record<string, unknown>;
  } catch {
    throw new Error("the model's reply was not valid JSON (it may have been cut off)");
  }
}

const s = (v: unknown): string => (v === null || v === undefined ? "" : String(v).trim());
const objs = (v: unknown): Record<string, unknown>[] =>
  Array.isArray(v)
    ? v.filter((x): x is Record<string, unknown> => !!x && typeof x === "object")
    : [];

/** persona_library._clean_card. */
export function cleanCard(card: Record<string, unknown>): PersonaCard {
  const out = {
    name: s(card["name"]),
    ageLabel: s(card["ageLabel"]),
    emoji: s(card["emoji"]),
    role: s(card["role"]),
    place: s(card["place"]),
    community: s(card["community"]),
    tagline: s(card["tagline"]),
  } as PersonaCard;
  out.household = objs(card["household"])
    .filter((m) => s(m["who"]))
    .map((m) => ({ who: s(m["who"]), emoji: s(m["emoji"]) || "👤" }));
  out.vitals = objs(card["vitals"])
    .filter((v) => s(v["value"]))
    .map((v) => ({ label: s(v["label"]), value: s(v["value"]) }));
  out.dayInLife = objs(card["dayInLife"])
    .filter((b) => s(b["text"]))
    .map((b) => ({ when: s(b["when"]), emoji: s(b["emoji"]) || "•", text: s(b["text"]) }));
  out.topics = objs(card["topics"])
    .filter((t) => s(t["key"]))
    .map((t) => {
      const key = s(t["key"]);
      const entry: PersonaCard["topics"][number] = {
        key,
        label: s(t["label"]) || TOPIC_LABEL[key] || key,
        emoji: s(t["emoji"]) || "•",
        headline: s(t["headline"]),
        points: (Array.isArray(t["points"]) ? t["points"] : []).map(s).filter(Boolean).slice(0, 5),
      } as PersonaCard["topics"][number];
      const stat = t["stat"] as Record<string, unknown> | undefined;
      if (stat && typeof stat === "object" && s(stat["value"]))
        (entry as { stat?: { value: string; label: string } }).stat = {
          value: s(stat["value"]),
          label: s(stat["label"]),
        };
      return entry;
    });
  out.worries = (Array.isArray(card["worries"]) ? card["worries"] : []).map(s).filter(Boolean);
  // the UI draws the persona first in their household; drop them if the model listed them too
  const me = out.name.toLowerCase();
  out.household = out.household.filter((m) => {
    const who = m.who.toLowerCase().split(" (")[0]!;
    return who !== me && who !== "";
  });
  return out;
}

/** persona_library._clean_record: validate and normalise (throws with a reason). */
export function cleanRecord(
  raw: Partial<GenRecord> & Record<string, unknown>,
  ctx: GenContext,
): GenRecord {
  if (raw.districtId !== ctx.districtId)
    throw new Error(`unknown district ${String(raw.districtId)}`);
  if (raw.gender !== "male" && raw.gender !== "female")
    throw new Error("gender must be 'male' or 'female'");
  const name = s(raw.name);
  const definition = s(raw.definition);
  if (!name || !definition) throw new Error("a persona needs a name and a definition");
  const byKey = new Map(objs(raw.topics).map((t) => [s(t["key"]), t]));
  const topics = PERSONA_TOPICS.map(({ key, label }) => ({
    key,
    label,
    profile: s(byKey.get(key)?.["profile"]),
  }));
  if (topics.filter((t) => t.profile).length < 3)
    throw new Error("a persona needs at least three topics written");
  const out: GenRecord = {
    districtId: ctx.districtId,
    districtName: ctx.districtName,
    regionId: ctx.regionId,
    gender: raw.gender,
    name,
    place: s(raw.place),
    definition,
    topics,
    card:
      raw.card && typeof raw.card === "object"
        ? cleanCard(raw.card as unknown as Record<string, unknown>)
        : null,
    traits:
      raw.traits && typeof raw.traits === "object" ? (raw.traits as Record<string, string>) : {},
    basedOn: (raw.basedOn as string | null | undefined) ?? null,
    provider: (raw.provider as string | null | undefined) ?? null,
  };
  if (raw.groundedIn && typeof raw.groundedIn === "object")
    out.groundedIn = raw.groundedIn as NonNullable<GenRecord["groundedIn"]>;
  return out;
}

// ── Place checks ────────────────────────────────────────────────────────────

const escapeRe = (x: string) => x.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const hasWord = (hay: string, name: string) =>
  new RegExp(`\\b${escapeRe(name.toLowerCase())}\\b`).test(hay);

/** persona_library._misplaced: another district named in the persona's place. */
export function misplaced(record: GenRecord, ctx: GenContext): string | null {
  const text = `${record.place ?? ""} ${record.card?.place ?? ""}`.toLowerCase();
  const own = record.districtName.split(" (")[0]!.toLowerCase();
  for (const d of ctx.districtNames) {
    const name = d.name.split(" (")[0]!.toLowerCase();
    if (d.id !== record.districtId && !own.includes(name) && hasWord(text, name)) return d.name;
  }
  if (record.districtId === "29-572" && text.includes("devanahalli")) return "Bengaluru Rural"; // Bengaluru Rural, not Urban
  return null;
}

/** encyclopedia.place_in_district: true / false, or null when there is no article to check against. */
export function placeInDistrict(placeRaw: string, ctx: GenContext): boolean | null {
  const pc = ctx.placeCheck;
  if (!pc.hasCorpus) return null;
  const place = placeRaw.replace(/\([^)]*\)/g, " "); // "(Old Mysuru region)" names a region, not the place
  const low = place.toLowerCase();
  const has = (names: string[]) => names.some((n) => hasWord(low, n));
  if (has(pc.ownNames)) return true; // its own district or taluk, even if a locality shares another's name
  for (const names of Object.values(pc.otherNames)) if (has(names)) return false;
  const generic = new Set(pc.generic);
  const titleWords = new Set(pc.titleWords);
  const words = (place.match(/[A-Za-z][A-Za-z'-]{2,}/g) ?? []).filter(
    (w) => !generic.has(w.toLowerCase()),
  );
  const specific = words.filter((w) => !titleWords.has(w.toLowerCase()));
  if (!specific.length) return true; // only the district's own name: fine
  const articleWords = new Set(pc.articleWords);
  return specific.some((w) => articleWords.has(w.toLowerCase()));
}

/** persona_library.generate's record from the profile reply, checked; the card is added by the caller. */
export function recordFromProfile(
  raw: Record<string, unknown>,
  ctx: GenContext,
  gender: "male" | "female",
  traits: Record<string, string>,
  provider: string,
): GenRecord {
  const topicsRaw =
    raw["topics"] && typeof raw["topics"] === "object" && !Array.isArray(raw["topics"])
      ? (raw["topics"] as Record<string, unknown>)
      : {};
  const record = cleanRecord(
    {
      districtId: ctx.districtId,
      gender,
      name: s(raw["name"]) || s(traits["name"]),
      place: s(raw["place"]),
      definition: s(raw["definition"]),
      topics: PERSONA_TOPICS.map(({ key, label }) => ({ key, label, profile: s(topicsRaw[key]) })),
      traits: {
        ...traits,
        age: s(raw["age"]) || s(traits["age"]),
        occupation: s(raw["occupation"]) || s(traits["occupation"]),
        community: s(raw["community"]) || s(traits["community"]),
      },
      provider,
      groundedIn: { encyclopedia: ctx.sources, regionBrief: true },
    } as Partial<GenRecord> & Record<string, unknown>,
    ctx,
  );
  const wrong = misplaced(record, ctx);
  if (wrong)
    throw new Error(`the model placed them in ${wrong}, not ${ctx.districtName} (${record.place})`);
  if (placeInDistrict(record.place ?? "", ctx) === false)
    throw new Error(
      `"${record.place}" is not a taluk or a place named in ${ctx.districtName}'s encyclopedia article`,
    );
  return record;
}

/** persona_library.build_card's input. */
export function cardInput(record: GenRecord): Record<string, unknown> {
  return {
    name: record.name,
    place: record.place ?? null,
    definition: record.definition,
    topics: record.topics.map((t) => ({ key: t.key, label: t.label, profile: t.profile })),
  };
}

// ── The persona's text and version ──────────────────────────────────────────

const PROMPT_TAIL =
  "Answer as this person would: from their own priorities, constraints, lived experience and " +
  "community, naming the local places, institutions, work and concerns that matter to them. Use " +
  "the profile below only where it genuinely bears on the question -- never recite it -- and " +
  "never invent statistics beyond it and the supplied evidence.\n\n";

/**
 * persona_library.build_prompt (and karnataka.build_persona_prompt for a researched persona). Deterministic:
 * the same record gives the same text, so its hash is the persona's version.
 */
export function buildPrompt(record: GenRecord, regionName: string): string {
  const sections = record.topics
    .filter((t) => t.profile.trim())
    .map((t) => `## ${t.label || TOPIC_LABEL[t.key] || t.key}\n${t.profile.trim()}`);
  const where =
    record.source === "curated" && record.curatedRef
      ? `a resident of Karnataka's ${regionName}`
      : `a resident of ${record.districtName || record.districtId} district in Karnataka's ${regionName}`;
  return (
    `PERSONA -- you are ${record.name}, ${where}.\n` +
    `Who you are: ${record.definition}\n\n` +
    PROMPT_TAIL +
    "PERSONA PROFILE\n\n" +
    sections.join("\n\n")
  );
}

/** sha256(prompt)[:10], as persona_library.persona_version. */
export async function personaVersion(record: GenRecord, regionName: string): Promise<string> {
  const bytes = new TextEncoder().encode(buildPrompt(record, regionName));
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return [...new Uint8Array(digest)]
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("")
    .slice(0, 10);
}

// ── Asking ──────────────────────────────────────────────────────────────────

/** persona_library.topic_evidence for a record, from the published context. */
export function askEvidence(
  ctx: GenContext,
  topic: "dropout" | "stunting" | "income",
  record: GenRecord,
): Record<string, unknown> | null {
  const ev = ctx.evidence[topic] ?? null;
  if (!ev) return null;
  // the income file keys districts by an internal spelling
  return topic === "income" ? { ...ev, district: record.districtName } : { ...ev };
}

/** The Worker `context` for one answer: identical evidence, with or without the persona. */
export function answerContext(
  personaPrompt: string | null,
  evidence: Record<string, unknown> | null,
): string {
  return JSON.stringify({ persona: personaPrompt, evidence });
}

/** An answer reply -> {answer, points} (persona_library._answer); throws on an empty answer. */
export function parseAnswer(text: string): { answer: string; points: string[] } {
  const data = parseModelJson(text);
  const answer = s(data["answer"]);
  if (!answer) throw new Error("the model gave an empty answer");
  const points = (Array.isArray(data["points"]) ? data["points"] : [])
    .map(s)
    .filter(Boolean)
    .slice(0, 6);
  return { answer, points };
}
