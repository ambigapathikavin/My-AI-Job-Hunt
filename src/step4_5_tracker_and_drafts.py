"""STEPS 4 & 5: Human-in-the-loop apply prep + Tracker + Follow-ups + Referral notes.

CRITICAL RULE (exact video rule):
  NEVER press Apply automatically! Bots violate LinkedIn/job board rules and drop you
  into the 194-CV spam pile. This script prepares everything so YOU click Apply:
    - Official direct apply link
    - Drafted form answers using ONLY your CV (unknown fields like salary/start date left BLANK)
    - Tracker sheet (data/tracker.json & data/tracker.csv) with 3-day & 7-day follow-up dates
    - Polite follow-up message draft with [Recruiter Name] placeholder
    - Short friendly referral request message draft for weak-tie connections on LinkedIn
"""

from __future__ import annotations

import csv
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from utils import (
    DATA_DIR,
    call_llm,
    ensure_dirs,
    extract_json_block,
    load_config,
    load_cv_text,
    read_json,
    today_str,
    write_json,
)

CSV_COLUMNS = [
    "id",
    "score",
    "company",
    "title",
    "location",
    "is_remote",
    "status",
    "date_found",
    "date_applied",
    "followup_3d_date",
    "followup_7d_date",
    "replied",
    "official_url",
    "source",
    "is_staffing_agency",
    "role_mismatch_warning",
    "biggest_gap",
    "reason",
    "tailored_cv_pdf",
]


def _add_days(iso_date: str, days: int) -> str:
    try:
        dt = datetime.strptime(iso_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        dt = datetime.now(timezone.utc)
    return (dt + timedelta(days=days)).strftime("%Y-%m-%d")


def draft_application_and_outreach(
    job: dict[str, Any], cv_text: str, cfg: dict[str, Any]
) -> dict[str, Any]:
    name = cfg.get("candidate", {}).get("name", "Your Name")
    company = job.get("company", "the company")
    title = job.get("title", "this role")

    default_followup = (
        f"Hi [Recruiter Name],\n\n"
        f"I recently applied for the {title} role at {company} and wanted to briefly follow up. "
        f"I'm genuinely excited about the team's work and would be happy to share anything else helpful. "
        f"Thanks so much for your time!\n\nBest,\n{name}"
    )
    default_referral = (
        f"Hi [Connection Name],\n\n"
        f"Hope you're doing well! I noticed the {title} role open at {company} and my background "
        f"looks like a strong match. If you're comfortable, would you be open to passing my name "
        f"along or pointing me to the right person on the hiring team? No worries at all if not.\n\n"
        f"Thanks!\n{name}"
    )
    default_form = {
        "why_interested": f"Interested in {title} at {company} based on strong overlap with my experience.",
        "relevant_experience_summary": "(Add GEMINI_API_KEY/ANTHROPIC_API_KEY for tailored CV-backed draft.)",
        "earliest_start_date": "",  # Intentionally left BLANK for you to fill in
        "expected_salary": "",      # Intentionally left BLANK for you to fill in
        "work_authorization": "",   # Intentionally left BLANK for you to fill in
    }

    prompt = f"""
Prepare human-in-the-loop application & outreach drafts using ONLY the candidate's CV.
NEVER invent start date, expected salary, visa status, or experience. Leave unknown fields as "".

CV:
\"\"\"
{cv_text[:6000]}
\"\"\"

ROLE: {title} at {company} ({job.get('location')})
DESCRIPTION:
\"\"\"
{job.get('description', '')[:3500]}
\"\"\"

Return ONLY valid JSON:
{{
  "form_drafts": {{
    "why_interested": "2-3 honest sentences tied to the role and CV",
    "relevant_experience_summary": "3-4 truthful sentences from CV only",
    "earliest_start_date": "",
    "expected_salary": "",
    "work_authorization": ""
  }},
  "followup_3d_message": "Short polite follow-up with [Recruiter Name] placeholder (<= 80 words)",
  "referral_request_message": "Short friendly message to a weak-tie employee at {company} with [Connection Name] placeholder (<= 75 words)"
}}
"""
    raw, _ = call_llm(
        prompt,
        cfg,
        system_instruction="Draft concise, human-sounding, 100% truthful job search notes. Leave unknown personal fields blank.",
    )
    if raw:
        try:
            data = extract_json_block(raw)
            fd = data.get("form_drafts") or default_form
            # Always ensure personal unknowns remain blank
            fd["earliest_start_date"] = ""
            fd["expected_salary"] = ""
            fd["work_authorization"] = ""
            return {
                "form_drafts": fd,
                "followup_3d_message": str(data.get("followup_3d_message") or default_followup).strip(),
                "referral_request_message": str(data.get("referral_request_message") or default_referral).strip(),
            }
        except Exception:
            pass
    return {
        "form_drafts": default_form,
        "followup_3d_message": default_followup,
        "referral_request_message": default_referral,
    }


def write_tracker_csv(entries: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for row in entries:
            writer.writerow(row)


def run_step4_5() -> list[dict[str, Any]]:
    ensure_dirs()
    cfg = load_config()
    cv_text = load_cv_text(cfg)

    day1 = int(cfg.get("workflow", {}).get("followup_day_1", 3))
    day2 = int(cfg.get("workflow", {}).get("followup_day_2", 7))

    matches = read_json(DATA_DIR / "matches_4plus.json", {"jobs": []}).get("jobs", [])
    tailored_idx = read_json(DATA_DIR / "tailored_index.json", {})
    existing_tracker = read_json(DATA_DIR / "tracker.json", [])
    by_id: dict[str, dict[str, Any]] = {item["id"]: item for item in existing_tracker}

    today = today_str()
    added_or_updated = 0

    for job in matches:
        jid = job["id"]
        art = tailored_idx.get(jid, {})
        if jid in by_id:
            # Refresh score/metadata/links while preserving user's manual status!
            entry = by_id[jid]
            entry["score"] = job.get("score", entry.get("score"))
            entry["reason"] = job.get("reason", entry.get("reason"))
            entry["biggest_gap"] = job.get("biggest_gap", entry.get("biggest_gap"))
            entry["tailored_cv_pdf"] = art.get("tailored_cv_pdf", entry.get("tailored_cv_pdf", ""))
            if art.get("hiring_manager_note"):
                entry["hiring_manager_note"] = art["hiring_manager_note"]
            if art.get("audit"):
                entry["truth_audit"] = art["audit"]
            continue

        drafts = draft_application_and_outreach(job, cv_text, cfg)
        entry = {
            "id": jid,
            "score": job.get("score", 0.0),
            "verdict": job.get("verdict", "APPLY"),
            "company": job.get("company", ""),
            "title": job.get("title", ""),
            "location": job.get("location", ""),
            "is_remote": bool(job.get("is_remote", False)),
            "status": "Not Applied",  # YOU ALWAYS press Apply yourself!
            "date_found": today,
            "date_applied": "",
            "followup_3d_date": _add_days(today, day1),
            "followup_7d_date": _add_days(today, day2),
            "replied": "No",
            "official_url": job.get("url", ""),
            "source": ", ".join(job.get("sources", [job.get("source", "")])),
            "is_staffing_agency": bool(job.get("is_staffing_agency", False)),
            "role_mismatch_warning": job.get("role_mismatch_warning", ""),
            "biggest_gap": job.get("biggest_gap", ""),
            "reason": job.get("reason", ""),
            "one_line_verdict": job.get("one_line_verdict", ""),
            "tailored_cv_pdf": art.get("tailored_cv_pdf", ""),
            "tailored_cv_md": art.get("tailored_cv_md", ""),
            "hiring_manager_note": art.get("hiring_manager_note", ""),
            "omitted_jd_requirements": art.get("omitted_jd_requirements", []),
            "truth_audit": art.get("audit", {}),
            "form_drafts": drafts["form_drafts"],
            "followup_3d_message": drafts["followup_3d_message"],
            "referral_request_message": drafts["referral_request_message"],
        }
        by_id[jid] = entry
        added_or_updated += 1

    entries = sorted(by_id.values(), key=lambda x: (x.get("score", 0.0), x.get("date_found", "")), reverse=True)
    write_json(DATA_DIR / "tracker.json", entries)
    write_tracker_csv(entries, DATA_DIR / "tracker.csv")
    print(f"[step4-5] Tracker updated ({added_or_updated} new >= 4.00 role(s); {len(entries)} total tracked).")
    return entries


if __name__ == "__main__":
    run_step4_5()
