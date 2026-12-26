"""Deterministic table-to-text generation for simple indicator tables."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
from typing import Any

import pandas as pd


DEFAULT_TEMPLATE_PATH = Path(__file__).with_name("templates.json")


@dataclass(frozen=True)
class SummaryResult:
    text: str
    ranking: pd.DataFrame
    statistics: dict[str, Any]


def normalize_indicator(indicator: object) -> str:
    """Normalize an indicator name for configuration lookup."""
    return re.sub(r"\s+", " ", str(indicator).casefold()).strip()


@lru_cache(maxsize=4)
def load_templates(path: str | Path = DEFAULT_TEMPLATE_PATH) -> dict[str, Any]:
    """Load generation templates from JSON."""
    with Path(path).open("r", encoding="utf-8") as template_file:
        return json.load(template_file)


def indicator_settings(indicator: object) -> dict[str, str]:
    """Return configured settings or a lightweight inferred fallback."""
    indicator_text = str(indicator).strip()
    normalized = normalize_indicator(indicator_text)
    configured = load_templates()["indicators"].get(normalized)
    if configured:
        return configured

    if "percentage" in normalized or " rate" in f" {normalized}":
        kind = "percentage"
    elif "ratio" in normalized:
        kind = "ratio"
    else:
        kind = "value"

    return {"kind": kind, "label": indicator_text.casefold()}


def find_column(columns: Iterable[object], preferred_name: str) -> str | None:
    """Return a case-insensitive exact column match, if one exists."""
    target = preferred_name.strip().casefold()
    for column in columns:
        name = str(column)
        if name.strip().casefold() == target:
            return name
    return None


def parse_numeric_value(value: object) -> float:
    """Parse a table value while tolerating commas and a trailing percent sign."""
    if pd.isna(value):
        raise ValueError("value is empty")

    if isinstance(value, bool):
        raise ValueError("boolean values are not supported")

    if isinstance(value, (int, float)):
        return float(value)

    cleaned = str(value).strip().replace(",", "")
    cleaned = re.sub(r"%$", "", cleaned).strip()
    if not cleaned:
        raise ValueError("value is empty")
    return float(cleaned)


def format_number(value: float) -> str:
    """Format counts as integers and other numbers with up to two decimals."""
    if value.is_integer():
        return f"{int(value):,}"
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def generate_sentence(entity: object, indicator: object, year: object, value: object) -> str:
    """Generate one factual sentence from a table row."""
    if pd.isna(entity) or pd.isna(indicator) or pd.isna(year):
        raise ValueError("entity, indicator, and year must not be empty")

    entity_text = str(entity).strip()
    indicator_text = str(indicator).strip()
    year_text = str(year).strip()

    if not entity_text or not indicator_text or not year_text:
        raise ValueError("entity, indicator, and year must not be empty")

    numeric_value = parse_numeric_value(value)
    formatted_value = format_number(numeric_value)
    settings = indicator_settings(indicator_text)
    template = settings.get("row_template")
    if template is None:
        template = load_templates()["fallbacks"].get(
            settings["kind"], load_templates()["fallbacks"]["value"]
        )

    return template.format(
        entity=entity_text,
        indicator=indicator_text,
        year=year_text,
        value=formatted_value,
    )


def generate_narratives(
    dataframe: pd.DataFrame,
    *,
    entity_column: str,
    indicator_column: str,
    year_column: str,
    value_column: str,
) -> pd.DataFrame:
    """Append a generated_text column to a copy of the supplied table."""
    selected = [entity_column, indicator_column, year_column, value_column]
    missing = [column for column in selected if column not in dataframe.columns]
    if missing:
        raise ValueError(f"Missing columns: {', '.join(missing)}")

    if dataframe.empty:
        raise ValueError("The uploaded table has no data rows.")

    output = dataframe.copy()
    narratives: list[str] = []
    errors: list[str] = []

    for position, (_, row) in enumerate(output.iterrows(), start=2):
        try:
            narratives.append(
                generate_sentence(
                    row[entity_column],
                    row[indicator_column],
                    row[year_column],
                    row[value_column],
                )
            )
        except (TypeError, ValueError):
            errors.append(str(position))
            narratives.append("")

    if errors:
        rows = ", ".join(errors[:10])
        suffix = "..." if len(errors) > 10 else ""
        raise ValueError(
            "Could not generate text for spreadsheet row(s): "
            f"{rows}{suffix}. Check for missing labels or non-numeric values."
        )

    output["generated_text"] = narratives
    return output


def _filtered_numeric_table(
    dataframe: pd.DataFrame,
    *,
    entity_column: str,
    indicator_column: str,
    year_column: str,
    value_column: str,
    indicator: object,
    years: Iterable[object],
) -> pd.DataFrame:
    required = [entity_column, indicator_column, year_column, value_column]
    missing = [column for column in required if column not in dataframe.columns]
    if missing:
        raise ValueError(f"Missing columns: {', '.join(missing)}")

    normalized_indicator = normalize_indicator(indicator)
    selected_years = {str(year).strip() for year in years}
    mask = (
        dataframe[indicator_column].map(normalize_indicator).eq(normalized_indicator)
        & dataframe[year_column].astype(str).str.strip().isin(selected_years)
    )
    filtered = dataframe.loc[mask, required].copy()
    if filtered.empty:
        raise ValueError("No rows match the selected indicator and year.")

    parsed_values: list[float] = []
    invalid_rows: list[str] = []
    for index, value in filtered[value_column].items():
        try:
            parsed_values.append(parse_numeric_value(value))
        except (TypeError, ValueError):
            invalid_rows.append(str(index + 2 if isinstance(index, int) else index))

    if invalid_rows:
        raise ValueError(
            "Non-numeric values were found in spreadsheet row(s): "
            + ", ".join(invalid_rows[:10])
        )

    filtered["_numeric_value"] = parsed_values
    return filtered


def _join_ranked_regions(ranking: pd.DataFrame, entity_column: str) -> str:
    items = [
        f"{row[entity_column]} ({format_number(float(row['value']))})"
        for _, row in ranking.iterrows()
    ]
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return " and ".join(items)
    return ", ".join(items[:-1]) + ", and " + items[-1]


def generate_overall_summary(
    dataframe: pd.DataFrame,
    *,
    entity_column: str,
    indicator_column: str,
    year_column: str,
    value_column: str,
    indicator: object,
    year: object,
) -> SummaryResult:
    """Generate a table-level summary and descending entity ranking."""
    filtered = _filtered_numeric_table(
        dataframe,
        entity_column=entity_column,
        indicator_column=indicator_column,
        year_column=year_column,
        value_column=value_column,
        indicator=indicator,
        years=[year],
    )

    entity_values = filtered[entity_column].astype("string").str.strip()
    if entity_values.isna().any() or entity_values.eq("").any():
        raise ValueError("Entity values must not be empty.")
    if entity_values.duplicated().any():
        raise ValueError(
            "The selected indicator and year contain multiple rows for the same entity. "
            "Filter or aggregate the table before generating a ranking."
        )
    filtered[entity_column] = entity_values

    ranking = filtered[[entity_column, "_numeric_value"]].rename(
        columns={"_numeric_value": "value"}
    )
    ranking = ranking.sort_values("value", ascending=False, kind="stable").reset_index(drop=True)
    ranking.insert(0, "rank", ranking["value"].rank(method="min", ascending=False).astype(int))

    highest = ranking.iloc[0]
    lowest = ranking.iloc[-1]
    top = ranking.head(3)
    settings = indicator_settings(indicator)
    kind = settings["kind"]
    unit = "%" if kind == "percentage" else ""
    average = float(ranking["value"].mean())
    total = float(ranking["value"].sum()) if kind == "count" else None

    values = {
        "region_count": len(ranking),
        "label": settings["label"],
        "year": str(year).strip(),
        "total": format_number(total) if total is not None else "",
        "average": format_number(average),
        "highest_entity": str(highest[entity_column]),
        "highest_value": format_number(float(highest["value"])),
        "lowest_entity": str(lowest[entity_column]),
        "lowest_value": format_number(float(lowest["value"])),
        "top_count": len(top),
        "top_regions": _join_ranked_regions(top, entity_column),
        "unit": unit,
    }
    summary_key = "count" if kind == "count" else "non_additive"
    text = load_templates()["summaries"][summary_key].format(**values)

    statistics = {
        "indicator": str(indicator),
        "year": str(year),
        "region_count": len(ranking),
        "total": total,
        "average": average,
        "highest_entity": str(highest[entity_column]),
        "highest_value": float(highest["value"]),
        "lowest_entity": str(lowest[entity_column]),
        "lowest_value": float(lowest["value"]),
        "generated_text": text,
    }
    return SummaryResult(text=text, ranking=ranking, statistics=statistics)


def generate_year_comparison(
    dataframe: pd.DataFrame,
    *,
    entity_column: str,
    indicator_column: str,
    year_column: str,
    value_column: str,
    indicator: object,
    from_year: object,
    to_year: object,
) -> pd.DataFrame:
    """Compare an indicator between two years for every matching entity."""
    from_year_text = str(from_year).strip()
    to_year_text = str(to_year).strip()
    if from_year_text == to_year_text:
        raise ValueError("Choose two different academic years.")

    filtered = _filtered_numeric_table(
        dataframe,
        entity_column=entity_column,
        indicator_column=indicator_column,
        year_column=year_column,
        value_column=value_column,
        indicator=indicator,
        years=[from_year_text, to_year_text],
    )
    filtered["_year"] = filtered[year_column].astype(str).str.strip()

    duplicates = filtered.duplicated([entity_column, "_year"], keep=False)
    if duplicates.any():
        raise ValueError(
            "The selected indicator has multiple rows for the same entity and year. "
            "Filter or combine the additional categories before comparing years."
        )

    pivot = filtered.pivot(
        index=entity_column, columns="_year", values="_numeric_value"
    )
    if from_year_text not in pivot.columns or to_year_text not in pivot.columns:
        raise ValueError("Both selected years must be present in the table.")

    pivot = pivot[[from_year_text, to_year_text]].dropna().reset_index()
    if pivot.empty:
        raise ValueError("No entity has values in both selected years.")

    pivot = pivot.rename(
        columns={from_year_text: "from_value", to_year_text: "to_value"}
    )
    pivot.insert(1, "from_year", from_year_text)
    pivot.insert(2, "to_year", to_year_text)
    pivot["absolute_change"] = pivot["to_value"] - pivot["from_value"]
    pivot["percentage_change"] = (
        pivot["absolute_change"] / pivot["from_value"].replace(0, pd.NA) * 100
    )

    settings = indicator_settings(indicator)
    unit = "%" if settings["kind"] == "percentage" else ""
    templates = load_templates()["comparisons"]
    narratives = []
    for _, row in pivot.iterrows():
        change = float(row["absolute_change"])
        baseline = float(row["from_value"])
        if change == 0:
            template = templates["no_change"]
            percentage_change = "0"
        elif baseline == 0:
            template = templates["zero_baseline"]
            percentage_change = ""
        elif change > 0:
            template = templates["increase"]
            percentage_change = format_number(abs(float(row["percentage_change"])))
        else:
            template = templates["decrease"]
            percentage_change = format_number(abs(float(row["percentage_change"])))

        narratives.append(
            template.format(
                entity=row[entity_column],
                label=settings["label"],
                from_value=format_number(float(row["from_value"])),
                to_value=format_number(float(row["to_value"])),
                from_year=from_year_text,
                to_year=to_year_text,
                percentage_change=percentage_change,
                unit=unit,
            )
        )

    pivot["generated_text"] = narratives
    return pivot
