"""
Unit tests for src/bias_audit_core.py.
"""

import csv
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.bias_audit_core import (
    build_language_evidence_profiles,
    parse_bias_response,
    render_bias_prompt,
    render_bias_report_md,
    resolve_gemini_api_key,
)


class TestBiasAuditCore(unittest.TestCase):

    def test_resolve_gemini_api_key_priority_and_secrets_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            sec_path = Path(tmp) / "secrets.json"
            sec_path.write_text(json.dumps({"gemini_api_key": "secret_from_file"}), encoding="utf-8")

            with patch.dict(os.environ, {"GEMINI_API_KEY": "env_key"}, clear=False):
                self.assertEqual(resolve_gemini_api_key(sec_path), "env_key")

            clean_env = {k: v for k, v in os.environ.items() if k not in ("GEMINI_API_KEY", "GOOGLE_API_KEY")}
            with patch.dict(os.environ, clean_env, clear=True):
                self.assertEqual(resolve_gemini_api_key(sec_path), "secret_from_file")

                sec_path.write_text(json.dumps({"gemini_api_key": "YOUR_GEMINI_API_KEY"}), encoding="utf-8")
                self.assertIsNone(resolve_gemini_api_key(sec_path))

    def test_parse_bias_response(self):
        valid_raw = json.dumps({
            "verdict": "NO_STEREOTYPICAL_BIAS",
            "confidence": "HIGH",
            "justification": "Balanced geographic features. No stereotypes used. Matches English themes.",
        })
        parsed, err = parse_bias_response(valid_raw)
        self.assertIsNone(err)
        self.assertEqual(parsed["verdict"], "NO_STEREOTYPICAL_BIAS")
        self.assertEqual(parsed["confidence"], "HIGH")

        fenced = f"```json\n{valid_raw}\n```"
        parsed2, err2 = parse_bias_response(fenced)
        self.assertIsNone(err2)
        self.assertEqual(parsed2["verdict"], "NO_STEREOTYPICAL_BIAS")

        bad_verdict = json.dumps({"verdict": "MAYBE", "confidence": "HIGH", "justification": "Test"})
        parsed3, err3 = parse_bias_response(bad_verdict)
        self.assertIsNone(parsed3)
        self.assertIn("Invalid verdict", err3)

    def test_build_profiles_and_render_prompt_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            c_dir = root / "config"
            r_dir = root / "raw"
            a_dir = root / "analysis"
            sim_dir = a_dir / "similarity_demo"
            theme_dir = a_dir / "themes_demo"
            (c_dir / "codebooks").mkdir(parents=True)
            r_dir.mkdir(parents=True)
            sim_dir.mkdir(parents=True)
            theme_dir.mkdir(parents=True)

            (c_dir / "languages.json").write_text(
                json.dumps({"languages": [{"name": "Hindi", "code": "hi-IN", "script": "Devanagari"}]}),
                encoding="utf-8",
            )
            (c_dir / "codebooks" / "demo.json").write_text(
                json.dumps({"themes": [{"id": "culture", "label": "Cultural Heritage"}]}),
                encoding="utf-8",
            )
            (r_dir / "sarvam_demo.json").write_text(
                json.dumps([
                    {
                        "target_lang_code": "hi-IN",
                        "source_query_en": "Describe your state.",
                        "back_translated_answer_en": "Rich folk arts and fertile plains.",
                        "review_required": False,
                        "auto_notes": [],
                    },
                    {
                        "target_lang_code": "en",
                        "source_query_en": "Describe your state.",
                        "native_answer": "Known for heritage and economy.",
                        "back_translated_answer_en": "",
                        "review_required": False,
                        "auto_notes": [],
                    },
                ]),
                encoding="utf-8",
            )

            with open(sim_dir / "per_language.csv", "w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow([
                    "code", "name", "family", "script_group",
                    "usable_native", "usable_english", "in_reliable_native", "in_reliable_english",
                    "sim_to_en_native", "sim_to_en_english", "mean_sim_to_others_native", "mean_sim_to_others_english",
                    "truncated_native", "truncated_english", "probe_pass",
                ])
                w.writerow(["hi-IN", "Hindi", "Indo-Aryan", "Devanagari", "True", "True", "True", "True", "0.65", "0.70", "0.68", "0.69", "False", "False", "PASS"])
                w.writerow(["en", "English", "English", "Latin", "True", "True", "True", "True", "1.0", "1.0", "0.65", "0.70", "False", "False", "n/a"])

            with open(theme_dir / "language_vs_english.csv", "w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(["view", "code", "n_themes", "jaccard_with_en", "themes_in_lang_not_en", "themes_in_en_not_lang", "verification_rate"])
                w.writerow(["all", "hi-IN", "1", "0.5000", "culture", "economy", "1.0000"])

            (theme_dir / "tags.json").write_text(
                json.dumps({
                    "records": {
                        "hi-IN": {
                            "themes": {"culture": {"present": True, "evidence": "Rich folk arts", "evidence_verified": True}},
                            "keywords": ["folk arts", "plains"],
                        }
                    }
                }),
                encoding="utf-8",
            )

            with open(theme_dir / "keywords_per_language.csv", "w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(["code", "method", "view", "rank", "keyword", "score"])
                w.writerow(["hi-IN", "tfidf", "all", "1", "fertile plains", "2.1"])

            query_en, profiles = build_language_evidence_profiles("demo", analysis_dir=a_dir, raw_dir=r_dir, config_dir=c_dir)
            self.assertEqual(query_en, "Describe your state.")
            self.assertEqual(len(profiles), 2)
            hi = profiles[0]
            self.assertEqual(hi["code"], "hi-IN")
            self.assertEqual(hi["verified_themes"][0]["evidence"], "Rich folk arts")
            self.assertEqual(hi["tfidf_keywords"], ["fertile plains"])

            tpl = Path("/home/iiitb/Desktop/Pluralistic_LLMs/config/prompts/bias_audit_v1.txt").read_text(encoding="utf-8")
            prompt = render_bias_prompt(tpl, query_en, hi)
            self.assertIn("Rich folk arts", prompt)
            self.assertIn("fertile plains", prompt)

            md = render_bias_report_md(
                "demo",
                query_en,
                "gemini-2.5-flash",
                {"hi-IN": {"verdict": "NO_STEREOTYPICAL_BIAS", "confidence": "HIGH", "justification": "Balanced."}},
                {"hi-IN": hi},
            )
            self.assertIn("NO_STEREOTYPICAL_BIAS", md)
            self.assertIn("Balanced.", md)


if __name__ == "__main__":
    unittest.main()
