"""STEP 7: Daily 8:00 AM IST Telegram Notification (mobile, laptop, tablet, web).

Sends:
  - Daily funnel summary (Checked → Deduplicated → Still Open → Scored → >= 4.00!)
  - Only NEW roles rated >= 4.00 / 5.00 (never spams already-sent jobs)
  - Score, match reason, biggest gap, staffing/mismatch warnings, official Apply link,
    short hiring manager note draft, and link to your mobile-friendly web tracker
  - Optional 3-day & 7-day follow-up reminders for Applied jobs

Required environment variables (GitHub Secrets or local .env):
  TELEGRAM_BOT_TOKEN
  TELEGRAM_CHAT_ID
"""

from __future__ import annotations

import html
import os
import sys
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from utils import DATA_DIR, ensure_dirs, load_config, read_json, today_str, write_json

MAX_MSG_LEN = 3900


def _esc(val: Any) -> str:
    return html.escape(str(val or ""))


def send_telegram(text: str, bot_token: str, chat_id: str) -> bool:
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    resp = requests.post(
        url,
        json={
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        },
        timeout=20,
    )
    if not resp.ok:
        print(f"[telegram] Send failed ({resp.status_code}): {resp.text[:300]}")
        return False
    return True


def format_job_card(job: dict[str, Any], rank: int) -> str:
    lines = [
        f"<b>{rank}. [{job.get('score', 0.0):.2f}/5.00] {_esc(job.get('title'))}</b>",
        f"🏢 {_esc(job.get('company'))} · 📍 {_esc(job.get('location') or 'Remote')}",
    ]
    if job.get("is_staffing_agency"):
        lines.append("⚠️ <i>Staffing agency — check end employer before applying.</i>")
    if job.get("role_mismatch_warning"):
        lines.append(f"⚠️ <i>Title check: {_esc(job['role_mismatch_warning'])}</i>")
    if job.get("reason"):
        lines.append(f"✅ <b>Why it fits:</b> {_esc(job['reason'])}")
    if job.get("biggest_gap"):
        lines.append(f"🎯 <b>Gap to prep:</b> {_esc(job['biggest_gap'])}")
    url = job.get("official_url") or job.get("url") or ""
    if url:
        lines.append(f'🔗 <a href="{html.escape(url, quote=True)}">Open Official Apply Page (Apply Yourself)</a>')
    hm = (job.get("hiring_manager_note") or "").strip()
    if hm:
        short_hm = hm[:420] + ("..." if len(hm) > 420 else "")
        lines.append(f"\n📝 <b>Draft HM Note:</b>\n<code>{_esc(short_hm)}</code>")
    return "\n".join(lines)


def run_step7(dry_run: bool = False) -> dict[str, Any]:
    ensure_dirs()
    cfg = load_config()
    notif_cfg = cfg.get("notifications", {})
    if not notif_cfg.get("telegram_enabled", True):
        print("[step7] Telegram notifications disabled in config.")
        return {"sent": False, "new_notified": 0}

    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

    tracker = read_json(DATA_DIR / "tracker.json", [])
    matches_payload = read_json(DATA_DIR / "matches_4plus.json", {"funnel": {}, "jobs": []})
    funnel = matches_payload.get("funnel", {})
    notified_ids: list[str] = read_json(DATA_DIR / "notified_ids.json", [])
    notified_set = set(notified_ids)
    min_score = float(cfg.get("scoring", {}).get("min_score_to_notify", 4.0))

    new_matches = [
        item for item in tracker
        if float(item.get("score", 0.0)) >= min_score and item["id"] not in notified_set
    ]
    new_matches.sort(key=lambda x: x.get("score", 0.0), reverse=True)

    today = today_str()
    due_followups: list[dict[str, Any]] = []
    if notif_cfg.get("send_followup_reminders", True):
        for item in tracker:
            if item.get("status", "").lower() == "applied" and item.get("replied", "No").lower() != "yes":
                if item.get("followup_3d_date") == today or item.get("followup_7d_date") == today:
                    due_followups.append(item)

    if not new_matches and not due_followups and not notif_cfg.get("notify_when_zero_matches", True):
        print("[step7] No new >= 4.00 matches or follow-ups today.")
        return {"sent": False, "new_notified": 0}

    dashboard_url = (notif_cfg.get("dashboard_url") or os.environ.get("DASHBOARD_URL") or "").strip()

    header_lines = [
        f"🌅 <b>Morning AI Job Hunt — {today}</b>",
        f"Checked: <b>{funnel.get('total_checked', 0)}</b> → Unique: <b>{funnel.get('deduplicated', 0)}</b> "
        f"→ Open: <b>{funnel.get('still_open', 0)}</b> → Scored: <b>{funnel.get('scored', 0)}</b>",
        f"⭐ New matches ≥ <b>{min_score:.2f}/5.00</b>: <b>{len(new_matches)}</b>",
    ]
    if funnel.get("scorer_used") == "fallback":
        header_lines.append("ℹ️ <i>Running in keyword fallback mode — add GEMINI_API_KEY for strict AI scoring.</i>")
    if dashboard_url:
        header_lines.append(f'📊 <a href="{html.escape(dashboard_url, quote=True)}">Open Mobile & Laptop Tracker</a>')
    header_lines.append("🛡️ <i>Human-in-the-loop: Review CV & always press Apply yourself.</i>")

    messages: list[str] = ["\n".join(header_lines)]

    if new_matches:
        chunk = ""
        for idx, job in enumerate(new_matches, start=1):
            card = format_job_card(job, idx)
            if len(chunk) + len(card) + 2 > MAX_MSG_LEN:
                if chunk:
                    messages.append(chunk)
                chunk = card
            else:
                chunk = f"{chunk}\n\n{card}" if chunk else card
        if chunk:
            messages.append(chunk)
    else:
        messages.append(
            f"No new jobs crossed <b>{min_score:.2f}/5.00</b> today — that's good! "
            f"Fewer, sharper applications win."
        )

    if due_followups:
        f_lines = ["⏰ <b>Follow-Up Reminders Due Today:</b>"]
        for item in due_followups:
            which = "3-day" if item.get("followup_3d_date") == today else "7-day"
            f_lines.append(f"• {which} follow-up: <b>{_esc(item.get('title'))}</b> @ {_esc(item.get('company'))}")
        messages.append("\n".join(f_lines))

    if dry_run or not bot_token or not chat_id:
        reason = "dry-run" if dry_run else "TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set"
        print(f"[step7] Preview mode ({reason}). {len(messages)} message(s) prepared:\n")
        for m in messages:
            print("-" * 50)
            print(m)
        print("-" * 50)
        return {"sent": False, "new_notified": 0, "preview_messages": len(messages)}

    all_ok = True
    for m in messages:
        if not send_telegram(m, bot_token, chat_id):
            all_ok = False

    if all_ok and new_matches:
        notified_ids.extend([j["id"] for j in new_matches])
        write_json(DATA_DIR / "notified_ids.json", notified_ids)
        print(f"[step7] Sent {len(messages)} Telegram message(s) for {len(new_matches)} new >= 4.00 role(s)!")
    return {"sent": all_ok, "new_notified": len(new_matches) if all_ok else 0}


if __name__ == "__main__":
    run_step7(dry_run="--dry-run" in sys.argv)
