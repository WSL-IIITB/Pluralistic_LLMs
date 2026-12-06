/**
 * Views for the "District Income Gap" use case: official district income (Economic Survey of Karnataka 2025-26) and
 * district poverty (NITI Aayog, National MPI 2023) -- the home view, one district, and one region. Every number comes
 * from public/data/district-income.json (or /api/district-income); there is no media research or analysis run for
 * this use case.
 */

import { useEffect, useMemo, useState } from "react";

import { KeyFindingsCard } from "@/components/dashboard/KeyFindings";
import { IncomeIntro } from "@/components/dashboard/UseCaseIntro";
import { DistrictMochaProfile } from "@/components/district/DistrictMochaProfile";
import {
  IncomeMedia,
  IncomeOnTheGround,
  IncomeReasonsStatewide,
} from "@/components/income/IncomeResearchViews";
import {
  allIncomeRecords,
  buildIncomeKeyFindings,
  incomeName,
  lakh,
  polygonIncome,
  rupees,
  useAllIncomeResearch,
  useDistrictIncome,
  useExplorerStore,
  usePersonaLibrary,
  type DistrictIncomeData,
  type IncomeDistrict,
} from "@/lib/worldview";

// Categorical slots 1-3 of the validated chart palette (light / dark steps); they pass every pair in both modes.
const SERIES = [
  "bg-[#257de0] dark:bg-[#338ced]",
  "bg-[#f47230] dark:bg-[#e76624]",
  "bg-[#00b894] dark:bg-[#00a888]",
];
const STROKE = ["stroke-[#257de0] dark:stroke-[#338ced]", "stroke-[#f47230] dark:stroke-[#e76624]"];

function useNames(): Record<string, string> {
  const districts = usePersonaLibrary((s) => s.districts);
  const load = usePersonaLibrary((s) => s.load);
  useEffect(() => {
    void load();
  }, [load]);
  return useMemo(
    () => Object.fromEntries(districts.map((d) => [d.districtId, d.name])),
    [districts],
  );
}

function useRegionOf(): (districtId: string) => string {
  const districts = usePersonaLibrary((s) => s.districts);
  return useMemo(() => {
    const m = Object.fromEntries(districts.map((d) => [d.districtId, d.regionId]));
    return (id: string) => m[id] ?? "";
  }, [districts]);
}

function Loading({ data }: { data: DistrictIncomeData | null | undefined }) {
  return (
    <p className="py-8 text-center text-[13px] text-muted-foreground">
      {data === null ? "The district income data could not be loaded." : "Loading district income…"}
    </p>
  );
}

function Stat({ value, label }: { value: string; label: string }) {
  return (
    <div className="rounded-xl border border-panel-border bg-secondary/40 px-3 py-2.5">
      <p className="text-[19px] leading-none font-semibold tabular-nums text-foreground">{value}</p>
      <p className="mt-1 text-[10px] tracking-wide text-muted-foreground uppercase">{label}</p>
    </div>
  );
}

const ordinal = (n: number) => {
  const s = ["th", "st", "nd", "rd"];
  const v = n % 100;
  return `${n}${s[(v - 20) % 10] ?? s[v] ?? s[0]}`;
};

// ── Charts ────────────────────────────────────────────────────────────────────

/**
 * Per capita income relative to the state average, over time (state average = 1). One axis, thin lines, a reference
 * line at 1, direct labels at the line ends, and a crosshair that reads out every series for the nearest year.
 */
function RelativeChart({
  series,
  state,
}: {
  series: { label: string; history: Record<string, number> }[];
  state: Record<string, number>;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const years = Object.keys(state).filter((y) => series.some((s) => s.history[y] != null));
  const x0 = (y: string) => Number(y.slice(0, 4));
  const pts = series.map((s) =>
    years.filter((y) => s.history[y] != null).map((y) => ({ y, v: s.history[y]! / state[y]! })),
  );
  const maxV = Math.max(1.2, ...pts.flat().map((p) => p.v));
  const W = 560;
  const H = 210;
  const L = 34;
  const R = 92;
  const T = 10;
  const B = 24;
  const first = x0(years[0]!);
  const last = x0(years[years.length - 1]!);
  const sx = (y: string) => L + ((x0(y) - first) / Math.max(1, last - first)) * (W - L - R);
  const sy = (v: number) => T + (1 - v / maxV) * (H - T - B);
  const ticks = [0, 1, 2, 3].filter((t) => t <= maxV);
  const tickYears = [
    ...new Set([years[0]!, ...years.filter((y) => x0(y) % 10 === 0), years[years.length - 1]!]),
  ].filter((y, i, a) => i === 0 || x0(y) - x0(a[i - 1]!) >= 4); // keep labels apart
  const hy = hover != null ? years[hover] : null;

  return (
    <div className="relative">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full"
        role="img"
        aria-label={`Per capita income relative to the Karnataka average, ${years[0]} to ${years[years.length - 1]}`}
        onMouseLeave={() => setHover(null)}
        onMouseMove={(e) => {
          const rect = e.currentTarget.getBoundingClientRect();
          const px = ((e.clientX - rect.left) / rect.width) * W;
          let best = 0;
          years.forEach((y, i) => {
            if (Math.abs(sx(y) - px) < Math.abs(sx(years[best]!) - px)) best = i;
          });
          setHover(best);
        }}
      >
        {ticks.map((t) => (
          <g key={t}>
            <line
              x1={L}
              x2={W - R}
              y1={sy(t)}
              y2={sy(t)}
              className={t === 1 ? "stroke-foreground/45" : "stroke-border"}
              strokeDasharray={t === 1 ? "4 3" : undefined}
              strokeWidth={1}
            />
            <text
              x={L - 6}
              y={sy(t) + 3.5}
              textAnchor="end"
              className="fill-muted-foreground text-[10px]"
            >
              {t === 0 ? "0" : `${t}×`}
            </text>
          </g>
        ))}
        <text x={W - R + 4} y={sy(1) + 3.5} className="fill-muted-foreground text-[10px]">
          state average
        </text>
        {tickYears.map((y) => (
          <text
            key={y}
            x={sx(y)}
            y={H - 6}
            textAnchor="middle"
            className="fill-muted-foreground text-[10px]"
          >
            {y.slice(0, 4)}
          </text>
        ))}
        {pts.map((p, i) => (
          <g key={series[i]!.label}>
            <polyline
              points={p.map((q) => `${sx(q.y)},${sy(q.v)}`).join(" ")}
              fill="none"
              strokeWidth={2}
              strokeLinejoin="round"
              strokeLinecap="round"
              className={STROKE[i % STROKE.length]}
            />
            {p.length > 0 && (
              <text
                x={sx(p[p.length - 1]!.y) + 6}
                y={sy(p[p.length - 1]!.v) + (i === 0 ? -2 : 10)}
                className="fill-foreground text-[10.5px] font-medium"
              >
                {series[i]!.label}
              </text>
            )}
          </g>
        ))}
        {hy && (
          <g>
            <line
              x1={sx(hy)}
              x2={sx(hy)}
              y1={T}
              y2={H - B}
              className="stroke-foreground/30"
              strokeWidth={1}
            />
            {pts.map((p, i) => {
              const q = p.find((z) => z.y === hy);
              return q ? (
                <circle
                  key={i}
                  cx={sx(hy)}
                  cy={sy(q.v)}
                  r={4}
                  strokeWidth={2}
                  className={`fill-background ${STROKE[i % STROKE.length]}`}
                />
              ) : null;
            })}
          </g>
        )}
      </svg>
      {hy && (
        <div
          className="pointer-events-none absolute top-1 rounded-lg border border-panel-border bg-popover px-2.5 py-1.5 text-[11px] shadow-md"
          style={{ left: `${Math.min(70, (sx(hy) / W) * 100)}%` }}
        >
          <p className="font-medium text-foreground">{hy}</p>
          {series.map((s, i) =>
            s.history[hy] != null ? (
              <p key={s.label} className="flex items-center gap-1.5 text-muted-foreground">
                <span className={`inline-block size-2 rounded-full ${SERIES[i % SERIES.length]}`} />
                {s.label}:{" "}
                <span className="text-foreground tabular-nums">{rupees(s.history[hy]!)}</span> (
                {(s.history[hy]! / state[hy]!).toFixed(2)}×)
              </p>
            ) : null,
          )}
          <p className="text-muted-foreground">
            State average:{" "}
            <span className="text-foreground tabular-nums">{rupees(state[hy]!)}</span>
          </p>
        </div>
      )}
      {series.length > 1 && (
        <div className="mt-1 flex flex-wrap gap-3 text-[11px] text-muted-foreground">
          {series.map((s, i) => (
            <span key={s.label} className="flex items-center gap-1.5">
              <span className={`inline-block h-0.5 w-4 rounded ${SERIES[i % SERIES.length]}`} />
              {s.label}
            </span>
          ))}
          <span className="flex items-center gap-1.5">
            <span className="inline-block w-4 border-t border-dashed border-foreground/45" />
            Karnataka average
          </span>
        </div>
      )}
    </div>
  );
}

/** The district's own economy by sector, one bar split three ways, labelled. */
function SectorBar({
  sectors,
}: {
  sectors: { agriculture: number; industry: number; services: number };
}) {
  const parts = [
    { label: "Agriculture", v: sectors.agriculture },
    { label: "Industry", v: sectors.industry },
    { label: "Services", v: sectors.services },
  ];
  return (
    <div>
      <div className="flex h-3 gap-[2px] overflow-hidden rounded-full">
        {parts.map((p, i) => (
          <div
            key={p.label}
            className={SERIES[i]}
            style={{ width: `${p.v}%` }}
            title={`${p.label}: ${p.v}%`}
          />
        ))}
      </div>
      <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-muted-foreground">
        {parts.map((p, i) => (
          <span key={p.label} className="flex items-center gap-1.5">
            <span className={`inline-block size-2 rounded-full ${SERIES[i]}`} />
            {p.label} <span className="tabular-nums text-foreground">{p.v}%</span>
          </span>
        ))}
      </div>
    </div>
  );
}

/** One district as a row: name, bar against the highest, value. The state average is a hairline. */
function IncomeRows({
  rows,
  max,
  stateAvg,
  onPick,
}: {
  rows: { key: string; name: string; value: number; note?: string; districtId: string }[];
  max: number;
  stateAvg: number;
  onPick: (districtId: string) => void;
}) {
  const avgAt = `${(stateAvg / max) * 100}%`;
  return (
    <ul className="space-y-1">
      {rows.map((r) => (
        <li key={r.key}>
          <button
            type="button"
            onClick={() => onPick(r.districtId)}
            title={`${r.name}: ${rupees(r.value)} per person, ${(r.value / stateAvg).toFixed(2)}× the state average${r.note ? ` (${r.note})` : ""}`}
            className="flex w-full items-center gap-2 rounded-md px-1 py-0.5 text-left text-[11.5px] text-muted-foreground transition-colors hover:bg-secondary/60 hover:text-foreground"
          >
            <span className="w-32 shrink-0 truncate">
              {r.name}
              {r.note && <span className="text-muted-foreground/70"> *</span>}
            </span>
            <span className="relative h-2 flex-1 rounded-full bg-secondary">
              <span
                className={`absolute inset-y-0 left-0 rounded-full ${r.value >= stateAvg ? "bg-primary/85" : "bg-primary/45"}`}
                style={{ width: `${(r.value / max) * 100}%` }}
              />
              <span
                className="absolute -inset-y-1 w-px bg-foreground/50"
                style={{ left: avgAt }}
                aria-hidden
              />
            </span>
            <span className="w-16 shrink-0 text-right tabular-nums text-foreground">
              {lakh(r.value)}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

function Sources({ data }: { data: DistrictIncomeData }) {
  const { survey, poverty } = data.sources;
  return (
    <p className="text-[11px] leading-snug text-muted-foreground">
      Sources:{" "}
      <a
        href={survey.url}
        target="_blank"
        rel="noreferrer"
        className="underline underline-offset-2 hover:text-foreground"
      >
        {survey.name}
      </a>{" "}
      ({survey.publisher}; Tables 1.7–1.9, Appendices 1.6–1.7) and{" "}
      <a
        href={poverty.url}
        target="_blank"
        rel="noreferrer"
        className="underline underline-offset-2 hover:text-foreground"
      >
        {poverty.name}
      </a>{" "}
      ({poverty.publisher}). {survey.note}
    </p>
  );
}

// ── Home view ─────────────────────────────────────────────────────────────────

export function IncomeOverview() {
  const data = useDistrictIncome();
  const names = useNames();
  const regionOf = useRegionOf();
  const focusDistrict = useExplorerStore((s) => s.focusDistrict);
  const research = useAllIncomeResearch();
  const findings = useMemo(
    () => (data ? buildIncomeKeyFindings(data, names, regionOf, research ?? null) : null),
    [data, names, regionOf, research],
  );
  if (!data) return <Loading data={data} />;
  const s = data.state;
  const all = allIncomeRecords(data);
  const top = all[0]!;
  const bottom = all[all.length - 1]!;
  const nameOf = (r: { name: string; districtId: string }) => incomeName(r, data, names);
  const pick = (id: string) => focusDistrict(id, regionOf(id), "numbers");
  const states = [...s.states2024].sort((a, b) => b.pci - a.pci);
  const maxState = Math.max(...states.map((x) => x.pci));

  return (
    <div className="space-y-7">
      {findings && <KeyFindingsCard findings={findings} />}

      <section>
        <p className="label-micro">Per capita income · {data.year}</p>
        <div className="mt-3 grid grid-cols-2 gap-2 @xl:grid-cols-4">
          <Stat value={lakh(s.pci)} label="Karnataka" />
          <Stat value={lakh(s.india2024.pci)} label="All India" />
          <Stat value={lakh(top.pci)} label={`Highest · ${nameOf(top)}`} />
          <Stat value={lakh(bottom.pci)} label={`Lowest · ${nameOf(bottom)}`} />
        </div>
      </section>

      <section>
        <p className="label-micro">All 31 districts, {data.year}</p>
        <p className="mt-1 text-[11px] leading-snug text-muted-foreground/90">
          Per capita income (output per person). The hairline is the state average, {rupees(s.pci)};
          darker bars are above it. Click a district to open it.
        </p>
        <div className="mt-3">
          <IncomeRows
            rows={all.map((r) => ({
              key: r.name,
              name: nameOf(r),
              value: r.pci,
              districtId: r.districtId,
              ...(r.name === "Vijayanagara" ? { note: "shares Ballari's area on the map" } : {}),
            }))}
            max={top.pci}
            stateAvg={s.pci}
            onPick={pick}
          />
        </div>
        <p className="mt-2 text-[10.5px] text-muted-foreground">
          * Vijayanagara has been a separate district since 2022-23 but shares Ballari&apos;s area
          on this map.
        </p>
      </section>

      {research && Object.keys(research).length > 0 && (
        <IncomeReasonsStatewide research={research} />
      )}

      <section>
        <p className="label-micro">How the gap opened</p>
        <p className="mt-1 text-[11px] leading-snug text-muted-foreground/90">
          Per capita income as a multiple of the Karnataka average. In 1970-71 the two were almost
          level (then-district boundaries: Kalaburagi still included today&apos;s Yadgir).
        </p>
        <div className="mt-3">
          <RelativeChart
            series={[
              { label: nameOf(top), history: top.history },
              { label: nameOf(bottom), history: bottom.history },
            ]}
            state={s.history}
          />
        </div>
      </section>

      <section>
        <p className="label-micro">Karnataka among the states · 2024-25</p>
        <p className="mt-1 text-[11px] leading-snug text-muted-foreground/90">
          The 14 states the Economic Survey compares (Table 1.7), and the all-India figure.
        </p>
        <ul className="mt-3 space-y-1">
          {[
            ...states,
            { state: "All India", pci: s.india2024.pci, rank: 0, income: s.india2024.income },
          ].map((x) => (
            <li
              key={x.state}
              className="flex items-center gap-2 px-1 text-[11.5px] text-muted-foreground"
              title={`${x.state}: ${rupees(x.pci)} per person`}
            >
              <span
                className={`w-32 shrink-0 truncate ${x.state === "Karnataka" ? "font-semibold text-foreground" : ""}`}
              >
                {x.state}
              </span>
              <span className="relative h-2 flex-1 rounded-full bg-secondary">
                <span
                  className={`absolute inset-y-0 left-0 rounded-full ${x.state === "Karnataka" ? "bg-primary" : x.state === "All India" ? "bg-foreground/40" : "bg-primary/35"}`}
                  style={{ width: `${(x.pci / maxState) * 100}%` }}
                />
              </span>
              <span className="w-16 shrink-0 text-right tabular-nums text-foreground">
                {lakh(x.pci)}
              </span>
            </li>
          ))}
        </ul>
      </section>

      <Sources data={data} />
    </div>
  );
}

export function IncomePanel() {
  return (
    <div className="panel-surface @container pointer-events-auto flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl">
      <header className="border-b border-panel-border px-5 py-3.5">
        <p className="label-micro">Study · district income</p>
        <h2 className="mt-1 text-sm font-medium text-foreground">
          How far apart Karnataka&apos;s districts are in income per person, and where poverty is
          concentrated
        </h2>
      </header>
      <div className="min-h-0 flex-1 space-y-6 overflow-y-auto px-5 py-4 [&::-webkit-scrollbar]:w-1.5 [&::-webkit-scrollbar-thumb]:rounded-full [&::-webkit-scrollbar-thumb]:bg-border">
        <IncomePreface />
        <IncomeOverview />
      </div>
    </div>
  );
}

function IncomePreface() {
  const data = useDistrictIncome();
  const names = useNames();
  if (!data) return null;
  const all = allIncomeRecords(data);
  const top = all[0]!;
  const bottom = all[all.length - 1]!;
  const ka = data.state.states2024.find((x) => x.state === "Karnataka");
  return (
    <IncomeIntro
      karnataka={data.state.pci}
      india={data.state.india2024.pci}
      latest={data.state.latest}
      rank={ka?.rank ?? null}
      ahead={data.state.states2024.filter((x) => ka && x.rank < ka.rank).map((x) => x.state)}
      top={{ name: incomeName(top, data, names), value: top.pci, share: top.shareOfState }}
      bottom={{ name: incomeName(bottom, data, names), value: bottom.pci }}
      surveyUrl={data.sources.survey.url}
    />
  );
}

// ── One district ──────────────────────────────────────────────────────────────

function DistrictNumbers({
  d,
  data,
  name,
}: {
  d: IncomeDistrict;
  data: DistrictIncomeData;
  name: string;
}) {
  const s = data.state;
  const records = [{ ...d, label: name }, ...(d.also ?? []).map((a) => ({ ...a, label: a.name }))];
  const pov = d.poverty;
  return (
    <div className="space-y-5">
      {d.combined && (
        <p className="rounded-xl border border-panel-border bg-secondary/30 px-3.5 py-2.5 text-[11px] leading-snug text-muted-foreground">
          This map area holds two districts: {d.combined.names.join(" and ")}. Together:{" "}
          <span className="font-medium text-foreground">{rupees(d.combined.pci)}</span> per person,{" "}
          {d.combined.shareOfState}% of the state economy. {d.combined.how}
        </p>
      )}
      {records.map((r) => (
        <section key={r.label} className="space-y-4">
          {records.length > 1 && (
            <p className="text-[13px] font-semibold text-foreground">{r.label}</p>
          )}
          <div className="grid grid-cols-2 gap-2 @lg:grid-cols-4">
            <Stat value={rupees(r.pci)} label={`Per person · ${data.year}`} />
            <Stat value={`${ordinal(r.rank)} of 31`} label="Rank in Karnataka" />
            <Stat value={`${(r.pci / s.pci).toFixed(2)}×`} label="Of state average" />
            <Stat value={`${r.shareOfState}%`} label="Of state economy" />
          </div>
          <div>
            <p className="label-micro mb-2">What the economy is made of</p>
            <SectorBar sectors={r.sectors} />
          </div>
          {Object.keys(r.history).length > 2 && (
            <div>
              <p className="label-micro mb-1">
                Against the state average, since {Object.keys(r.history)[0]}
              </p>
              <RelativeChart series={[{ label: r.label, history: r.history }]} state={s.history} />
            </div>
          )}
        </section>
      ))}
      {pov && (
        <section>
          <p className="label-micro mb-2">People in multidimensional poverty (NITI Aayog)</p>
          <div className="grid grid-cols-2 gap-2 @lg:grid-cols-4">
            <Stat value={`${pov["2015-16"].headcount}%`} label="2015-16" />
            <Stat value={`${pov["2019-21"].headcount}%`} label="2019-21" />
            <Stat value={`${s.poverty.karnataka["2019-21"]}%`} label="Karnataka 2019-21" />
            <Stat value={`${s.poverty.india["2019-21"]}%`} label="India 2019-21" />
          </div>
          <p className="mt-2 text-[10.5px] leading-snug text-muted-foreground">
            Share of people deprived across health, education and living standards (NFHS-4 and
            NFHS-5), as listed for &ldquo;{pov.nameInReport}&rdquo;.{" "}
            {d.also?.length
              ? "The figure covers Vijayanagara too, which was not yet a separate district."
              : ""}
          </p>
        </section>
      )}
      <Sources data={data} />
    </div>
  );
}

const SHEET_TABS = [
  { id: "reasons", label: "On the ground" },
  { id: "numbers", label: "Numbers" },
  { id: "media", label: "Media & sources" },
  { id: "profile", label: "Profile" },
] as const;

export function IncomeDistrictSheet({ districtId }: { districtId: string }) {
  const data = useDistrictIncome();
  const names = useNames();
  const tab = useExplorerStore((s) => s.districtTab);
  const setTab = useExplorerStore((s) => s.setDistrictTab);
  const research = useAllIncomeResearch();
  const shown = SHEET_TABS.some((t) => t.id === tab) ? tab : "numbers";
  const d = data?.districts[districtId];
  const r = research?.[districtId];
  return (
    <div>
      <div className="mb-4 flex gap-1 rounded-lg bg-secondary/60 p-1" role="tablist">
        {SHEET_TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={shown === t.id}
            onClick={() => setTab(t.id)}
            className={
              "flex-1 rounded-md px-2.5 py-1.5 text-[11.5px] font-medium transition-colors " +
              (shown === t.id
                ? "bg-background text-foreground shadow-sm"
                : "text-muted-foreground hover:text-foreground")
            }
          >
            {t.label}
          </button>
        ))}
      </div>
      {shown === "profile" ? (
        <DistrictMochaProfile districtId={districtId} />
      ) : shown === "reasons" || shown === "media" ? (
        !r ? (
          <p className="rounded-xl border border-dashed border-panel-border px-4 py-3 text-[12px] text-muted-foreground">
            {research === undefined
              ? "Loading the media research…"
              : "No media research for this district yet."}
          </p>
        ) : shown === "reasons" ? (
          <IncomeOnTheGround r={r} />
        ) : (
          <IncomeMedia r={r} />
        )
      ) : !data ? (
        <Loading data={data} />
      ) : !d ? (
        <p className="text-[12px] text-muted-foreground">No income figures for this district.</p>
      ) : (
        <DistrictNumbers d={d} data={data} name={incomeName(d, data, names)} />
      )}
    </div>
  );
}

// ── One region ────────────────────────────────────────────────────────────────

export function IncomeRegionView({ regionId }: { regionId: string }) {
  const data = useDistrictIncome();
  const names = useNames();
  const districts = usePersonaLibrary((s) => s.districts);
  const focusDistrict = useExplorerStore((s) => s.focusDistrict);
  if (!data) return <Loading data={data} />;
  const ids = districts.filter((d) => d.regionId === regionId).map((d) => d.districtId);
  const rows = ids
    .map((id) => data.districts[id])
    .filter((d): d is IncomeDistrict => !!d)
    .sort((a, b) => polygonIncome(b) - polygonIncome(a));
  const pop = rows.reduce(
    (a, d) => a + d.impliedPopulation + (d.also ?? []).reduce((x, y) => x + y.impliedPopulation, 0),
    0,
  );
  const nddp = rows.reduce(
    (a, d) => a + d.nddpCrore + (d.also ?? []).reduce((x, y) => x + y.nddpCrore, 0),
    0,
  );
  const regionPci = pop ? (nddp * 1e7) / pop : null;
  const share = rows.reduce((a, d) => a + (d.combined?.shareOfState ?? d.shareOfState), 0);
  const max = Math.max(...allIncomeRecords(data).map((r) => r.pci));
  return (
    <div className="grid gap-5 @lg:grid-cols-2">
      <section>
        <p className="label-micro">Per capita income · {rows.length} districts</p>
        <p className="mt-1.5 text-[30px] leading-none font-semibold tracking-tight text-foreground">
          {regionPci ? rupees(regionPci) : "—"}
        </p>
        <p className="mt-2 text-[11px] leading-snug text-muted-foreground">
          Karnataka {rupees(data.state.pci)} ({data.year}). The region holds {share.toFixed(1)}% of
          the state economy. Computed from the districts&apos; NDDP and per capita income.
        </p>
      </section>
      <section>
        <p className="label-micro">Districts — click to zoom in</p>
        <div className="mt-2">
          <IncomeRows
            rows={rows.map((d) => ({
              key: d.districtId,
              name: names[d.districtId] ?? d.name,
              value: polygonIncome(d),
              districtId: d.districtId,
              ...(d.combined ? { note: `${d.combined.names.join(" + ")} combined` } : {}),
            }))}
            max={max}
            stateAvg={data.state.pci}
            onPick={(id) => focusDistrict(id, regionId, "numbers")}
          />
        </div>
      </section>
    </div>
  );
}
