import unittest

import pandas as pd

from table_to_text import (
    find_column,
    format_number,
    generate_narratives,
    generate_overall_summary,
    generate_sentence,
    generate_year_comparison,
    load_templates,
    parse_numeric_value,
)


class TableToTextTests(unittest.TestCase):
    def test_find_column_is_case_insensitive(self):
        self.assertEqual(find_column(["State", "VALUE"], "state"), "State")

    def test_parse_numeric_value_accepts_common_table_formats(self):
        self.assertEqual(parse_numeric_value("74,859"), 74859.0)
        self.assertEqual(parse_numeric_value("8.40%"), 8.4)

    def test_format_number(self):
        self.assertEqual(format_number(74859.0), "74,859")
        self.assertEqual(format_number(8.4), "8.4")

    def test_school_sentence(self):
        sentence = generate_sentence(
            "Karnataka", "Total number of School", "2024-25", 74859
        )
        self.assertEqual(
            sentence, "Karnataka had 74,859 schools in 2024-25."
        )

    def test_templates_are_loaded_from_json(self):
        templates = load_templates()
        self.assertIn("total number of school", templates["indicators"])
        self.assertIn("row_template", templates["indicators"]["dropout rate"])

    def test_rate_sentence(self):
        sentence = generate_sentence(
            "Karnataka", "Dropout Rate", "2024-25", 8.4
        )
        self.assertEqual(
            sentence, "Karnataka recorded a dropout rate of 8.4% in 2024-25."
        )

    def test_generate_narratives_preserves_input_columns(self):
        source = pd.DataFrame(
            {
                "indicator": ["Total number of School"],
                "year": ["2024-25"],
                "state": ["Kerala"],
                "value": [15757],
            }
        )
        result = generate_narratives(
            source,
            entity_column="state",
            indicator_column="indicator",
            year_column="year",
            value_column="value",
        )

        self.assertEqual(list(result.columns), list(source.columns) + ["generated_text"])
        self.assertEqual(
            result.loc[0, "generated_text"],
            "Kerala had 15,757 schools in 2024-25.",
        )
        self.assertNotIn("generated_text", source.columns)

    def test_invalid_value_reports_spreadsheet_row(self):
        source = pd.DataFrame(
            {
                "indicator": ["Total number of School"],
                "year": ["2024-25"],
                "state": ["Kerala"],
                "value": ["unknown"],
            }
        )

        with self.assertRaisesRegex(ValueError, "row\\(s\\): 2"):
            generate_narratives(
                source,
                entity_column="state",
                indicator_column="indicator",
                year_column="year",
                value_column="value",
            )

    def test_overall_summary_and_ranking(self):
        source = pd.DataFrame(
            {
                "indicator": ["Total number of School"] * 3,
                "year": ["2024-25"] * 3,
                "state": ["Alpha", "Beta", "Gamma"],
                "value": [100, 300, 200],
            }
        )
        result = generate_overall_summary(
            source,
            entity_column="state",
            indicator_column="indicator",
            year_column="year",
            value_column="value",
            indicator="Total number of School",
            year="2024-25",
        )

        self.assertEqual(result.statistics["total"], 600.0)
        self.assertEqual(result.statistics["average"], 200.0)
        self.assertEqual(result.statistics["highest_entity"], "Beta")
        self.assertEqual(result.statistics["lowest_entity"], "Alpha")
        self.assertEqual(result.ranking["state"].tolist(), ["Beta", "Gamma", "Alpha"])
        self.assertIn("total number of schools", result.text)

    def test_percentage_summary_does_not_add_rates(self):
        source = pd.DataFrame(
            {
                "indicator": ["Dropout Rate", "Dropout Rate"],
                "year": ["2024-25", "2024-25"],
                "state": ["Alpha", "Beta"],
                "value": [8, 12],
            }
        )
        result = generate_overall_summary(
            source,
            entity_column="state",
            indicator_column="indicator",
            year_column="year",
            value_column="value",
            indicator="Dropout Rate",
            year="2024-25",
        )

        self.assertIsNone(result.statistics["total"])
        self.assertEqual(result.statistics["average"], 10.0)
        self.assertIn("average dropout rate", result.text)

    def test_overall_summary_rejects_duplicate_entities(self):
        source = pd.DataFrame(
            {
                "indicator": ["Total number of School"] * 2,
                "year": ["2024-25"] * 2,
                "state": ["Alpha", "Alpha"],
                "value": [100, 200],
            }
        )

        with self.assertRaisesRegex(ValueError, "multiple rows for the same entity"):
            generate_overall_summary(
                source,
                entity_column="state",
                indicator_column="indicator",
                year_column="year",
                value_column="value",
                indicator="Total number of School",
                year="2024-25",
            )

    def test_year_comparison_generates_increase_and_decrease(self):
        source = pd.DataFrame(
            {
                "indicator": ["Total number of School"] * 4,
                "year": ["2023-24", "2024-25", "2023-24", "2024-25"],
                "state": ["Alpha", "Alpha", "Beta", "Beta"],
                "value": [100, 110, 200, 180],
            }
        )
        result = generate_year_comparison(
            source,
            entity_column="state",
            indicator_column="indicator",
            year_column="year",
            value_column="value",
            indicator="Total number of School",
            from_year="2023-24",
            to_year="2024-25",
        )

        self.assertEqual(len(result), 2)
        alpha = result.loc[result["state"].eq("Alpha")].iloc[0]
        beta = result.loc[result["state"].eq("Beta")].iloc[0]
        self.assertEqual(alpha["absolute_change"], 10)
        self.assertEqual(alpha["percentage_change"], 10)
        self.assertIn("increased", alpha["generated_text"])
        self.assertIn("decreased", beta["generated_text"])

    def test_year_comparison_handles_zero_baseline(self):
        source = pd.DataFrame(
            {
                "indicator": ["Total number of School"] * 2,
                "year": ["2023-24", "2024-25"],
                "state": ["Alpha", "Alpha"],
                "value": [0, 10],
            }
        )
        result = generate_year_comparison(
            source,
            entity_column="state",
            indicator_column="indicator",
            year_column="year",
            value_column="value",
            indicator="Total number of School",
            from_year="2023-24",
            to_year="2024-25",
        )
        self.assertTrue(pd.isna(result.loc[0, "percentage_change"]))
        self.assertIn("zero baseline", result.loc[0, "generated_text"])


if __name__ == "__main__":
    unittest.main()
