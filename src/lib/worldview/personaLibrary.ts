/**
 * The persona library: one man and one woman per Karnataka district, independent of the
 * dropout study (backend/app/persona_library.py). Curated personas are the 12 researched
 * regional ones placed in their own district; the rest are generated, or made by a user.
 *
 * With a backend: GET /api/persona-library (summaries) and /api/persona-library/<id>.
 * On the static site: public/data/persona-library.json (everything, read-only).
 */

import { create } from "zustand";

import { apiUrl, assetUrl, dataUrl, STATIC_DATA } from "./api";
import { CHAT_URL, ChatError, streamChat, type StreamOptions } from "./chat";
import { useChatStore } from "./chatStore";
import * as gen from "./personaGen";
import type { PersonaCard, PersonaStudyLens, PersonaStuntingLens } from "./personaCards";
import type { StudyTopic } from "./stunting";

export type PersonaSource = "curated" | "generated" | "custom" | "draft";
export type Gender = "male" | "female";

export interface LibraryDistrict {
  districtId: string;
  name: string;
  regionId: string;
}

export interface LibraryPersonaSummary {
  id: string;
  source: PersonaSource;
  districtId: string;
  districtName: string;
  regionId: string;
  gender: Gender;
  name: string;
  role: string | null;
  place: string | null;
  emoji: string | null;
  curatedRef: { regionId: string; personaId: string } | null;
  basedOn: string | null;
  createdAt: string | null;
  version: string;
}

export interface LibraryPersona {
  id: string;
  source: PersonaSource;
  districtId: string;
  districtName: string;
  regionId: string;
  gender: Gender;
  name: string;
  place?: string;
  definition: string;
  topics: { key: string; label: string; profile: string }[];
  /** Display card; null for curated personas, whose card lives in personaCards/. */
  card: PersonaCard | null;
  curatedRef?: { regionId: string; personaId: string } | null;
  traits?: Record<string, string>;
  basedOn?: string | null;
  provider?: string | null;
  createdAt?: string;
  version?: string;
  /** District (generated) personas carry their own study lenses; curated ones have theirs in personaCards/. */
  lenses?: { dropout?: PersonaStudyLens; stunting?: PersonaStuntingLens };
  /** The encyclopedia articles a district persona was grounded in. */
  groundedIn?: {
    encyclopedia: { title: string; url: string; revid: number }[];
    regionBrief?: boolean;
  };
}

export interface AskAnswer {
  answer: string;
  points: string[];
}

export interface AskResult {
  question: string;
  personaId: string;
  personaVersion: string;
  evidence: { used: boolean; district: string | null; topic?: StudyTopic };
  generic: AskAnswer;
  persona: AskAnswer;
  similarity: number | null;
  onlyWithPersona: string[];
  onlyWithout: string[];
  provider: string;
}

/** The backend is there (the stunting pipeline run needs it; nothing else in this file does any more). */
export const LIBRARY_LIVE = !STATIC_DATA;

/**
 * Creating, fine-tuning and asking personas: through the backend, or on the static site through the chat
 * Worker's persona modes (personaGen.ts), with the user's own personas kept in this browser.
 */
export const PERSONA_VIA_WORKER = STATIC_DATA && !!CHAT_URL;
export const PERSONA_TOOLS_LIVE = LIBRARY_LIVE || PERSONA_VIA_WORKER;
/** Shown as the model that wrote a persona or answer on the static site. */
const WORKER_PROVIDER = "Gemma (through the chat Worker)";

/** The library id of a curated regional persona (it lives in the district its card names). */
const CURATED_DISTRICT: Record<string, string> = {
  "old-mysuru/male": "29-573",
  "old-mysuru/female": "29-572",
  "bayaluseeme/male": "29-566",
  "bayaluseeme/female": "29-582",
  "karavali/male": "29-563",
  "karavali/female": "29-569",
  "malnad/male": "29-570",
  "malnad/female": "29-576",
  "kitturu-karnataka/male": "29-555",
  "kitturu-karnataka/female": "29-557",
  "kalyana-karnataka/male": "29-579",
  "kalyana-karnataka/female": "29-565",
};

export function curatedLibraryId(regionId: string, personaId: string): string | null {
  const d = CURATED_DISTRICT[`${regionId}/${personaId}`];
  return d ? `${d}-${personaId}` : null;
}

export function curatedDistrictId(regionId: string, personaId: string): string | null {
  return CURATED_DISTRICT[`${regionId}/${personaId}`] ?? null;
}

// ── Loading ──────────────────────────────────────────────────────────────────

interface LibraryState {
  status: "idle" | "loading" | "ready" | "error";
  districts: LibraryDistrict[];
  personas: LibraryPersonaSummary[];
  /** Full records already fetched (all of them on the static site). */
  full: Record<string, LibraryPersona>;
  load(force?: boolean): Promise<void>;
  fetchPersona(id: string): Promise<LibraryPersona | null>;
}

async function getJson<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, init);
  if (!r.ok) {
    let detail = `${r.status} ${r.statusText}`;
    try {
      const body = (await r.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      /* not JSON */
    }
    throw new Error(detail);
  }
  return (await r.json()) as T;
}

function summarise(p: LibraryPersona): LibraryPersonaSummary {
  return {
    id: p.id,
    source: p.source,
    districtId: p.districtId,
    districtName: p.districtName,
    regionId: p.regionId,
    gender: p.gender,
    name: p.card?.name ?? p.name,
    role: p.card?.role ?? null,
    place: p.card?.place ?? p.place ?? null,
    emoji: p.card?.emoji ?? null,
    curatedRef: p.curatedRef ?? null,
    basedOn: p.basedOn ?? null,
    createdAt: p.createdAt ?? null,
    version: p.version ?? "",
  };
}

export const usePersonaLibrary = create<LibraryState>((set, get) => ({
  status: "idle",
  districts: [],
  personas: [],
  full: {},

  async load(force = false) {
    if (!force && (get().status === "loading" || get().status === "ready")) return;
    set({ status: "loading" });
    const fromSnapshot = async () => {
      const d = await getJson<{ districts: LibraryDistrict[]; personas: LibraryPersona[] }>(
        assetUrl("data/persona-library.json"),
      );
      const all = [...d.personas, ...(STATIC_DATA ? Object.values(readLocalPersonas()) : [])];
      set({
        status: "ready",
        districts: d.districts,
        personas: all.map(summarise),
        full: Object.fromEntries(all.map((p) => [p.id, p])),
      });
    };
    try {
      if (STATIC_DATA) return await fromSnapshot();
      const d = await getJson<{ districts: LibraryDistrict[]; personas: LibraryPersonaSummary[] }>(
        apiUrl("/api/persona-library"),
      );
      set({ status: "ready", districts: d.districts, personas: d.personas });
    } catch {
      try {
        await fromSnapshot(); // backend down: fall back to the published snapshot
      } catch {
        set({ status: "error" });
      }
    }
  },

  async fetchPersona(id) {
    const cached = get().full[id];
    if (cached) return cached;
    if (STATIC_DATA) return null;
    try {
      const p = await getJson<LibraryPersona>(
        apiUrl(`/api/persona-library/${encodeURIComponent(id)}`),
      );
      set((s) => ({ full: { ...s.full, [id]: p } }));
      return p;
    } catch {
      return null;
    }
  },
}));

// ── Personas made in this browser (static site) ──────────────────────────────

const LOCAL_KEY = "wv.customPersonas";

function readLocalPersonas(): Record<string, LibraryPersona> {
  try {
    const v = JSON.parse(window.localStorage.getItem(LOCAL_KEY) ?? "{}") as unknown;
    return v && typeof v === "object" ? (v as Record<string, LibraryPersona>) : {};
  } catch {
    return {};
  }
}

function writeLocalPersonas(map: Record<string, LibraryPersona>): void {
  try {
    window.localStorage.setItem(LOCAL_KEY, JSON.stringify(map));
  } catch {
    throw new Error("This browser would not save the persona (storage is full or blocked).");
  }
}

/** Raised when the chat Worker needs the team passphrase first. */
export class PassphraseNeeded extends Error {
  constructor() {
    super("Enter the team passphrase to use the persona tools.");
  }
}

/** One persona-mode call to the chat Worker; returns the model's full reply text. */
async function worker(
  mode: NonNullable<StreamOptions["mode"]>,
  context: string,
  user: string,
): Promise<string> {
  const passphrase = useChatStore.getState().passphrase;
  if (!CHAT_URL)
    throw new Error("The chat service is not configured for this copy of the dashboard.");
  if (!passphrase) throw new PassphraseNeeded();
  try {
    return await streamChat({
      url: CHAT_URL,
      passphrase,
      mode,
      context,
      messages: [{ role: "user", content: user }],
      onDelta: () => {},
    });
  } catch (e) {
    if (e instanceof ChatError && e.code === "unauthorized") {
      useChatStore.getState().lock();
      throw new PassphraseNeeded();
    }
    if (e instanceof ChatError && e.code === "rate_limited")
      throw new Error(
        `Too many requests just now: wait about ${e.retryAfter ?? 60} seconds and try again.`,
      );
    throw e;
  }
}

const genContexts = new Map<string, Promise<gen.GenContext>>();
function genContext(districtId: string): Promise<gen.GenContext> {
  let p = genContexts.get(districtId);
  if (!p) {
    p = getJson<gen.GenContext>(
      dataUrl(`/api/persona-library/gen-context/${encodeURIComponent(districtId)}`),
    );
    p.catch(() => genContexts.delete(districtId));
    genContexts.set(districtId, p);
  }
  return p;
}

async function generateViaWorker(
  districtId: string,
  gender: Gender,
  traits: Record<string, string>,
): Promise<LibraryPersona> {
  const ctx = await genContext(districtId);
  const library = Object.values(usePersonaLibrary.getState().full);
  const profile = await worker(
    "persona_profile",
    JSON.stringify(gen.profileInput(ctx, gender, traits, library)),
    gen.PROFILE_REQUEST,
  );
  const record = gen.recordFromProfile(
    gen.parseModelJson(profile),
    ctx,
    gender,
    traits,
    WORKER_PROVIDER,
  );
  const card = await worker(
    "persona_card",
    JSON.stringify(gen.cardInput(record)),
    gen.CARD_REQUEST,
  );
  record.card = gen.cleanCard(gen.parseModelJson(card));
  const wrong = gen.misplaced(record, ctx);
  if (wrong)
    throw new Error(`The card placed them in ${wrong}, not ${ctx.districtName}. Try again.`);
  return {
    ...record,
    id: "draft",
    source: "draft",
    version: await gen.personaVersion(record, ctx.regionName),
  } as LibraryPersona;
}

async function saveLocal(persona: LibraryPersona): Promise<LibraryPersona> {
  const ctx = await genContext(persona.districtId);
  const record = gen.cleanRecord(
    persona as unknown as gen.GenRecord & Record<string, unknown>,
    ctx,
  );
  const map = readLocalPersonas();
  const editing =
    persona.source === "custom" && persona.id.startsWith("custom-") && !!map[persona.id];
  const id = editing
    ? persona.id
    : `custom-${record.districtId}-${record.gender}-${Math.random().toString(16).slice(2, 8)}`;
  const now = new Date().toISOString();
  const saved = {
    ...record,
    id,
    source: "custom",
    createdAt: (editing ? map[id]?.createdAt : undefined) ?? now,
    updatedAt: now,
    version: await gen.personaVersion(record, ctx.regionName),
  } as LibraryPersona;
  writeLocalPersonas({ ...map, [id]: saved });
  return saved;
}

async function askViaWorker(
  persona: LibraryPersona,
  question: string,
  topic: StudyTopic,
): Promise<AskResult> {
  const ctx = await genContext(persona.districtId);
  const record = persona as unknown as gen.GenRecord;
  const t = (["dropout", "stunting", "income"] as const).find((x) => x === topic) ?? "dropout";
  // always on the district's evidence here: the live site is not a general chatbot
  const evidence = gen.askEvidence(ctx, t, record);
  const [generic, withPersona] = await Promise.all([
    worker("persona_answer", gen.answerContext(null, evidence), question),
    worker(
      "persona_answer",
      gen.answerContext(gen.buildPrompt(record, ctx.regionName), evidence),
      question,
    ),
  ]);
  return {
    question,
    personaId: persona.id,
    personaVersion: persona.version ?? (await gen.personaVersion(record, ctx.regionName)),
    evidence: { used: !!evidence, district: persona.districtName, topic },
    generic: gen.parseAnswer(generic),
    persona: gen.parseAnswer(withPersona),
    // the backend compares the answers with a sentence-embedding model the browser doesn't have; no score
    similarity: null,
    onlyWithPersona: [],
    onlyWithout: [],
    provider: WORKER_PROVIDER,
  };
}

// ── Actions ──────────────────────────────────────────────────────────────────

const json = (body: unknown, method = "POST"): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export interface GenerateTraits {
  name?: string;
  age?: string;
  occupation?: string;
  community?: string;
  taluk?: string;
  notes?: string;
}

export function generatePersona(
  districtId: string,
  gender: Gender,
  traits: GenerateTraits,
): Promise<LibraryPersona> {
  const clean = Object.fromEntries(Object.entries(traits).filter(([, v]) => v && v.trim()));
  if (PERSONA_VIA_WORKER)
    return generateViaWorker(districtId, gender, clean as Record<string, string>);
  return getJson(
    apiUrl("/api/persona-library/generate"),
    json({ districtId, gender, traits: clean }),
  );
}

export async function rebuildCard(persona: LibraryPersona): Promise<PersonaCard> {
  if (PERSONA_VIA_WORKER) {
    const ctx = await genContext(persona.districtId);
    const record = gen.cleanRecord(
      persona as unknown as gen.GenRecord & Record<string, unknown>,
      ctx,
    );
    return gen.cleanCard(
      gen.parseModelJson(
        await worker("persona_card", JSON.stringify(gen.cardInput(record)), gen.CARD_REQUEST),
      ),
    );
  }
  return getJson(apiUrl("/api/persona-library/card"), json({ persona }));
}

export async function saveCustomPersona(persona: LibraryPersona): Promise<LibraryPersona> {
  if (PERSONA_VIA_WORKER) {
    const saved = await saveLocal(persona);
    usePersonaLibrary.setState((s) => ({ full: { ...s.full, [saved.id]: saved } }));
    await usePersonaLibrary.getState().load(true);
    return saved;
  }
  const editing = persona.source === "custom" && persona.id.startsWith("custom-");
  const saved = await getJson<LibraryPersona>(
    apiUrl(
      editing
        ? `/api/persona-library/custom/${encodeURIComponent(persona.id)}`
        : "/api/persona-library/custom",
    ),
    json(persona, editing ? "PUT" : "POST"),
  );
  usePersonaLibrary.setState((s) => ({ full: { ...s.full, [saved.id]: saved } }));
  await usePersonaLibrary.getState().load(true);
  return saved;
}

export async function deleteCustomPersona(id: string): Promise<void> {
  if (PERSONA_VIA_WORKER) {
    const map = readLocalPersonas();
    delete map[id];
    writeLocalPersonas(map);
  } else
    await getJson(apiUrl(`/api/persona-library/custom/${encodeURIComponent(id)}`), {
      method: "DELETE",
    });
  usePersonaLibrary.setState((s) => {
    const full = { ...s.full };
    delete full[id];
    return { full };
  });
  await usePersonaLibrary.getState().load(true);
}

export function askWithAndWithout(
  persona: LibraryPersona,
  question: string,
  useEvidence: boolean,
  topic: StudyTopic = "dropout",
): Promise<AskResult> {
  if (PERSONA_VIA_WORKER) return askViaWorker(persona, question, topic);
  const body =
    persona.source === "draft"
      ? { persona, question, useEvidence, topic }
      : { personaId: persona.id, question, useEvidence, topic };
  return getJson(apiUrl("/api/persona-library/ask"), json(body));
}
