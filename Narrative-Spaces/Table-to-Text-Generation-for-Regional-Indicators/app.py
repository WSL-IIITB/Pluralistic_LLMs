"""Streamlit interface for the lightweight table-to-text generator."""

from __future__ import annotations

from io import BytesIO

import pandas as pd
import streamlit as st

from table_to_text import (
    find_column,
    generate_narratives,
    generate_overall_summary,
    generate_year_comparison,
)


st.set_page_config(page_title="Table-to-Text Generator", page_icon="📄")
st.title("Table-to-Text Generator")
st.caption("Upload a CSV or Excel table, generate factual text, and download the results as CSV.")


def select_column(label: str, columns: list[str], preferred: str) -> str:
    detected = find_column(columns, preferred)
    default_index = columns.index(detected) if detected is not None else 0
    return st.selectbox(label, columns, index=default_index)


uploaded_file = st.file_uploader("Upload a table", type=["csv", "xlsx"])

if uploaded_file is not None:
    try:
        uploaded_bytes = uploaded_file.getvalue()

        if uploaded_file.name.lower().endswith(".csv"):
            dataframe = pd.read_csv(BytesIO(uploaded_bytes))
        else:
            excel_file = pd.ExcelFile(BytesIO(uploaded_bytes), engine="openpyxl")
            selected_sheet = st.selectbox("Sheet", excel_file.sheet_names)
            dataframe = pd.read_excel(excel_file, sheet_name=selected_sheet)

        dataframe.columns = [str(column).strip() for column in dataframe.columns]

        if dataframe.empty or not len(dataframe.columns):
            st.error("The selected table is empty.")
            st.stop()

        st.subheader("Input preview")
        st.dataframe(dataframe, use_container_width=True, hide_index=True)

        st.subheader("Choose columns")
        columns = list(dataframe.columns)
        left, right = st.columns(2)

        with left:
            entity_column = select_column("Entity column", columns, "state")
            indicator_column = select_column("Indicator column", columns, "indicator")

        with right:
            year_column = select_column("Year column", columns, "year")
            value_column = select_column("Value column", columns, "value")

        valid_mapping = len(
            {entity_column, indicator_column, year_column, value_column}
        ) == 4
        if not valid_mapping:
            st.error("Choose a different table column for each field.")

        row_tab, summary_tab, comparison_tab = st.tabs(
            ["Row narratives", "Table summary", "Year comparison"]
        )

        with row_tab:
            st.write("Generate one factual sentence for every table row.")
            if st.button("Generate row narratives", type="primary") and valid_mapping:
                try:
                    result = generate_narratives(
                        dataframe,
                        entity_column=entity_column,
                        indicator_column=indicator_column,
                        year_column=year_column,
                        value_column=value_column,
                    )
                except ValueError as error:
                    st.error(str(error))
                else:
                    st.subheader("Generated narratives")
                    st.dataframe(result, use_container_width=True, hide_index=True)

                    csv_bytes = result.to_csv(index=False).encode("utf-8-sig")
                    st.download_button(
                        "Download CSV",
                        data=csv_bytes,
                        file_name="table_to_text_output.csv",
                        mime="text/csv",
                    )
                    st.success(f"Generated {len(result):,} narratives.")

        indicators = sorted(
            dataframe[indicator_column].dropna().astype(str).unique().tolist()
        )

        with summary_tab:
            st.write("Generate statistics, a short summary, and a descending ranking.")
            if indicators:
                summary_indicator = st.selectbox(
                    "Indicator", indicators, key="summary_indicator"
                )
                summary_years = sorted(
                    dataframe.loc[
                        dataframe[indicator_column].astype(str).eq(summary_indicator),
                        year_column,
                    ]
                    .dropna()
                    .astype(str)
                    .unique()
                    .tolist()
                )
                summary_year = st.selectbox(
                    "Academic year", summary_years, key="summary_year"
                )

                if st.button("Generate table summary") and valid_mapping:
                    try:
                        summary = generate_overall_summary(
                            dataframe,
                            entity_column=entity_column,
                            indicator_column=indicator_column,
                            year_column=year_column,
                            value_column=value_column,
                            indicator=summary_indicator,
                            year=summary_year,
                        )
                    except ValueError as error:
                        st.error(str(error))
                    else:
                        st.info(summary.text)
                        total = summary.statistics["total"]
                        metric_columns = st.columns(4)
                        metric_columns[0].metric(
                            "Regions", summary.statistics["region_count"]
                        )
                        metric_columns[1].metric(
                            "Total", f"{total:,.2f}".rstrip("0").rstrip(".") if total is not None else "Not additive"
                        )
                        metric_columns[2].metric(
                            "Average", f"{summary.statistics['average']:,.2f}".rstrip("0").rstrip(".")
                        )
                        metric_columns[3].metric(
                            "Highest", summary.statistics["highest_entity"]
                        )
                        st.dataframe(
                            summary.ranking, use_container_width=True, hide_index=True
                        )
                        summary_csv = pd.DataFrame(
                            [summary.statistics]
                        ).to_csv(index=False).encode("utf-8-sig")
                        st.download_button(
                            "Download summary CSV",
                            data=summary_csv,
                            file_name="table_summary.csv",
                            mime="text/csv",
                        )

        with comparison_tab:
            st.write("Compare the same indicator across two academic years.")
            if indicators:
                comparison_indicator = st.selectbox(
                    "Indicator", indicators, key="comparison_indicator"
                )
                comparison_years = sorted(
                    dataframe.loc[
                        dataframe[indicator_column].astype(str).eq(comparison_indicator),
                        year_column,
                    ]
                    .dropna()
                    .astype(str)
                    .unique()
                    .tolist()
                )

                if len(comparison_years) < 2:
                    st.info("This indicator needs at least two academic years for comparison.")
                else:
                    year_columns = st.columns(2)
                    with year_columns[0]:
                        from_year = st.selectbox(
                            "From year", comparison_years, index=0, key="from_year"
                        )
                    with year_columns[1]:
                        to_year = st.selectbox(
                            "To year",
                            comparison_years,
                            index=len(comparison_years) - 1,
                            key="to_year",
                        )

                    if st.button("Generate year comparison") and valid_mapping:
                        try:
                            comparison = generate_year_comparison(
                                dataframe,
                                entity_column=entity_column,
                                indicator_column=indicator_column,
                                year_column=year_column,
                                value_column=value_column,
                                indicator=comparison_indicator,
                                from_year=from_year,
                                to_year=to_year,
                            )
                        except ValueError as error:
                            st.error(str(error))
                        else:
                            st.dataframe(
                                comparison, use_container_width=True, hide_index=True
                            )
                            comparison_csv = comparison.to_csv(index=False).encode(
                                "utf-8-sig"
                            )
                            st.download_button(
                                "Download comparison CSV",
                                data=comparison_csv,
                                file_name="year_comparison.csv",
                                mime="text/csv",
                            )
                            st.success(
                                f"Generated {len(comparison):,} year comparisons."
                            )

    except (OSError, ValueError, pd.errors.ParserError) as error:
        st.error(f"The file could not be read: {error}")
