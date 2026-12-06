/**
 * The "District Income Gap" use case: official district income from the Economic Survey of Karnataka 2025-26
 * (Directorate of Economics and Statistics) and district poverty from NITI Aayog's National Multidimensional Poverty
 * Index 2023. GET /api/district-income, or public/data/district-income.json on the static site; imported by
 * scripts/import_district_income.py. Per capita income here is output per person (NDDP / population), not what a
 * typical household earns.
 */

import { useEffect, useState } from "react";

import { cachedJson } from "./api";
import type { IncomeResearch } from "./incomeResearch";
import { INCOME_CATEGORY_LABEL } from "./incomeResearch";
import { KARNATAKA_REGIONS } from "./karnataka";
import type { KeyFinding } from "./keyFindings";

export interface IncomePoverty {
  nameInReport: string;
  "2015-16": { headcount: number; intensity: number; mpi: number };
  "2019-21": { headcount: number; intensity: number; mpi: number };
}

export interface IncomeRecord {
  name: string;
  /** Per capita income (per capita NDDP at current prices), 2024-25, rupees. */
  pci: number;
  /** 1 = highest of the Survey's 31 districts. */
  rank: number;
  gddpCrore: number;
  nddpCrore: number;
  /** The district's share of the state's GDDP, %. */
  shareOfState: number;
  /** The district's own economy by sector, % of its GDDP. */
  sectors: { agriculture: number; industry: number; services: number };
  impliedPopulation: number;
  /** Per capita income by year ("1970-71" -> rupees), from the year the district existed. */
  history: Record<string, number>;
}

export interface IncomeDistrict extends IncomeRecord {
  districtId: string;
  poverty?: IncomePoverty;
  /** Districts that share this map polygon (Vijayanagara, under Ballari). */
  also?: IncomeRecord[];
  /** Figure for the whole polygon when it holds two districts (computed, not published). */
  combined?: { names: string[]; pci: number; shareOfState: number; how: string };
}

export interface DistrictIncomeData {
  version: number;
  measure: string;
  sources: {
    survey: {
      name: string;
      publisher: string;
      url: string;
      pages: Record<string, number | number[]>;
      note: string;
    };
    poverty: { name: string; publisher: string; url: string; page: number; note: string };
    importedOn: string;
  };
  year: string;
  state: {
    pci: number;
    gddpCrore: number;
    history: Record<string, number>;
    latest: { year: string; karnataka: number; india: number; status: string };
    india2024: { income: number; pci: number };
    states2024: { state: string; income: number; pci: number; rank: number }[];
    poverty: { karnataka: Record<string, number>; india: Record<string, number> };
  };
  districts: Record<string, IncomeDistrict>;
}

const load = cachedJson<DistrictIncomeData>("/api/district-income");

/** The use case's data; undefined while loading, null if unavailable. */
export function useDistrictIncome(): DistrictIncomeData | null | undefined {
  const [data, setData] = useState<DistrictIncomeData | null | undefined>(undefined);
  useEffect(() => {
    let alive = true;
    void load().then((d) => alive && setData(d));
    return () => {
      alive = false;
    };
  }, []);
  return data;
}

/** Rupees in the Indian grouping: 855960 -> "₹8,55,960". */
export function rupees(v: number): string {
  return `₹${Math.round(v).toLocaleString("en-IN")}`;
}

/** Rupees in lakh: 855960 -> "₹8.56 lakh". */
export function lakh(v: number, digits = 2): string {
  return `₹${(v / 1e5).toFixed(digits)} lakh`;
}

/** Every Survey district (31: Vijayanagara included), highest per capita income first. */
export function allIncomeRecords(
  data: DistrictIncomeData,
): (IncomeRecord & { districtId: string })[] {
  const out: (IncomeRecord & { districtId: string })[] = [];
  for (const d of Object.values(data.districts)) {
    out.push(d);
    for (const a of d.also ?? []) out.push({ ...a, districtId: d.districtId });
  }
  return out.sort((a, b) => b.pci - a.pci);
}

/**
 * A district's display name. The map's name for an area that holds two districts ("Ballari (incl. Vijayanagara)")
 * would mislabel one district's own figure, so those use the Survey district's name.
 */
export function incomeName(
  r: { name: string; districtId: string },
  data: DistrictIncomeData,
  names: Record<string, string>,
): string {
  const poly = data.districts[r.districtId];
  if (poly?.also?.length) return r.name;
  return names[r.districtId] ?? r.name;
}

/** The figure a map polygon stands for: the combined one where two districts share it. */
export function polygonIncome(d: IncomeDistrict): number {
  return d.combined?.pci ?? d.pci;
}

const ratio = (a: number, b: number) => (a / b).toFixed(1);

/** The use case's headline results, every number computed from the data. */
export function buildIncomeKeyFindings(
  data: DistrictIncomeData,
  names: Record<string, string>,
  regionOf: (districtId: string) => string,
  research: Record<string, IncomeResearch> | null = null,
): KeyFinding[] {
  const s = data.state;
  const all = allIncomeRecords(data);
  const top = all[0]!;
  const bottom = all[all.length - 1]!;
  const nameOf = (r: IncomeRecord & { districtId: string }) => incomeName(r, data, names);
  const above = all.filter((r) => r.pci > s.pci);
  const bihar = s.states2024.find((x) => x.state === "Bihar");
  const tn = s.states2024.find((x) => x.state === "Tamil Nadu");
  const ka = s.states2024.find((x) => x.state === "Karnataka");
  const hTop = top.history["1970-71"];
  const hBottom = bottom.history["1970-71"];
  const fell = all.filter((r) => r.history["2023-24"] != null && r.pci < r.history["2023-24"]!);
  const poor = Object.values(data.districts)
    .filter((d) => d.poverty)
    .sort((a, b) => b.poverty!["2019-21"].headcount - a.poverty!["2019-21"].headcount);
  const poorest = poor.slice(0, 3);
  const out: KeyFinding[] = [];

  out.push({
    id: "state",
    lead: "Karnataka is well above India.",
    text:
      `Per capita income was ${rupees(s.pci)} in 2024-25 against ${rupees(s.india2024.pci)} for India ` +
      `(${ratio(s.pci, s.india2024.pci)} times), and ${rupees(s.latest.karnataka)} against ${rupees(s.latest.india)} ` +
      `in the ${s.latest.year} ${s.latest.status}.` +
      (ka
        ? ` Among the 14 states the Survey compares for 2024-25, it ranks ${ka.rank === 3 ? "third" : `#${ka.rank}`}, ` +
          `behind ${s.states2024
            .filter((x) => x.rank < ka.rank)
            .map((x) => x.state)
            .join(" and ")}.`
        : ""),
  });
  out.push({
    id: "gap",
    lead: "Inside the state, the gap is as wide as India's.",
    text:
      `${nameOf(top)} produces ${rupees(top.pci)} per person and ${nameOf(bottom)} ${rupees(bottom.pci)}: ` +
      `${ratio(top.pci, bottom.pci)} times apart.` +
      (tn && bihar
        ? ` Tamil Nadu and Bihar, among the richest and poorest states, are ${ratio(tn.pci, bihar.pci)} times apart.`
        : ""),
    action: {
      kind: "district",
      districtId: bottom.districtId,
      regionId: regionOf(bottom.districtId),
      label: `See ${nameOf(bottom)}`,
    },
  });
  out.push({
    id: "concentration",
    lead: "One district is 40% of the economy.",
    text:
      `${nameOf(top)} accounts for ${top.shareOfState}% of the state's GDDP; the next largest, ` +
      `${nameOf(all.filter((r) => r !== top).sort((a, b) => b.shareOfState - a.shareOfState)[0]!)}, ` +
      `for ${all.filter((r) => r !== top).sort((a, b) => b.shareOfState - a.shareOfState)[0]!.shareOfState}%. ` +
      `Only ${above.length} of ${all.length} districts are above the state average (${above.map(nameOf).join(", ")}), ` +
      `so the average describes very few places.`,
  });
  if (hTop != null && hBottom != null)
    out.push({
      id: "history",
      lead: "The gap is recent.",
      text:
        `In 1970-71 ${nameOf(top)} was at ₹${hTop} per person and ${nameOf(bottom)} at ₹${hBottom}, almost level ` +
        `(then-district boundaries). By 1990-91 the ratio was ${ratio(top.history["1990-91"]!, bottom.history["1990-91"]!)}; ` +
        `by 2024-25, ${ratio(top.pci, bottom.pci)}.`,
    });
  if (fell.length)
    out.push({
      id: "fell",
      lead:
        fell.length === 1
          ? `${nameOf(fell[0]!)} went backwards.`
          : "Some districts went backwards.",
      text:
        `${fell.map((r) => `${nameOf(r)} (${rupees(r.history["2023-24"]!)} to ${rupees(r.pci)})`).join(", ")} ` +
        `${fell.length === 1 ? "is the only district whose" : "are the districts whose"} per capita income fell from ` +
        `2023-24 to 2024-25, in current prices.`,
    });
  if (poorest.length) {
    const regions = [...new Set(poorest.map((d) => regionOf(d.districtId)))];
    const oneRegion = regions.length === 1 && regions[0] ? regions[0] : null;
    const regionName = oneRegion
      ? (KARNATAKA_REGIONS.find((r) => r.id === oneRegion)?.shortName ?? oneRegion)
      : null;
    const lowIncome = poorest.filter((d) => d.rank > all.length - 6).length;
    out.push({
      id: "poverty",
      lead: "Low income and poverty sit in the same places.",
      text:
        `NITI Aayog counts ${poorest.map((d) => `${names[d.districtId] ?? d.name} ${d.poverty!["2019-21"].headcount}%`).join(", ")} ` +
        `of people as multidimensionally poor (2019-21), against ${s.poverty.karnataka["2019-21"]}% for Karnataka and ` +
        `${s.poverty.india["2019-21"]}% for India. ${lowIncome === poorest.length ? "All of them are" : `${lowIncome} of them are`} also among the six ` +
        `lowest-income districts` +
        (regionName ? `, and all are in ${regionName}.` : "."),
      ...(oneRegion
        ? { action: { kind: "region" as const, regionId: oneRegion, label: `See ${regionName}` } }
        : {}),
    });
  }
  const files = Object.values(research ?? {});
  if (files.length) {
    const counts = new Map<string, number>();
    for (const r of files)
      for (const c of new Set(r.reasons.map((x) => x.category)))
        if (c !== "other") counts.set(c, (counts.get(c) ?? 0) + 1);
    const top3 = [...counts.entries()].sort((a, b) => b[1] - a[1]).slice(0, 3);
    const fully = files.filter((r) => r.officialWhy.verdict === "supported").length;
    const partly = files.filter((r) => r.officialWhy.verdict === "partly").length;
    const sources = files.reduce((a, r) => a + r.sources.length, 0);
    if (top3.length)
      out.push({
        id: "media",
        lead: "What local reporting points to.",
        text:
          `Across ${files.length} districts and ${sources} verified sources, the reasons given most often are ` +
          top3
            .map(
              ([c, k]) =>
                `${INCOME_CATEGORY_LABEL[c as keyof typeof INCOME_CATEGORY_LABEL].toLowerCase()} (${k} districts)`,
            )
            .join(", ") +
          `. Local reporting clearly explains the official income rank for ${fully} of ${files.length} districts and ` +
          `partly for ${partly}; mostly it describes local problems without saying why a district ranks where it does.`,
      });
  }
  out.push({
    id: "caveats",
    lead: "What these numbers are not.",
    text:
      "Per capita income is the district's output divided by its population, not what a typical household earns: a few " +
      "high earners lift the average. District estimates for 2024-25 are provisional, and the poverty figures are from " +
      "2019-21. " +
      (files.length
        ? "The media research is what agents found and the checker could verify; a thin district means little was found, " +
          "not that nothing is happening."
        : "There is no media research for this use case yet."),
  });
  return out;
}
