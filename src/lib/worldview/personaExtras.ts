/**
 * What sits beside a library persona but is not part of it, fetched only when the persona is opened
 * (GET /api/persona-library/extras/<id>; on the static site public/data/persona-extras/<id>.json):
 *   - its base attributes: the persona's basic facts in fixed keys, each with the quote that states it
 *     (scripts/build_persona_attributes.py)
 *   - its use-case attributes: per use case, the household fields the study cares about, each marked as stated by
 *     the persona, documented for the district, conditional or unknown (scripts/enrich_personas.py)
 *   - its scores in the persona-place evaluation (scripts/eval_persona_region_match.py)
 * and the evaluation's summary across all personas (GET /api/persona-eval).
 */

import { useEffect, useState } from "react";

import { cachedJson } from "./api";
import type { StudyTopic } from "./stunting";

export interface BaseAttribute {
  value: string;
  quote: string;
  basis: "persona";
}

export interface BaseAttributes {
  personaId: string;
  attributes: Record<string, BaseAttribute>;
  dropped: { key: string; value: string; quote: string }[];
  placeCheck: {
    place: string;
    inDistrict: boolean | null;
    sources: { title: string; url: string; revid?: number }[];
  };
}

export type UseCaseBasis = "persona" | "district-evidence" | "conditional" | "unknown";

export interface UseCaseValue {
  value: string;
  basis: UseCaseBasis;
  quote?: string;
  evidence?: string[];
  claims?: string[];
  sources?: { title: string; outlet: string; url: string; date: string }[];
}

export interface UseCaseAttributes {
  useCase: StudyTopic;
  schemaStatus: string;
  evidenceItems: number;
  values: Record<string, UseCaseValue>;
  dropped: { key: string; value: string; basis: string; reason: string }[];
  filledAt: string;
  /** The reviewed schema's fields, in order (label, definition, why it bears on the outcome). */
  fields: { key: string; label: string; definition: string; why: string }[];
}

export interface PersonaFit {
  place: string;
  own: number;
  matches: string[];
  othersMean: number;
  others: number;
  bestOther: string;
  bestOtherScore: number;
}

export interface PersonaEvaluation {
  run: "baseline" | "after";
  district?: PersonaFit;
  regional?: PersonaFit;
  districtRank?: { position: number; of: number; reason: string };
  regionRank?: { position: number; of: number; reason: string };
}

export interface PersonaExtras {
  personaId: string;
  attributes: BaseAttributes | null;
  enrichment: { useCases: Partial<Record<StudyTopic, UseCaseAttributes>> } | null;
  evaluation: PersonaEvaluation | null;
}

const loaders = new Map<string, () => Promise<PersonaExtras | null>>();

/** The persona's extras; undefined while loading, null if there are none. */
export function usePersonaExtras(personaId: string | null): PersonaExtras | null | undefined {
  const [state, setState] = useState<{ id: string | null; data: PersonaExtras | null | undefined }>(
    {
      id: null,
      data: undefined,
    },
  );
  useEffect(() => {
    if (!personaId) return;
    // personas made in the browser (and drafts) have no published extras file: don't ask for one
    if (personaId.startsWith("custom-") || personaId === "draft") {
      setState({ id: personaId, data: null });
      return;
    }
    let alive = true;
    let load = loaders.get(personaId);
    if (!load) {
      load = cachedJson<PersonaExtras>(`/api/persona-library/extras/${personaId}`);
      loaders.set(personaId, load);
    }
    void load().then((data) => alive && setState({ id: personaId, data }));
    return () => {
      alive = false;
    };
  }, [personaId]);
  return state.id === personaId ? state.data : undefined;
}

export interface EvalMetrics {
  pairs: number;
  matched: number;
  mismatched: number;
  meanMatched: number;
  meanMismatched: number;
  auc: number;
  top1: number;
  meanMargin: number;
  meanHard?: number;
  aucHard?: number;
  meanEasy?: number;
  aucEasy?: number;
  review: number;
}

export interface EvalLevel {
  judge: EvalMetrics | null;
  tfidf: EvalMetrics | null;
  ranking?: { personas: number; top1: number; top2: number; chanceTop1?: number };
}

export interface PersonaEvalSummary {
  runs: Partial<
    Record<
      "baseline" | "after",
      { judge: string; personas: number; pairs: number; levels: Record<string, EvalLevel> }
    >
  >;
  earlier: {
    label: string;
    method: string;
    meanMatched: number;
    meanMismatched: number;
    top1: number;
    top2: number;
  };
}

const loadSummary = cachedJson<PersonaEvalSummary>("/api/persona-eval");

/** The evaluation summary across all personas; undefined while loading, null if it could not be loaded. */
export function usePersonaEvalSummary(): PersonaEvalSummary | null | undefined {
  const [data, setData] = useState<PersonaEvalSummary | null | undefined>(undefined);
  useEffect(() => {
    let alive = true;
    void loadSummary().then((d) => alive && setData(d));
    return () => {
      alive = false;
    };
  }, []);
  return data;
}
