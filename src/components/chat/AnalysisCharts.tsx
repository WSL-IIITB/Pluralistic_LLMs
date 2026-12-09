/**
 * Charts for the chat's computed analysis (src/lib/worldview/analysis.ts). Each chart is derived by the
 * dashboard from the operation it ran, never drawn from model text. Plain HTML/SVG, no chart library.
 *
 * Colours (validated with the dataviz palette checker, light and dark): series teal/orange/violet/ochre;
 * "left out" bars are a hatched neutral. Text stays in the text inks; every chart has hover values and the
 * figures are also listed under "How this was worked out".
 */

import { useCallback, useMemo, useRef, useState } from "react";

import {
  formatValue,
  type AnalysisResult,
  type BarChartSpec,
  type BarTone,
  type ChartSpec,
  type LineChartSpec,
  type ScatterChartSpec,
  type Unit,
} from "@/lib/worldview";

const TONE_CLASS: Record<BarTone, string> = {
  base: "bg-[#009689] dark:bg-[#14a596]",
  highlight: "bg-[#f54900] dark:bg-[#f0602a]",
  excluded: "hatched bg-muted-foreground/25",
  reference: "bg-muted-foreground/45",
};

/** Width of an element, so SVG charts draw at 1:1 and their text stays readable in a narrow chat. */
function useWidth(): [(el: HTMLDivElement | null) => void, number] {
  const [w, setW] = useState(0);
  const observer = useRef<ResizeObserver | null>(null);
  const ref = useCallback((el: HTMLDivElement | null) => {
    observer.current?.disconnect();
    observer.current = null;
    if (!el) return;
    setW(el.clientWidth);
    observer.current = new ResizeObserver(([e]) => {
      if (e) setW(Math.round(e.contentRect.width));
    });
    observer.current.observe(el);
  }, []);
  return [ref, w];
}

/** Chart size from the container width (drawn 1:1, so 10px text stays 10px). */
function chartSize(width: number): { W: number; H: number } {
  const W = Math.max(240, width || 320);
  return { W, H: Math.round(Math.min(260, Math.max(190, W * 0.62))) };
}
const SERIES = [
  "stroke-[#009689] dark:stroke-[#14a596]",
  "stroke-[#f54900] dark:stroke-[#f0602a]",
  "stroke-[#6d5bd0] dark:stroke-[#8f7cf0]",
  "stroke-[#a07400] dark:stroke-[#b8891a]",
];
const SERIES_FILL = [
  "fill-[#009689] dark:fill-[#14a596]",
  "fill-[#f54900] dark:fill-[#f0602a]",
  "fill-[#6d5bd0] dark:fill-[#8f7cf0]",
  "fill-[#a07400] dark:fill-[#b8891a]",
];
const SERIES_BG = [
  "bg-[#009689] dark:bg-[#14a596]",
  "bg-[#f54900] dark:bg-[#f0602a]",
  "bg-[#6d5bd0] dark:bg-[#8f7cf0]",
  "bg-[#a07400] dark:bg-[#b8891a]",
];

/** Short axis tick: ₹8.6L, 37%, 1.2 Cr. */
function tick(v: number, unit: Unit): string {
  if (v === 0) return unit === "₹" || unit === "₹ crore" ? "₹0" : unit === "%" ? "0%" : "0";
  if (unit === "₹")
    return v >= 1e5 ? `₹${(v / 1e5).toFixed(v >= 1e6 ? 0 : 1)}L` : `₹${Math.round(v / 1e3)}k`;
  if (unit === "%") return `${Math.round(v)}%`;
  if (unit === "pp") return `${Math.round(v * 10) / 10} pp`;
  if (unit === "₹ crore") return `₹${(v / 1e5).toFixed(1)}L cr`;
  if (unit === "people") return v >= 1e5 ? `${(v / 1e5).toFixed(0)}L` : String(Math.round(v));
  return String(Math.round(v * 100) / 100);
}

function niceMax(v: number): number {
  if (v <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(v));
  const n = v / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
}

/** Round tick values covering [lo, hi] with about `n` steps of 1, 2, 2.5 or 5 x 10^k. */
function niceTicks(lo: number, hi: number, n: number): number[] {
  const span = hi - lo || Math.abs(hi) || 1;
  const raw = span / n;
  const p = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * p).find((st) => st >= raw) ?? 10 * p;
  const start = Math.floor(lo / step) * step;
  const out: number[] = [];
  for (let v = start; v < hi + step * 0.999; v += step) out.push(Math.round(v / step) * step);
  return out.length > 1 ? out : [start, start + step];
}

function Legend({ items }: { items: { label: string; swatch: string }[] }) {
  if (items.length < 2) return null;
  return (
    <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-1 text-[10.5px] text-muted-foreground">
      {items.map((it) => (
        <span key={it.label} className="inline-flex items-center gap-1.5">
          <span className={`size-2.5 rounded-[3px] ${it.swatch}`} aria-hidden />
          {it.label}
        </span>
      ))}
    </div>
  );
}

function BarChart({ spec }: { spec: BarChartSpec }) {
  const [hover, setHover] = useState<number | null>(null);
  // Left-out bars don't set the scale (a left-out outlier would squash the rest); they are cut at the edge.
  const scaled = spec.items.filter((i) => i.tone !== "excluded");
  const max = niceMax(
    Math.max(
      ...(scaled.length ? scaled : spec.items).map((i) => i.value),
      ...spec.lines.map((l) => l.value),
    ),
  );
  const frac = (v: number) => Math.max(0, Math.min(1, v / max));
  const pos = (v: number) => `${frac(v) * 100}%`;
  const many = spec.items.length > 14;
  return (
    <div>
      <div className="relative">
        {/* reference lines span the bar column only */}
        <div className="pointer-events-none absolute inset-y-0 right-14 left-[7.5rem]">
          {spec.lines.map((l, i) => {
            const right = frac(l.value) > 0.5;
            return (
              <div
                key={l.label}
                className="absolute inset-y-0 border-l border-dashed border-foreground/55"
                style={{ left: pos(l.value) }}
              >
                <span
                  className={`absolute max-w-[13rem] truncate rounded bg-background/85 px-1 text-[9.5px] leading-tight whitespace-nowrap text-foreground/80 ${right ? "right-1" : "left-1"}`}
                  style={{ top: `${i * 13 - 2}px` }}
                  title={`${l.label} ${formatValue(l.value, spec.unit)}`}
                >
                  {l.label} {formatValue(l.value, spec.unit)}
                </span>
              </div>
            );
          })}
        </div>
        <ul
          className={`space-y-[2px] ${spec.lines.length ? "pt-[calc(13px*var(--n))]" : ""}`}
          style={{ ["--n" as string]: spec.lines.length }}
        >
          {spec.items.map((it, i) => {
            const showValue =
              !many || hover === i || it.tone !== "base" || i === 0 || i === spec.items.length - 1;
            return (
              <li
                key={`${it.label}-${i}`}
                className={`flex items-center gap-2 rounded-sm text-[10.5px] ${hover === i ? "bg-foreground/5" : ""}`}
                onMouseEnter={() => setHover(i)}
                onMouseLeave={() => setHover(null)}
                title={`${it.label}: ${formatValue(it.value, spec.unit)}`}
              >
                <span className="w-[7rem] shrink-0 truncate text-right text-muted-foreground">
                  {it.label}
                </span>
                <span className="relative h-3 flex-1">
                  <span
                    className={`absolute inset-y-0 left-0 rounded-r-[4px] ${TONE_CLASS[it.tone]}`}
                    style={{ width: pos(it.value) }}
                  />
                  {it.value > max && (
                    // off the scale: two slashes mark the cut
                    <span
                      className="absolute inset-y-0 right-1.5 w-2 -skew-x-[20deg] border-x-2 border-background"
                      aria-hidden
                    />
                  )}
                </span>
                <span className="w-12 shrink-0 text-[10px] tabular-nums text-foreground/80">
                  {showValue ? tick(it.value, spec.unit) : ""}
                </span>
              </li>
            );
          })}
        </ul>
      </div>
      <Legend items={spec.legend.map((l) => ({ label: l.label, swatch: TONE_CLASS[l.tone] }))} />
    </div>
  );
}

const PAD = { l: 46, r: 12, t: 10, b: 34 };

function ScatterChart({ spec }: { spec: ScatterChartSpec }) {
  const [hover, setHover] = useState<number | null>(null);
  const [box, width] = useWidth();
  const { W, H } = chartSize(width);
  const xs = spec.points.map((p) => p.x);
  const ys = spec.points.map((p) => p.y);
  const x0 = Math.min(...xs);
  const x1 = Math.max(...xs);
  const xt = niceTicks(x0, x1, 4);
  const yt = niceTicks(0, Math.max(...ys), 5);
  const xa = xt[0]!;
  const xb = xt[xt.length - 1]!;
  const y0 = 0;
  const y1 = yt[yt.length - 1]!;
  const sx = (v: number) => PAD.l + ((v - xa) / (xb - xa || 1)) * (W - PAD.l - PAD.r);
  const sy = (v: number) => H - PAD.b - ((v - y0) / (y1 - y0 || 1)) * (H - PAD.t - PAD.b);
  // least-squares line, to show the direction
  const n = xs.length;
  const mx = xs.reduce((a, b) => a + b, 0) / n;
  const my = ys.reduce((a, b) => a + b, 0) / n;
  const slope =
    xs.reduce((a, x, i) => a + (x - mx) * (ys[i]! - my), 0) /
    xs.reduce((a, x) => a + (x - mx) ** 2, 0);
  const h = hover !== null ? spec.points[hover] : null;
  return (
    <div ref={box} className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={spec.title}>
        {yt.map((v) => (
          <g key={v}>
            <line
              x1={PAD.l}
              x2={W - PAD.r}
              y1={sy(v)}
              y2={sy(v)}
              className="stroke-foreground/10"
            />
            <text
              x={PAD.l - 6}
              y={sy(v) + 3}
              textAnchor="end"
              className="fill-muted-foreground text-[9.5px]"
            >
              {tick(v, spec.y.unit)}
            </text>
          </g>
        ))}
        {xt.map((v) => (
          <text
            key={v}
            x={sx(v)}
            y={H - PAD.b + 13}
            textAnchor="middle"
            className="fill-muted-foreground text-[9.5px]"
          >
            {tick(v, spec.x.unit)}
          </text>
        ))}
        <text
          x={(PAD.l + W - PAD.r) / 2}
          y={H - 4}
          textAnchor="middle"
          className="fill-muted-foreground text-[10px]"
        >
          {spec.x.label}
        </text>
        <text
          transform={`translate(11 ${(PAD.t + H - PAD.b) / 2}) rotate(-90)`}
          textAnchor="middle"
          className="fill-muted-foreground text-[10px]"
        >
          {spec.y.label}
        </text>
        {Number.isFinite(slope) && (
          <line
            x1={sx(x0)}
            x2={sx(x1)}
            y1={sy(my + slope * (x0 - mx))}
            y2={sy(my + slope * (x1 - mx))}
            className="stroke-foreground/40"
            strokeDasharray="4 3"
          />
        )}
        {spec.points.map((p, i) => (
          <g key={p.label} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
            <circle cx={sx(p.x)} cy={sy(p.y)} r={11} className="fill-transparent" />
            <circle
              cx={sx(p.x)}
              cy={sy(p.y)}
              r={hover === i ? 5.5 : 4.5}
              className={`${SERIES_FILL[0]} stroke-background`}
              strokeWidth={2}
            />
          </g>
        ))}
      </svg>
      {h && (
        <div
          className="pointer-events-none absolute rounded-md border border-panel-border bg-background/95 px-2 py-1 text-[10.5px] shadow"
          style={{
            left: `${(sx(h.x) / W) * 100}%`,
            top: `${(sy(h.y) / H) * 100}%`,
            transform: "translate(-50%, -120%)",
          }}
        >
          <div className="font-medium text-foreground">{h.label}</div>
          <div className="text-muted-foreground tabular-nums">
            {formatValue(h.x, spec.x.unit)} · {formatValue(h.y, spec.y.unit)}
          </div>
        </div>
      )}
    </div>
  );
}

function LineChart({ spec }: { spec: LineChartSpec }) {
  const [hover, setHover] = useState<number | null>(null);
  const [box, width] = useWidth();
  const { W, H } = chartSize(width);
  const years = useMemo(
    () => [...new Set(spec.series.flatMap((s) => s.points.map((p) => p.x)))].sort(),
    [spec],
  );
  const yt = niceTicks(0, Math.max(...spec.series.flatMap((s) => s.points.map((p) => p.y))), 5);
  const y1 = yt[yt.length - 1]!;
  const sx = (i: number) =>
    PAD.l + (years.length < 2 ? 0 : (i / (years.length - 1)) * (W - PAD.l - PAD.r));
  const sy = (v: number) => H - PAD.b - (v / y1) * (H - PAD.t - PAD.b);
  const every = Math.max(1, Math.ceil(years.length / Math.max(3, Math.floor(W / 70))));
  // ticks every `every` years plus the last year, dropping a tick that would crowd the last one
  const shown = new Set(
    years
      .map((_, i) => i)
      .filter(
        (i) => i === years.length - 1 || (i % every === 0 && years.length - 1 - i >= every * 0.75),
      ),
  );
  const series = spec.series.slice(0, SERIES.length);
  return (
    <div ref={box} className="relative">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full"
        role="img"
        aria-label={spec.title}
        onMouseLeave={() => setHover(null)}
        onMouseMove={(e) => {
          const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
          const x = ((e.clientX - r.left) / r.width) * W;
          const i = Math.round(((x - PAD.l) / (W - PAD.l - PAD.r)) * (years.length - 1));
          setHover(Math.max(0, Math.min(years.length - 1, i)));
        }}
      >
        {yt.map((v) => (
          <g key={v}>
            <line
              x1={PAD.l}
              x2={W - PAD.r}
              y1={sy(v)}
              y2={sy(v)}
              className="stroke-foreground/10"
            />
            <text
              x={PAD.l - 6}
              y={sy(v) + 3}
              textAnchor="end"
              className="fill-muted-foreground text-[9.5px]"
            >
              {tick(v, spec.unit)}
            </text>
          </g>
        ))}
        {years.map((y, i) =>
          shown.has(i) ? (
            <text
              key={y}
              x={sx(i)}
              y={H - PAD.b + 13}
              textAnchor={i === 0 ? "start" : i === years.length - 1 ? "end" : "middle"}
              className="fill-muted-foreground text-[9.5px]"
            >
              {y}
            </text>
          ) : null,
        )}
        {hover !== null && (
          <line
            x1={sx(hover)}
            x2={sx(hover)}
            y1={PAD.t}
            y2={H - PAD.b}
            className="stroke-foreground/30"
          />
        )}
        {series.map((s, k) => (
          <polyline
            key={s.label}
            fill="none"
            strokeWidth={2}
            strokeLinejoin="round"
            className={SERIES[k]}
            points={s.points.map((p) => `${sx(years.indexOf(p.x))},${sy(p.y)}`).join(" ")}
          />
        ))}
        {hover !== null &&
          series.map((s, k) => {
            const p = s.points.find((q) => q.x === years[hover]);
            return p ? (
              <circle
                key={s.label}
                cx={sx(hover)}
                cy={sy(p.y)}
                r={4}
                className={`${SERIES_FILL[k]} stroke-background`}
                strokeWidth={2}
              />
            ) : null;
          })}
      </svg>
      {hover !== null && (
        <div
          className="pointer-events-none absolute top-1 whitespace-nowrap rounded-md border border-panel-border bg-background/95 px-2 py-1 text-[10.5px] shadow"
          style={{
            left: `${(sx(hover) / W) * 100}%`,
            transform: hover > years.length / 2 ? "translateX(-105%)" : "translateX(5%)",
          }}
        >
          <div className="font-medium text-foreground">{years[hover]}</div>
          {series.map((s, k) => {
            const p = s.points.find((q) => q.x === years[hover]);
            return p ? (
              <div
                key={s.label}
                className="flex items-center gap-1.5 text-muted-foreground tabular-nums"
              >
                <span className={`size-2 rounded-full ${SERIES_BG[k]}`} aria-hidden />
                {s.label}: {formatValue(p.y, spec.unit)}
              </div>
            ) : null;
          })}
        </div>
      )}
      <Legend items={series.map((s, k) => ({ label: s.label, swatch: SERIES_BG[k]! }))} />
    </div>
  );
}

function Chart({ spec }: { spec: ChartSpec }) {
  return (
    <figure className="overflow-hidden rounded-lg border border-panel-border bg-background/60 px-3 py-2.5">
      <figcaption className="mb-2 text-[11.5px] font-medium leading-snug text-foreground">
        {spec.title}
      </figcaption>
      {spec.kind === "bars" ? (
        <BarChart spec={spec} />
      ) : spec.kind === "scatter" ? (
        <ScatterChart spec={spec} />
      ) : (
        <LineChart spec={spec} />
      )}
    </figure>
  );
}

/** The computed figures and charts shown with an answer. */
export function AnalysisView({
  analysis,
  renderLine,
}: {
  analysis: AnalysisResult;
  renderLine: (text: string) => React.ReactNode;
}) {
  const charts = analysis.steps.map((s) => s.chart).filter((c): c is ChartSpec => !!c);
  return (
    <div className="mt-3 space-y-2">
      {charts.map((c, i) => (
        <Chart key={i} spec={c} />
      ))}
      <details className="rounded-lg border border-panel-border bg-background/40 px-3 py-2 text-[11.5px]">
        <summary className="cursor-pointer font-medium text-foreground/90 select-none">
          How this was worked out
        </summary>
        <p className="mt-1.5 text-[11px] text-muted-foreground">
          The dashboard computed these figures exactly from the official tables; the model only
          chose the calculation and wrote the answer around the results.
        </p>
        <ol className="mt-1.5 list-decimal space-y-1.5 pl-4 text-muted-foreground">
          {analysis.steps.map((s, i) => (
            <li key={i}>
              <span className="font-medium text-foreground/85">{s.title}</span>
              <ul className="mt-0.5 space-y-0.5">
                {s.lines.map((l, j) => (
                  <li key={j} className="leading-snug">
                    {renderLine(l)}
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ol>
        {analysis.skipped.length > 0 && (
          <p className="mt-1.5 text-[11px] text-amber-800 dark:text-amber-300/90">
            Could not compute: {analysis.skipped.join("; ")}.
          </p>
        )}
      </details>
    </div>
  );
}
