/**
 * Sections of the Personas tab that sit beside a persona: its base attributes (its basic facts in fixed keys), its
 * use-case attributes for the use case on screen, how well it fits its own place in the persona-place evaluation,
 * and the evaluation's summary across all personas. Data: src/lib/worldview/personaExtras.ts.
 */

import { ChevronDown, ExternalLink } from "lucide-react";
import { useState } from "react";

import {
  rgbaCss,
  usePersonaEvalSummary,
  type EvalMetrics,
  type PersonaExtras,
  type RGBAColor,
  type StudyTopic,
  type UseCaseBasis,
} from "@/lib/worldview";

const BASE_LABEL: Record<string, string> = {
  age: "Age",
  gender: "Gender",
  place: "Taluk / town",
  occupation: "Occupation",
  community: "Community",
  religion: "Religion",
  home_language: "Home language",
  household: "Household",
  children: "Children",
  land: "Land",
  income: "Income",
  own_schooling: "Own schooling",
  housing: "Housing",
  water_source: "Water source",
  transport: "Transport",
  health_access: "Health care",
};

const USE_CASE_LABEL: Record<StudyTopic, string> = {
  dropout: "school dropout",
  stunting: "child stunting",
  income: "district income",
};

const BASIS: Record<Exclude<UseCaseBasis, "unknown">, { label: string; title: string }> = {
  persona: { label: "Stated", title: "The persona's own text says this (quote on hover)" },
  "district-evidence": {
    label: "District evidence",
    title: "The persona does not say; the district's research or official figures document it",
  },
  conditional: {
    label: "Conditional",
    title: "Neither says; it would follow if a stated fact held",
  },
};

function Collapsible({
  title,
  note,
  children,
  defaultOpen = false,
}: {
  title: string;
  note: string;
  children: React.ReactNode;
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <section className="rounded-2xl border border-dashed border-panel-border p-4">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex w-full items-start gap-2 text-left"
      >
        <ChevronDown
          className={`mt-0.5 size-3.5 shrink-0 transition-transform ${open ? "" : "-rotate-90"}`}
          aria-hidden
        />
        <span>
          <span className="label-micro block">{title}</span>
          <span className="mt-1 block text-[11.5px] leading-snug text-muted-foreground">
            {note}
          </span>
        </span>
      </button>
      {open && <div className="mt-4">{children}</div>}
    </section>
  );
}

/** The persona's basic facts in fixed keys, each backed by a quote from its own text. */
export function BaseAttributesSection({
  extras,
  color,
}: {
  extras: PersonaExtras | null | undefined;
  color: RGBAColor;
}) {
  const block = extras?.attributes;
  if (!block) return null;
  const rows = Object.entries(block.attributes);
  const place = block.placeCheck;
  return (
    <Collapsible
      title={`Base attributes · ${rows.length} of ${Object.keys(BASE_LABEL).length} fields`}
      note="The persona's basic facts restated in the same keys for every persona, so they can be compared. Each value is backed by a quote from the persona's own text (hover a value); values whose quote was not found were dropped."
    >
      <dl className="grid gap-x-4 gap-y-2 @lg:grid-cols-2">
        {rows.map(([key, a]) => (
          <div key={key} className="min-w-0">
            <dt className="text-[10.5px] tracking-wide text-muted-foreground uppercase">
              {BASE_LABEL[key] ?? key}
            </dt>
            <dd
              title={`“${a.quote}”`}
              className="cursor-help border-l-2 pl-2 text-[12.5px] leading-snug text-foreground"
              style={{ borderColor: rgbaCss(color, 0.6) }}
            >
              {a.value}
            </dd>
          </div>
        ))}
      </dl>
      {place && (
        <p className="mt-3 text-[11.5px] text-muted-foreground">
          {place.inDistrict === false ? "✗" : "✓"} Place check: “{place.place}”{" "}
          {place.inDistrict === false
            ? "is not a taluk or a place named in its district's article"
            : "lies in its district"}{" "}
          (
          {place.sources.map((s, i) => (
            <span key={s.url}>
              {i > 0 && ", "}
              <a
                href={s.url}
                target="_blank"
                rel="noreferrer"
                className="underline decoration-dotted underline-offset-2 hover:text-foreground"
              >
                {s.title}
              </a>
            </span>
          ))}
          , Wikipedia).
        </p>
      )}
    </Collapsible>
  );
}

/** The use case's household fields for this persona, with where each value comes from. */
export function UseCaseAttributesSection({
  extras,
  topic,
  color,
}: {
  extras: PersonaExtras | null | undefined;
  topic: StudyTopic;
  color: RGBAColor;
}) {
  const [showUnknown, setShowUnknown] = useState(false);
  const res = extras?.enrichment?.useCases[topic];
  if (!res) return null;
  const fields = res.fields.length
    ? res.fields
    : Object.keys(res.values).map((key) => ({ key, label: key, definition: "", why: "" }));
  const known = fields.filter((f) => res.values[f.key] && res.values[f.key]!.basis !== "unknown");
  const unknown = fields.filter((f) => !known.includes(f));
  return (
    <Collapsible
      title={`Use-case attributes · ${USE_CASE_LABEL[topic]} (separate from the persona)`}
      note={`The household fields the ${USE_CASE_LABEL[topic]} use case asks about, filled from the persona's own text and their district's evidence. ${known.length} of ${fields.length} have a value; every value was checked (quotes word for word, numbers against the evidence).`}
    >
      <div className="space-y-2.5">
        {known.map((f) => {
          const v = res.values[f.key]!;
          const b = BASIS[v.basis as Exclude<UseCaseBasis, "unknown">];
          return (
            <div key={f.key} className="rounded-xl border border-panel-border bg-secondary/30 p-3">
              <div className="flex flex-wrap items-baseline gap-2">
                <p className="text-[12px] font-semibold text-foreground" title={f.definition}>
                  {f.label}
                </p>
                <span
                  title={b.title}
                  className="rounded-full border px-2 py-px text-[10px] font-medium text-foreground/80"
                  style={{
                    borderColor:
                      v.basis === "persona" ? rgbaCss(color, 0.8) : "var(--color-panel-border)",
                  }}
                >
                  {b.label}
                </span>
              </div>
              <p
                className="mt-1 text-[12px] leading-snug text-foreground/90"
                title={v.quote ? `“${v.quote}”` : undefined}
              >
                {v.value}
              </p>
              {v.sources && v.sources.length > 0 && (
                <p className="mt-1.5 text-[10.5px] text-muted-foreground">
                  {v.sources.slice(0, 3).map((s, i) => (
                    <span key={`${s.title}-${i}`}>
                      {i > 0 && " · "}
                      {s.url ? (
                        <a
                          href={s.url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-0.5 underline decoration-dotted underline-offset-2 hover:text-foreground"
                        >
                          {s.outlet || s.title}
                          {s.date ? `, ${s.date.slice(0, 4)}` : ""}
                          <ExternalLink className="size-2.5" aria-hidden />
                        </a>
                      ) : (
                        <span>{s.outlet || s.title}</span>
                      )}
                    </span>
                  ))}
                </p>
              )}
            </div>
          );
        })}
      </div>
      {unknown.length > 0 && (
        <div className="mt-3">
          <button
            type="button"
            onClick={() => setShowUnknown((v) => !v)}
            className="text-[11.5px] text-muted-foreground underline decoration-dotted underline-offset-2 hover:text-foreground"
          >
            {showUnknown ? "Hide" : "Show"} {unknown.length} field{unknown.length === 1 ? "" : "s"}{" "}
            nothing supports
          </button>
          {showUnknown && (
            <ul className="mt-1.5 list-disc pl-5 text-[11.5px] text-muted-foreground">
              {unknown.map((f) => (
                <li key={f.key}>
                  {f.label}
                  {f.definition ? `: ${f.definition}` : ""}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </Collapsible>
  );
}

function FitTile({ label, own, others }: { label: string; own: number; others: string }) {
  return (
    <div className="rounded-xl border border-panel-border bg-secondary/30 p-3">
      <p className="text-[10.5px] tracking-wide text-muted-foreground uppercase">{label}</p>
      <p className="mt-0.5 text-[20px] leading-none font-semibold text-foreground tabular-nums">
        {own}
        <span className="text-[12px] font-normal text-muted-foreground"> / 10</span>
      </p>
      <p className="mt-1 text-[11px] leading-snug text-muted-foreground">{others}</p>
    </div>
  );
}

/** This persona in the persona-place evaluation: how well an LLM judge thinks it fits its own place, with place
 * names hidden, against the other places it was paired with. */
export function PlaceFitSection({ extras }: { extras: PersonaExtras | null | undefined }) {
  const ev = extras?.evaluation;
  if (!ev || (!ev.district && !ev.regional)) return null;
  return (
    <Collapsible
      title="Does this persona fit its place? · evaluation"
      note="An LLM judge (Gemma) read this persona with every district, taluk and region name hidden, next to encyclopedia descriptions of places, and scored the fit from 1 to 10. A persona should score its own place higher than the others."
    >
      <div className="grid gap-2.5 @lg:grid-cols-2">
        {ev.district && (
          <FitTile
            label={`Own district · ${ev.district.place}`}
            own={ev.district.own}
            others={`Other districts average ${ev.district.othersMean} (${ev.district.others} paired); highest ${ev.district.bestOther} at ${ev.district.bestOtherScore}.`}
          />
        )}
        {ev.regional && (
          <FitTile
            label={`Own region · ${ev.regional.place}`}
            own={ev.regional.own}
            others={`Other regions average ${ev.regional.othersMean}; highest ${ev.regional.bestOther} at ${ev.regional.bestOtherScore}.`}
          />
        )}
      </div>
      {(ev.districtRank || ev.regionRank) && (
        <p className="mt-3 text-[11.5px] leading-snug text-muted-foreground">
          {ev.districtRank &&
            `Asked to pick its district among the ${ev.districtRank.of} in its region, the judge ranked the right one ${ordinal(ev.districtRank.position)}. `}
          {ev.regionRank &&
            `Among the 6 regions it ranked the right one ${ordinal(ev.regionRank.position)}.`}
        </p>
      )}
      {ev.district && ev.district.matches.length > 0 && (
        <p className="mt-2 text-[11.5px] leading-snug text-muted-foreground">
          What matched its district: {ev.district.matches.join("; ")}.
        </p>
      )}
    </Collapsible>
  );
}

function ordinal(n: number): string {
  return n === 1 ? "first" : n === 2 ? "second" : n === 3 ? "third" : `${n}th`;
}

function pct(x: number | undefined | null): string {
  return x === undefined || x === null ? "–" : `${Math.round(x * 100)}%`;
}

function Row({
  name,
  m,
  rank,
}: {
  name: string;
  m: EvalMetrics | null;
  rank?: string | undefined;
}) {
  if (!m) return null;
  return (
    <tr className="border-t border-panel-border">
      <td className="py-1.5 pr-3 text-foreground">{name}</td>
      <td className="py-1.5 pr-3 text-right tabular-nums">
        {m.meanMatched.toFixed(1)} vs {m.meanMismatched.toFixed(1)}
      </td>
      <td className="py-1.5 pr-3 text-right tabular-nums">{m.auc.toFixed(2)}</td>
      <td className="py-1.5 text-right tabular-nums">{rank ?? "–"}</td>
    </tr>
  );
}

/** The persona-place evaluation across all personas: baseline (before the encyclopedia grounding) and now. */
export function PersonaEvalSummarySection() {
  const data = usePersonaEvalSummary();
  if (!data) return null;
  const runs = (["after", "baseline"] as const).filter((r) => data.runs[r]);
  if (!runs.length) return null;
  return (
    <Collapsible
      title="Persona evaluation · all personas"
      note="Does each persona fit its own place better than other places? Gemma scored every persona against encyclopedia descriptions of its own and other places (1–10), with place names hidden (masked) and shown. AUC is the chance that a persona's own place outscores another place (0.5 = no better than chance)."
    >
      <div className="space-y-5">
        {runs.map((r) => {
          const run = data.runs[r]!;
          const lv = run.levels;
          const rank = (k: string) => {
            const x = lv[k]?.ranking;
            return x
              ? `${pct(x.top1)}${x.chanceTop1 ? ` (chance ${pct(x.chanceTop1)})` : ""}`
              : undefined;
          };
          return (
            <div key={r}>
              <p className="text-[12px] font-semibold text-foreground">
                {r === "after"
                  ? "Now (district personas rebuilt from encyclopedia data)"
                  : "Baseline (before the rebuild)"}{" "}
                <span className="font-normal text-muted-foreground">
                  · {run.personas} personas, {run.pairs} pairs
                </span>
              </p>
              <div className="mt-1.5 overflow-x-auto">
                <table className="w-full text-[11.5px] text-muted-foreground">
                  <thead>
                    <tr className="text-left text-[10.5px] tracking-wide uppercase">
                      <th className="py-1 pr-3 font-medium">Level · names</th>
                      <th className="py-1 pr-3 text-right font-medium">Own vs other place</th>
                      <th className="py-1 pr-3 text-right font-medium">AUC</th>
                      <th className="py-1 text-right font-medium">Picks own place</th>
                    </tr>
                  </thead>
                  <tbody>
                    <Row
                      name="Region · hidden"
                      m={lv["regional/masked"]?.judge ?? null}
                      rank={rank("regional/masked")}
                    />
                    <Row
                      name="Region · shown"
                      m={lv["regional/unmasked"]?.judge ?? null}
                      rank={rank("regional/unmasked")}
                    />
                    <Row
                      name="District · hidden"
                      m={lv["district/masked"]?.judge ?? null}
                      rank={rank("district/masked")}
                    />
                    <Row
                      name="District · shown"
                      m={lv["district/unmasked"]?.judge ?? null}
                      rank={rank("district/unmasked")}
                    />
                  </tbody>
                </table>
              </div>
              {lv["district/masked"]?.judge?.aucHard !== undefined && (
                <p className="mt-1.5 text-[11px] leading-snug text-muted-foreground">
                  Against neighbouring districts in the same region (names hidden), AUC{" "}
                  {lv["district/masked"]!.judge!.aucHard!.toFixed(2)}; against districts in other
                  regions, {lv["district/masked"]!.judge!.aucEasy?.toFixed(2)}. TF-IDF word overlap
                  on the same pairs: AUC {lv["district/masked"]?.tfidf?.auc.toFixed(2)} (districts,
                  hidden), {lv["regional/masked"]?.tfidf?.auc.toFixed(2)} (regions, hidden).
                </p>
              )}
            </div>
          );
        })}
        <p className="text-[11px] leading-snug text-muted-foreground">
          {data.earlier.label}: matched {data.earlier.meanMatched} vs mismatched{" "}
          {data.earlier.meanMismatched} out of 100, own region ranked first for{" "}
          {pct(data.earlier.top1)} of the 12 researched personas. It compared words with place names
          left in, so part of its match is the names themselves.
        </p>
      </div>
    </Collapsible>
  );
}
