/**
 * Computed analysis for the Ask chat.
 *
 * The model never does arithmetic. For a question that needs numbers worked out ("the average without
 * Bengaluru Urban", "how many districts fall below it", "does income track stunting?"), the Worker's planner
 * prompt turns the question into a small JSON plan over the knowledge pack's tables; this module checks the
 * plan against a closed set of operations and the tables' own columns, computes every figure exactly, and
 * returns:
 *   - a COMPUTED ANALYSIS block (figures pre-formatted as the answer should quote them, with source ids) that
 *     is appended to the answer call's context, and
 *   - chart specs derived from each operation, drawn in the chat by AnalysisCharts.tsx.
 * Plain TypeScript with no React, so scripts/chat_eval can run it under Node.
 */

// ── Tables (built by scripts/build_knowledge_pack.py) ─────────────────────────

/** "pp": percentage points, a difference between two percentages. */
export type Unit = "%" | "pp" | "₹" | "₹ crore" | "people" | "";

export interface TableColumn {
  key: string;
  label: string;
  unit: Unit;
  source: string | null;
  note?: string | undefined;
  higherIsWorse?: boolean;
  /** For per-person figures: the ratio of totals that reproduces the official aggregate. */
  weighted?: {
    num: string;
    den: string;
    scale: number;
    label: string;
    /** The place whose official figure this ratio reproduces over the whole table ("Karnataka"). */
    aggregate?: string;
    aggregateLabel?: string;
  };
}

export interface TableRow {
  id: string;
  name: string;
  region: string;
  history?: Record<string, number>;
  [key: string]: unknown;
}

export interface AnalysisTable {
  label: string;
  rowsLabel: string;
  columns: TableColumn[];
  historyColumn?: {
    key: string;
    label: string;
    unit: Unit;
    source: string | null;
    state: Record<string, number>;
  };
  rows: TableRow[];
}

export interface AnalysisConstant {
  key: string;
  label: string;
  unit: Unit;
  value: number;
  source: string | null;
}

export interface AnalysisData {
  tables: Record<string, AnalysisTable>;
  constants: AnalysisConstant[];
  /** Map-district aliases (from the pack index), so "Bangalore" finds Bengaluru Urban. */
  aliases: { id: string; name: string; aliases: string[] }[];
}

// ── Chart specs ───────────────────────────────────────────────────────────────

/** base / highlight: the two compared groups; excluded: left out on request; reference: shown for context only. */
export type BarTone = "base" | "highlight" | "excluded" | "reference";

export interface BarChartSpec {
  kind: "bars";
  title: string;
  unit: Unit;
  items: { label: string; value: number; tone: BarTone }[];
  /** Dashed reference lines (an average, a threshold). */
  lines: { label: string; value: number }[];
  /** Legend entries for the tones used. */
  legend: { tone: BarTone; label: string }[];
  source: string | null;
}

export interface ScatterChartSpec {
  kind: "scatter";
  title: string;
  x: { label: string; unit: Unit };
  y: { label: string; unit: Unit };
  points: { label: string; x: number; y: number; tone: BarTone }[];
  sources: string[];
}

export interface LineChartSpec {
  kind: "line";
  title: string;
  unit: Unit;
  series: { label: string; points: { x: string; y: number }[] }[];
  source: string | null;
}

export type ChartSpec = BarChartSpec | ScatterChartSpec | LineChartSpec;

export interface AnalysisStepResult {
  title: string;
  /** Pre-formatted facts for the COMPUTED ANALYSIS block. */
  lines: string[];
  chart?: ChartSpec | undefined;
  /** Same table, column and filters: a later count's chart then replaces this summary's. */
  key?: string | undefined;
  sources: string[];
}

export interface AnalysisResult {
  steps: AnalysisStepResult[];
  /** Plan steps that could not be run, with why. */
  skipped: string[];
  /** The block appended to the answer call's context. */
  block: string;
  sourceIds: string[];
}

// ── Formatting ────────────────────────────────────────────────────────────────

/** Indian digit grouping: 386156 -> "3,86,156". */
export function groupIndian(n: number): string {
  const neg = n < 0;
  const s = String(Math.round(Math.abs(n)));
  let head = s.slice(0, -3);
  let tail = s.slice(-3);
  while (head.length > 2) {
    tail = `${head.slice(-2)},${tail}`;
    head = head.slice(0, -2);
  }
  return (neg ? "-" : "") + (head ? `${head},${tail}` : tail);
}

export function formatValue(v: number, unit: Unit): string {
  switch (unit) {
    case "%":
      return `${round(v, 1).toFixed(1)}%`;
    case "pp":
      return `${round(v, 1).toFixed(1)} percentage points`;
    case "₹":
      return `₹${groupIndian(v)}`;
    case "₹ crore":
      return `₹${groupIndian(v)} crore`;
    case "people":
      return groupIndian(v);
    default:
      return String(round(v, 2));
  }
}

/** A difference between two values of a unit ("percentage points" for %). */
function formatDiff(v: number, unit: Unit): string {
  if (unit === "%") return `${round(Math.abs(v), 1).toFixed(1)} percentage points`;
  return formatValue(Math.abs(v), unit);
}

/** Half up, ignoring float noise: an average of 29.349999999999998 is 29.35 and rounds to 29.4. */
const round = (v: number, d: number) => Math.round(v * 10 ** d + 1e-9) / 10 ** d;
const fmtRatio = (v: number) => `${round(v, 2).toFixed(2)}`;
const cite = (ids: (string | null | undefined)[]) =>
  [...new Set(ids.filter((x): x is string => !!x))].map((id) => `[${id}]`).join("");

// ── Plan ──────────────────────────────────────────────────────────────────────

type Stat = "mean" | "median" | "weighted" | "min" | "max";
const OPS = [
  "summary",
  "count",
  "rank",
  "group",
  "correlate",
  "compare",
  "trend",
  "outliers",
  "share",
] as const;
type Op = (typeof OPS)[number];

interface Filter {
  exclude: string[];
  only: string[];
  region: string | null;
  where: { column: string; op: "<" | "<=" | ">" | ">="; value: number }[];
}

interface Step extends Filter {
  id: string;
  op: Op;
  table: string;
  column: string;
  x?: string | undefined;
  y?: string | undefined;
  compare?: "below" | "above" | undefined;
  value?: number | string | { step: string; stat: Stat } | undefined;
  order?: "asc" | "desc" | undefined;
  limit?: number | undefined;
  stat?: Stat | undefined;
  items?: string[] | undefined;
  from?: string | undefined;
  to?: string | undefined;
  rankBy?: string | undefined;
  top?: number | undefined;
  topPercent?: number | undefined;
}

const MAX_STEPS = 5;
const str = (v: unknown): string | undefined =>
  typeof v === "string" && v.trim() ? v.trim() : undefined;
const strList = (v: unknown): string[] =>
  Array.isArray(v)
    ? v
        .map(str)
        .filter((x): x is string => !!x)
        .slice(0, 40)
    : [];

/** Pull the first JSON object out of the planner's reply (it may wrap it in prose or a code fence). */
export function parsePlan(text: string): { steps: unknown[] } | null {
  // The planner sometimes thinks aloud and writes a corrected plan after a first one: take the last
  // top-level JSON object that parses and has an "analysis" key.
  const blocks: string[] = [];
  let depth = 0;
  let start = -1;
  let inStr: string | null = null;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i]!;
    if (inStr) {
      if (ch === "\\") i++;
      else if (ch === inStr) inStr = null;
      continue;
    }
    if (ch === '"') inStr = ch;
    else if (ch === "{") {
      if (depth === 0) start = i;
      depth++;
    } else if (ch === "}" && depth > 0) {
      depth--;
      if (depth === 0 && start >= 0) blocks.push(text.slice(start, i + 1));
    }
  }
  for (const b of blocks.reverse()) {
    try {
      const obj = JSON.parse(b) as { analysis?: unknown };
      if (!("analysis" in obj)) continue;
      const a = obj.analysis as { steps?: unknown } | null | undefined;
      if (!a || !Array.isArray(a.steps) || a.steps.length === 0) return null;
      return { steps: a.steps.slice(0, MAX_STEPS) };
    } catch {
      /* not JSON: try the previous block */
    }
  }
  return null;
}

type Loose<K extends string> = { [P in K]?: unknown };
type RawStep = Loose<
  | "id"
  | "op"
  | "table"
  | "column"
  | "x"
  | "y"
  | "compare"
  | "value"
  | "order"
  | "limit"
  | "stat"
  | "items"
  | "from"
  | "to"
  | "exclude"
  | "only"
  | "region"
  | "where"
  | "rankBy"
  | "top"
  | "topPercent"
>;

function normStep(raw: unknown, i: number): Step | string {
  if (!raw || typeof raw !== "object") return `step ${i + 1} is not an object`;
  const r = raw as RawStep;
  const op = str(r.op) as Op | undefined;
  if (!op || !OPS.includes(op)) return `step ${i + 1}: unknown operation ${JSON.stringify(r.op)}`;
  const where = Array.isArray(r.where)
    ? r.where
        .map((w) => w as Loose<"column" | "op" | "value">)
        .filter(
          (w) =>
            str(w.column) &&
            ["<", "<=", ">", ">="].includes(String(w.op)) &&
            typeof w.value === "number",
        )
        .map((w) => ({
          column: String(w.column),
          op: w.op as "<" | "<=" | ">" | ">=",
          value: w.value as number,
        }))
    : [];
  let value: Step["value"];
  if (typeof r.value === "number" || typeof r.value === "string") value = r.value;
  else if (r.value && typeof r.value === "object") {
    const v = r.value as Loose<"step" | "stat">;
    const stat = str(v.stat) as Stat | undefined;
    if (str(v.step) && stat && ["mean", "median", "weighted", "min", "max"].includes(stat))
      value = { step: String(v.step), stat };
  }
  return {
    id: str(r.id) ?? `s${i + 1}`,
    op,
    table: str(r.table) ?? "districts",
    column: str(r.column) ?? "",
    x: str(r.x),
    y: str(r.y),
    compare: r.compare === "above" ? "above" : r.compare === "below" ? "below" : undefined,
    value,
    order: r.order === "asc" ? "asc" : "desc",
    limit: typeof r.limit === "number" ? Math.max(1, Math.min(31, Math.round(r.limit))) : undefined,
    stat: (["mean", "median", "weighted"] as const).find((s) => s === r.stat),
    items: strList(r.items),
    rankBy: str(r.rankBy),
    top: typeof r.top === "number" ? Math.max(1, Math.round(r.top)) : undefined,
    topPercent:
      typeof r.topPercent === "number" && r.topPercent > 0 && r.topPercent <= 100
        ? r.topPercent
        : undefined,
    from: str(r.from),
    to: str(r.to),
    exclude: strList(r.exclude),
    only: strList(r.only),
    region: str(r.region) ?? null,
    where,
  };
}

// ── Helpers ───────────────────────────────────────────────────────────────────

const norm = (s: string) =>
  s
    .toLowerCase()
    .replace(/\(.*?\)/g, "")
    .replace(/[^a-z]/g, "");

/** Rows a free-text name refers to: an exact row name first, then the map district's aliases. */
function resolve(table: AnalysisTable, ref: string, data: AnalysisData): TableRow[] {
  const n = norm(ref);
  if (!n) return [];
  const exact = table.rows.filter((r) => norm(r.name) === n);
  if (exact.length) return exact;
  const hit = data.aliases.find((d) => norm(d.name) === n || d.aliases.some((a) => norm(a) === n));
  if (!hit) return [];
  const byId = table.rows.filter((r) => r.id === hit.id);
  // in the 31-row income table Ballari and Vijayanagara share an id: an alias means the primary record
  return byId.length > 1 ? byId.filter((r) => norm(hit.name).startsWith(norm(r.name))) : byId;
}

function num(row: TableRow, key: string): number | null {
  const v = row[key];
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

interface Filtered {
  rows: TableRow[];
  excluded: TableRow[];
  missing: TableRow[];
  unknown: string[];
  scope: string;
}

function applyFilter(t: AnalysisTable, f: Filter, columns: string[], data: AnalysisData): Filtered {
  const unknown: string[] = [];
  const pick = (refs: string[]) =>
    refs.flatMap((ref) => {
      const rows = resolve(t, ref, data);
      if (!rows.length) unknown.push(ref);
      return rows;
    });
  const ex = new Set(pick(f.exclude));
  const only = f.only.length ? new Set(pick(f.only)) : null;
  const region = f.region ? norm(f.region) : null;
  let rows = t.rows.filter((r) => !ex.has(r));
  if (only) rows = rows.filter((r) => only.has(r));
  if (region) rows = rows.filter((r) => norm(r.region) === region);
  for (const w of f.where) {
    rows = rows.filter((r) => {
      const v = num(r, w.column);
      if (v === null) return false;
      return w.op === "<"
        ? v < w.value
        : w.op === "<="
          ? v <= w.value
          : w.op === ">"
            ? v > w.value
            : v >= w.value;
    });
  }
  const missing = rows.filter((r) => columns.some((c) => num(r, c) === null));
  rows = rows.filter((r) => !missing.includes(r));
  const scopeParts: string[] = [];
  if (region) scopeParts.push(`in ${f.region}`);
  if (only) scopeParts.push(`only ${[...only].map((r) => r.name).join(", ")}`);
  for (const w of f.where) {
    const c = t.columns.find((x) => x.key === w.column);
    scopeParts.push(
      `where ${c?.label ?? w.column} ${w.op} ${c ? formatValue(w.value, c.unit) : w.value}`,
    );
  }
  return { rows, excluded: [...ex], missing, unknown, scope: scopeParts.join(", ") };
}

const mean = (xs: number[]) => xs.reduce((a, b) => a + b, 0) / xs.length;
function median(xs: number[]): number {
  const s = [...xs].sort((a, b) => a - b);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? s[m]! : (s[m - 1]! + s[m]!) / 2;
}
function sd(xs: number[]): number {
  const m = mean(xs);
  return Math.sqrt(xs.reduce((a, b) => a + (b - m) ** 2, 0) / xs.length);
}
function pearson(xs: number[], ys: number[]): number {
  const mx = mean(xs);
  const my = mean(ys);
  let sxy = 0;
  let sxx = 0;
  let syy = 0;
  for (let i = 0; i < xs.length; i++) {
    sxy += (xs[i]! - mx) * (ys[i]! - my);
    sxx += (xs[i]! - mx) ** 2;
    syy += (ys[i]! - my) ** 2;
  }
  return sxy / Math.sqrt(sxx * syy);
}
function ranks(xs: number[]): number[] {
  const idx = xs.map((v, i) => [v, i] as const).sort((a, b) => a[0] - b[0]);
  const out = new Array<number>(xs.length);
  for (let i = 0; i < idx.length;) {
    let j = i;
    while (j + 1 < idx.length && idx[j + 1]![0] === idx[i]![0]) j++;
    for (let k = i; k <= j; k++) out[idx[k]![1]] = (i + j) / 2 + 1;
    i = j + 1;
  }
  return out;
}

function weightedOf(t: AnalysisTable, col: TableColumn, rows: TableRow[]): number | null {
  const w = col.weighted;
  if (!w) return null;
  let n = 0;
  let d = 0;
  for (const r of rows) {
    const a = num(r, w.num);
    const b = num(r, w.den);
    if (a === null || b === null) return null;
    n += a;
    d += b;
  }
  return d > 0 ? (n * w.scale) / d : null;
}

/** ", matching the official ... figure" when a computed aggregate reproduces a published constant (to rounding). */
function officialMatch(ctx: Ctx, v: number, unit: Unit): string {
  const c = ctx.data.constants.find(
    (k) => k.unit === unit && Math.abs(k.value - v) / k.value < 0.0005,
  );
  return c
    ? ` (the official figure, ${c.label}, is ${formatValue(c.value, c.unit)}${cite([c.source]) ? ` ${cite([c.source])}` : ""}; the dashboard's total matches it to rounding)`
    : "";
}

function strengthWord(r: number): string {
  const a = Math.abs(r);
  const s = a >= 0.7 ? "strong" : a >= 0.4 ? "moderate" : a >= 0.2 ? "weak" : "very weak or no";
  return `${s} ${r >= 0 ? "positive" : "negative"}`;
}

// ── Execution ─────────────────────────────────────────────────────────────────

interface Ctx {
  data: AnalysisData;
  /** Stats of earlier summary steps, by step id. */
  stats: Record<
    string,
    {
      unit: Unit;
      values: Partial<Record<Stat, number>>;
      label: string;
      /** Set when the weighted figure is a whole place's figure, e.g. Karnataka without Bengaluru Urban. */
      aggregate?: { name: string; label: string; without: string[] };
    }
  >;
}

function column(t: AnalysisTable, key: string): TableColumn | string {
  const c = t.columns.find((x) => x.key === key);
  return c ?? `the ${t.rowsLabel} table has no column "${key}"`;
}

function exclusionNote(f: Filtered, col: TableColumn): string[] {
  const out: string[] = [];
  if (f.excluded.length)
    out.push(`Left out on request: ${f.excluded.map((r) => r.name).join(", ")}.`);
  if (f.missing.length)
    out.push(
      `No figure (left out): ${f.missing.map((r) => r.name).join(", ")}.${col.note ? ` ${col.note}` : ""}`,
    );
  if (f.unknown.length) out.push(`Not found in the data: ${f.unknown.join(", ")}.`);
  return out;
}

function runStep(step: Step, ctx: Ctx): AnalysisStepResult | string {
  const t = ctx.data.tables[step.table];
  if (!t) return `no table "${step.table}"`;
  switch (step.op) {
    case "summary":
    case "count":
    case "rank":
    case "outliers": {
      const col = column(t, step.column);
      if (typeof col === "string") return col;
      const f = applyFilter(t, step, [col.key], ctx.data);
      if (f.rows.length < 2) return `fewer than two ${t.rowsLabel} have ${col.label}`;
      const vals = f.rows.map((r) => num(r, col.key)!);
      const src = cite([col.source]);
      const scope = f.scope ? ` (${f.scope})` : "";
      if (step.op === "summary") return summary(step, t, col, f, vals, ctx, scope, src);
      if (step.op === "count") return count(step, t, col, f, vals, ctx, scope, src);
      if (step.op === "rank") return rank(step, t, col, f, scope, src);
      return outliers(t, col, f, vals, scope, src);
    }
    case "group":
      return group(step, t, ctx);
    case "correlate":
      return correlate(step, t, ctx);
    case "compare":
      return compare(step, t, ctx);
    case "trend":
      return trend(step, t, ctx);
    case "share":
      return share(step, t, ctx);
  }
}

function summary(
  step: Step,
  t: AnalysisTable,
  col: TableColumn,
  f: Filtered,
  vals: number[],
  ctx: Ctx,
  scope: string,
  src: string,
): AnalysisStepResult {
  const m = mean(vals);
  const md = median(vals);
  const lo = f.rows[vals.indexOf(Math.min(...vals))]!;
  const hi = f.rows[vals.indexOf(Math.max(...vals))]!;
  const w = weightedOf(t, col, f.rows);
  const u = col.unit;
  const lines = [
    `Summary of ${col.label} over ${f.rows.length} ${t.rowsLabel}${scope}: simple average (mean) ${formatValue(m, u)}, median ${formatValue(md, u)}, lowest ${lo.name} ${formatValue(num(lo, col.key)!, u)}, highest ${hi.name} ${formatValue(num(hi, col.key)!, u)}, standard deviation ${formatValue(sd(vals), u)}. ${src}`.trim(),
  ];
  const whole = !f.scope && !!col.weighted?.aggregate;
  const without = f.excluded.map((r) => r.name).join(", ");
  if (w !== null)
    lines.push(
      `Population-weighted figure for the same ${t.rowsLabel}, ${col.weighted!.label}: ${formatValue(w, u)}.${whole && f.excluded.length ? ` This is ${col.weighted!.aggregateLabel} recomputed without ${without}.` : ""} ${src}`.trim(),
    );
  const lines2: { label: string; value: number }[] = [{ label: "average", value: m }];
  if (f.excluded.length) {
    const withAll = applyFilter(t, { ...step, exclude: [] }, [col.key], ctx.data);
    const allVals = withAll.rows.map((r) => num(r, col.key)!);
    const mAll = mean(allVals);
    lines.push(
      `For comparison, with ${f.excluded.map((r) => r.name).join(", ")} included (${withAll.rows.length} ${t.rowsLabel}): simple average ${formatValue(mAll, u)}, median ${formatValue(median(allVals), u)}. Leaving ${f.excluded.length === 1 ? "it" : "them"} out moves the simple average by ${formatDiff(mAll - m, u)} (${m < mAll ? "down" : "up"}).`,
    );
    const wAll = weightedOf(t, col, withAll.rows);
    if (w !== null && wAll !== null)
      lines.push(
        `Population-weighted with ${f.excluded.map((r) => r.name).join(", ")} included: ${formatValue(wAll, u)}${officialMatch(ctx, wAll, u)}; without: ${formatValue(w, u)}.`,
      );
    lines2.push({ label: `with ${f.excluded.map((r) => r.name).join(", ")}`, value: mAll });
  }
  lines.push(...exclusionNote(f, col));
  ctx.stats[step.id] = {
    unit: u,
    label: `${col.label} over ${f.rows.length} ${t.rowsLabel}${f.excluded.length ? ` without ${f.excluded.map((r) => r.name).join(", ")}` : ""}`,
    values: {
      mean: m,
      median: md,
      min: Math.min(...vals),
      max: Math.max(...vals),
      ...(w !== null ? { weighted: w } : {}),
    },
    ...(whole && w !== null
      ? {
          aggregate: {
            name: col.weighted!.aggregate!,
            label: col.weighted!.aggregateLabel ?? col.weighted!.aggregate!,
            without: f.excluded.map((r) => r.name),
          },
        }
      : {}),
  };
  const items = [
    ...f.rows.map((r) => ({ label: r.name, value: num(r, col.key)!, tone: "base" as BarTone })),
    ...f.excluded
      .filter((r) => num(r, col.key) !== null)
      .map((r) => ({ label: r.name, value: num(r, col.key)!, tone: "excluded" as BarTone })),
  ].sort((a, b) => b.value - a.value);
  return {
    key: filterKey(step.table, col.key, f),
    title: `${cap(col.label)}${scope}`,
    lines,
    sources: [col.source].filter((x): x is string => !!x),
    chart: {
      kind: "bars",
      title: `${cap(col.label)}${scope}`,
      unit: u,
      items,
      lines: lines2,
      legend: f.excluded.length
        ? [
            { tone: "base", label: "included" },
            { tone: "excluded", label: "left out" },
          ]
        : [],
      source: col.source,
    },
  };
}

function thresholdOf(
  step: Step,
  col: TableColumn,
  ctx: Ctx,
): { value: number; label: string; short: string; aggregate?: Aggregate } | string {
  const v = step.value;
  if (typeof v === "number")
    return { value: v, label: formatValue(v, col.unit), short: formatValue(v, col.unit) };
  if (typeof v === "string") {
    const c = ctx.data.constants.find((k) => k.key === v);
    if (!c) return `unknown constant "${v}"`;
    if (c.unit !== col.unit) return `"${c.label}" is in different units from ${col.label}`;
    return {
      value: c.value,
      label: `${c.label}, ${formatValue(c.value, c.unit)}${cite([c.source]) ? ` ${cite([c.source])}` : ""}`,
      short: cap(c.key.split("_")[0]!),
    };
  }
  if (v && typeof v === "object") {
    const s = ctx.stats[v.step];
    if (!s) return `step "${v.step}" has no summary to compare with`;
    if (s.unit !== col.unit) return `step "${v.step}" is in different units from ${col.label}`;
    const x = s.values[v.stat];
    if (x === undefined) return `step "${v.step}" has no ${v.stat}`;
    const statName =
      v.stat === "weighted"
        ? "population-weighted figure"
        : v.stat === "mean"
          ? "simple average"
          : v.stat;
    if (v.stat === "weighted" && s.aggregate)
      return {
        value: x,
        label: `${aggregateName(s.aggregate)}, ${formatValue(x, s.unit)}`,
        short: `${s.aggregate.name}${s.aggregate.without.length ? ` without ${s.aggregate.without.join(", ")}` : ""}`,
        aggregate: s.aggregate,
      };
    return {
      value: x,
      label: `the ${statName} of ${s.label}, ${formatValue(x, s.unit)}`,
      short: v.stat === "mean" ? "average" : v.stat === "weighted" ? "weighted average" : v.stat,
    };
  }
  return "no threshold given";
}

interface Aggregate {
  name: string;
  label: string;
  without: string[];
}
const aggregateName = (a: Aggregate) =>
  `${a.label}${a.without.length ? ` without ${a.without.join(", ")}` : ""}`;

function ordinal(n: number): string {
  const v = n % 100;
  const suffix = ["th", "st", "nd", "rd"];
  return `${n}${suffix[(v - 20) % 10] ?? suffix[v] ?? "th"}`;
}

function count(
  step: Step,
  t: AnalysisTable,
  col: TableColumn,
  filtered: Filtered,
  _vals: number[],
  ctx: Ctx,
  scope: string,
  src: string,
): AnalysisStepResult | string {
  const th = thresholdOf(step, col, ctx);
  if (typeof th === "string") return th;
  const dir = step.compare ?? "below";
  let f = filtered;
  // Comparing e.g. Karnataka-without-Bengaluru-Urban with the states: Karnataka's own row is not one of the others.
  const agg = th.aggregate;
  const selfRow = agg ? f.rows.find((r) => norm(r.name) === norm(agg.name)) : undefined;
  const rankLines: string[] = [];
  if (agg && selfRow) {
    f = { ...f, rows: f.rows.filter((r) => r !== selfRow) };
    const above = f.rows.filter((r) => num(r, col.key)! > th.value).length;
    const official = num(selfRow, col.key)!;
    const before = t.rows.filter((r) => (num(r, col.key) ?? -Infinity) > official).length;
    rankLines.push(
      `${aggregateName(agg)} (${formatValue(th.value, col.unit)}) would rank ${ordinal(above + 1)} of the ${f.rows.length + 1} ${t.rowsLabel}, against ${ordinal(before + 1)} with ${agg.name}'s official figure (${formatValue(official, col.unit)}). ${src}`.trim(),
    );
  }
  const hit = f.rows.filter((r) =>
    dir === "below" ? num(r, col.key)! < th.value : num(r, col.key)! > th.value,
  );
  const sorted = [...hit].sort((a, b) => num(b, col.key)! - num(a, col.key)!);
  const others = selfRow ? ` other` : "";
  const lines = [
    `${t.rowsLabel[0]!.toUpperCase()}${t.rowsLabel.slice(1)} ${dir} ${th.label}${scope}: ${hit.length} of the ${f.rows.length}${others} ${t.rowsLabel}${hit.length ? `: ${sorted.map((r) => `${r.name} ${formatValue(num(r, col.key)!, col.unit)}`).join(", ")}` : ""}. ${src}`.trim(),
    ...rankLines,
    ...exclusionNote(f, col),
  ];
  const items = [
    ...f.rows.map((r) => ({
      label: r.name,
      value: num(r, col.key)!,
      tone: (hit.includes(r) ? "highlight" : "base") as BarTone,
    })),
    ...f.excluded
      .filter((r) => num(r, col.key) !== null)
      .map((r) => ({ label: r.name, value: num(r, col.key)!, tone: "excluded" as BarTone })),
    ...(selfRow
      ? [
          {
            label: `${selfRow.name} (official)`,
            value: num(selfRow, col.key)!,
            tone: "reference" as BarTone,
          },
        ]
      : []),
  ].sort((a, b) => b.value - a.value);
  return {
    key: `count:${filterKey(step.table, col.key, f)}`,
    title: `${cap(t.rowsLabel)} ${dir} ${formatValue(th.value, col.unit)}`,
    lines,
    sources: [col.source].filter((x): x is string => !!x),
    chart: {
      kind: "bars",
      title: `${cap(col.label)}: ${hit.length} of ${f.rows.length} ${t.rowsLabel} ${dir} ${formatValue(th.value, col.unit)}`,
      unit: col.unit,
      items,
      lines: [{ label: th.short, value: th.value }],
      legend: [
        { tone: "highlight", label: dir },
        { tone: "base", label: dir === "below" ? "at or above" : "at or below" },
        ...(f.excluded.length ? [{ tone: "excluded" as BarTone, label: "left out" }] : []),
        ...(selfRow
          ? [{ tone: "reference" as BarTone, label: `${selfRow.name}, official figure` }]
          : []),
      ],
      source: col.source,
    },
  };
}

function rank(
  step: Step,
  t: AnalysisTable,
  col: TableColumn,
  f: Filtered,
  scope: string,
  src: string,
): AnalysisStepResult {
  const sorted = [...f.rows].sort((a, b) =>
    step.order === "asc"
      ? num(a, col.key)! - num(b, col.key)!
      : num(b, col.key)! - num(a, col.key)!,
  );
  const top = sorted.slice(0, step.limit ?? Math.min(10, sorted.length));
  const word = step.order === "asc" ? "lowest" : "highest";
  return {
    title: `${cap(word)} ${col.label}`,
    lines: [
      `${cap(t.rowsLabel)} ranked by ${col.label}, ${word} first${scope} (${top.length} of ${f.rows.length}): ${top.map((r, i) => `${i + 1}. ${r.name} ${formatValue(num(r, col.key)!, col.unit)}`).join("; ")}. ${src}`.trim(),
      ...exclusionNote(f, col),
    ],
    sources: [col.source].filter((x): x is string => !!x),
    chart: {
      kind: "bars",
      title: `${cap(col.label)}: ${word} ${top.length}${scope}`,
      unit: col.unit,
      items: top.map((r) => ({ label: r.name, value: num(r, col.key)!, tone: "base" as BarTone })),
      lines: [],
      legend: [],
      source: col.source,
    },
  };
}

function outliers(
  t: AnalysisTable,
  col: TableColumn,
  f: Filtered,
  vals: number[],
  scope: string,
  src: string,
): AnalysisStepResult {
  const s = [...vals].sort((a, b) => a - b);
  const q = (p: number) => {
    const i = (s.length - 1) * p;
    const lo = Math.floor(i);
    return s[lo]! + (s[Math.ceil(i)]! - s[lo]!) * (i - lo);
  };
  const q1 = q(0.25);
  const q3 = q(0.75);
  const iqr = q3 - q1;
  const lo = q1 - 1.5 * iqr;
  const hi = q3 + 1.5 * iqr;
  const out = f.rows.filter((r) => num(r, col.key)! < lo || num(r, col.key)! > hi);
  return {
    title: `Outliers in ${col.label}`,
    lines: [
      `Outliers in ${col.label}${scope} by the 1.5 x interquartile-range rule (normal range ${formatValue(lo, col.unit)} to ${formatValue(hi, col.unit)}; quartiles ${formatValue(q1, col.unit)} and ${formatValue(q3, col.unit)}): ${out.length ? out.map((r) => `${r.name} ${formatValue(num(r, col.key)!, col.unit)}`).join(", ") : "none"}. ${src}`.trim(),
      ...exclusionNote(f, col),
    ],
    sources: [col.source].filter((x): x is string => !!x),
    chart: {
      kind: "bars",
      title: `${cap(col.label)}: outliers marked${scope}`,
      unit: col.unit,
      items: f.rows
        .map((r) => ({
          label: r.name,
          value: num(r, col.key)!,
          tone: (out.includes(r) ? "highlight" : "base") as BarTone,
        }))
        .sort((a, b) => b.value - a.value),
      lines: [
        { label: "median", value: median(vals) },
        ...(hi < Math.max(...vals) ? [{ label: "upper fence", value: hi }] : []),
        ...(lo > Math.min(...vals) ? [{ label: "lower fence", value: lo }] : []),
      ],
      legend: out.length
        ? [
            { tone: "highlight", label: "outlier" },
            { tone: "base", label: "within range" },
          ]
        : [],
      source: col.source,
    },
  };
}

function group(step: Step, t: AnalysisTable, ctx: Ctx): AnalysisStepResult | string {
  const col = column(t, step.column);
  if (typeof col === "string") return col;
  // grouping covers every region: a region filter here would leave one group
  const f = applyFilter(t, { ...step, region: null }, [col.key], ctx.data);
  const regions = [...new Set(f.rows.map((r) => r.region).filter(Boolean))];
  if (regions.length < 2) return `${t.rowsLabel} have no regions to group by`;
  const stat = step.stat ?? "mean";
  const rows = regions
    .map((reg) => {
      const rs = f.rows.filter((r) => r.region === reg);
      const vals = rs.map((r) => num(r, col.key)!);
      const v =
        stat === "median"
          ? median(vals)
          : stat === "weighted"
            ? (weightedOf(t, col, rs) ?? mean(vals))
            : mean(vals);
      return { reg, v, n: rs.length };
    })
    .sort((a, b) => b.v - a.v);
  const statWord =
    stat === "weighted" && col.weighted
      ? "population-weighted"
      : stat === "median"
        ? "median"
        : "simple average";
  const src = cite([col.source]);
  return {
    title: `${cap(col.label)} by region`,
    lines: [
      `${cap(col.label)} by region (${statWord} of the region's ${t.rowsLabel}), highest first: ${rows.map((r) => `${r.reg} ${formatValue(r.v, col.unit)} (${r.n} ${t.rowsLabel})`).join("; ")}. ${src}`.trim(),
      ...exclusionNote(f, col),
    ],
    sources: [col.source].filter((x): x is string => !!x),
    chart: {
      kind: "bars",
      title: `${cap(col.label)} by region (${statWord})`,
      unit: col.unit,
      items: rows.map((r) => ({ label: r.reg, value: r.v, tone: "base" as BarTone })),
      lines: [],
      legend: [],
      source: col.source,
    },
  };
}

function correlate(step: Step, t: AnalysisTable, ctx: Ctx): AnalysisStepResult | string {
  const cx = column(t, step.x ?? "");
  const cy = column(t, step.y ?? "");
  if (typeof cx === "string") return cx;
  if (typeof cy === "string") return cy;
  const f = applyFilter(t, step, [cx.key, cy.key], ctx.data);
  if (f.rows.length < 5) return `fewer than five ${t.rowsLabel} have both figures`;
  const xs = f.rows.map((r) => num(r, cx.key)!);
  const ys = f.rows.map((r) => num(r, cy.key)!);
  const r = pearson(xs, ys);
  const rho = pearson(ranks(xs), ranks(ys));
  const src = cite([cx.source, cy.source]);
  return {
    title: `${cap(cx.label)} vs ${cy.label}`,
    lines: [
      `Correlation across ${f.rows.length} ${t.rowsLabel} between ${cx.label} and ${cy.label}: Pearson r = ${r.toFixed(2)} (${strengthWord(r)}), Spearman rank correlation = ${rho.toFixed(2)}. A correlation across ${t.rowsLabel} does not show that one causes the other. ${src}`.trim(),
      ...exclusionNote(f, {
        ...cx,
        note: [cx.note, cy.note].filter(Boolean).join(" ") || undefined,
      }),
    ],
    sources: [cx.source, cy.source].filter((x): x is string => !!x),
    chart: {
      kind: "scatter",
      title: `${cap(cx.label)} vs ${cy.label} (r = ${r.toFixed(2)})`,
      x: { label: cx.label, unit: cx.unit },
      y: { label: cy.label, unit: cy.unit },
      points: f.rows.map((row) => ({
        label: row.name,
        x: num(row, cx.key)!,
        y: num(row, cy.key)!,
        tone: "base" as BarTone,
      })),
      sources: [cx.source, cy.source].filter((x): x is string => !!x),
    },
  };
}

function compare(step: Step, t: AnalysisTable, ctx: Ctx): AnalysisStepResult | string {
  const col = column(t, step.column);
  if (typeof col === "string") return col;
  const rows: { name: string; v: number }[] = [];
  const unknown: string[] = [];
  for (const ref of step.items ?? []) {
    if (/^karnataka$/i.test(ref) || /^india$/i.test(ref)) {
      const c = ctx.data.constants.find((k) => k.key === `${ref.toLowerCase()}_${col.key}`);
      if (c) rows.push({ name: ref.toLowerCase() === "india" ? "India" : "Karnataka", v: c.value });
      else unknown.push(ref);
      continue;
    }
    const hit = resolve(t, ref, ctx.data)[0];
    const v = hit ? num(hit, col.key) : null;
    if (hit && v !== null) rows.push({ name: hit.name, v });
    else unknown.push(ref);
  }
  if (rows.length < 2) return `need two ${t.rowsLabel} with ${col.label} to compare`;
  const [a, ...rest] = rows;
  const src = cite([col.source]);
  const lines = [
    `${cap(col.label)}: ${rows.map((r) => `${r.name} ${formatValue(r.v, col.unit)}`).join(", ")}. ${src}`.trim(),
    ...rest.map(
      (b) =>
        `${a!.name} vs ${b.name}: difference ${formatDiff(a!.v - b.v, col.unit)} (${a!.v >= b.v ? `${a!.name} higher` : `${b.name} higher`}); ${a!.name} is ${fmtRatio(a!.v / b.v)} times ${b.name}.`,
    ),
  ];
  if (unknown.length) lines.push(`Not found in the data: ${unknown.join(", ")}.`);
  return {
    title: `${cap(col.label)}: ${rows.map((r) => r.name).join(" vs ")}`,
    lines,
    sources: [col.source].filter((x): x is string => !!x),
    chart: {
      kind: "bars",
      title: `${cap(col.label)}`,
      unit: col.unit,
      items: rows.map((r) => ({ label: r.name, value: r.v, tone: "base" as BarTone })),
      lines: [],
      legend: [],
      source: col.source,
    },
  };
}

/**
 * What share of a total (income, population) a set of rows holds: the top N or top X% by another column, or
 * named rows. For a per-person column the totals behind it are used (income = net product, not per capita
 * figures, which cannot be added up), and the whole place's per-person figure is given with and without them.
 */
function share(step: Step, t: AnalysisTable, ctx: Ctx): AnalysisStepResult | string {
  let col = column(t, step.column);
  if (typeof col === "string") return col;
  const perPerson = col.weighted;
  const rankCol = column(t, step.rankBy ?? (perPerson ? col.key : col.key));
  if (typeof rankCol === "string") return rankCol;
  // per capita figures can't be summed: use the total they are made from (net product), ranked by the per capita figure
  if (perPerson) {
    const total = t.columns.find((c) => c.key === perPerson.num);
    if (!total) return `cannot add up ${col.label}`;
    col = total;
  }
  if (col.unit === "%") return `${col.label} is a percentage and cannot be added up`;
  const f = applyFilter(t, step, [col.key, rankCol.key], ctx.data);
  if (f.rows.length < 2) return `fewer than two ${t.rowsLabel} have ${col.label}`;
  const ranked = [...f.rows].sort((a, b) => num(b, rankCol.key)! - num(a, rankCol.key)!);
  let picked: TableRow[];
  let how: string;
  if (step.items?.length) {
    picked = step.items
      .flatMap((ref) => resolve(t, ref, ctx.data))
      .filter((r) => f.rows.includes(r));
    how = picked.map((r) => r.name).join(", ");
  } else if (step.topPercent) {
    const n = Math.max(1, Math.round((f.rows.length * step.topPercent) / 100));
    picked = ranked.slice(0, n);
    how = `the top ${step.topPercent}% of ${f.rows.length} ${t.rowsLabel} by ${rankCol.label} (${n} ${n === 1 ? t.rowsLabel.replace(/s$/, "") : t.rowsLabel}, rounded): ${picked.map((r) => r.name).join(", ")}`;
  } else {
    const n = Math.min(step.top ?? 1, f.rows.length - 1);
    picked = ranked.slice(0, n);
    how = `the top ${n} ${t.rowsLabel} by ${rankCol.label}: ${picked.map((r) => r.name).join(", ")}`;
  }
  if (!picked.length) return "none of those rows are in the data";
  const sum = (rows: TableRow[], key: string) => rows.reduce((a, r) => a + (num(r, key) ?? 0), 0);
  const total = sum(f.rows, col.key);
  const part = sum(picked, col.key);
  const src = cite([col.source, rankCol.source]);
  const lines = [
    `${cap(how)}. Together they hold ${formatValue((part / total) * 100, "%")} of the total ${col.label} (${formatValue(part, col.unit)} of ${formatValue(total, col.unit)}) across the ${f.rows.length} ${t.rowsLabel}. ${src}`.trim(),
  ];
  if (perPerson) {
    const popKey = perPerson.den;
    const popCol = t.columns.find((c) => c.key === popKey);
    const popPart = sum(picked, popKey);
    const popTotal = sum(f.rows, popKey);
    if (popCol && popTotal > 0)
      lines.push(
        `They have ${formatValue((popPart / popTotal) * 100, "%")} of the ${popCol.label.split(" (")[0]} (${formatValue(popPart, popCol.unit)} of ${formatValue(popTotal, popCol.unit)}).`,
      );
    const rest = f.rows.filter((r) => !picked.includes(r));
    const withAll = weightedOf(t, rankCol, f.rows);
    const without = weightedOf(t, rankCol, rest);
    if (withAll !== null && without !== null && perPerson.aggregate && !f.scope)
      lines.push(
        `${perPerson.aggregateLabel ?? perPerson.aggregate}: ${formatValue(withAll, rankCol.unit)} with them${officialMatch(ctx, withAll, rankCol.unit)}, ${formatValue(without, rankCol.unit)} without them, a drop of ${formatValue(((withAll - without) / withAll) * 100, "%")}. ${src}`.trim(),
      );
  }
  lines.push(...exclusionNote(f, col));
  const items = ranked
    .map((r) => ({
      label: r.name,
      value: ((num(r, col.key) ?? 0) / total) * 100,
      tone: (picked.includes(r) ? "highlight" : "base") as BarTone,
    }))
    .sort((a, b) => b.value - a.value);
  return {
    title: `Share of total ${col.label}`,
    lines,
    sources: [col.source, rankCol.source].filter((x): x is string => !!x),
    chart: {
      kind: "bars",
      title: `Share of total ${col.label}: ${picked.length === 1 ? picked[0]!.name : `${picked.length} ${t.rowsLabel}`} ${formatValue((part / total) * 100, "%")}`,
      unit: "%",
      items,
      lines: [],
      legend: [
        {
          tone: "highlight",
          label: picked.length === 1 ? picked[0]!.name : "the group asked about",
        },
        { tone: "base", label: `other ${t.rowsLabel}` },
      ],
      source: col.source,
    },
  };
}

function trend(step: Step, t: AnalysisTable, ctx: Ctx): AnalysisStepResult | string {
  const h = t.historyColumn;
  if (!h) return `the ${t.rowsLabel} table has no yearly history`;
  const series: { label: string; points: { x: string; y: number }[] }[] = [];
  const unknown: string[] = [];
  const items = step.items?.length ? step.items : ["Karnataka"];
  for (const ref of items.slice(0, 6)) {
    let hist: Record<string, number> | undefined;
    let label = ref;
    if (/^karnataka$/i.test(ref)) {
      hist = h.state;
      label = "Karnataka";
    } else {
      const row = resolve(t, ref, ctx.data)[0];
      hist = row?.history;
      label = row?.name ?? ref;
    }
    if (!hist || !Object.keys(hist).length) {
      unknown.push(ref);
      continue;
    }
    const years = Object.keys(hist)
      .sort()
      .filter((y) => (!step.from || y >= step.from) && (!step.to || y <= step.to));
    series.push({ label, points: years.map((y) => ({ x: y, y: hist![y]! })) });
  }
  if (!series.length) return "no yearly figures for those names";
  const src = cite([h.source]);
  const lines = series.map((s) => {
    const a = s.points[0]!;
    const b = s.points[s.points.length - 1]!;
    return `${s.label}, ${h.label}: ${a.x} ${formatValue(a.y, h.unit)}, ${b.x} ${formatValue(b.y, h.unit)} (${fmtRatio(b.y / a.y)} times the ${a.x} figure, at current prices). ${src}`.trim();
  });
  lines.push(
    "These are current-price figures from different base years: compare them as multiples or against the state, not as real growth.",
  );
  if (unknown.length) lines.push(`No yearly figures for: ${unknown.join(", ")}.`);
  return {
    title: `${cap(h.label)} over time`,
    lines,
    sources: [h.source].filter((x): x is string => !!x),
    chart: {
      kind: "line",
      title: `${cap(h.label)} over time`,
      unit: h.unit,
      series,
      source: h.source,
    },
  };
}

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const filterKey = (table: string, column: string, f: Filtered) =>
  [
    table,
    column,
    f.excluded
      .map((r) => r.name)
      .sort()
      .join("+"),
    f.scope,
  ].join("|");

// ── General query: formulas over the tables ───────────────────────────────────
//
// For anything the fixed operations don't cover, the planner writes a "query": a filter, derived columns,
// optional grouping with aggregates, sorting and a limit, all as formulas in a small expression language
// that is parsed here (never eval'd). Identifiers can only name the table's columns, `name`, `region` and the
// constants; functions are a fixed list. Every value is computed over the rows exactly.
//
// Order: the step's exclude/only/region filters -> "where" -> "derive" -> "groupBy" + "aggregate" (or the
// rows) -> "sort" / "limit". Set functions (mean, sum, rank, share...) see the rows left at that stage.

type QVal = number | string | boolean | null;
type QNode =
  | { k: "num"; v: number }
  | { k: "str"; v: string }
  | { k: "id"; name: string }
  | { k: "un"; op: "-" | "not"; a: QNode }
  | { k: "bin"; op: string; a: QNode; b: QNode }
  | { k: "call"; fn: string; args: QNode[] };

const MAX_EXPR = 400;
const ELEMENTWISE = new Set(["abs", "sqrt", "log", "ln", "exp", "round", "if", "pct", "coalesce"]);
const AGGREGATES = new Set([
  "mean",
  "avg",
  "median",
  "sum",
  "std",
  "count",
  "min",
  "max",
  "percentile",
  "weighted_mean",
  "corr",
  "total",
  "lookup",
]);
const WINDOW = new Set(["rank", "rank_asc", "zscore", "share", "cumshare"]);

function tokenize(src: string): string[] {
  const out: string[] = [];
  const re =
    /\s*(\d+(?:\.\d+)?(?:e[+-]?\d+)?|[A-Za-z_][A-Za-z0-9_]*|'[^']*'|"[^"]*"|<=|>=|==|!=|&&|\|\||[-+*/^(),<>!%])/gy;
  let m: RegExpExecArray | null;
  let pos = 0;
  while (pos < src.length) {
    re.lastIndex = pos;
    m = re.exec(src);
    if (!m) {
      if (/^\s+$/.test(src.slice(pos))) break;
      throw new Error(`cannot read the formula near "${src.slice(pos, pos + 12)}"`);
    }
    out.push(m[1]!);
    pos = re.lastIndex;
  }
  return out;
}

function parseExpr(src: string): QNode {
  if (src.length > MAX_EXPR) throw new Error("formula is too long");
  const t = tokenize(src);
  let i = 0;
  const peek = () => t[i];
  const take = (x?: string) => {
    const v = t[i];
    if (x !== undefined && v?.toLowerCase() !== x) throw new Error(`expected "${x}" in "${src}"`);
    i++;
    return v;
  };
  const PREC: Record<string, number> = {
    or: 1,
    "||": 1,
    and: 2,
    "&&": 2,
    "==": 3,
    "!=": 3,
    "<": 4,
    "<=": 4,
    ">": 4,
    ">=": 4,
    "+": 5,
    "-": 5,
    "*": 6,
    "/": 6,
    "%": 6,
    "^": 7,
  };
  const binOp = (tok: string | undefined) => {
    const k = tok?.toLowerCase();
    return k && k in PREC ? (k === "&&" ? "and" : k === "||" ? "or" : k) : null;
  };
  function primary(): QNode {
    const tok = take();
    if (tok === undefined) throw new Error(`formula "${src}" ends too early`);
    if (tok === "(") {
      const e = expr(0);
      take(")");
      return e;
    }
    if (tok === "-") return { k: "un", op: "-", a: expr(PREC["^"]!) };
    if (tok.toLowerCase() === "not" || tok === "!") return { k: "un", op: "not", a: expr(3) };
    if (/^\d/.test(tok)) return { k: "num", v: Number(tok) };
    if (/^['"]/.test(tok)) return { k: "str", v: tok.slice(1, -1) };
    if (/^[A-Za-z_]/.test(tok)) {
      const low = tok.toLowerCase();
      if (low === "true" || low === "false") return { k: "num", v: low === "true" ? 1 : 0 };
      if (peek() === "(") {
        take("(");
        const args: QNode[] = [];
        if (peek() !== ")") {
          args.push(expr(0));
          while (peek() === ",") {
            take(",");
            args.push(expr(0));
          }
        }
        take(")");
        const fn = low === "select" || low === "value" || low === "value_of" ? "lookup" : low;
        if (!ELEMENTWISE.has(fn) && !AGGREGATES.has(fn) && !WINDOW.has(fn))
          throw new Error(`unknown function ${tok}()`);
        return { k: "call", fn, args };
      }
      return { k: "id", name: ["row", "district", "state"].includes(low) ? "name" : tok };
    }
    throw new Error(`unexpected "${tok}" in "${src}"`);
  }
  function expr(min: number): QNode {
    let left = primary();
    for (;;) {
      const op = binOp(peek());
      if (!op || PREC[op]! <= min - (op === "^" ? 1 : 0)) break;
      take();
      const right = expr(op === "^" ? PREC[op]! : PREC[op]! + 1);
      left = { k: "bin", op, a: left, b: right };
    }
    return left;
  }
  const node = expr(0);
  if (i < t.length) throw new Error(`unexpected "${t[i]}" in "${src}"`);
  return node;
}

/** Column keys a formula reads (for sources and units). */
function idsOf(n: QNode, out = new Set<string>()): Set<string> {
  if (n.k === "id") out.add(n.name);
  else if (n.k === "un") idsOf(n.a, out);
  else if (n.k === "bin") {
    idsOf(n.a, out);
    idsOf(n.b, out);
  } else if (n.k === "call") n.args.forEach((a) => idsOf(a, out));
  return out;
}

interface QEnv {
  rows: TableRow[];
  /** Derived columns so far, by name, one value per row of `rows`. */
  derived: Record<string, QVal[]>;
  table: AnalysisTable;
  data: AnalysisData;
  /** Inside a group: the whole set. */
  parent?: QEnv | undefined;
  /** The rows before "where" (after exclude/only/region), for total(). */
  base?: QEnv | undefined;
  /** Derived columns that are one value for every row (e.g. a lookup or an average). */
  scalars?: Set<string> | undefined;
}
interface QRes {
  v: QVal[];
  scalar: boolean;
}

const isNum = (x: QVal): x is number => typeof x === "number" && Number.isFinite(x);
const nums = (r: QRes) => r.v.filter(isNum);

function evalQ(n: QNode, env: QEnv): QRes {
  const len = env.rows.length;
  const fill = (x: QVal): QRes => ({ v: new Array<QVal>(len).fill(x), scalar: true });
  switch (n.k) {
    case "num":
      return fill(n.v);
    case "str":
      return fill(n.v);
    case "id": {
      const key = n.name;
      if (key in env.derived) return { v: env.derived[key]!, scalar: !!env.scalars?.has(key) };
      if (key === "name" || key === "region")
        return { v: env.rows.map((r) => r[key] as string), scalar: false };
      if (env.table.columns.some((c) => c.key === key))
        return { v: env.rows.map((r) => num(r, key)), scalar: false };
      const c = env.data.constants.find((k) => k.key === key);
      if (c) return fill(c.value);
      throw new Error(`unknown name "${key}" (use a column of the ${env.table.rowsLabel} table)`);
    }
    case "un": {
      const a = evalQ(n.a, env);
      return {
        v: a.v.map((x) => (n.op === "-" ? (isNum(x) ? -x : null) : !truthy(x))),
        scalar: a.scalar,
      };
    }
    case "bin": {
      const a = evalQ(n.a, env);
      const b = evalQ(n.b, env);
      const v = a.v.map((x, i) => binary(n.op, x, b.v[i] ?? null));
      return { v, scalar: a.scalar && b.scalar };
    }
    case "call":
      return callQ(n.fn, n.args, env);
  }
}

const truthy = (x: QVal) => x !== null && x !== false && x !== 0 && x !== "";

function binary(op: string, x: QVal, y: QVal): QVal {
  if (op === "and") return truthy(x) && truthy(y);
  if (op === "or") return truthy(x) || truthy(y);
  if (op === "==" || op === "!=") {
    const eq =
      typeof x === "string" || typeof y === "string"
        ? norm(String(x ?? "")) === norm(String(y ?? ""))
        : x === y;
    return op === "==" ? eq : !eq;
  }
  if (!isNum(x) || !isNum(y)) return null;
  switch (op) {
    case "+":
      return x + y;
    case "-":
      return x - y;
    case "*":
      return x * y;
    case "/":
      return y === 0 ? null : x / y;
    case "%":
      return y === 0 ? null : x % y;
    case "^":
      return x ** y;
    case "<":
      return x < y;
    case "<=":
      return x <= y;
    case ">":
      return x > y;
    case ">=":
      return x >= y;
  }
  return null;
}

function callQ(fn: string, args: QNode[], env: QEnv): QRes {
  const len = env.rows.length;
  const A = args.map((a) => evalQ(a, env));
  const one = (k: number) => {
    const r = A[k];
    if (!r) throw new Error(`${fn}() needs ${k + 1} argument${k ? "s" : ""}`);
    return r;
  };
  const scalarOf = (x: QVal): QRes => ({ v: new Array<QVal>(len).fill(x), scalar: true });
  const map1 = (f: (x: number) => number | null): QRes => ({
    v: one(0).v.map((x) => (isNum(x) ? f(x) : null)),
    scalar: one(0).scalar,
  });
  // min/max with two arguments are element-wise; with one they summarise the set
  if ((fn === "min" || fn === "max") && A.length === 2)
    return {
      v: A[0]!.v.map((x, i) => {
        const y = A[1]!.v[i] ?? null;
        return isNum(x) && isNum(y) ? (fn === "min" ? Math.min(x, y) : Math.max(x, y)) : null;
      }),
      scalar: A[0]!.scalar && A[1]!.scalar,
    };
  switch (fn) {
    case "abs":
      return map1(Math.abs);
    case "sqrt":
      return map1((x) => (x < 0 ? null : Math.sqrt(x)));
    case "log":
      return map1((x) => (x <= 0 ? null : Math.log10(x)));
    case "ln":
      return map1((x) => (x <= 0 ? null : Math.log(x)));
    case "exp":
      return map1(Math.exp);
    case "round": {
      const d = A[1] && isNum(A[1].v[0] ?? null) ? (A[1].v[0] as number) : 0;
      return map1((x) => Math.round(x * 10 ** d + 1e-9) / 10 ** d);
    }
    case "pct":
      return {
        v: one(0).v.map((x, i) => {
          const y = one(1).v[i] ?? null;
          return isNum(x) && isNum(y) && y !== 0 ? (x / y) * 100 : null;
        }),
        scalar: one(0).scalar && one(1).scalar,
      };
    case "if":
      return {
        v: one(0).v.map((c, i) => (truthy(c) ? (one(1).v[i] ?? null) : (one(2).v[i] ?? null))),
        scalar: one(0).scalar && one(1).scalar && one(2).scalar,
      };
    case "coalesce":
      return {
        v: one(0).v.map((x, i) => (x === null ? (one(1).v[i] ?? null) : x)),
        scalar: one(0).scalar && one(1).scalar,
      };
    case "mean":
    case "avg": {
      const xs = nums(one(0));
      return scalarOf(xs.length ? mean(xs) : null);
    }
    case "median": {
      const xs = nums(one(0));
      return scalarOf(xs.length ? median(xs) : null);
    }
    case "sum":
      return scalarOf(nums(one(0)).reduce((a, b) => a + b, 0));
    case "lookup": {
      // lookup(x, condition): x for the (first) row where the condition holds, e.g. lookup(pci, name == 'Kalaburagi')
      const c = one(1).v;
      const k = c.findIndex(truthy);
      if (k >= 0) return scalarOf(one(0).v[k] ?? null);
      // lookup(pci, name == 'Karnataka'): Karnataka and India are constants, not rows
      const cond = args[1];
      const col = args[0];
      if (cond?.k === "bin" && cond.op === "==" && col?.k === "id") {
        const lit = cond.a.k === "str" ? cond.a.v : cond.b.k === "str" ? cond.b.v : null;
        const c2 = lit
          ? env.data.constants.find((x) => x.key === `${norm(lit)}_${col.name}`)
          : undefined;
        if (c2) return scalarOf(c2.value);
      }
      return scalarOf(null);
    }
    case "total": {
      // the sum over every row (all groups), e.g. a group's share: sum(x) / total(x) * 100
      // over the rows before "where", so a filtered group's share of the whole works
      const base = env.base ?? env.parent?.base;
      let whole: QRes;
      try {
        whole = base ? evalQ(args[0]!, base) : env.parent ? evalQ(args[0]!, env.parent) : one(0);
      } catch {
        whole = env.parent ? evalQ(args[0]!, env.parent) : one(0); // uses a derived column: the set after "where"
      }
      return scalarOf(nums(whole).reduce((a, b) => a + b, 0));
    }
    case "std": {
      const xs = nums(one(0));
      return scalarOf(xs.length ? sd(xs) : null);
    }
    case "count":
      return scalarOf(A.length ? one(0).v.filter((x) => x !== null && x !== false).length : len);
    case "min": {
      const xs = nums(one(0));
      return scalarOf(xs.length ? Math.min(...xs) : null);
    }
    case "max": {
      const xs = nums(one(0));
      return scalarOf(xs.length ? Math.max(...xs) : null);
    }
    case "percentile": {
      const xs = nums(one(0)).sort((a, b) => a - b);
      const p = (one(1).v[0] as number) ?? 50;
      if (!xs.length || !isNum(p)) return scalarOf(null);
      const k = ((xs.length - 1) * Math.max(0, Math.min(100, p))) / 100;
      const lo = Math.floor(k);
      return scalarOf(xs[lo]! + (xs[Math.ceil(k)]! - xs[lo]!) * (k - lo));
    }
    case "weighted_mean": {
      let s = 0;
      let w = 0;
      one(0).v.forEach((x, i) => {
        const y = one(1).v[i] ?? null;
        if (isNum(x) && isNum(y)) {
          s += x * y;
          w += y;
        }
      });
      return scalarOf(w ? s / w : null);
    }
    case "corr": {
      const xs: number[] = [];
      const ys: number[] = [];
      one(0).v.forEach((x, i) => {
        const y = one(1).v[i] ?? null;
        if (isNum(x) && isNum(y)) {
          xs.push(x);
          ys.push(y);
        }
      });
      return scalarOf(xs.length >= 3 ? pearson(xs, ys) : null);
    }
    case "rank":
    case "rank_asc": {
      const v = one(0).v;
      const order = v
        .map((x, i) => ({ x, i }))
        .filter((o): o is { x: number; i: number } => isNum(o.x))
        .sort((a, b) => (fn === "rank" ? b.x - a.x : a.x - b.x));
      const out = new Array<QVal>(len).fill(null);
      order.forEach((o, r) => (out[o.i] = r + 1));
      return { v: out, scalar: false };
    }
    case "zscore": {
      const xs = nums(one(0));
      const m = mean(xs);
      const s = sd(xs);
      return { v: one(0).v.map((x) => (isNum(x) && s ? (x - m) / s : null)), scalar: false };
    }
    case "share": {
      const tot = nums(one(0)).reduce((a, b) => a + b, 0);
      return { v: one(0).v.map((x) => (isNum(x) && tot ? (x / tot) * 100 : null)), scalar: false };
    }
    case "cumshare": {
      // share of the total held by this row and every row above it (highest first)
      const v = one(0).v;
      const tot = nums(one(0)).reduce((a, b) => a + b, 0);
      const order = v
        .map((x, i) => ({ x, i }))
        .filter((o): o is { x: number; i: number } => isNum(o.x))
        .sort((a, b) => b.x - a.x);
      const out = new Array<QVal>(len).fill(null);
      let run = 0;
      for (const o of order) {
        run += o.x;
        out[o.i] = tot ? (run / tot) * 100 : null;
      }
      return { v: out, scalar: false };
    }
  }
  throw new Error(`unknown function ${fn}()`);
}

/** Units of a formula: a plain column (or an average of one) keeps its unit; anything else needs one given. */
function unitOf(
  n: QNode,
  table: AnalysisTable,
  derivedUnits: Record<string, Unit>,
  given?: Unit,
): Unit {
  if (given !== undefined) return given;
  if (n.k === "id")
    return derivedUnits[n.name] ?? table.columns.find((c) => c.key === n.name)?.unit ?? "";
  if (
    n.k === "call" &&
    ["mean", "avg", "median", "min", "max", "percentile", "sum", "weighted_mean"].includes(n.fn) &&
    n.args[0]
  )
    return unitOf(n.args[0], table, derivedUnits);
  if (n.k === "call" && (n.fn === "share" || n.fn === "cumshare" || n.fn === "pct")) return "%";
  if (n.k === "un" && n.op === "-") return unitOf(n.a, table, derivedUnits);
  if (n.k === "bin" && (n.op === "+" || n.op === "-")) {
    const a = unitOf(n.a, table, derivedUnits);
    const b = unitOf(n.b, table, derivedUnits);
    if (a === "%" && b === "%") return n.op === "-" ? "pp" : "%";
    return a === b ? a : "";
  }
  return "";
}

const UNITS: Unit[] = ["%", "pp", "₹", "₹ crore", "people", ""];
const asUnit = (u: unknown): Unit | undefined =>
  UNITS.includes(u as Unit) ? (u as Unit) : undefined;

/** Format a query value: units as elsewhere; plain numbers with sensible decimals. */
function fmtQ(v: QVal, unit: Unit): string {
  if (v === null) return "no figure";
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (typeof v === "string") return v;
  if (unit) return formatValue(v, unit);
  if (Number.isInteger(v) && Math.abs(v) >= 1000) return groupIndian(v);
  if (Number.isInteger(v)) return String(v);
  const a = Math.abs(v);
  return a >= 100 ? v.toFixed(1) : a >= 1 ? v.toFixed(2) : v.toFixed(3);
}

type Loose2 = { [k: string]: unknown };
const rowsN = (n: number, t: AnalysisTable) =>
  `${n} ${n === 1 ? t.rowsLabel.replace(/s$/, "") : t.rowsLabel}`;

function runQuery(raw: Loose2, data: AnalysisData, i: number): AnalysisStepResult | string {
  const tkey = typeof raw["table"] === "string" ? (raw["table"] as string) : "districts";
  const t = data.tables[tkey];
  if (!t) return `no table "${tkey}"`;
  const filter: Filter = {
    exclude: strList(raw["exclude"]),
    only: strList(raw["only"]),
    region: str(raw["region"]) ?? null,
    where: [],
  };
  const f = applyFilter(t, filter, [], data);
  const env: QEnv = { rows: f.rows, derived: {}, table: t, data };
  // total() sums over every row not left out with "exclude": "only" / "region" / "where" pick a group of that whole
  const whole = applyFilter(t, { ...filter, only: [], region: null }, [], data);
  env.base = { rows: whole.rows, derived: {}, table: t, data };
  const used = new Set<string>();
  const notes: string[] = [];
  const derivedUnits: Record<string, Unit> = {};

  // where
  const whereSrc = str(raw["where"]);
  if (whereSrc) {
    const node = parseExpr(whereSrc);
    idsOf(node, used);
    const keep = evalQ(node, env).v.map(truthy);
    env.rows = env.rows.filter((_, k) => keep[k]);
    notes.push(`rows kept where ${whereSrc}`);
  }
  // derive
  const derive = Array.isArray(raw["derive"]) ? (raw["derive"] as Loose2[]).slice(0, 8) : [];
  const shownDerived: { name: string; unit: Unit; src: string }[] = [];
  for (const d of derive) {
    const name = str(d["name"]);
    const src = str(d["expr"]);
    if (!name || !src || !/^[A-Za-z_][A-Za-z0-9_]*$/.test(name)) continue;
    const node = parseExpr(src);
    idsOf(node, used);
    const res = evalQ(node, env);
    env.derived[name] = res.v;
    if (res.scalar) (env.scalars ??= new Set()).add(name);
    else env.scalars?.delete(name);
    derivedUnits[name] = unitOf(node, t, derivedUnits, asUnit(d["unit"]));
    shownDerived.push({ name, unit: derivedUnits[name], src });
  }
  const label = (key: string) =>
    t.columns.find((c) => c.key === key)?.label ?? key.replace(/_/g, " ");
  const unitFor = (key: string): Unit =>
    derivedUnits[key] ?? t.columns.find((c) => c.key === key)?.unit ?? "";
  const valueOf = (key: string, k: number): QVal =>
    key in env.derived
      ? (env.derived[key]![k] ?? null)
      : key === "name" || key === "region"
        ? (env.rows[k]![key] as string)
        : num(env.rows[k]!, key);

  const title = str(raw["title"]) ?? "Query";
  const groupBy = str(raw["groupBy"]);
  const aggs = Array.isArray(raw["aggregate"]) ? (raw["aggregate"] as Loose2[]).slice(0, 8) : [];
  const order = raw["order"] === "asc" ? "asc" : "desc";
  const limit =
    typeof raw["limit"] === "number"
      ? Math.max(1, Math.min(40, Math.round(raw["limit"])))
      : undefined;
  const sortKey = str(raw["sort"]);
  const lines: string[] = [];
  let chart: ChartSpec | undefined;

  const scope = [
    f.scope,
    f.excluded.length ? `without ${f.excluded.map((r) => r.name).join(", ")}` : "",
  ]
    .filter(Boolean)
    .join("; ");

  if (aggs.length) {
    const parsed = aggs
      .map((a) => ({ name: str(a["name"]), src: str(a["expr"]), unit: asUnit(a["unit"]) }))
      .filter(
        (a): a is { name: string; src: string; unit: Unit | undefined } => !!a.name && !!a.src,
      )
      .map((a) => {
        const node = parseExpr(a.src);
        idsOf(node, used);
        return { ...a, node, u: unitOf(node, t, derivedUnits, a.unit) };
      });
    const evalGroup = (rows: TableRow[], idx: number[]) => {
      const sub: QEnv = {
        rows,
        derived: Object.fromEntries(
          Object.entries(env.derived).map(([k, v]) => [k, idx.map((j) => v[j] ?? null)]),
        ),
        table: t,
        data,
        parent: env,
        scalars: env.scalars,
      };
      return parsed.map((a) => {
        const r = evalQ(a.node, sub);
        if (!r.scalar && rows.length === 1) return r.v[0] ?? null; // one row: its own value
        if (!r.scalar)
          throw new Error(
            `aggregate "${a.name}" must reduce the rows to one value (wrap it in mean(), sum()...)`,
          );
        return r.v[0] ?? null;
      });
    };
    if (groupBy) {
      if (
        groupBy !== "region" &&
        groupBy !== "name" &&
        !(groupBy in env.derived) &&
        !t.columns.some((c) => c.key === groupBy)
      )
        return `cannot group by "${groupBy}"`;
      const keys = [...new Set(env.rows.map((_, k) => String(valueOf(groupBy, k) ?? "")))].filter(
        Boolean,
      );
      let groups = keys.map((g) => {
        const idx = env.rows
          .map((_, k) => k)
          .filter((k) => String(valueOf(groupBy, k) ?? "") === g);
        return {
          g,
          n: idx.length,
          vals: evalGroup(
            idx.map((k) => env.rows[k]!),
            idx,
          ),
        };
      });
      const si = Math.max(
        0,
        parsed.findIndex((a) => a.name === sortKey),
      );
      groups.sort((a, b) => {
        const x = a.vals[si] ?? null;
        const y = b.vals[si] ?? null;
        return isNum(x) && isNum(y) ? (order === "asc" ? x - y : y - x) : 0;
      });
      if (limit) groups = groups.slice(0, limit);
      lines.push(
        `${title}${new RegExp(`by ${groupBy}`, "i").test(title) ? "" : ` by ${groupBy}`}${scope ? ` (${scope})` : ""}: ` +
          groups
            .map(
              (g) =>
                `${g.g} (${rowsN(g.n, t)}): ${parsed.map((a, k) => `${a.name.replace(/_/g, " ")} ${fmtQ(g.vals[k] ?? null, a.u)}`).join(", ")}`,
            )
            .join("; ") +
          ".",
      );
      const ci = si;
      const a0 = parsed[ci];
      if (a0)
        chart = {
          kind: "bars",
          title: `${title}: ${a0.name.replace(/_/g, " ")}`,
          unit: a0.u,
          items: groups
            .filter((g) => isNum(g.vals[ci] ?? null))
            .map((g) => ({ label: g.g, value: g.vals[ci] as number, tone: "base" as BarTone })),
          lines: [],
          legend: [],
          source: null,
        };
    } else {
      const vals = evalGroup(
        env.rows,
        env.rows.map((_, k) => k),
      );
      lines.push(
        `${title} over ${rowsN(env.rows.length, t)}${scope ? ` (${scope})` : ""}: ` +
          parsed
            .map((a, k) => `${a.name.replace(/_/g, " ")} = ${fmtQ(vals[k] ?? null, a.u)}`)
            .join("; ") +
          ".",
      );
    }
  } else {
    // a list of rows -- unless every derived value is one number (e.g. a ratio of two lookups): say it once
    if (shownDerived.length && !sortKey && shownDerived.every((d) => env.scalars?.has(d.name))) {
      lines.push(
        `${title}: ` +
          shownDerived
            .map(
              (d) =>
                `${d.name.replace(/_/g, " ")} = ${fmtQ(env.derived[d.name]?.[0] ?? null, d.unit)}`,
            )
            .join("; ") +
          ".",
      );
      for (const d of shownDerived) notes.push(`${d.name.replace(/_/g, " ")} = ${d.src}`);
      const sources1 = [...used]
        .map(
          (k) =>
            t.columns.find((c) => c.key === k)?.source ??
            data.constants.find((c) => c.key === k)?.source,
        )
        .filter((x): x is string => !!x);
      if (sources1.length) lines[0] = `${lines[0]} ${cite(sources1)}`;
      lines.push(
        `How (the formulas the dashboard ran; describe them in words, do not quote them): ${notes.join("; ")}.`,
      );
      return { title, lines, sources: [...new Set(sources1)] };
    }
    let idx = env.rows.map((_, k) => k);
    const sk = sortKey ?? shownDerived[0]?.name;
    if (sk) {
      idx = idx
        .filter((k) => valueOf(sk, k) !== null)
        .sort((a, b) => {
          const x = valueOf(sk, a);
          const y = valueOf(sk, b);
          return isNum(x) && isNum(y)
            ? order === "asc"
              ? x - y
              : y - x
            : String(x).localeCompare(String(y));
        });
    }
    const total = idx.length;
    if (limit) idx = idx.slice(0, limit);
    const show = (Array.isArray(raw["show"]) ? strList(raw["show"]) : []).filter(
      (k) => k in env.derived || t.columns.some((c) => c.key === k),
    );
    const cols = [
      ...new Set([...(sk ? [sk] : []), ...shownDerived.map((d) => d.name), ...show]),
    ].slice(0, 5);
    cols.forEach((c) => used.add(c));
    lines.push(
      `${title}${scope ? ` (${scope})` : ""}: ${rowsN(total, t)}${limit && total > idx.length ? `, first ${idx.length} shown` : ""}${sk ? `, sorted by ${label(sk)} (${order === "asc" ? "lowest" : "highest"} first)` : ""}.`,
    );
    idx.forEach((k, r) =>
      lines.push(
        `${r + 1}. ${env.rows[k]!.name}: ${cols.map((c) => `${label(c)} ${fmtQ(valueOf(c, k), unitFor(c))}`).join(", ")}`,
      ),
    );
    const ck = (str((raw["chart"] as Loose2 | undefined)?.["y"]) ?? sk ?? cols[0]) as
      string | undefined;
    const kind = str((raw["chart"] as Loose2 | undefined)?.["kind"]);
    const xk = str((raw["chart"] as Loose2 | undefined)?.["x"]);
    if (kind === "scatter" && xk && ck) {
      const pts = idx
        .map((k) => ({ label: env.rows[k]!.name, x: valueOf(xk, k), y: valueOf(ck, k) }))
        .filter((p): p is { label: string; x: number; y: number } => isNum(p.x) && isNum(p.y))
        .map((p) => ({ ...p, tone: "base" as BarTone }));
      if (pts.length >= 3)
        chart = {
          kind: "scatter",
          title,
          x: { label: label(xk), unit: unitFor(xk) },
          y: { label: label(ck), unit: unitFor(ck) },
          points: pts,
          sources: [],
        };
    } else if (kind !== "none" && ck) {
      const items = idx
        .map((k) => ({ label: env.rows[k]!.name, value: valueOf(ck, k), tone: "base" as BarTone }))
        .filter((it): it is { label: string; value: number; tone: BarTone } => isNum(it.value));
      if (items.length >= 2 && items.every((it) => it.value >= 0))
        chart = {
          kind: "bars",
          title: title.toLowerCase().includes(label(ck).toLowerCase())
            ? title
            : `${title}: ${label(ck)}`,
          unit: unitFor(ck),
          items,
          lines: [],
          legend: [],
          source: null,
        };
    }
  }
  for (const d of shownDerived) notes.push(`${d.name.replace(/_/g, " ")} = ${d.src}`);
  const sources = [...used]
    .map(
      (k) =>
        t.columns.find((c) => c.key === k)?.source ??
        data.constants.find((c) => c.key === k)?.source,
    )
    .filter((x): x is string => !!x);
  const src = cite(sources);
  if (src) lines[0] = `${lines[0]} ${src}`;
  if (notes.length)
    lines.push(
      `How (the formulas the dashboard ran; describe them in words, do not quote them): ${notes.join("; ")}.`,
    );
  if (f.unknown.length) lines.push(`Not found in the data: ${f.unknown.join(", ")}.`);
  const missing = [...used]
    .filter((k) => t.columns.some((c) => c.key === k))
    .flatMap((k) => f.rows.filter((r) => num(r, k) === null).map((r) => r.name));
  if (missing.length)
    lines.push(
      `No figure for: ${[...new Set(missing)].join(", ")} (left out of sums and averages).`,
    );
  if (chart && "source" in chart) chart.source = sources[0] ?? null;
  if (chart && chart.kind === "scatter") chart.sources = [...new Set(sources)];
  void i;
  return { title, lines, chart, sources: [...new Set(sources)] };
}

/** Run a parsed plan. Steps that are invalid are skipped (and listed), never thrown. */
export function runAnalysis(plan: { steps: unknown[] }, data: AnalysisData): AnalysisResult | null {
  const ctx: Ctx = { data, stats: {} };
  const steps: AnalysisStepResult[] = [];
  const skipped: string[] = [];
  plan.steps.forEach((raw, i) => {
    if (raw && typeof raw === "object" && (raw as { op?: unknown }).op === "query") {
      try {
        const r = runQuery(raw as Loose2, data, i);
        if (typeof r === "string") skipped.push(`step ${i + 1} (query): ${r}`);
        else steps.push(r);
      } catch (err) {
        skipped.push(`step ${i + 1} (query): ${err instanceof Error ? err.message : "failed"}`);
      }
      return;
    }
    const step = normStep(raw, i);
    if (typeof step === "string") {
      skipped.push(step);
      return;
    }
    try {
      const r = runStep(step, ctx);
      if (typeof r === "string") skipped.push(`step ${i + 1} (${step.op}): ${r}`);
      else steps.push(r);
    } catch (err) {
      skipped.push(`step ${i + 1} (${step.op}): ${err instanceof Error ? err.message : "failed"}`);
    }
  });
  if (!steps.length) return null;
  // A count over the same table, column and filters as an earlier summary shows every bar again, plus the
  // threshold: keep only the count's chart.
  for (let i = 0; i < steps.length - 1; i++) {
    const a = steps[i]!;
    const dup = a.key && steps.slice(i + 1).some((s) => s.key === `count:${a.key}`);
    if (dup) steps[i] = { ...a, chart: undefined };
  }
  const sourceIds = [...new Set(steps.flatMap((s) => s.sources))];
  const charts = steps.filter((s) => s.chart).length;
  const chartNote = charts
    ? ` The dashboard shows ${charts === 1 ? "a chart" : `${charts} charts`} of these results directly under your answer: never say you cannot make or show a chart; you may refer to "the chart below".`
    : "";
  const block = [
    `COMPUTED ANALYSIS (calculated exactly by the dashboard from the official tables, not by you). Quote these figures exactly as written, with the source ids given, and say briefly how each was worked out (for example "a simple average of the 30 districts"). Do not calculate anything else yourself.${chartNote}`,
    ...steps.flatMap((s, i) => [`${i + 1}. ${s.title}`, ...s.lines.map((l) => `- ${l}`)]),
    ...(skipped.length ? [`Could not be computed: ${skipped.join("; ")}.`] : []),
  ].join("\n");
  return { steps, skipped, block, sourceIds };
}

/** Words that suggest a question needs figures worked out (gates the extra planner call). */
export const ANALYTIC_QUESTION =
  /\b(average|mean|median|exclud\w*|without|remov\w*|except|leav(e|ing) out|how many|count|number of|rank\w*|top \d+|bottom \d+|highest|lowest|correlat\w*|relationship|related|compare|comparison|versus|vs\.?|ratio|times (higher|lower|more|less)|gap|difference|percent(age)?|share|total|sum|distribution|spread|outliers?|skew\w*|trend|grew|growth|chart|graph|plot|diagram|visuali[sz]\w*|above|below|more than|less than|fall (under|below|above)|weighted|by region|per region|contribut\w*|account(s|ed)? for|proportion|fraction|percentile|increase\w*|decrease\w*|change\w*|fell|rose|drop\w*|ratio|divided|multipl\w*|formula|calculate|compute|work out)\b/i;

/** A short reply that continues the previous calculation ("and without Udupi?", "what about stunting?"). */
const FOLLOW_UP =
  /^\s*(and|but|what about|how about|now|also|same|then|instead|only|just|excluding|without|with|plus|compare|vs\.?|versus)\b/i;

/** Whether a question should go to the planner first (one extra Worker call). */
export function wantsAnalysis(question: string, previousQuestion: string): boolean {
  if (ANALYTIC_QUESTION.test(question)) return true;
  return (
    question.length < 80 && FOLLOW_UP.test(question) && ANALYTIC_QUESTION.test(previousQuestion)
  );
}

/** What the planner is told about the data: tables, columns, names, constants. */
export function plannerContext(
  data: AnalysisData,
  useCase: string | undefined,
  focus: string | null,
): string {
  const L = [
    `Current use case on screen: ${useCase ?? "dropout"}${focus ? `; the map is focused on ${focus}` : ""}.`,
    "TABLES",
  ];
  for (const [key, t] of Object.entries(data.tables)) {
    L.push(`table "${key}": ${t.label}. Rows: ${t.rows.map((r) => r.name).join(", ")}.`);
    for (const c of t.columns)
      L.push(
        `  column "${c.key}": ${c.label} (${c.unit || "number"})${c.weighted ? '; supports a population-weighted figure (stat "weighted")' : ""}${c.note ? `. ${c.note}` : ""}`,
      );
    if (t.historyColumn)
      L.push(
        `  yearly history for op "trend": ${t.historyColumn.label}, years ${Object.keys(t.historyColumn.state).sort()[0]} to ${Object.keys(t.historyColumn.state).sort().slice(-1)[0]}; items may include "Karnataka".`,
      );
    if (t.rows.some((r) => r.region))
      L.push(`  regions: ${[...new Set(t.rows.map((r) => r.region))].join(", ")}`);
  }
  L.push("CONSTANTS");
  for (const c of data.constants) L.push(`  "${c.key}": ${c.label} (${c.unit})`);
  return L.join("\n");
}
