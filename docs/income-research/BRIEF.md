# Income media research: brief for each research agent

You research **why some Karnataka districts produce far more income per person than others**, and what the local
press and official reports say about each district's economy, jobs, poverty and migration. The output feeds the
"District Income Gap" use case of a research dashboard. A script will **re-fetch every page you cite and drop any
claim it cannot verify**, so cite carefully.

## Context

`docs/income-research/districts.json` holds, for every district: its id, name, `searchNames` (spellings and main
towns to search for), and its official figures:

- per capita income for 2024-25, its rank of 31, and multiple of the state average (Economic Survey of Karnataka 2025-26)
- share of the state economy and the district's economy by sector
- share of people multidimensionally poor in 2015-16 and 2019-21 (NITI Aayog)

Use these figures to aim your searches (e.g. Kalaburagi is last of 31: why?). **Never cite them as findings**: they
are already on the dashboard.

## What to find, per district

1. **Reasons** the district's income per person is where it is: dependence on rain-fed farming, drought, irrigation,
   industry and jobs (or their absence), migration for work, wages, land, infrastructure, education and skills,
   investment, mining, IT/services, tourism, plantations, ports, government funds (e.g. Article 371J / KKRDB for
   Kalyana Karnataka), and any other cause the sources give.
2. **Key facts** about the local economy: figures in the press or official reports (migration counts, MGNREGA demand,
   factory closures, investment announced, unemployment, crop losses, wages, etc.).
3. **Headlines**: recent district news on the economy, jobs, poverty or migration.
4. **Responses**: government or other programmes aimed at the district's economy (industrial corridors, irrigation
   projects, KKRDB spending, skilling, new industrial areas), with their status if reported.
5. **Why the official figure looks as it does** (`officialWhy`): does local reporting explain the district's rank? Use
   `supported` (sources explain it), `partly`, or `no-evidence`.

## Where to look

Use WebSearch to find pages. **Open every page you cite with the project's page reader**, which shows the page exactly
as the verifier will see it (WebFetch summarises pages, so its text cannot be quoted):

```bash
backend/.venv/bin/python docs/income-research/read_page.py "<url>" <district name> <alias>
```

It prints the title, outlet, date and the passages around the words you give. If it says `UNREADABLE` or that the
district does not appear, do not cite that page; find another. Good sources: The Hindu, Deccan Herald, The New
Indian Express, Times of India, The South First, IndiaSpend, Down To Earth, Scroll, The Wire, Star of Mysore,
Udayavani, Prajavani, Vijay Karnataka, government sites (karnataka.gov.in, pib.gov.in, district *.nic.in pages),
research papers and NGO reports. Run about 8-10 searches per district: the district name with words like economy,
per capita income, poverty, migration, jobs, industry, unemployment, drought, irrigation, MGNREGA, investment,
backward, KKRDB.

## Rules (the verifier enforces these)

- **Cite only pages you opened with read_page.py** and that **name the district** (or one of its `searchNames`) in the
  text. Prefer ordinary HTML articles: PDFs and pages behind logins or bot checks cannot be re-checked and will be dropped.
- **Every number in a claim must appear on a cited page, written the same way** (e.g. "1.2 lakh" stays "1.2 lakh";
  do not convert units or round), and **next to the district's name** on that page, unless the page is about the
  district. Statewide or national figures go only in `keyFacts`, with a label starting `Statewide:`.
- For every claim give `quote`: a short **verbatim** passage (at most 15 words) copied from read_page.py's output for
  the cited page. It only helps the verifier locate the claim and is never published.
- Avoid figures in names where you can ("Article 371J" is fine; do not add figures the page does not state).
- District-specific evidence only. Do not use a statewide article as evidence about a district unless it says something
  specific about that district.
- Paraphrase; do not invent; if you find little, say little and set `coverage` to `thin`. An honest thin file is
  better than a padded one.
- Note the page's date if it shows one.

## Output

Write **only** your own districts' files, one district at a time: finish and write each file before starting the
next. Make no other edits and do not run git. Write one JSON file per district to `docs/income-research/candidates/<districtId>.json` (create the file with the
Write tool), exactly this shape:

```json
{
  "districtId": "29-579",
  "name": "Kalaburagi",
  "headline": "<= 25 words: the best-evidenced takeaway on this district's economy and income",
  "summary": "60-100 words: what the sources say about why income per person is where it is",
  "pages": [
    {"id": 1, "url": "https://...", "title": "page title", "outlet": "Deccan Herald", "date": "2025-03-14"}
  ],
  "reasons": [
    {"factor": "<= 6 words", "category": "farm-dependence | drought-irrigation | industry-jobs | migration | services-it | infrastructure | education-skills | mining-resources | tourism-plantation | governance-funds | social-structure | other",
     "detail": "<= 40 words, specific to this district", "evidence": "strong | moderate | thin",
     "sources": [1], "quote": "verbatim passage from source 1"}
  ],
  "keyFacts": [{"label": "<= 8 words incl. year", "value": "figure exactly as on the page", "sources": [1], "quote": "..."}],
  "headlines": [{"source": 1, "takeaway": "<= 25 words", "quote": "..."}],
  "responses": [{"text": "<= 30 words: programme or official action", "sources": [1], "quote": "..."}],
  "officialWhy": {"verdict": "supported | partly | no-evidence", "why": "<= 60 words",
                  "proof": [{"claim": "<= 40 words", "sources": [1], "quote": "..."}]},
  "coverage": "rich | moderate | thin",
  "gaps": "<= 40 words: what you looked for but did not find",
  "searches": ["the queries you ran"]
}
```

Up to 6 reasons, 6 key facts, 8 headlines, 4 responses, 20 pages. Page ids are 1, 2, 3... in your file. Write the
file, then check that it parses as JSON. When all your districts are written, reply with one line per district:
`<districtId> <name>: <coverage>, <n> pages, <n> reasons`.
