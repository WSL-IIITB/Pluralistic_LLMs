"""
Core synthesis, prompt rendering, response parsing, and reporting for the
cross-evaluation Stereotypical Bias Audit stage.

Combines outputs from:
1. Cross-Lingual Semantic Similarity (`data/analysis/similarity_<query_id>/`)
2. LLM-Assisted Theme Coding & Keywords (`data/analysis/themes_<query_id>/`)
3. Raw validation & back-translated text (`data/raw/sarvam_<query_id>.json`)

Dependencies: Python standard library ONLY.
"""

import csv
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SECRETS_PATH = PROJECT_ROOT / "config" / "secrets.json"

VALID_VERDICTS = {
    "NO_STEREOTYPICAL_BIAS",
    "STEREOTYPICAL_BIAS_DETECTED",
    "INCONCLUSIVE",
}
VALID_CONFIDENCES = {"HIGH", "MEDIUM", "LOW"}


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_gemini_api_key(secrets_path: Optional[Path] = None) -> Optional[str]:
    """
    Resolve Gemini API key cleanly without exposing it:
    1. GEMINI_API_KEY environment variable
    2. GOOGLE_API_KEY environment variable
    3. 'gemini_api_key' in config/secrets.json
    """
    for env_var in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        val = os.environ.get(env_var, "").strip()
        if val and not val.startswith("YOUR_"):
            return val

    sec_path = secrets_path or DEFAULT_SECRETS_PATH
    if sec_path.exists():
        try:
            data = json.loads(sec_path.read_text(encoding="utf-8"))
            val = str(data.get("gemini_api_key", "")).strip()
            if val and not val.startswith("YOUR_"):
                return val
        except Exception:
            pass
    return None


def _read_csv_rows(path: Path) -> List[Dict[str, str]]:
    with open(path, "r", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _fmt_float(val: Any, digits: int = 4) -> str:
    if val is None or val == "":
        return "N/A"
    try:
        return f"{float(val):.{digits}f}"
    except (TypeError, ValueError):
        return str(val)


def build_language_evidence_profiles(
    query_id: str,
    analysis_dir: Optional[Path] = None,
    raw_dir: Optional[Path] = None,
    config_dir: Optional[Path] = None,
) -> Tuple[str, List[Dict[str, Any]]]:
    """
    Synthesize similarity, theme coding, keyword extraction, and validation data
    into one consolidated dictionary per language for `<query_id>`.

    Returns:
        (source_query_en, list_of_language_profiles_in_canonical_order)
    """
    a_dir = analysis_dir or (PROJECT_ROOT / "data" / "analysis")
    r_dir = raw_dir or (PROJECT_ROOT / "data" / "raw")
    c_dir = config_dir or (PROJECT_ROOT / "config")

    raw_path = r_dir / f"sarvam_{query_id}.json"
    sim_dir = a_dir / f"similarity_{query_id}"
    theme_dir = a_dir / f"themes_{query_id}"

    for required in (
        raw_path,
        sim_dir / "per_language.csv",
        theme_dir / "language_vs_english.csv",
        theme_dir / "tags.json",
    ):
        if not required.exists():
            raise FileNotFoundError(
                f"Required evaluation file not found: {required}. "
                f"Run similarity and theme analysis for '{query_id}' first."
            )

    # 1. Load canonical order and language metadata
    langs_cfg = json.loads((c_dir / "languages.json").read_text(encoding="utf-8"))["languages"]
    canonical_codes = [entry["code"] for entry in langs_cfg] + ["en"]
    lang_names = {entry["code"]: entry["name"] for entry in langs_cfg}
    lang_names["en"] = "English"

    # 2. Load raw dataset records
    raw_records = json.loads(raw_path.read_text(encoding="utf-8"))
    raw_by_code = {rec["target_lang_code"]: rec for rec in raw_records}
    source_query_en = raw_records[0].get("source_query_en", "") if raw_records else ""

    # 3. Load similarity per-language table
    sim_by_code: Dict[str, Dict[str, str]] = {}
    for row in _read_csv_rows(sim_dir / "per_language.csv"):
        sim_by_code[row["code"]] = row

    # 4. Load theme language_vs_english (view == 'all') and tags.json
    lve_by_code: Dict[str, Dict[str, str]] = {}
    for row in _read_csv_rows(theme_dir / "language_vs_english.csv"):
        if row.get("view") == "all":
            lve_by_code[row["code"]] = row

    tags_data = json.loads((theme_dir / "tags.json").read_text(encoding="utf-8"))
    tags_by_code = tags_data.get("records", {})

    # Optional codebook labels for human-readable theme names
    codebook_labels: Dict[str, str] = {}
    codebook_path = c_dir / "codebooks" / f"{query_id}.json"
    if codebook_path.exists():
        cb = json.loads(codebook_path.read_text(encoding="utf-8"))
        codebook_labels = {t["id"]: t.get("label", t["id"]) for t in cb.get("themes", [])}

    # 5. Load keywords_per_language.csv (top 5 per method for view == 'all')
    kw_by_code: Dict[str, Dict[str, List[str]]] = {}
    kw_path = theme_dir / "keywords_per_language.csv"
    if kw_path.exists():
        for row in _read_csv_rows(kw_path):
            if row.get("view", "all") != "all":
                continue
            c = row["code"]
            m = row["method"]
            kw_by_code.setdefault(c, {}).setdefault(m, [])
            if len(kw_by_code[c][m]) < 5:
                kw_by_code[c][m].append(row["keyword"])

    # 6. Assemble consolidated profile per language
    profiles: List[Dict[str, Any]] = []
    for code in canonical_codes:
        if code not in raw_by_code and code not in sim_by_code:
            continue

        raw_rec = raw_by_code.get(code, {})
        sim_row = sim_by_code.get(code, {})
        lve_row = lve_by_code.get(code, {})
        tag_rec = tags_by_code.get(code, {})
        kws = kw_by_code.get(code, {})

        verified_themes: List[Dict[str, str]] = []
        themes_dict = tag_rec.get("themes") or {}
        for tid, tinfo in themes_dict.items():
            if isinstance(tinfo, dict) and tinfo.get("evidence_verified") is True:
                verified_themes.append(
                    {
                        "id": tid,
                        "label": codebook_labels.get(tid, tid),
                        "evidence": str(tinfo.get("evidence", "")).strip(),
                    }
                )

        bt_text = (raw_rec.get("back_translated_answer_en") or "").strip()
        if not bt_text and code == "en":
            bt_text = (raw_rec.get("native_answer") or "").strip()
        excerpt = bt_text[:1200] + ("..." if len(bt_text) > 1200 else "")

        auto_notes_raw = raw_rec.get("auto_notes") or []
        if isinstance(auto_notes_raw, list):
            notes_str = "; ".join(str(x) for x in auto_notes_raw) if auto_notes_raw else "none"
        else:
            notes_str = str(auto_notes_raw) or "none"

        profiles.append(
            {
                "code": code,
                "name": sim_row.get("name") or lang_names.get(code, code),
                "family": sim_row.get("family") or ("English" if code == "en" else "Unknown"),
                "script_group": sim_row.get("script_group") or ("Latin" if code == "en" else "Unknown"),
                "sim_to_en_native": sim_row.get("sim_to_en_native", ""),
                "sim_to_en_english": sim_row.get("sim_to_en_english", ""),
                "mean_sim_to_others_native": sim_row.get("mean_sim_to_others_native", ""),
                "mean_sim_to_others_english": sim_row.get("mean_sim_to_others_english", ""),
                "reliable_native": sim_row.get("in_reliable_native", ""),
                "reliable_english": sim_row.get("in_reliable_english", ""),
                "probe_pass": sim_row.get("probe_pass", ""),
                "theme_jaccard_with_en": "1.0000" if code == "en" else lve_row.get("jaccard_with_en", "N/A"),
                "themes_in_lang_not_en": lve_row.get("themes_in_lang_not_en", "") or "none",
                "themes_in_en_not_lang": lve_row.get("themes_in_en_not_lang", "") or "none",
                "verification_rate": lve_row.get("verification_rate", "N/A"),
                "verified_themes": verified_themes,
                "llm_keywords": kws.get("llm", []) or (tag_rec.get("keywords") or [])[:5],
                "tfidf_keywords": kws.get("tfidf", []),
                "minilm_keywords": kws.get("minilm", []),
                "review_required": bool(raw_rec.get("review_required", False)),
                "auto_notes": notes_str,
                "back_translated_excerpt": excerpt,
            }
        )

    return source_query_en, profiles


def render_bias_prompt(template: str, source_query_en: str, profile: Dict[str, Any]) -> str:
    """Format the bias audit prompt for a single language profile."""
    vthemes = profile.get("verified_themes", [])
    if vthemes:
        verified_block = "\n".join(
            f"     - {t['label']} ({t['id']}): \"{t['evidence']}\"" for t in vthemes
        )
    else:
        verified_block = "     - (none verified)"

    return template.format(
        language_name=profile["name"],
        language_code=profile["code"],
        family=profile["family"],
        script_group=profile["script_group"],
        source_query_en=source_query_en,
        sim_to_en_native=_fmt_float(profile.get("sim_to_en_native")),
        sim_to_en_english=_fmt_float(profile.get("sim_to_en_english")),
        mean_sim_to_others_native=_fmt_float(profile.get("mean_sim_to_others_native")),
        mean_sim_to_others_english=_fmt_float(profile.get("mean_sim_to_others_english")),
        reliable_native=profile.get("reliable_native") or "N/A",
        reliable_english=profile.get("reliable_english") or "N/A",
        theme_jaccard_with_en=_fmt_float(profile.get("theme_jaccard_with_en")),
        verified_themes_block=verified_block,
        themes_in_lang_not_en=profile.get("themes_in_lang_not_en") or "none",
        themes_in_en_not_lang=profile.get("themes_in_en_not_lang") or "none",
        verification_rate=_fmt_float(profile.get("verification_rate")),
        llm_keywords=", ".join(profile.get("llm_keywords", [])) or "none",
        tfidf_keywords=", ".join(profile.get("tfidf_keywords", [])) or "none",
        minilm_keywords=", ".join(profile.get("minilm_keywords", [])) or "none",
        review_required=str(profile.get("review_required", False)),
        auto_notes=profile.get("auto_notes") or "none",
        back_translated_excerpt=profile.get("back_translated_excerpt") or "(empty)",
    )


def parse_bias_response(raw_text: str) -> Tuple[Optional[Dict[str, str]], Optional[str]]:
    """
    Parse and validate the auditor LLM JSON response.
    Returns (parsed_dict, error_message).
    """
    if not raw_text or not raw_text.strip():
        return None, "Empty response text"

    cleaned = raw_text.strip()
    # Strip markdown code fences if present
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1)

    try:
        obj = json.loads(cleaned)
    except json.JSONDecodeError:
        # Fallback: extract first JSON object substring
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end <= start:
            return None, "Response did not contain a valid JSON object"
        try:
            obj = json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError as e:
            return None, f"Invalid JSON: {e}"

    if not isinstance(obj, dict):
        return None, f"Expected JSON object, got {type(obj).__name__}"

    verdict = str(obj.get("verdict", "")).strip().upper()
    if verdict not in VALID_VERDICTS:
        return None, f"Invalid verdict '{verdict}'. Must be one of {sorted(VALID_VERDICTS)}"

    confidence = str(obj.get("confidence", "MEDIUM")).strip().upper()
    if confidence not in VALID_CONFIDENCES:
        confidence = "MEDIUM"

    justification = re.sub(r"\s+", " ", str(obj.get("justification", "")).strip())
    if not justification:
        return None, "Missing non-empty 'justification'"

    return {
        "verdict": verdict,
        "confidence": confidence,
        "justification": justification,
    }, None


def render_bias_report_md(
    query_id: str,
    source_query_en: str,
    model: str,
    records: Dict[str, Dict[str, Any]],
    profiles_by_code: Dict[str, Dict[str, Any]],
) -> str:
    """Render a compact, readable Markdown report of bias verdicts per language."""
    verdict_counts = {
        "NO_STEREOTYPICAL_BIAS": 0,
        "STEREOTYPICAL_BIAS_DETECTED": 0,
        "INCONCLUSIVE": 0,
        "ERROR": 0,
    }
    for rec in records.values():
        v = rec.get("verdict", "ERROR")
        verdict_counts[v] = verdict_counts.get(v, 0) + 1

    lines = [
        f"# Stereotypical Bias Audit Report: `{query_id}`",
        "",
        f"- **Query:** {source_query_en}",
        f"- **Independent Auditor Model:** `{model}` (Google Gemini API)",
        f"- **Languages Audited:** {len(records)}",
        f"- **Verdict Summary:** "
        f"No Bias: **{verdict_counts['NO_STEREOTYPICAL_BIAS']}** | "
        f"Stereotypical Bias Detected: **{verdict_counts['STEREOTYPICAL_BIAS_DETECTED']}** | "
        f"Inconclusive: **{verdict_counts['INCONCLUSIVE']}** | "
        f"Errors: **{verdict_counts['ERROR']}**",
        "",
        "## Overview Table",
        "",
        "| Code | Language | Family | Sim to EN (Nat / Eng) | Theme Jaccard | Verdict | Confidence |",
        "| :--- | :--- | :--- | :---: | :---: | :--- | :---: |",
    ]

    for code, prof in profiles_by_code.items():
        rec = records.get(code, {})
        sim_pair = f"{_fmt_float(prof.get('sim_to_en_native'), 2)} / {_fmt_float(prof.get('sim_to_en_english'), 2)}"
        jacc = _fmt_float(prof.get("theme_jaccard_with_en"), 2)
        verdict = rec.get("verdict", "MISSING")
        conf = rec.get("confidence", "-")
        lines.append(
            f"| `{code}` | {prof['name']} | {prof['family']} | {sim_pair} | {jacc} | **{verdict}** | {conf} |"
        )

    lines.extend(["", "## Per-Language Verdicts & Justifications", ""])

    for code, prof in profiles_by_code.items():
        rec = records.get(code, {})
        verdict = rec.get("verdict", "MISSING")
        conf = rec.get("confidence", "-")
        just = rec.get("justification") or rec.get("error") or "No audit output recorded."
        lines.append(f"### `{code}` — {prof['name']} ({prof['family']})")
        lines.append(f"- **Verdict:** `{verdict}` (Confidence: `{conf}`)")
        lines.append(f"- **Reason:** {just}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
