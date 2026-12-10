# Pluralistic Worldview Explorer

A dark, cartographic dashboard that shows how Karnataka's four regions —
**Mysuru-Bengaluru**, **North Karnataka**, **Karavali** and **Malnad** — hold different
viewpoints on a shared topic, and how much answering _as each region_ changes an LLM's reply.

Enter a topic and a LangGraph backend streams results in real time: it gathers social
posts (YouTube, Reddit) and mainstream/official web sources region by region, places each
in its region, clusters each region's viewpoints, extracts the **point of deflection**
between co-occurring viewpoints, writes a Karnataka-wide answer, and then writes **one
reply per region in that region's persona** (built from its persona description,
`backend/app/data/personas/`).

The **Divergence** tab then re-asks every region the same question with the same
evidence but _no persona_, and measures how far the two replies diverge: semantic
similarity (primary indicator) against a sampling-noise floor, the specific points that
were added, dropped or reframed, a reply-similarity heatmap, and a t-SNE map of every
extracted point. The **Data** tab (India-wide secondary-school dropout data) is separate
and unchanged.

> Preserve the visual language when editing: dark theme, floating glass panels
> (`panel-surface`), small uppercase labels (`label-micro`), cool-neutral chrome.

## Quick start

```sh
npm install
npm run dev
```

With no backend configured the app replays one recorded real run (`high school dropouts`),
divergence view included. For live runs, start the backend (`backend/`, see
`backend/.env.example`) and set `VITE_WORLDVIEW_STREAM=sse`.

## Regions and personas

- **Membership** — `backend/app/data/karnataka_regions.json` maps all 30 map districts to
  the four regions (Uttara Kannada → Karavali; the seven districts no persona names are
  folded into the nearest region), plus region-name aliases and a town/alt-spelling
  lexicon (Mangaluru, Manipal, Hubballi, Coorg…) used to place posts. Posts about
  Karnataka as a whole go to a non-persona **statewide** bucket; posts about elsewhere are
  dropped.
- **Geometry** — `public/geo/karnataka-regions.geojson` is generated from that file:
  `python -m app.data.build_karnataka_regions_geo` (from `backend/`, needs `shapely`).
- **Personas** — `backend/app/karnataka.py` builds each region's persona prompt
  deterministically from its description file; the prompt's hash is shown with every
  divergence score. `GET /api/personas` serves them.
- **Divergence** — `backend/app/graph/nodes/divergence.py`. Runs on every configured model in
  `reasoning_modes.DIVERGENCE_PROVIDERS` (Gemma and Claude today) plus the run's own model,
  all on the same persona and evidence; the tab switches between models and compares them.
  Points are always extracted by the run's own model and embedded with the local
  `all-MiniLM-L6-v2` (never a provider API), so the measuring tools never vary with the
  model being measured.

## Second study: under-5 stunting

A **Dropout | Stunting** switch in the top bar changes every data view; the personas are shared.

- **Model** — the NITI team's PROVISIONAL stunting workbook (Tableau Public) is stored in
  `backend/app/data/niti/stunting/` and extracted with `scripts/extract_stunting_twbx.py` (needs
  `tableauhyperapi`). `backend/app/stunting.py` reproduces its formulas (`/api/stunting`): NFHS-6
  stunting per district, 11 factors in 4 buckets, and for a target cut the value each factor would need.
  The target slider and bucket priority recompute it in the browser (`prescribe()` in
  `src/lib/worldview/stunting.ts`). Mandya has no figures in the workbook.
- **Media research** — `scripts/research_stunting_districts.py` (Claude web search -> page fetch ->
  Claude compile -> verification: every number must be on a cited page) writes
  `backend/app/data/district_research_stunting/<id>.json` (`/api/stunting/research`), including
  `modelFactorWhy`: local evidence for each district's top prescribed factors.
- **Views** — Map / UIDAI-NITI tabs: statewide overview, key findings, target controls; map district sheet:
  on the ground, news vs data, numbers, media & sources; Personas tab: the district's stunting data and,
  for the 12 researched personas, a stunting lens (`personaCards/stuntingLens/`, `scripts/build_stunting_lenses.py`);
  the Ask chat routes stunting questions to the STUNTING sections of the knowledge pack.
- **Pipeline** — a run on a stunting question ("Run the stunting analysis") compares persona replies with the
  stunting model instead of the dropout workbooks; each topic opens on its own latest run.

## Persona library (Personas tab)

A man and a woman for every district, kept independent of the dropout study
(`backend/app/persona_library.py`, `/api/persona-library`):

- **Researched** — the 12 regional personas, each placed in the district its card names. Their text
  had the dropout framing removed (`scripts/neutralize_personas.py`; removed sentences are listed in
  `docs/persona-research/neutralized-deletions.md`). The study's reading of their household (school
  pressures, NITI data lens) lives in `src/lib/worldview/personaCards/studyLens/` and shows as a
  separate section.
- **Generated** — LLM-written for the empty district slots from the district's encyclopedia article (English
  Wikipedia, pinned revision) and the region's research brief; the persona's taluk or town must lie in its
  district (`scripts/generate_district_personas.py --district 29-577` or `--all`). Not source-verified. Each
  carries its own dropout and stunting lenses and an intro script played with the browser's voice
  (`scripts/build_persona_lenses.py`).
- **Your persona** — created or fine-tuned in the tab (pick region, district, taluk/town and traits,
  generate, edit, save). Stored in `backend/app/data/persona_library/custom/` (git-ignored).

"Ask a question" answers the same question twice with identical evidence — without a persona and as
the persona — and shows how far they differ.

On the published (static) site the same tools run through the chat Worker, behind the team passphrase
(`src/lib/worldview/personaGen.ts`, `PERSONA_VIA_WORKER` in `personaLibrary.ts`):

- `scripts/export_static_data.py` writes `public/data/persona-gen/<districtId>.json` per district (served from
  `/api/persona-library/gen-context/<id>`): the region brief, the encyclopedia excerpt and taluks the generator
  reads, the word lists the place check uses, and the dropout / stunting / income evidence `ask` hands to answers.
- The Worker's `persona_profile`, `persona_card` and `persona_answer` modes hold the backend's own prompts
  (copied into `proxy/src/chatRules.json`) and fix each mode's temperature, output limit and JSON mode. Gemma
  writes; the browser builds the inputs and runs the same checks as the backend (`_clean_record`, `_clean_card`,
  `_misplaced`, `place_in_district`; prompt text and version hash identical to `build_prompt`).
- Personas made or fine-tuned there are saved in that browser only (`localStorage`). Answers always use the
  district's evidence, and there is no similarity score (the backend's comparison needs a sentence-embedding
  model). The stunting pipeline run still needs the backend.
- Pilot: `cd backend && .venv/bin/python ../scripts/chat_eval/persona_pilot.py` sends the Worker's exact requests
  to Gemma for several districts and runs the browser's checks on the replies.

### Base personas, use-case enrichment and evaluation

Four steps, each checked, with every failure listed (`docs/persona-eval/REPORT.md`):

1. **Encyclopedia corpus** — `scripts/fetch_encyclopedia.py` fetches the Wikipedia article for each district (two for
   Ballari's map area), the region articles that exist, and the list of Karnataka's taluks into
   `backend/app/data/encyclopedia/` (`app/encyclopedia.py` reads them).
2. **Base attributes** — `scripts/build_persona_attributes.py` restates every persona's basic facts (age, occupation,
   community, household, land, income, schooling, water, transport, health care…) in 16 fixed keys, each backed by a
   quote found word for word in the persona's text, and checks the persona's place against the taluk list
   (`backend/app/data/persona_library/attributes/`, log in `docs/persona-research/base-attributes.md`). The researched
   cards still carry a few dropout-framed worry chips because the recorded intros speak them; they are listed there.
3. **Use-case enrichment** — `scripts/enrich_personas.py schema` proposes at most 12 household fields per use case
   from the district research (reviewed in `docs/persona-enrichment/*.schema.json`); `enrich_personas.py fill` fills them
   for each persona from its own text and its district's evidence, marking each value *stated*, *district evidence*,
   *conditional* or *unknown* (`backend/app/data/persona_library/enrichment/`).
4. **Evaluation** — `scripts/eval_persona_region_match.py` asks Gemma how well each persona fits encyclopedia
   descriptions of its own and other places (1–10), with place names shown and hidden, at region and district level,
   plus ranking tests; TF-IDF on the same pairs for comparison (`backend/app/data/persona_eval/{baseline,after}.json`,
   `docs/persona-eval/manual_sample.csv` for human scoring). `scripts/write_persona_eval_report.py` writes the report.

The Personas tab shows each persona's use-case attributes for the use case on screen, its base attributes, its fit
score and the evaluation summary (`GET /api/persona-library/extras/<id>`, `GET /api/persona-eval`; static:
`public/data/persona-extras/`, `public/data/persona-eval.json`). The scripts that call Claude take the deployment from
`AZURE_ANTHROPIC_DEPLOYMENT` (they were run with `claude-sonnet-4-6`).

## District income gap (use case)

The third use case, beside dropout and stunting, uses official data only:

- **Economic Survey of Karnataka 2025-26** (Directorate of Economics and Statistics): district GDDP, NDDP and per
  capita income for 2024-25 (Appendix 1.6, Tables 1.8-1.9), district per capita income since 1960-61 (Appendix 1.7),
  and the 14-state comparison (Table 1.7).
- **National Multidimensional Poverty Index: A Progress Review 2023** (NITI Aayog): each district's share of people in
  multidimensional poverty, 2015-16 and 2019-21.

`scripts/import_district_income.py <survey.pdf> <mpi.pdf>` (needs `pypdf`) parses both PDFs, cross-checks the tables
against each other and writes `backend/app/data/district_income/karnataka.json` (served at `/api/district-income`,
snapshot in `public/data/district-income.json`). Vijayanagara shares Ballari's map area, so it is listed under Ballari
and the area also gets a combined figure. Media research per district (economy, jobs, poverty, migration) was gathered by research agents following
`docs/income-research/BRIEF.md` and kept only where `scripts/verify_income_research.py` could re-fetch every cited page
and find each figure on it next to the district's name (`backend/app/data/district_research_income/`, served at
`/api/district-income/research`). Persona answers use the figures and this research as evidence. There is no analysis
run for this use case yet.

The Ask chat covers it too: `scripts/build_knowledge_pack.py` writes an `INCOME` section (state comparison, the district
ranking, how the gap opened, poverty, research tallies) and an `INCOME DISTRICT` section per district (official figures
plus the verified research). The router sends them for income words (per capita, poverty, inequality…) or, on the
income use case, for any question that does not mention school; CAVEATS rule 12 holds the income rules (output per
person, Karnataka 3rd of 14 states, no rupee growth across decades). The chat eval has income questions
(`scripts/chat_eval/questions.json`, ids `income-*`).

## Calculations and charts in the Ask chat

The chat can work figures out ("the average without Bengaluru Urban, and how many fall below it", "is stunting higher
where income is lower?", "chart dropout by region") and draws a chart with the answer. The model never does the
arithmetic:

1. `scripts/build_knowledge_pack.py` writes `tables` into the pack: the 30 map districts (dropout rate, stunting, per
   capita income, poverty), the 31 Survey income districts (income, product, population, sector shares, yearly history)
   and the 14 Survey states, each column with its unit and source id.
2. For a question with calculation words (`ANALYTIC_QUESTION` in `src/lib/worldview/analysis.ts`) the browser first
   asks the Worker with `mode: "plan"`. The Worker's server-held `planner` rules (`proxy/src/chatRules.json`) make the
   model reply with a JSON plan: fixed operations (summary, count, rank, group, correlate, compare, trend, outliers,
   share) or, for anything else, a `query` of formulas over the tables: a `where` condition, derived columns,
   `groupBy` with aggregates, sort and limit. Formulas are parsed by a small expression engine in `analysis.ts`
   (never eval'd): column names, constants, arithmetic, comparisons, and a fixed list of functions (mean, median, sum,
   percentile, weighted_mean, corr, total, lookup, rank, zscore, share, cumshare, if, pct, round, log...).
3. `runAnalysis` checks the plan and computes every figure exactly: simple and population-weighted averages (the
   weighted one reproduces Karnataka's official ₹3,86,156), counts against an earlier result, rankings, Pearson and
   Spearman correlations. Invalid steps are skipped and listed; an empty plan falls back to a normal answer.
4. The results go into the answer request as a `COMPUTED ANALYSIS` section (figures pre-formatted, with source ids,
   and its own instruction to quote them as written); the answer rules themselves are unchanged. Charts are dropped if
   the answer is a refusal. `AnalysisCharts.tsx` draws the charts (bars, scatter, line) from the operations, with hover
   values and a "How this was worked out" list. A calculation question costs two Worker calls (plan + answer), so
   the per-IP limit of 10 calls a minute is 5 such questions.

Eval: `cd backend && .venv/bin/python ../scripts/chat_eval/run_analysis_eval.py` (Gemma plans and answers; the real
executor computes via `analysis_helper.mjs`; checks the figures in the answer, citations and charts). With `--main` it
runs every `questions.json` question the planner gate fires on through the same path, with that question's own checks.

## District profiles (outside context)

Every district sheet, in both topics, has a **Profile** tab with that district's background from
[District Mocha](https://district-mocha.netlify.app/india.html), an AI-assisted development dashboard by another team:
baseline figures (population, per-capita income, GDDP, literacy, HDI, economy split), strengths, challenges,
opportunities, goals, programmes, industries and role-based actions. Items that mention the active topic are marked.
It is labelled as outside context: the figures have no per-figure sources and were not checked by this study.
Vijayanagara's page is shown under Ballari, which shares its map polygon.

- Data: `backend/app/data/district_mocha/karnataka.json` (`GET /api/district-mocha`, `public/data/district-mocha.json`
  on the static site), built by `scripts/import_district_mocha.py` from a full scrape of the site (kept outside the
  repo in `../district-mocha/`).
- Chat: each district has a `DISTRICT CONTEXT` section, tagged (OUTSIDE) and cited to its District Mocha page. It is
  sent only for background questions about a named district (economy, GDDP, HDI, population, industries, profile…)
  and is the first section dropped when the context budget is tight. CAVEATS rule 11 and the chat rules make the
  model attribute it and never use it as evidence for dropout or stunting causes.

To refresh: re-run the scraper in `../district-mocha/scraper/`, then
`python3 scripts/import_district_mocha.py ../district-mocha/district-mocha.json`, re-export the static snapshot and
rebuild the knowledge pack (`python3 scripts/build_knowledge_pack.py`).

## Wiring it to real data — the three plug points

Everything runs offline by default. There are exactly three seams to make it live:

### 1. Mapbox basemap (optional) — `VITE_MAPBOX_TOKEN`

Set a token in `.env` (see `.env.example`) to render a Mapbox **dark** basemap _under_ the
deck.gl columns. **Without a token the map still works** — deck.gl draws the districts and
columns on the dark canvas alone. The token is read in
[`WorldviewMap.tsx`](src/components/dashboard/map/WorldviewMap.tsx) (`readMapboxToken`) and
passed to `react-map-gl` in [`DeckMap.tsx`](src/components/dashboard/map/DeckMap.tsx).

### 2. District boundaries — `public/geo/india-districts.geojson`

A simplified Census-2011 district GeoJSON (760 districts, ~0.5 MB) ships in
[`public/geo/`](public/geo/). To use official Survey of India / Datameet boundaries, drop
in a replacement whose feature properties expose `st_code`, `dt_code`, `st_nm`, `district`
(LGD/Census codes) — **no code changes needed**. The typed loader
([`geo/districts.ts`](src/lib/worldview/geo/districts.ts)) recomputes centroids/bboxes on
load and keys each district as `${st_code}-${dt_code}`. If the file is missing, the map
degrades to the backdrop and the rest of the dashboard keeps working. See
[`public/geo/README.md`](public/geo/README.md).

After replacing the district file, regenerate the dissolved state-boundary layer (the bold,
always-visible state borders + solid landmass backing that keep the map reading as one
continuous piece rather than a translucent patchwork of district polygons):

```sh
node scripts/build-state-boundaries.mjs
```

This runs `turf.union` once, offline, per state and writes `public/geo/india-states.geojson`
(~80 KB). It's purely additive — `turf` is a devDependency only (never shipped to the
client), and if this file is absent the map still works, just without the dedicated
state-border/backing layers ([`geo/states.ts`](src/lib/worldview/geo/states.ts)).

### 3. Backend stream — `src/lib/worldview/stream/config.ts`

Flip **one line** to go from mock to a real backend:

```ts
// stream/config.ts
const DEFAULT_SOURCE: SourceKind = "mock"; // change to "sse"
```

…or set env vars without editing code: `VITE_WORLDVIEW_STREAM=sse` and
`VITE_WORLDVIEW_API_URL=https://your-api/worldview/stream`.

The real endpoint accepts `?q=<query>&mode=basic|medium|high|extrahigh&provider=...` and emits a **Server-Sent-Events**
stream of JSON [`WorldviewEvent`](src/lib/worldview/types.ts)s — one event object per
`data:` line, ideally mirroring the event `type` in the SSE `event:` field, ending with a
`done` (or `error`) event. The SSE client is
[`stream/sseStream.ts`](src/lib/worldview/stream/sseStream.ts); it already handles
reconnect and cancellation. To use WebSockets instead, implement one more `StreamSource`
against the same interface ([`stream/source.ts`](src/lib/worldview/stream/source.ts)) and
return it from `createStreamSource()`.

## Streaming event schema

All event types are defined in [`src/lib/worldview/types.ts`](src/lib/worldview/types.ts)
(mirrored by `backend/app/schema.py`). Every event carries a `queryRunId`.

| `type`               | payload (key fields)                                                   | drives                                |
| -------------------- | ---------------------------------------------------------------------- | ------------------------------------- |
| `query_started`      | `query`, `queryType` (`descriptive`\|`policy`), `mode`, `provider`     | run identity + answer mode            |
| `status`             | `ticker`, `phase`, `counts`, `progress` (0–1)                          | ticker + progress bar                 |
| `region_defined`     | `regionId`, `name`, `justification`, `districtIds`                     | region names                          |
| `cluster_defined`    | `clusterId`, `label`, `summary`, `representativePosts`, `regionId`     | legend, column colours                |
| `region_resolved`    | `regionId`, `clusterId`, `volume`, `confidence`, `method`              | region fills, 3D columns              |
| `deflection`         | `clusterA/B`, `level`, `unitA/B`, `point`                              | deflection panel + map arcs           |
| `answer_chunk`       | `segment` (`{ text, kind?, clusterId?, regionId?, citations? }`)       | overview + per-region persona replies |
| `research_document`  | `document` (`{ id, url, title, domain, snippet }`)                     | numbered sources                      |
| `divergence_region`  | similarity, noise floor, points only-with / only-without / reframed    | Divergence tab                        |
| `divergence_summary` | reply-similarity matrix, cross-region similarity, t-SNE points         | Divergence tab                        |
| `divergence_models`  | per region: how far two models' replies agree, each model's divergence | Divergence tab (across models)        |
| `done` / `error`     | `counts` / `message`                                                   | terminal state / reconnect            |

## Architecture

```
backend/app/
  karnataka.py              — regions, place lexicon, persona builder
  graph/build.py            — source → research → resolve_regions → cluster → aggregate
                              → deflect → synthesize → answer_regions → divergence
  graph/nodes/              — one module per stage
src/lib/worldview/
  types.ts / store.ts       — event schema + Zustand run store (applyEvent reducer)
  karnataka.ts              — region ids, names, validated colours, camera
  selectors.ts / palette.ts — legend grouping, split-region metric, colours
  stream/                   — mock (replays stream/demoRun.json) ↔ SSE swap
src/components/
  dashboard/map/            — deck.gl map: Karnataka regions (Story) / India districts (Data)
  dashboard/                — query bar, answer, legend, region, deflection, history panels
  divergence/               — Divergence tab: scores, point diffs, heatmap, t-SNE
scripts/
  build-demo-run.mjs        — rebuilds the offline demo from an SSE capture
  build-state-boundaries.mjs — dissolves districts → india-states.geojson (turf, dev-only)
```

**SSR safety.** deck.gl / mapbox-gl (which need `window`/WebGL) are `lazy`-imported and
only mounted on the client after `useEffect`, wrapped in an error boundary. The server
renders just the dark backdrop, so there is no `window is not defined` crash and no map
code in the SSR path.

**Regenerating the offline demo.** Capture a real run and rebuild the fixture:
`curl -sN "http://localhost:8001/api/worldview/stream?q=...&mode=medium" > run.sse && node scripts/build-demo-run.mjs run.sse`.

## Scripts

```sh
npm run dev       # dev server (SSR)
npm run build     # production build
npm run lint      # eslint
npm run format    # prettier --write
```

---

This project was built with [Lovable](https://lovable.dev). Commits pushed to the connected
branch sync back into the Lovable editor, so keep the branch in a working state and avoid
rewriting published history.
