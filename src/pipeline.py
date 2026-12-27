"""Orchestrator: Runs the full 7-step AI Job Hunt workflow & exports docs/data.json.

Usage:
  python src/pipeline.py                 # Full run (Steps 1 -> 2 -> 3 -> 4/5 -> Dashboard -> Step 7)
  python src/pipeline.py --dry-notify    # Full run, preview Telegram message without sending
  python src/pipeline.py --skip-scrape   # Re-score & rebuild dashboard from existing raw_jobs.json
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from step1_find_roles import run_step1
from step2_score_roles import run_step2
from step3_tailor_cv import run_step3
from step4_5_tracker_and_drafts import run_step4_5
from step7_notify_email import run_step7
from utils import DOCS_DIR, DATA_DIR, ensure_dirs, load_config, read_json, utc_now_iso, write_json


def export_dashboard_data() -> None:
    """Exports consolidated JSON for the mobile/laptop web dashboard (docs/index.html)."""
    cfg = load_config()
    scored_payload = read_json(DATA_DIR / "scored_jobs.json", {"funnel": {}, "jobs": []})
    tracker = read_json(DATA_DIR / "tracker.json", [])

    # Compact all scored jobs (drop huge raw descriptions to keep dashboard super fast on mobile)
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
                "is_remote": bool(j.get("is_remote", False)),
                "official_url": j.get("url", ""),
                "source": ", ".join(j.get("sources", [j.get("source", "")])),
                "is_staffing_agency": bool(j.get("is_staffing_agency", False)),
                "role_mismatch_warning": j.get("role_mismatch_warning", ""),
                "reason": j.get("reason", ""),
                "biggest_gap": j.get("biggest_gap", ""),
                "one_line_verdict": j.get("one_line_verdict", ""),
            }
        )

    payload = {
        "generated_at": utc_now_iso(),
        "candidate_name": cfg.get("candidate", {}).get("name", ""),
        "min_score_threshold": float(cfg.get("scoring", {}).get("min_score_to_notify", 4.0)),
        "target_titles": cfg.get("search", {}).get("target_titles", []),
        "locations": cfg.get("search", {}).get("locations", []),
        "funnel": scored_payload.get("funnel", {}),
        "tracker": tracker,
        "all_scored": compact_scored,
    }
    write_json(DOCS_DIR / "data.json", payload)
    print(f"[dashboard] Exported docs/data.json ({len(tracker)} tracked, {len(compact_scored)} scored).")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the 7-step AI Job Hunt pipeline")
    parser.add_argument("--dry-notify", action="store_true", help="Preview Telegram alert without sending")
    parser.add_argument("--skip-scrape", action="store_true", help="Skip Step 1 scraping and reuse raw_jobs.json")
    parser.add_argument("--skip-tailor", action="store_true", help="Skip Step 3 CV tailoring")
    args = parser.parse_args()

    ensure_dirs()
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
