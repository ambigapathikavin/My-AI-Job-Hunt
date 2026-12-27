"""Orchestrator: Runs the full 7-step AI Job Hunt workflow & exports docs/data.json.

Usage:
  python src/pipeline.py                 # Full run (Steps 1 -> 2 -> 3 -> 4/5 -> Dashboard -> Step 7)
  python src/pipeline.py --dry-notify    # Full run, preview Email alert without sending
  python src/pipeline.py --skip-scrape   # Re-score & rebuild dashboard from existing raw_jobs.json
  python src/pipeline.py --export-only   # Refresh docs/data.json for the web app without scraping/scoring
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from step1_find_roles import run_step1
from step2_score_roles import run_step2, deduplicate
from step3_tailor_cv import run_step3
from step4_5_tracker_and_drafts import run_step4_5
from step7_notify_email import run_step7
from utils import (
    DATA_DIR,
    DOCS_DIR,
    ensure_dirs,
    load_config,
    load_cv_text,
    read_json,
    utc_now_iso,
    write_json,
)


def export_dashboard_data() -> None:
    """Exports consolidated JSON for the Career-Ops-style web app (docs/index.html)."""
    cfg = load_config()
    scored_payload = read_json(DATA_DIR / "scored_jobs.json", {"funnel": {}, "jobs": []})
    raw_payload = read_json(DATA_DIR / "raw_jobs.json", {"stats": {}, "jobs": []})
    tracker = read_json(DATA_DIR / "tracker.json", [])

    scored_ids = {j.get("id") for j in scored_payload.get("jobs", [])}
    tracked_ids = {j.get("id") for j in tracker}

    compact_scored = []
    for j in scored_payload.get("jobs", []):
        compact_scored.append(
            {
                "id": j.get("id"),
                "score": j.get("score", 0.0),
                "verdict": j.get("verdict", "SKIP"),
                "company": j.get("company", ""),
                "title": j.get("title", ""),
                "location": j.get("location", ""),
                "date_posted": j.get("date_posted", ""),
                "is_remote": bool(j.get("is_remote", False)),
                "official_url": j.get("url", ""),
                "source": ", ".join(j.get("sources", [j.get("source", "")])),
                "is_staffing_agency": bool(j.get("is_staffing_agency", False)),
                "role_mismatch_warning": j.get("role_mismatch_warning", ""),
                "reason": j.get("reason", ""),
                "biggest_gap": j.get("biggest_gap", ""),
                "one_line_verdict": j.get("one_line_verdict", ""),
                "still_open": bool(j.get("still_open", True)),
                "open_check_note": j.get("open_check_note", ""),
                "scored_at": j.get("scored_at", ""),
            }
        )

    # Deduplicated unscored roles for the Pipeline "INBOX" tab
    inbox_roles = []
    for j in deduplicate(raw_payload.get("jobs", [])):
        if j.get("id") in scored_ids or j.get("id") in tracked_ids:
            continue
        inbox_roles.append(
            {
                "id": j.get("id"),
                "company": j.get("company", ""),
                "title": j.get("title", ""),
                "location": j.get("location", ""),
                "date_posted": j.get("date_posted", ""),
                "is_remote": bool(j.get("is_remote", False)),
                "official_url": j.get("url", ""),
                "source": ", ".join(j.get("sources", [j.get("source", "")])),
                "is_staffing_agency": False,
                "status": "Inbox",
            }
        )

    try:
        cv_text = load_cv_text(cfg)
    except Exception:
        cv_text = ""

    # Redact personal contact details before exporting to public docs/data.json
    cv_public = re.sub(r"[\w\.\-+]+@[\w\.\-]+\.\w+", "[hidden email]", cv_text)
    cv_public = re.sub(r"(?<!\d)(?:\+?\d[\d\s\-]{7,}\d)(?!\d)", "[hidden phone]", cv_public)

    search_cfg = cfg.get("search", {})
    notif_cfg = cfg.get("notifications", {})
    payload = {
        "generated_at": utc_now_iso(),
        "candidate_name": cfg.get("candidate", {}).get("name", ""),
        "candidate_email": "",
        "candidate_location": "India",
        "min_score_threshold": float(cfg.get("scoring", {}).get("min_score_to_notify", 4.0)),
        "target_titles": search_cfg.get("target_titles", []),
        "locations": search_cfg.get("locations", []),
        "schedule": {
            "cron_utc": "30 2 * * *",
            "label": "Daily at 8:00 AM IST (02:30 UTC)",
            "email_enabled": bool(notif_cfg.get("email_enabled", True)),
            "email_to": "your inbox (via GitHub Secrets)",
            "never_auto_apply": bool(cfg.get("workflow", {}).get("never_auto_apply", True)),
            "repo_url": "https://github.com/ambigapathikavin/My-AI-Job-Hunt",
        },
        "portals": {
            "jobspy_sites": search_cfg.get("jobspy_sites", []),
            "ats_boards": search_cfg.get("ats_boards", {}),
            "career_ops_export": search_cfg.get("career_ops_export", ""),
            "freehire_api_url": search_cfg.get("freehire_api_url", ""),
            "raw_stats": raw_payload.get("stats", {}),
        },
        "funnel": scored_payload.get("funnel", {}),
        "tracker": tracker,
        "all_scored": compact_scored,
        "inbox": inbox_roles[:200],
        "master_cv_md": cv_public,
    }
    write_json(DOCS_DIR / "data.json", payload)
    print(
        f"[dashboard] Exported docs/data.json ({len(tracker)} tracked, "
        f"{len(compact_scored)} scored, {len(inbox_roles[:200])} inbox)."
    )

    # Also sync directly into official career-ops/data/pipeline.md & applications.md
    co_data = ROOT / "career-ops" / "data"
    if (ROOT / "career-ops").exists():
        co_data.mkdir(parents=True, exist_ok=True)
        seen_urls: set[str] = set()
        pending_lines: list[str] = []
        for j in raw_payload.get("jobs", []):
            url = (j.get("url") or "").strip()
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            comp = re.sub(r"[\|\r\n]+", " ", str(j.get("company") or "Unknown")).strip()
            title = re.sub(r"[\|\r\n]+", " ", str(j.get("title") or "Role")).strip()
            loc = re.sub(r"[\|\r\n]+", " ", str(j.get("location") or "Remote")).strip()
            dp = str(j.get("date_posted") or "").strip()
            extra = f" | posted: {dp}" if dp else ""
            pending_lines.append(f"- [ ] {url} | {comp} | {title} | {loc}{extra}")

        proc_lines: list[str] = []
        app_rows: list[str] = []
        for idx, item in enumerate(tracker, start=1):
            url = (item.get("official_url") or item.get("url") or "").strip()
            comp = re.sub(r"[\|\r\n]+", " ", str(item.get("company") or "Unknown")).strip()
            title = re.sub(r"[\|\r\n]+", " ", str(item.get("title") or "Role")).strip()
            sc = float(item.get("score") or 0.0)
            st = re.sub(r"[\|\r\n]+", " ", str(item.get("status") or "Evaluated")).strip()
            dt = str(item.get("date_found") or "").strip()
            notes = re.sub(r"[\|\r\n]+", " ", str(item.get("one_line_verdict") or item.get("reason") or "")).strip()[:160]
            proc_lines.append(f"- [x] #{idx:03d} | {url} | {comp} | {title} | score: {sc:.1f}/5")
            app_rows.append(f"| {idx:03d} | {dt} | {comp} | {title} | {sc:.1f}/5 | {st} | — | — | {notes} |")

        (co_data / "pipeline.md").write_text(
            "# Pipeline\n\n## Pendientes\n\n"
            + "\n".join(pending_lines)
            + "\n\n## Procesadas\n\n"
            + "\n".join(proc_lines)
            + "\n",
            encoding="utf-8",
        )
        apps_header = (
            "# Applications Tracker\n\n"
            "| # | Date | Company | Role | Score | Status | PDF | Report | Notes |\n"
            "|---|------|---------|------|-------|--------|-----|--------|-------|\n"
        )
        (co_data / "applications.md").write_text(apps_header + "\n".join(app_rows) + "\n", encoding="utf-8")
        print(f"[career-ops] Synced {len(pending_lines)} pending & {len(app_rows)} tracked roles.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the 7-step AI Job Hunt pipeline")
    parser.add_argument("--dry-notify", action="store_true", help="Preview Email alert without sending")
    parser.add_argument("--skip-scrape", action="store_true", help="Skip Step 1 scraping and reuse raw_jobs.json")
    parser.add_argument("--skip-tailor", action="store_true", help="Skip Step 3 CV tailoring")
    parser.add_argument("--export-only", action="store_true", help="Only refresh docs/data.json")
    args = parser.parse_args()

    ensure_dirs()
    if args.export_only:
        export_dashboard_data()
        return

    print("=== AI Job Hunt Pipeline (Exact 7-Step Video Workflow) ===")
    if not args.skip_scrape:
        run_step1()
    run_step2()
    if not args.skip_tailor:
        run_step3()
    run_step4_5()
    export_dashboard_data()
    run_step7(dry_run=args.dry_notify)
    print("=== Pipeline Complete! Remember: always review and press Apply yourself. ===")


if __name__ == "__main__":
    main()
