# Table-to-Text Generation for Regional Indicators

Part of **Narrative Spaces** at Web Science Lab, IIIT Bangalore.

Contributors include Ankit Karwasra and Sarthak Goyal. Mentor Aparna M.

A Streamlit application that converts CSV or Excel indicator tables into factual text using Python calculations and editable JSON templates. It does not call a language model or paid API.

## Features

- Map entity, indicator, academic year and numeric value columns.
- Generate one narrative per row.
- Summarise one indicator/year with averages, extrema, rankings and totals where meaningful.
- Compare entities across two years, with absolute and percentage changes.
- Preview and export results as CSV.
- Handle supported numeric formatting, missing/invalid values, duplicate entities and zero baselines. Percentages and ratios are not summed as counts.

## Setup and run

Python 3.11 is recommended. From this folder:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

On Windows PowerShell activate with `.venv\Scripts\Activate.ps1`.

Upload `examples/sample_indicators.csv` to try the three modes. Its regions and values are synthetic. Use `state` as entity, `indicator` as indicator, `year` as academic year and `value` as numeric value. For example, Region A has 100 schools in 2023-24 and 110 in 2024-25, a rise of 10 (10%).

## Code layout

| File | Role |
| --- | --- |
| `app.py` | Upload, column mapping, mode selection, preview and download interface |
| `table_to_text.py` | Validation, calculations and sentence generation |
| `templates.json` | Indicator wording and measure types |
| `tests/test_table_to_text.py` | Regression checks for generation and edge cases |
| `examples/sample_indicators.csv` | Small synthetic input |

## Tests

```bash
python -m unittest discover -s tests -v
```

All 13 existing tests passed during packaging. Dependencies are bounded compatibility ranges, not a fully locked environment.

## Current limitations

Input must already be tabular and contain meaningful indicator definitions. The application does not verify source statistics, scrape websites, ingest APIs or rewrite text using an LLM. Broader datasets and additional reviewed templates are future work.
