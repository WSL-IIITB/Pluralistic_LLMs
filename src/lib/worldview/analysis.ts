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

export type Unit = "%" | "₹" | "₹ crore" | "people" | "";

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
  const start = text.indexOf("{");
  const end = text.lastIndexOf("}");
  if (start < 0 || end <= start) return null;
  try {
    const obj = JSON.parse(text.slice(start, end + 1)) as { analysis?: unknown };
    const a = obj.analysis as { steps?: unknown } | null | undefined;
    if (!a || !Array.isArray(a.steps) || a.steps.length === 0) return null;
    return { steps: a.steps.slice(0, MAX_STEPS) };
  } catch {
    return null;
  }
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

/** Run a parsed plan. Steps that are invalid are skipped (and listed), never thrown. */
export function runAnalysis(plan: { steps: unknown[] }, data: AnalysisData): AnalysisResult | null {
  const ctx: Ctx = { data, stats: {} };
  const steps: AnalysisStepResult[] = [];
  const skipped: string[] = [];
  plan.steps.forEach((raw, i) => {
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
  /\b(average|mean|median|exclud\w*|without|remov\w*|except|leav(e|ing) out|how many|count|number of|rank\w*|top \d+|bottom \d+|highest|lowest|correlat\w*|relationship|related|compare|comparison|versus|vs\.?|ratio|times (higher|lower|more|less)|gap|difference|percent(age)?|share|total|sum|distribution|spread|outliers?|skew\w*|trend|grew|growth|chart|graph|plot|diagram|visuali[sz]\w*|above|below|more than|less than|fall (under|below|above)|weighted|by region|per region)\b/i;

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
