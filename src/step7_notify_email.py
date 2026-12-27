"""STEP 7: Daily 8:00 AM IST Email Notification (mobile, laptop, tablet, web).

Sends a clean, mobile-friendly HTML + plain-text email digest to your inbox using
standard SMTP (Gmail App Password by default — zero extra dependencies!).

Features:
  - Funnel summary (Checked -> Unique -> Still Open -> Scored -> >= 4.00!)
  - Only NEW roles rated >= 4.00 / 5.00 (never spams already-emailed jobs)
  - Big direct "Open Official Apply Page (Apply Yourself)" button per role
  - Score, match reason, biggest gap, staffing/mismatch warnings, Hiring Manager note draft
  - Optional tailored PDF CV attachments right inside the email!
  - Optional 3-day & 7-day follow-up reminders for Applied jobs

Required environment variables (GitHub Secrets or local env):
  EMAIL_USERNAME      (e.g., your Gmail address)
  EMAIL_APP_PASSWORD  (16-char Google App Password — NOT your normal password!)
Optional:
  EMAIL_TO            (defaults to candidate.email in config/profile.yaml)
  SMTP_HOST           (defaults to smtp.gmail.com)
  SMTP_PORT           (defaults to 465 for SSL, or 587 for STARTTLS)
"""

from __future__ import annotations

import html
import os
import smtplib
import ssl
import sys
from email.message import EmailMessage
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from utils import DATA_DIR, ensure_dirs, load_config, read_json, today_str, write_json


def _esc(val: Any) -> str:
    return html.escape(str(val or ""))


def _build_plain_text(
    today: str,
    funnel: dict[str, Any],
    min_score: float,
    new_matches: list[dict[str, Any]],
    due_followups: list[dict[str, Any]],
    dashboard_url: str,
) -> str:
    lines = [
        f"Morning AI Job Hunt — {today}",
        "=" * 48,
        (
            f"Checked: {funnel.get('total_checked', 0)} -> "
            f"Unique: {funnel.get('deduplicated', 0)} -> "
            f"Open: {funnel.get('still_open', 0)} -> "
            f"Scored: {funnel.get('scored', 0)} -> "
            f"New >= {min_score:.2f}/5.00: {len(new_matches)}"
        ),
        "Human-in-the-loop: Review CV & always press Apply yourself.",
    ]
    if dashboard_url:
        lines.append(f"Tracker Dashboard: {dashboard_url}")
    lines.append("")

    if new_matches:
        for i, j in enumerate(new_matches, start=1):
            lines.append(f"{i}. [{float(j.get('score', 0)):.2f}/5.00] {j.get('title')} @ {j.get('company')}")
            lines.append(f"   Location: {j.get('location') or 'Remote'}")
            if j.get("is_staffing_agency"):
                lines.append("   WARNING: Staffing agency — check end employer before applying.")
            if j.get("role_mismatch_warning"):
                lines.append(f"   WARNING: {j['role_mismatch_warning']}")
            if j.get("reason"):
                lines.append(f"   Why it fits: {j['reason']}")
            if j.get("biggest_gap"):
                lines.append(f"   Gap to prep: {j['biggest_gap']}")
            if j.get("official_url"):
                lines.append(f"   Apply Link: {j['official_url']}")
            if j.get("hiring_manager_note"):
                lines.append(f"   Draft HM Note:\n   {j['hiring_manager_note']}")
            lines.append("")
    else:
        lines.append(
            f"No new roles crossed {min_score:.2f}/5.00 today — fewer, sharper applications win!"
        )
        lines.append("")

    if due_followups:
        lines.append("Follow-Up Reminders Due Today:")
        for item in due_followups:
            which = "3-day" if item.get("followup_3d_date") == today else "7-day"
            lines.append(f"  - {which} follow-up: {item.get('title')} @ {item.get('company')}")
    return "\n".join(lines)


def _build_html(
    today: str,
    funnel: dict[str, Any],
    min_score: float,
    new_matches: list[dict[str, Any]],
    due_followups: list[dict[str, Any]],
    dashboard_url: str,
) -> str:
    cards_html = []
    for i, j in enumerate(new_matches, start=1):
        score = float(j.get("score", 0.0))
        url = j.get("official_url") or j.get("url") or ""
        warn_parts = []
        if j.get("is_staffing_agency"):
            warn_parts.append(
                "<div style='background:#fef3c7;color:#92400e;padding:6px 10px;border-radius:6px;"
                "font-size:12px;margin-top:8px;'>⚠️ <b>Staffing agency</b> — verify the real end employer before applying.</div>"
            )
        if j.get("role_mismatch_warning"):
            warn_parts.append(
                f"<div style='background:#fee2e2;color:#991b1b;padding:6px 10px;border-radius:6px;"
                f"font-size:12px;margin-top:8px;'>⚠️ <b>Title check:</b> {_esc(j['role_mismatch_warning'])}</div>"
            )
        hm_html = ""
        if j.get("hiring_manager_note"):
            hm_html = (
                "<div style='background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;"
                "padding:10px;margin-top:10px;font-size:12.5px;color:#334155;white-space:pre-wrap;'>"
                f"<b>Draft Hiring Manager Note:</b><br>{_esc(j['hiring_manager_note'])}</div>"
            )
        btn_html = ""
        if url:
            btn_html = (
                f"<div style='margin-top:12px;'><a href='{html.escape(url, quote=True)}' "
                "style='display:inline-block;background:#10b981;color:#ffffff;text-decoration:none;"
                "font-weight:700;font-size:13px;padding:10px 16px;border-radius:8px;'>"
                "Open Official Apply Page (Apply Yourself) →</a></div>"
            )
        pdf_note = ""
        if j.get("tailored_cv_pdf"):
            pdf_note = (
                f"<div style='font-size:11.5px;color:#64748b;margin-top:8px;'>"
                f"📎 Tailored PDF CV attached: {_esc(Path(j['tailored_cv_pdf']).name)}</div>"
            )
        cards_html.append(
            f"""
            <div style="border:1px solid #cbd5e1;border-left:5px solid #10b981;border-radius:10px;
                        padding:16px;margin-bottom:16px;background:#ffffff;">
              <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px;">
                <div>
                  <div style="font-size:16px;font-weight:700;color:#0f172a;">
                    {i}. {_esc(j.get('title'))}
                  </div>
                  <div style="font-size:13px;color:#475569;margin-top:2px;">
                    {_esc(j.get('company'))} &middot; {_esc(j.get('location') or 'Remote')}
                  </div>
                </div>
                <span style="background:#d1fae5;color:#065f46;font-weight:800;font-size:13px;
                             padding:5px 10px;border-radius:999px;white-space:nowrap;">
                  {score:.2f} / 5.00
                </span>
              </div>
              {''.join(warn_parts)}
              <div style="font-size:13.5px;color:#1e293b;margin-top:10px;">
                <b>Why it fits:</b> {_esc(j.get('reason'))}
              </div>
              <div style="font-size:13.5px;color:#1e293b;margin-top:6px;">
                <b>Biggest gap to prepare:</b> {_esc(j.get('biggest_gap'))}
              </div>
              {btn_html}
              {pdf_note}
              {hm_html}
            </div>
            """
        )

    if not cards_html:
        cards_html.append(
            f"<div style='border:1px dashed #cbd5e1;border-radius:10px;padding:20px;text-align:center;"
            f"color:#475569;background:#f8fafc;'>No new jobs scored <b>≥ {min_score:.2f}/5.00</b> today. "
            "Quality over quantity — fewer, sharper applications win!</div>"
        )

    followups_html = ""
    if due_followups:
        items_li = "".join(
            f"<li style='margin-bottom:4px;'><b>{'3-day' if x.get('followup_3d_date') == today else '7-day'}</b> "
            f"follow-up: {_esc(x.get('title'))} @ {_esc(x.get('company'))}</li>"
            for x in due_followups
        )
        followups_html = (
            "<div style='background:#eff6ff;border:1px solid #bfdbfe;border-radius:10px;"
            f"padding:14px;margin-top:16px;font-size:13px;color:#1e3a8a;'>"
            f"<b>⏰ Follow-Up Reminders Due Today:</b><ul style='margin:8px 0 0;padding-left:18px;'>{items_li}</ul></div>"
        )

    dash_link = ""
    if dashboard_url:
        dash_link = (
            f"<p style='margin:10px 0 0;'><a href='{html.escape(dashboard_url, quote=True)}' "
            "style='color:#38bdf8;font-weight:600;text-decoration:none;'>"
            "Open Mobile &amp; Laptop Tracker Dashboard →</a></p>"
        )

    fallback_notice = ""
    if funnel.get("scorer_used") == "fallback":
        fallback_notice = (
            "<p style='margin:8px 0 0;font-size:12px;color:#fde68a;'>"
            "Running in keyword fallback mode — add GEMINI_API_KEY in GitHub Secrets for strict AI scoring.</p>"
        )

    return f"""<!DOCTYPE html>
<html>
<body style="margin:0;padding:0;background:#f1f5f9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;">
  <div style="max-width:680px;margin:0 auto;padding:18px 12px;">
    <div style="background:#0f172a;color:#f8fafc;border-radius:12px;padding:20px;margin-bottom:16px;">
      <h1 style="margin:0;font-size:20px;">🌅 Morning AI Job Hunt — {_esc(today)}</h1>
      <p style="margin:6px 0 0;font-size:13px;color:#cbd5e1;">
        Checked <b>{funnel.get('total_checked', 0)}</b> &rarr;
        Unique <b>{funnel.get('deduplicated', 0)}</b> &rarr;
        Open <b>{funnel.get('still_open', 0)}</b> &rarr;
        Scored <b>{funnel.get('scored', 0)}</b> &rarr;
        <span style="color:#34d399;font-weight:700;">New ≥ {min_score:.2f}: {len(new_matches)}</span>
      </p>
      {fallback_notice}
      {dash_link}
    </div>
    {''.join(cards_html)}
    {followups_html}
    <p style="text-align:center;font-size:11.5px;color:#64748b;margin-top:18px;">
      Human-in-the-loop rule: Review every tailored CV and always press Apply yourself.
    </p>
  </div>
</body>
</html>"""


def send_smtp_email(
    subject: str,
    plain_text: str,
    html_body: str,
    email_from: str,
    email_to: str,
    app_password: str,
    smtp_host: str,
    smtp_port: int,
    attachments: list[Path],
) -> bool:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = email_from
    msg["To"] = email_to
    msg.set_content(plain_text)
    msg.add_alternative(html_body, subtype="html")

    for path in attachments:
        if path.exists() and path.is_file():
            data = path.read_bytes()
            msg.add_attachment(
                data,
                maintype="application",
                subtype="pdf",
                filename=path.name,
            )

    try:
        context = ssl.create_default_context()
        if smtp_port == 465:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, context=context, timeout=25) as server:
                server.login(email_from, app_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=25) as server:
                server.ehlo()
                server.starttls(context=context)
                server.login(email_from, app_password)
                server.send_message(msg)
        return True
    except Exception as exc:
        print(f"[email] SMTP send failed: {exc}")
        return False


def run_step7(dry_run: bool = False) -> dict[str, Any]:
    ensure_dirs()
    cfg = load_config()
    notif_cfg = cfg.get("notifications", {})
    if not notif_cfg.get("email_enabled", True):
        print("[step7] Email notifications disabled in config.")
        return {"sent": False, "new_notified": 0}

    email_from = os.environ.get("EMAIL_USERNAME", "").strip()
    app_password = os.environ.get("EMAIL_APP_PASSWORD", "").strip()
    email_to = (
        os.environ.get("EMAIL_TO", "").strip()
        or notif_cfg.get("email_to", "").strip()
        or cfg.get("candidate", {}).get("email", "").strip()
    )
    smtp_host = os.environ.get("SMTP_HOST", "").strip() or notif_cfg.get("smtp_host", "smtp.gmail.com")
    smtp_port = int(os.environ.get("SMTP_PORT", "").strip() or notif_cfg.get("smtp_port", 465))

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
    subject = (
        f"🎯 {len(new_matches)} Job Match(es) ≥ {min_score:.2f}/5.00 — {today}"
        if new_matches
        else f"🌅 Daily AI Job Hunt ({today}) — No New ≥ {min_score:.2f} Roles"
    )

    plain_text = _build_plain_text(today, funnel, min_score, new_matches, due_followups, dashboard_url)
    html_body = _build_html(today, funnel, min_score, new_matches, due_followups, dashboard_url)

    attachments: list[Path] = []
    if notif_cfg.get("attach_tailored_pdfs", True):
        for j in new_matches[:5]:
            rel_pdf = j.get("tailored_cv_pdf", "")
            if rel_pdf:
                attachments.append(ROOT / rel_pdf)

    if dry_run or not email_from or not app_password or not email_to:
        reason = "dry-run" if dry_run else "EMAIL_USERNAME / EMAIL_APP_PASSWORD / EMAIL_TO not set"
        print(f"[step7] Email preview mode ({reason}).")
        print(f"To: {email_to or '(unset)'}")
        print(f"Subject: {subject}")
        print(f"Attachments: {len(attachments)}")
        print("-" * 50)
        print(plain_text)
        print("-" * 50)
        return {"sent": False, "new_notified": 0}

    ok = send_smtp_email(
        subject=subject,
        plain_text=plain_text,
        html_body=html_body,
        email_from=email_from,
        email_to=email_to,
        app_password=app_password,
        smtp_host=smtp_host,
        smtp_port=smtp_port,
        attachments=attachments,
    )
    if ok and new_matches:
        notified_ids.extend([j["id"] for j in new_matches])
        write_json(DATA_DIR / "notified_ids.json", notified_ids)
        print(f"[step7] Sent daily email to {email_to} with {len(new_matches)} new >= {min_score:.2f} role(s)!")
    elif ok:
        print(f"[step7] Sent daily email update to {email_to}.")
    return {"sent": ok, "new_notified": len(new_matches) if ok else 0}


if __name__ == "__main__":
    run_step7(dry_run="--dry-run" in sys.argv)
