/**
 * Media and official-source research on each district's economy, jobs, poverty and migration, for the District Income
 * Gap use case (GET /api/district-income/research, or public/data/income-research.json on the static site). Gathered
 * by research agents and kept only where scripts/verify_income_research.py could re-fetch the cited page and find
 * every number on it, next to the district's name.
 */

import { useEffect, useState } from "react";

import { cachedJson } from "./api";
import type { ResearchSource } from "./districtResearch";

export type IncomeCategory =
  | "farm-dependence"
  | "drought-irrigation"
  | "industry-jobs"
  | "migration"
  | "services-it"
  | "infrastructure"
  | "education-skills"
  | "mining-resources"
  | "tourism-plantation"
  | "governance-funds"
  | "social-structure"
  | "other";

export const INCOME_CATEGORY_LABEL: Record<IncomeCategory, string> = {
  "farm-dependence": "Dependence on farming",
  "drought-irrigation": "Drought & irrigation",
  "industry-jobs": "Industry & jobs",
  migration: "Migration for work",
  "services-it": "Services & IT",
  infrastructure: "Roads, power & infrastructure",
  "education-skills": "Education & skills",
  "mining-resources": "Mining & natural resources",
  "tourism-plantation": "Tourism & plantations",
  "governance-funds": "Government funds & schemes",
  "social-structure": "Land, caste & social structure",
  other: "Other",
};

export const INCOME_CATEGORY_EMOJI: Record<IncomeCategory, string> = {
  "farm-dependence": "🌾",
  "drought-irrigation": "💧",
  "industry-jobs": "🏭",
  migration: "🚌",
  "services-it": "💻",
  infrastructure: "🛣️",
  "education-skills": "🎓",
  "mining-resources": "⛏️",
  "tourism-plantation": "☕",
  "governance-funds": "🏛️",
  "social-structure": "🧭",
  other: "📌",
};

export interface IncomeResearch {
  districtId: string;
  name: string;
  regionId: string;
  topic: "income";
  researchedOn: string;
  method: string;
  headline: string;
  summary: string;
  reasons: {
    factor: string;
    category: IncomeCategory;
    detail: string;
    sources: number[];
    evidence: "strong" | "moderate" | "thin";
  }[];
  keyFacts: { label: string; value: string; sources: number[] }[];
  headlines: { title: string; outlet: string; date: string; url: string; takeaway: string }[];
  responses: { text: string; sources: number[] }[];
  sources: ResearchSource[];
  /** Does local reporting explain the district's official income rank? */
  officialWhy: {
    verdict: "supported" | "partly" | "no-evidence";
    why: string;
    proof: { claim: string; sources: number[] }[];
  };
  coverage: "rich" | "moderate" | "thin";
  gaps: string;
  verificationNotes: string[];
  verification: {
    pagesCited: number;
    pagesUnreachable: number;
    pagesOffTopic: number;
    claimsKept: number;
    claimsDropped: number;
  };
}

const load = cachedJson<Record<string, IncomeResearch>>("/api/district-income/research");

/** Every district's income research; undefined while loading, null if unavailable. */
export function useAllIncomeResearch(): Record<string, IncomeResearch> | null | undefined {
  const [data, setData] = useState<Record<string, IncomeResearch> | null | undefined>(undefined);
  useEffect(() => {
    let alive = true;
    void load().then((d) => alive && setData(d));
    return () => {
      alive = false;
    };
  }, []);
  return data;
}
