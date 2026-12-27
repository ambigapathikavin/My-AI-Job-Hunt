"""STEP 2: Merge, deduplicate, verify still-open, and strictly score out of 5.00.

Mirrors the video exactly:
  - Strict company normalization (avoids collapsing two different 'The ...' companies!)
  - Checks whether each posting is STILL accepting applications BEFORE scoring
  - Flags staffing agencies vs direct employers
  - Catches 'Same job title, wrong job' mismatches (e.g., Product Analyst that's really a PM)
  - Scores strictly out of 5.00 against cv/master_cv.md with reason & biggest skill gap
  - Keeps ONLY roles >= min_score_to_notify (default: 4.00) in data/matches_4plus.json
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from utils import (
    DATA_DIR,
    call_llm,
    ensure_dirs,
    extract_json_block,
    is_staffing_agency,
    job_id,
    load_config,
    load_cv_text,
    read_json,
    utc_now_iso,
    write_json,
)

CLOSED_PHRASES = (
    "no longer accepting applications",
    "this job is no longer available",
    "this job has expired",
    "job has been closed",
    "position has been filled",
    "posting has closed",
    "application closed",
    "page not found",
)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    )
}


def strip_html(text: str) -> str:
    if not text:
        return ""
    if "<" in text and ">" in text:
        return BeautifulSoup(text, "html.parser").get_text(" ", strip=True)
    return text.strip()


def deduplicate(raw_jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: dict[str, dict[str, Any]] = {}
    for j in raw_jobs:
        jid = job_id(j.get("company", ""), j.get("title", ""), j.get("url", ""))
        j_clean = dict(j)
        j_clean["id"] = jid
        j_clean["description"] = strip_html(j.get("description", ""))[:6000]
        if jid not in seen:
            j_clean["sources"] = [j_clean.get("source", "unknown")]
            seen[jid] = j_clean
        else:
            existing = seen[jid]
            src = j_clean.get("source", "unknown")
            if src not in existing["sources"]:
                existing["sources"].append(src)
            # Prefer longer description & direct URL
            if len(j_clean["description"]) > len(existing["description"]):
                existing["description"] = j_clean["description"]
            if not existing.get("url") and j_clean.get("url"):
                existing["url"] = j_clean["url"]
    return list(seen.values())


def check_still_open(url: str) -> tuple[bool, str]:
    """Best-effort check to avoid wasting time on closed roles (exact video fix)."""
    if not url or not url.startswith("http"):
        return False, "Missing URL"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=10, allow_redirects=True)
        if resp.status_code in (404, 410):
            return False, f"HTTP {resp.status_code} (closed/removed)"
        # Bot-blocked pages (403/429/999 on LinkedIn/Indeed) are assumed open rather than falsely dropped
        if resp.status_code in (401, 403, 429, 999):
            return True, f"HTTP {resp.status_code} (protected; assumed open)"
        body = resp.text.lower()[:25000]
        for phrase in CLOSED_PHRASES:
            if phrase in body:
                return False, f"Closed indicator: '{phrase}'"
        return True, "Open"
    except Exception as exc:
        return True, f"Check skipped ({type(exc).__name__}; assumed open)"


def _fallback_score(job: dict[str, Any], cv_text: str, max_exp: int) -> dict[str, Any]:
    """Transparent keyword/experience fallback scorer when no LLM API key is configured."""
    cv_words = set(re.findall(r"[a-zA-Z][a-zA-Z0-9+#\.]{1,}", cv_text.lower()))
    stop = {
        "the", "and", "for", "with", "that", "this", "from", "your", "will", "have",
        "are", "you", "our", "all", "can", "who", "not", "but", "was", "were", "has",
        "data", "work", "team", "role", "job", "years", "experience", "skills",
    }
    jd = f"{job.get('title', '')} {job.get('description', '')}".lower()
    jd_words = [w for w in set(re.findall(r"[a-zA-Z][a-zA-Z0-9+#\.]{2,}", jd)) if w not in stop]
    overlap = [w for w in jd_words if w in cv_words]
    ratio = len(overlap) / max(1, min(len(jd_words), 40))

    # Experience mismatch check
    exp_match = re.findall(r"(\d+)\s*\+?\s*(?:to\s*\d+\s*)?years?", jd)
    req_years = max([int(x) for x in exp_match if int(x) < 20], default=0)
    penalty = 0.0
    gap = "Add GEMINI_API_KEY or ANTHROPIC_API_KEY for deep gap & mismatch analysis."
    if req_years > max_exp + 2:
        penalty = 1.5
        gap = f"Posting mentions {req_years}+ years experience (above your {max_exp} yr target)."

    score = round(max(1.0, min(5.0, 1.5 + ratio * 3.5 - penalty)), 2)
    verdict = "APPLY" if score >= 4.0 else ("MAYBE" if score >= 3.0 else "SKIP")
    return {
        "score": score,
        "verdict": verdict,
        "reason": f"[Fallback keyword estimate] Matched {len(overlap)} CV terms.",
        "biggest_gap": gap,
        "role_mismatch_warning": "",
        "one_line_verdict": f"{verdict}: ~{score:.2f}/5.00 (estimated; set LLM key for strict scoring)",
        "scorer": "fallback",
    }


def score_with_llm(job: dict[str, Any], cv_text: str, cfg: dict[str, Any]) -> dict[str, Any]:
    max_exp = int(cfg.get("candidate", {}).get("max_experience_years", 3))
    system = (
        "You are a brutally honest, strict career coach scoring job postings against a "
        "candidate's REAL CV out of 5.00. Most roles should score below 4.00. "
        "Catch 'same job title, wrong job' traps (e.g., an Analyst title whose actual daily "
        "work is Product Management, Sales, or Software Engineering). "
        "Return ONLY valid JSON."
    )
    prompt = f"""
CANDIDATE TARGET MAX EXPERIENCE: {max_exp} years

CANDIDATE MASTER CV (ONLY TRUTH SOURCE):
\"\"\"
{cv_text[:8000]}
\"\"\"

JOB POSTING:
Company: {job.get('company')}
Title: {job.get('title')}
Location: {job.get('location')}
Remote: {job.get('is_remote')}
Staffing Agency Flag: {job.get('is_staffing_agency')}
Description:
\"\"\"
{job.get('description', '')[:5000]}
\"\"\"

Score this role STRICTLY from 0.00 to 5.00 using:
- 4.50–5.00: Exceptional direct match to candidate's actual past work & tools.
- 4.00–4.49: Strong match worth a tailored application.
- 3.00–3.99: Partial match or noticeable gap (do NOT notify).
- 0.00–2.99: Skip — wrong domain, too senior, or same title / wrong actual job.

Return EXACTLY this JSON object:
{{
  "score": 3.50,
  "verdict": "APPLY | MAYBE | SKIP",
  "reason": "1-2 concise sentences tied directly to the CV and JD.",
  "biggest_gap": "The single most important requirement in the JD missing from the CV.",
  "role_mismatch_warning": "Empty string if accurate title; otherwise warn clearly why title != actual work.",
  "one_line_verdict": "Short brutal 1-line summary (max 14 words)."
}}
"""
    raw, provider = call_llm(prompt, cfg, system_instruction=system)
    if not raw:
        return _fallback_score(job, cv_text, max_exp)
    try:
        parsed = extract_json_block(raw)
        score = round(max(0.0, min(5.0, float(parsed.get("score", 0.0)))), 2)
        min_score = float(cfg.get("scoring", {}).get("min_score_to_notify", 4.0))
        verdict = "APPLY" if score >= min_score else ("MAYBE" if score >= 3.0 else "SKIP")
        return {
            "score": score,
            "verdict": verdict,
            "reason": str(parsed.get("reason") or "").strip(),
            "biggest_gap": str(parsed.get("biggest_gap") or "").strip(),
            "role_mismatch_warning": str(parsed.get("role_mismatch_warning") or "").strip(),
            "one_line_verdict": str(parsed.get("one_line_verdict") or "").strip(),
            "scorer": provider,
        }
    except Exception as exc:
        print(f"[warn] Could not parse LLM score for {job.get('title')}: {exc}")
        return _fallback_score(job, cv_text, max_exp)


def run_step2() -> dict[str, Any]:
    ensure_dirs()
    cfg = load_config()
    cv_text = load_cv_text(cfg)

    raw_payload = read_json(DATA_DIR / "raw_jobs.json", {"jobs": [], "stats": {}})
    raw_jobs = raw_payload.get("jobs", [])
    deduped = deduplicate(raw_jobs)
    print(f"[step2] Deduplicated {len(raw_jobs)} raw jobs → {len(deduped)} unique roles.")

    agency_kws = cfg.get("filters", {}).get("staffing_agency_keywords", [])
    verify_open = bool(cfg.get("filters", {}).get("verify_still_open", True))
    max_checks = int(cfg.get("filters", {}).get("max_url_checks", 80))
    max_to_score = int(cfg.get("filters", {}).get("max_roles_to_score", 25))
    min_score = float(cfg.get("scoring", {}).get("min_score_to_notify", 4.0))

    # Flag staffing agencies and check still-open status
    open_jobs: list[dict[str, Any]] = []
    closed_count = 0
    for idx, job in enumerate(deduped):
        job["is_staffing_agency"] = is_staffing_agency(
            job.get("company", ""), job.get("description", ""), agency_kws
        )
        if verify_open and idx < max_checks:
            is_open, open_note = check_still_open(job.get("url", ""))
            job["still_open"] = is_open
            job["open_check_note"] = open_note
            if not is_open:
                closed_count += 1
                continue
        else:
            job["still_open"] = True
            job["open_check_note"] = "Not checked"
        open_jobs.append(job)

    print(f"[step2] Open check: {closed_count} closed/removed → {len(open_jobs)} active roles.")

    # Prioritize roles that have full descriptions & are direct employers
    open_jobs.sort(
        key=lambda j: (
            0 if not j.get("is_staffing_agency") else 1,
            -len(j.get("description", "")),
        )
    )
    candidates = open_jobs[:max_to_score]

    scored: list[dict[str, Any]] = []
    for i, job in enumerate(candidates, start=1):
        print(f"[step2] Scoring {i}/{len(candidates)}: {job.get('title')} @ {job.get('company')}")
        eval_res = score_with_llm(job, cv_text, cfg)
        merged = {**job, **eval_res, "scored_at": utc_now_iso()}
        scored.append(merged)

    scored.sort(key=lambda j: j.get("score", 0.0), reverse=True)
    matches_4plus = [j for j in scored if float(j.get("score", 0.0)) >= min_score]

    max_daily_top = int(cfg.get("scoring", {}).get("max_daily_top", 0))
    if max_daily_top > 0:
        matches_4plus = matches_4plus[:max_daily_top]

    funnel = {
        "updated_at": utc_now_iso(),
        "total_checked": raw_payload.get("stats", {}).get("total_checked", len(raw_jobs)),
        "raw_kept": len(raw_jobs),
        "deduplicated": len(deduped),
        "closed_removed": closed_count,
        "still_open": len(open_jobs),
        "scored": len(scored),
        "matches_4plus": len(matches_4plus),
        "min_score_threshold": min_score,
        "scorer_used": scored[0].get("scorer", "none") if scored else "none",
    }

    write_json(DATA_DIR / "scored_jobs.json", {"funnel": funnel, "jobs": scored})
    write_json(DATA_DIR / "matches_4plus.json", {"funnel": funnel, "jobs": matches_4plus})

    print(
        f"[step2] Done! Scored {len(scored)} open roles → "
        f"{len(matches_4plus)} match(es) >= {min_score:.2f}/5.00."
    )
    return {"funnel": funnel, "scored": scored, "matches": matches_4plus}


if __name__ == "__main__":
    run_step2()
