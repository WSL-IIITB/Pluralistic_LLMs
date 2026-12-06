/**
 * "About this use case": the short preface at the top of each topic's home view -- what the problem is, where
 * Karnataka stands against India, and what the page shows. The India and Karnataka figures are published ones, linked
 * below the text; the district range comes from the dashboard's own data.
 */

import { Fragment } from "react";

/** UDISE+ 2024-25, Table 6.13 (Classes 9-10 and 6-8, boys and girls together). */
const DROPOUT = { karnataka: 18.3, india: 11.5, karnataka6to8: 2.1, india6to8: 3.5 };
/** Under-5 stunting: NFHS-6 (2023-24) and NFHS-5 (2019-21). */
const STUNTING = { karnataka: 26.5, india: 29.3, karnatakaBefore: 35.4, indiaBefore: 35.5 };

export interface DistrictRange {
  lowest: { name: string; value: number };
  highest: { name: string; value: number };
}

const pct = (v: number) => `${v.toFixed(1)}%`;

function IntroCard({
  children,
  sources,
  note,
}: {
  children: React.ReactNode;
  sources: { label: string; url: string }[];
  note?: string | undefined;
}) {
  return (
    <section aria-labelledby="use-case-title">
      <p id="use-case-title" className="label-micro">
        About this use case
      </p>
      <p className="mt-2 text-[13px] leading-relaxed text-foreground/85">{children}</p>
      <p className="mt-2 text-[11px] leading-snug text-muted-foreground">
        Karnataka and India figures:{" "}
        {sources.map((s, i) => (
          <Fragment key={s.url}>
            {i > 0 && ", "}
            <a
              href={s.url}
              target="_blank"
              rel="noreferrer"
              className="underline underline-offset-2 hover:text-foreground"
            >
              {s.label}
            </a>
          </Fragment>
        ))}
        .{note && ` ${note}`}
      </p>
    </section>
  );
}

export function DropoutIntro({ range }: { range: DistrictRange | null }) {
  return (
    <IntroCard
      sources={[
        {
          label: "UDISE+ 2024-25, Table 6.13",
          url: "https://educationforallinindia.com/wp-content/uploads/2025/09/Dropout-Transition-and-Retention-Rate-UDISEPlus-2024-25-DSEL.pdf",
        },
      ]}
    >
      This use case looks at students who leave school in Classes 9 and 10, the years leading up to
      the Class 10 board exam. Karnataka does better than India until Class 8: dropout in Classes
      6–8 is {pct(DROPOUT.karnataka6to8)}, against {pct(DROPOUT.india6to8)} nationally. Then it
      falls behind. In 2024–25,{" "}
      <b className="font-semibold text-foreground">
        {pct(DROPOUT.karnataka)} of its Class 9–10 students dropped out, against{" "}
        {pct(DROPOUT.india)} across India
      </b>
      . Only West Bengal was higher, and Arunachal Pradesh was level with Karnataka.
      {range &&
        ` Within the state, district rates run from ${pct(range.lowest.value)} in ${range.lowest.name} to ${pct(range.highest.value)} in ${range.highest.name}.`}{" "}
      This page brings together what news, government and NGO sources say about why students leave
      in each of the 30 districts, and checks it against the factors in UIDAI/NITI&apos;s data.
      Click a region or district on the map to go deeper.
    </IntroCard>
  );
}

export function StuntingIntro({
  range,
  districtMean,
}: {
  range: DistrictRange | null;
  districtMean: number | null;
}) {
  return (
    <IntroCard
      sources={[
        {
          label: "NFHS-6 as reported by ETV Bharat",
          url: "https://www.etvbharat.com/en/bharat/nfhs-6-report-stunting-children-in-india-malnutrition-bihar-madhya-pradesh-gujarat-most-affected-states-enn26082701133",
        },
        {
          label: "The News Minute",
          url: "https://www.thenewsminute.com/karnataka/spousal-violence-in-karnataka-falls-from-444-to-141-nfhs-6",
        },
      ]}
      note={
        districtMean != null
          ? `The ${pct(districtMean)} district mean below counts every district equally, so it differs from the state figure.`
          : undefined
      }
    >
      A stunted child is too short for their age, usually because of poor nutrition and repeated
      illness over a long time. This use case looks at stunting in children under five.{" "}
      <b className="font-semibold text-foreground">
        In Karnataka {pct(STUNTING.karnataka)} of them are stunted, against {pct(STUNTING.india)}{" "}
        across India
      </b>{" "}
      (NFHS-6, 2023–24). In the previous survey the two were almost level, at{" "}
      {pct(STUNTING.karnatakaBefore)} and {pct(STUNTING.indiaBefore)}, so Karnataka has improved
      faster than the country.
      {range &&
        ` The state figure hides wide gaps, though: district rates run from ${pct(range.lowest.value)} in ${range.lowest.name} to ${pct(range.highest.value)} in ${range.highest.name}.`}{" "}
      This page shows where stunting is highest, what news and research sources say is behind it,
      and how far NITI&apos;s model says each factor would have to change to bring it down. Click a
      district on the map to go deeper.
    </IntroCard>
  );
}

const rs = (v: number) => `₹${Math.round(v).toLocaleString("en-IN")}`;
const ordinalWord = (n: number) =>
  ["first", "second", "third", "fourth", "fifth"][n - 1] ?? `#${n}`;

export function IncomeIntro({
  karnataka,
  india,
  latest,
  rank,
  ahead,
  top,
  bottom,
  surveyUrl,
}: {
  karnataka: number;
  india: number;
  latest: { year: string; karnataka: number; india: number; status: string };
  rank: number | null;
  ahead: string[];
  top: { name: string; value: number; share: number };
  bottom: { name: string; value: number };
  surveyUrl: string;
}) {
  return (
    <IntroCard
      sources={[{ label: "Economic Survey of Karnataka 2025-26", url: surveyUrl }]}
      note="Per capita income is a district's output divided by its population, not what a typical household earns."
    >
      This use case looks at how unevenly income is spread across Karnataka&apos;s districts. As a
      whole the state is well off:{" "}
      <b className="font-semibold text-foreground">
        per capita income was {rs(karnataka)} in 2024–25, against {rs(india)} across India
      </b>
      {rank
        ? `, ${ordinalWord(rank)} among the 14 states the Survey compares${ahead.length ? `, after ${ahead.join(" and ")}` : ""}`
        : ""}
      . The {latest.year} {latest.status} is {rs(latest.karnataka)}, against {rs(latest.india)}{" "}
      nationally. Inside the state the gap is wide: {top.name} produces {rs(top.value)} per person
      and is {top.share}% of the state economy, while {bottom.name} produces {rs(bottom.value)}: a
      gap of {(top.value / bottom.value).toFixed(1)} times. This page ranks every district, shows
      how the gap opened since 1970, and sets income beside NITI Aayog&apos;s district poverty
      figures and what local news and official reports say about each district&apos;s economy. Click
      a district on the map to go deeper.
    </IntroCard>
  );
}
