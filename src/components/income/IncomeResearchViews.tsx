/**
 * The income use case's media research in the district sheet: "On the ground" (what the sources point to, key facts,
 * local responses), "Media & sources", and whether local reporting explains the district's official income rank.
 * Data: useAllIncomeResearch (verified by scripts/verify_income_research.py).
 */

import { ExternalLink } from "lucide-react";

import {
  INCOME_CATEGORY_EMOJI,
  INCOME_CATEGORY_LABEL,
  type IncomeCategory,
  type IncomeResearch,
  type ResearchSource,
} from "@/lib/worldview";

const EVIDENCE_CLS: Record<"strong" | "moderate" | "thin", string> = {
  strong: "text-emerald-700 dark:text-emerald-300",
  moderate: "text-amber-700 dark:text-amber-300",
  thin: "text-muted-foreground",
};

const VERDICT: Record<IncomeResearch["officialWhy"]["verdict"], { label: string; cls: string }> = {
  supported: {
    label: "Explained by local reporting",
    cls: "bg-emerald-500/15 text-emerald-800 dark:text-emerald-200",
  },
  partly: { label: "Partly explained", cls: "bg-amber-500/15 text-amber-800 dark:text-amber-200" },
  "no-evidence": { label: "No local explanation found", cls: "bg-secondary text-muted-foreground" },
};

export function Sources({ ids, sources }: { ids: number[]; sources: ResearchSource[] }) {
  return (
    <span className="ml-1 inline-flex flex-wrap gap-1 align-baseline">
      {ids.map((id) => {
        const s = sources.find((x) => x.id === id);
        return s ? (
          <a
            key={id}
            href={s.url}
            target="_blank"
            rel="noreferrer"
            title={`${s.outlet} — ${s.title}`}
            className="rounded bg-secondary px-1 text-[10px] tabular-nums text-muted-foreground hover:text-foreground"
          >
            {id}
          </a>
        ) : null;
      })}
    </span>
  );
}

function Coverage({ r }: { r: IncomeResearch }) {
  const v = r.verification;
  return (
    <p className="text-[10px] leading-snug text-muted-foreground">
      {r.coverage} coverage · {r.sources.length} verified sources · researched {r.researchedOn} by
      research agents. Every cited page was re-fetched and every number in a claim checked to be on
      it and next to the district&apos;s name; {v.claimsDropped} claims were dropped in checking and{" "}
      {v.pagesUnreachable} pages could not be re-fetched.
    </p>
  );
}

export function IncomeOfficialWhy({ r }: { r: IncomeResearch }) {
  const v = VERDICT[r.officialWhy.verdict];
  return (
    <section>
      <p className="label-micro mb-2">Does local reporting explain this rank?</p>
      <span className={`inline-block rounded-full px-2 py-0.5 text-[11px] font-medium ${v.cls}`}>
        {v.label}
      </span>
      {r.officialWhy.why && (
        <p className="mt-1.5 text-[12px] leading-snug text-muted-foreground">{r.officialWhy.why}</p>
      )}
      {r.officialWhy.proof.length > 0 && (
        <ul className="mt-1.5 space-y-1">
          {r.officialWhy.proof.map((p, i) => (
            <li key={i} className="text-[12px] leading-snug text-foreground/90">
              • {p.claim}
              <Sources ids={p.sources} sources={r.sources} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function IncomeOnTheGround({ r }: { r: IncomeResearch }) {
  return (
    <div className="space-y-4">
      <div>
        <p className="text-[14px] leading-snug font-semibold text-foreground">{r.headline}</p>
        {r.summary && (
          <p className="mt-1.5 text-[12.5px] leading-relaxed text-muted-foreground">{r.summary}</p>
        )}
      </div>
      {r.reasons.length > 0 && (
        <section>
          <p className="label-micro">What the sources point to</p>
          <ul className="mt-2 space-y-2">
            {r.reasons.map((x, i) => (
              <li
                key={i}
                className="rounded-lg border border-panel-border bg-secondary/30 px-3 py-2"
              >
                <p className="text-[12.5px] font-medium text-foreground">
                  {INCOME_CATEGORY_EMOJI[x.category]} {x.factor}
                  <span className={`ml-2 text-[10px] font-normal ${EVIDENCE_CLS[x.evidence]}`}>
                    {x.evidence}
                  </span>
                </p>
                <p className="mt-0.5 text-[12px] leading-snug text-muted-foreground">
                  {x.detail}
                  <Sources ids={x.sources} sources={r.sources} />
                </p>
              </li>
            ))}
          </ul>
        </section>
      )}
      {r.keyFacts.length > 0 && (
        <section>
          <p className="label-micro">Key facts</p>
          <div className="mt-2 grid gap-2 @lg:grid-cols-2">
            {r.keyFacts.map((f, i) => (
              <div key={i} className="rounded-lg border border-panel-border px-3 py-2">
                <p className="text-[15px] leading-tight font-semibold text-foreground tabular-nums">
                  {f.value}
                </p>
                <p className="mt-0.5 text-[11px] text-muted-foreground">
                  {f.label}
                  <Sources ids={f.sources} sources={r.sources} />
                </p>
              </div>
            ))}
          </div>
        </section>
      )}
      {r.responses.length > 0 && (
        <section>
          <p className="label-micro">What is being done</p>
          <ul className="mt-2 space-y-1.5">
            {r.responses.map((x, i) => (
              <li key={i} className="text-[12px] leading-snug text-foreground/90">
                • {x.text}
                <Sources ids={x.sources} sources={r.sources} />
              </li>
            ))}
          </ul>
        </section>
      )}
      <IncomeOfficialWhy r={r} />
      {r.gaps && <p className="text-[11px] leading-snug text-muted-foreground">Gaps: {r.gaps}</p>}
      <Coverage r={r} />
    </div>
  );
}

export function IncomeMedia({ r }: { r: IncomeResearch }) {
  return (
    <div className="space-y-4">
      <section>
        <p className="label-micro">In the news</p>
        {r.headlines.length ? (
          <ul className="mt-2 space-y-2">
            {r.headlines.map((h) => (
              <li key={h.url}>
                <a
                  href={h.url}
                  target="_blank"
                  rel="noreferrer"
                  className="group flex items-start gap-1.5 text-[12.5px] font-medium text-foreground hover:underline"
                >
                  {h.title}
                  <ExternalLink className="mt-0.5 size-3 shrink-0 text-muted-foreground" />
                </a>
                <p className="text-[10.5px] text-muted-foreground">
                  {h.outlet}
                  {h.date ? ` · ${h.date}` : ""}
                </p>
                <p className="mt-0.5 text-[12px] leading-snug text-muted-foreground">
                  {h.takeaway}
                </p>
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-2 text-[12px] text-muted-foreground">
            No district-specific news items survived checking.
          </p>
        )}
      </section>
      <section>
        <p className="label-micro">All verified sources</p>
        <ol className="mt-2 space-y-1">
          {r.sources.map((s) => (
            <li key={s.id} className="text-[11.5px] leading-snug text-muted-foreground">
              <span className="tabular-nums">{s.id}.</span>{" "}
              <a
                href={s.url}
                target="_blank"
                rel="noreferrer"
                className="text-foreground/90 hover:underline"
              >
                {s.title}
              </a>{" "}
              · {s.outlet}
              {s.date ? ` · ${s.date}` : ""} · {s.type}
            </li>
          ))}
        </ol>
      </section>
      <Coverage r={r} />
    </div>
  );
}

/** Statewide: how many districts' sources point to each kind of reason. */
export function IncomeReasonsStatewide({ research }: { research: Record<string, IncomeResearch> }) {
  const files = Object.values(research);
  const counts = new Map<IncomeCategory, number>();
  for (const r of files)
    for (const c of new Set(r.reasons.map((x) => x.category)))
      counts.set(c, (counts.get(c) ?? 0) + 1);
  const rows = [...counts.entries()].filter(([c]) => c !== "other").sort((a, b) => b[1] - a[1]);
  if (!rows.length) return null;
  const n = files.length;
  return (
    <section>
      <p className="label-micro">What the media research points to</p>
      <p className="mt-1 text-[11px] leading-snug text-muted-foreground/90">
        Share of the {n} researched districts where verified sources give each kind of reason. Bars
        count districts, not people.
      </p>
      <ul className="mt-3 space-y-2.5">
        {rows.map(([c, k]) => (
          <li key={c} title={`${INCOME_CATEGORY_LABEL[c]}: ${k} of ${n} districts`}>
            <div className="flex items-baseline justify-between gap-3">
              <span className="text-[12px] text-foreground/90">
                <span className="mr-1.5">{INCOME_CATEGORY_EMOJI[c]}</span>
                {INCOME_CATEGORY_LABEL[c]}
              </span>
              <span className="shrink-0 text-[11px] tabular-nums text-muted-foreground">
                {k} of {n}
              </span>
            </div>
            <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-secondary">
              <div
                className="h-full rounded-full bg-primary/80"
                style={{ width: `${(k / n) * 100}%` }}
              />
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
