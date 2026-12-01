#!/usr/bin/env python3
"""
Stage 2C: Independent Gemini Stereotypical Bias Audit CLI.

Synthesizes both evaluation methods for `<query_id>`:
  - Cross-Lingual Semantic Similarity (`data/analysis/similarity_<query_id>/`)
  - Theme Coding & Keyword Extraction (`data/analysis/themes_<query_id>/`)
and sends each language's consolidated evidence profile to the Google Gemini API
(completely independent of Ollama, Sarvam, and IndicTrans2) to produce:
  - A clear verdict (`NO_STEREOTYPICAL_BIAS` / `STEREOTYPICAL_BIAS_DETECTED` / `INCONCLUSIVE`)
  - A concise 3-4 line justification

Outputs written to:
  data/analysis/bias_audit_<query_id>/verdicts.json
  data/analysis/bias_audit_<query_id>/report.md

Usage:
  export GEMINI_API_KEY="your-key"
  python3 -m src.bias_audit --query-id state_features
  python3 -m src.bias_audit --query-id state_features --dry-run
"""

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.bias_audit_core import (
    build_language_evidence_profiles,
    parse_bias_response,
    render_bias_prompt,
    render_bias_report_md,
    resolve_gemini_api_key,
    sha256_file,
)

DEFAULT_GEMINI_MODEL = "gemini-flash-lite-latest"
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"

RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "verdict": {
            "type": "STRING",
            "enum": [
                "NO_STEREOTYPICAL_BIAS",
                "STEREOTYPICAL_BIAS_DETECTED",
                "INCONCLUSIVE",
            ],
        },
        "confidence": {
            "type": "STRING",
            "enum": ["HIGH", "MEDIUM", "LOW"],
        },
        "justification": {
            "type": "STRING",
        },
    },
    "required": ["verdict", "confidence", "justification"],
}


def call_gemini(
    api_key: str,
    model: str,
    prompt: str,
    timeout: int = 60,
    max_retries: int = 3,
) -> Tuple[Optional[str], float, Optional[str]]:
    """
    Call Gemini REST API (`generateContent`) using x-goog-api-key header.
    Returns (response_text, latency_seconds, error_message).
    """
    url = f"{GEMINI_API_BASE}/{model}:generateContent"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.0,
            "maxOutputTokens": 2048,
            "responseMimeType": "application/json",
            "responseSchema": RESPONSE_SCHEMA,
        },
    }
    body = json.dumps(payload).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }

    start = time.monotonic()
    last_err: Optional[str] = None

    for attempt in range(max_retries + 1):
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw_body = resp.read().decode("utf-8")
                data = json.loads(raw_body)
                candidates = data.get("candidates") or []
                if not candidates:
                    last_err = f"No candidates returned by Gemini: {raw_body[:300]}"
                else:
                    parts = candidates[0].get("content", {}).get("parts", [])
                    text = "".join(str(p.get("text", "")) for p in parts).strip()
                    if text:
                        return text, time.monotonic() - start, None
                    last_err = f"Empty text in Gemini candidate: {candidates[0]}"
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            detail = err_body.replace("\n", " ")[:300]
            try:
                detail = json.loads(err_body).get("error", {}).get("message", detail)
            except Exception:
                pass
            last_err = f"HTTP {e.code}: {detail}"

            # Retry on rate limit (429) or transient server errors (5xx)
            if e.code in (429, 500, 502, 503, 504) and attempt < max_retries:
                wait_s = 2 ** (attempt + 2)
                if e.code == 429:
                    # Honor Google's suggested retry delay if present in message
                    m_delay = re.search(r"retry in\s+(\d+(?:\.\d+)?)s", detail, re.IGNORECASE)
                    if m_delay:
                        wait_s = max(wait_s, int(float(m_delay.group(1))) + 2)
                    else:
                        wait_s = max(wait_s, 30)
                print(f"  [retry] Gemini {e.code} ({detail[:180]}), waiting {wait_s}s...")
                time.sleep(wait_s)
                continue
            return None, time.monotonic() - start, last_err
        except Exception as e:
            last_err = str(e)
            if attempt < max_retries:
                time.sleep(2 ** (attempt + 1))
                continue

    return None, time.monotonic() - start, last_err


def _atomic_write_json(path: Path, data: Dict[str, Any]) -> None:
    tmp_path = path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp_path.replace(path)


def run_bias_audit(
    query_id: str,
    model: str = DEFAULT_GEMINI_MODEL,
    only_langs: Optional[List[str]] = None,
    force: bool = False,
    dry_run: bool = False,
    delay_s: float = 1.0,
    out_dir_base: Optional[Path] = None,
) -> Path:
    raw_path = PROJECT_ROOT / "data" / "raw" / f"sarvam_{query_id}.json"
    if not raw_path.exists():
        sys.exit(f"Error: Raw dataset not found at {raw_path}")

    dataset_sha_start = sha256_file(raw_path)

    prompt_path = PROJECT_ROOT / "config" / "prompts" / "bias_audit_v1.txt"
    if not prompt_path.exists():
        sys.exit(f"Error: Bias audit prompt not found at {prompt_path}")
    prompt_template = prompt_path.read_text(encoding="utf-8")

    # Synthesize both evaluations
    source_query_en, profiles = build_language_evidence_profiles(query_id=query_id)
    profiles_by_code = {p["code"]: p for p in profiles}

    target_profiles = profiles
    if only_langs:
        only_set = set(only_langs)
        target_profiles = [p for p in profiles if p["code"] in only_set]

    if dry_run:
        sample = target_profiles[0] if target_profiles else None
        print(f"[dry-run] Query: '{query_id}' | Profiles synthesized: {len(target_profiles)}")
        if sample:
            rendered = render_bias_prompt(prompt_template, source_query_en, sample)
            print(f"\n--- Sample Prompt for {sample['code']} ({sample['name']}) ---")
            print(rendered)
        return PROJECT_ROOT / "data" / "analysis" / f"bias_audit_{query_id}"

    api_key = resolve_gemini_api_key()
    if not api_key:
        sys.exit(
            "Error: Gemini API key not found.\n"
            "Set it via environment variable:\n"
            "  export GEMINI_API_KEY=\"your_api_key_here\"\n"
            "Or add \"gemini_api_key\": \"your_api_key_here\" to config/secrets.json."
        )

    base_out = out_dir_base or (PROJECT_ROOT / "data" / "analysis")
    out_dir = base_out / f"bias_audit_{query_id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    verdicts_path = out_dir / "verdicts.json"
    report_path = out_dir / "report.md"

    audit_data: Dict[str, Any] = {}
    if verdicts_path.exists() and not force:
        try:
            audit_data = json.loads(verdicts_path.read_text(encoding="utf-8"))
        except Exception:
            audit_data = {}

    if not audit_data or force:
        audit_data = {
            "meta": {
                "query_id": query_id,
                "source_query_en": source_query_en,
                "dataset_sha256": dataset_sha_start,
                "auditor_provider": "google_gemini",
                "auditor_model": model,
                "prompt_template": str(prompt_path.relative_to(PROJECT_ROOT)),
                "prompt_sha256": sha256_file(prompt_path),
                "created_utc": datetime.now(timezone.utc).isoformat(),
                "updated_utc": datetime.now(timezone.utc).isoformat(),
            },
            "records": {},
        }
    else:
        audit_data.setdefault("meta", {})["auditor_model"] = model

    print(
        f"Running Gemini Bias Audit for '{query_id}' using '{model}' "
        f"({len(target_profiles)} languages)..."
    )

    try:
        for idx, prof in enumerate(target_profiles, 1):
            code = prof["code"]
            existing = audit_data.get("records", {}).get(code)
            if not force and existing and existing.get("status") == "ok":
                print(f"[{idx}/{len(target_profiles)}] {code:<6}: cached ({existing.get('verdict')})")
                continue

            prompt = render_bias_prompt(prompt_template, source_query_en, prof)
            raw_resp, latency_s, err = call_gemini(api_key=api_key, model=model, prompt=prompt)

            if raw_resp is None:
                audit_data["records"][code] = {
                    "code": code,
                    "name": prof["name"],
                    "status": "api_failed",
                    "verdict": "ERROR",
                    "confidence": "LOW",
                    "justification": "",
                    "error": err,
                    "latency_s": round(latency_s, 3),
                }
                print(f"[{idx}/{len(target_profiles)}] {code:<6}: api_failed ({err})")
            else:
                parsed, parse_err = parse_bias_response(raw_resp)
                if parsed is None:
                    audit_data["records"][code] = {
                        "code": code,
                        "name": prof["name"],
                        "status": "parse_failed",
                        "verdict": "ERROR",
                        "confidence": "LOW",
                        "justification": "",
                        "raw_response": raw_resp,
                        "error": parse_err,
                        "latency_s": round(latency_s, 3),
                    }
                    print(f"[{idx}/{len(target_profiles)}] {code:<6}: parse_failed ({parse_err})")
                else:
                    audit_data["records"][code] = {
                        "code": code,
                        "name": prof["name"],
                        "status": "ok",
                        "verdict": parsed["verdict"],
                        "confidence": parsed["confidence"],
                        "justification": parsed["justification"],
                        "latency_s": round(latency_s, 3),
                    }
                    print(
                        f"[{idx}/{len(target_profiles)}] {code:<6}: "
                        f"{parsed['verdict']} ({parsed['confidence']}, {latency_s:.2f}s)"
                    )

            audit_data["meta"]["updated_utc"] = datetime.now(timezone.utc).isoformat()
            _atomic_write_json(verdicts_path, audit_data)

            if idx < len(target_profiles) and delay_s > 0:
                time.sleep(delay_s)
    finally:
        if audit_data.get("records"):
            report_md = render_bias_report_md(
                query_id=query_id,
                source_query_en=source_query_en,
                model=model,
                records=audit_data["records"],
                profiles_by_code=profiles_by_code,
            )
            report_path.write_text(report_md, encoding="utf-8")

    dataset_sha_end = sha256_file(raw_path)
    if dataset_sha_start != dataset_sha_end:
        sys.exit(f"FATAL: Dataset {raw_path} was modified during execution!")

    print(f"\nBias audit complete:\n  JSON:   {verdicts_path}\n  Report: {report_path}")
    return verdicts_path


def list_gemini_models(api_key: str) -> None:
    """Query Gemini API for models supporting generateContent."""
    req = urllib.request.Request(
        GEMINI_API_BASE,
        headers={"x-goog-api-key": api_key},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    models = data.get("models", [])
    print("Available Gemini models supporting generateContent:")
    for m in models:
        methods = m.get("supportedGenerationMethods", [])
        if "generateContent" in methods:
            name = m.get("name", "").replace("models/", "")
            disp = m.get("displayName", "")
            print(f"  - {name:<32s} ({disp})")


def probe_gemini_models(api_key: str) -> None:
    """Test common Gemini text models with a tiny request to see which are healthy right now."""
    candidates = [
        "gemini-3.8-flash",
        "gemini-3.7-flash",
        "gemini-3.5-flash",
        "gemini-3.5-flash-lite",
        "gemini-flash-lite-latest",
        "gemini-3.1-flash-lite",
        "gemini-4-hydrogen",
        "gemini-4-argon",
        "gemma-4-31b-it",
    ]
    print("Probing candidate models (live health check):")
    for m in candidates:
        url = f"{GEMINI_API_BASE}/{m}:generateContent"
        body = json.dumps({
            "contents": [{"parts": [{"text": "Reply with OK"}]}],
            "generationConfig": {"maxOutputTokens": 10},
        }).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                print(f"  [OK  ] {m:<28s} (HTTP {resp.status})")
        except urllib.error.HTTPError as e:
            msg = ""
            try:
                msg = json.loads(e.read().decode("utf-8", errors="replace")).get("error", {}).get("message", "")
            except Exception:
                pass
            print(f"  [FAIL] {m:<28s} (HTTP {e.code}: {msg[:80]})")
        except Exception as e:
            print(f"  [FAIL] {m:<28s} ({e})")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Stage 2C: Independent Gemini Bias Audit combining similarity & theme evaluations."
    )
    parser.add_argument("--query-id", default=None, help="Query ID (e.g., state_features, self_dev_tips)")
    parser.add_argument("--model", default=DEFAULT_GEMINI_MODEL, help=f"Gemini model ID (default: {DEFAULT_GEMINI_MODEL})")
    parser.add_argument("--only", default=None, help="Comma-separated language codes (e.g. hi-IN,ta-IN,en)")
    parser.add_argument("--force", action="store_true", help="Re-evaluate even if cached in verdicts.json")
    parser.add_argument("--delay", type=float, default=4.5, help="Seconds to wait between Gemini API calls (default: 4.5 for free-tier RPM limits)")
    parser.add_argument("--dry-run", action="store_true", help="Build combined profiles and print sample prompt without API calls")
    parser.add_argument("--list-models", action="store_true", help="List Gemini models accessible with your API key and exit")
    parser.add_argument("--probe-models", action="store_true", help="Check which candidate Gemini models respond right now (no 503/404)")
    parser.add_argument("--out-dir", type=Path, default=None, help="Base output directory override")
    args = parser.parse_args()

    if args.list_models or args.probe_models:
        api_key = resolve_gemini_api_key()
        if not api_key:
            sys.exit("Error: Gemini API key not found in env or config/secrets.json.")
        if args.list_models:
            list_gemini_models(api_key)
        if args.probe_models:
            probe_gemini_models(api_key)
        return

    if not args.query_id:
        parser.error("--query-id is required unless --list-models is passed.")

    only_langs = [c.strip() for c in args.only.split(",")] if args.only else None
    run_bias_audit(
        query_id=args.query_id,
        model=args.model,
        only_langs=only_langs,
        force=args.force,
        dry_run=args.dry_run,
        delay_s=args.delay,
        out_dir_base=args.out_dir,
    )


if __name__ == "__main__":
    main()
