/**
 * Map heatmap: colours each Karnataka district by how much of the current use case's problem it has.
 *
 *   dropout  → secondary dropout rate (%), higher is worse
 *   stunting → under-5 stunting (%), higher is worse
 *   income   → per capita income (₹), LOWER is worse; on a log scale because Bengaluru Urban
 *              is about six times the lowest district and would wash out the rest
 *
 * The ramp is sequential: light mode runs near-white → orange → red, dark mode runs from a dark warm
 * grey (just above the map's landmass) → burnt orange → bright red, so the worst districts are the
 * most prominent in both. Districts with no figure are a flat grey, outside the ramp.
 */

import { useMemo } from "react";

import type { Theme } from "@/lib/theme";

import { useDistrictProfiles } from "./districtProfiles";
import { polygonIncome, useDistrictIncome } from "./districtIncome";
import { useStunting, type StudyTopic } from "./stunting";
import type { RGBAColor } from "./types";

type RGB = [number, number, number];

/** Ramp stops, t = 0 (least problem) → 1 (most). */
const RAMPS: Record<Theme, RGB[]> = {
  light: [
    [255, 247, 238],
    [253, 212, 170],
    [251, 146, 60],
    [234, 88, 12],
    [185, 28, 28],
  ],
  dark: [
    [62, 52, 46],
    [112, 56, 32],
    [176, 74, 28],
    [222, 78, 34],
    [244, 46, 42],
  ],
};

const NO_DATA: Record<Theme, RGB> = {
  light: [176, 172, 166],
  dark: [88, 86, 84],
};

/** Colour at t ∈ [0, 1] on the theme's ramp (linear between stops). */
export function heatColor(t: number, theme: Theme): RGB {
  const stops = RAMPS[theme];
  const x = Math.max(0, Math.min(1, t)) * (stops.length - 1);
  const i = Math.min(stops.length - 2, Math.floor(x));
  const f = x - i;
  const a = stops[i]!;
  const b = stops[i + 1]!;
  return [0, 1, 2].map((k) => Math.round(a[k]! + (b[k]! - a[k]!) * f)) as RGB;
}

export function heatNoDataColor(theme: Theme): RGB {
  return NO_DATA[theme];
}

/** CSS linear-gradient for the legend bar, least problem on the left. */
export function heatGradientCss(theme: Theme): string {
  const stops = RAMPS[theme];
  return `linear-gradient(to right, ${stops
    .map((c, i) => `rgb(${c.join(",")}) ${Math.round((i / (stops.length - 1)) * 100)}%`)
    .join(", ")})`;
}

export interface HeatScale {
  topic: StudyTopic;
  /** What is being shown, e.g. "Secondary dropout rate". */
  label: string;
  /** Short note on the direction, e.g. "redder = more dropout". */
  direction: string;
  /** district id → raw value (null = no figure). */
  values: Record<string, number | null>;
  /** district id → note shown under the value in the tooltip (e.g. how it was derived). */
  notes: Record<string, string>;
  /** 0 (least problem) … 1 (most) for a district; null if it has no figure. */
  t(districtId: string): number | null;
  format(v: number): string;
  /** Raw values at the legend's left (t = 0) and right (t = 1) ends. */
  low: number;
  high: number;
}

const pct = (v: number) => `${v.toFixed(1)}%`;
const lakh = (v: number) => `₹${(v / 1e5).toFixed(2)} lakh`;

function makeScale(
  topic: StudyTopic,
  label: string,
  direction: string,
  values: Record<string, number | null>,
  notes: Record<string, string>,
  format: (v: number) => string,
  higherIsWorse: boolean,
  log: boolean,
): HeatScale | null {
  const nums = Object.values(values).filter((v): v is number => typeof v === "number" && v > 0);
  if (nums.length < 2) return null;
  const min = Math.min(...nums);
  const max = Math.max(...nums);
  const f = (v: number) => (log ? Math.log(v) : v);
  const span = f(max) - f(min) || 1;
  return {
    topic,
    label,
    direction,
    values,
    notes,
    format,
    low: higherIsWorse ? min : max,
    high: higherIsWorse ? max : min,
    t(id) {
      const v = values[id];
      if (typeof v !== "number") return null;
      const u = (f(v) - f(min)) / span;
      return higherIsWorse ? u : 1 - u;
    },
  };
}

/** The heat scale for a use case; null while its data loads (or if it fails). */
export function useHeatScale(topic: StudyTopic): HeatScale | null {
  const { byId, ready } = useDistrictProfiles();
  const stunting = useStunting();
  const income = useDistrictIncome();

  return useMemo(() => {
    const values: Record<string, number | null> = {};
    const notes: Record<string, string> = {};
    if (topic === "stunting") {
      if (!stunting) return null;
      for (const [id, d] of Object.entries(stunting.districts)) values[id] = d.stunting;
      return makeScale(
        topic,
        "Under-5 stunting",
        "redder = more children stunted",
        values,
        notes,
        pct,
        true,
        false,
      );
    }
    if (topic === "income") {
      if (!income) return null;
      for (const [id, d] of Object.entries(income.districts)) {
        values[id] = polygonIncome(d);
        if (d.combined)
          notes[id] = `${d.combined.names.join(" and ")} together (computed, not published)`;
      }
      return makeScale(
        topic,
        "Per capita income",
        "redder = lower income (log scale)",
        values,
        notes,
        lakh,
        false,
        true,
      );
    }
    if (!ready) return null;
    for (const [id, d] of Object.entries(byId)) {
      if (typeof d.dropoutRate === "number") values[id] = d.dropoutRate;
      else if (d.subAreas.length > 0) {
        values[id] = d.subAreas.reduce((a, s) => a + s.dropoutRate, 0) / d.subAreas.length;
        notes[id] =
          `Average of ${d.subAreas.map((s) => `${s.name} ${pct(s.dropoutRate)}`).join(", ")}`;
      } else values[id] = null;
    }
    return makeScale(
      topic,
      "Secondary dropout rate",
      "redder = more dropout",
      values,
      notes,
      pct,
      true,
      false,
    );
    // byId is rebuilt each render; `ready` flips once when it loads.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [topic, ready, stunting, income]);
}

/** deck.gl fill for a district under the heat scale. */
export function heatFill(
  scale: HeatScale,
  districtId: string,
  theme: Theme,
  alpha: number,
): RGBAColor {
  const t = scale.t(districtId);
  const c = t === null ? heatNoDataColor(theme) : heatColor(t, theme);
  return [c[0], c[1], c[2], alpha];
}
