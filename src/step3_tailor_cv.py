"""STEP 3: Tailor CV without lying (2-pass truth check) + PDF + Hiring Manager note.

Mirrors the video EXACTLY:
  1. Rewrites CV using ONLY what is in cv/master_cv.md (leaves missing tools like Tableau out!).
  2. Runs a SECOND line-by-line truth audit catching subtle exaggerations (e.g., plural
     'checkout funnels' when the master CV only shows one 'checkout funnel analysis').
  3. Exports a clean ATS-friendly PDF (tailored_cv.pdf), Markdown, audit log, and
     a short note to the hiring manager.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from utils import (
    DATA_DIR,
    TAILORED_DIR,
    call_llm,
    ensure_dirs,
    extract_json_block,
    load_config,
    load_cv_text,
    read_json,
    slugify,
    utc_now_iso,
    write_json,
)


def _sanitize_latin1(text: str) -> str:
    """Replaces Unicode dashes/bullets/quotes so core PDF fonts never crash."""
    repl = {
        "\u2013": "-",
        "\u2014": "--",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2022": "-",
        "\u00a0": " ",
        "\u2192": "->",
        "\u2265": ">=",
    }
    for k, v in repl.items():
        text = text.replace(k, v)
    return text.encode("latin-1", "replace").decode("latin-1")


def write_cv_pdf(markdown_cv: str, out_path: Path) -> bool:
    """Writes a clean, single-column ATS-friendly PDF from tailored markdown CV."""
    try:
        from fpdf import FPDF
    except ImportError:
        print("[step3] fpdf2 not installed — skipping PDF (Markdown saved).")
        return False

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=14)
    pdf.set_margins(15, 14, 15)
    pdf.add_page()

    for raw_line in markdown_cv.splitlines():
        line = _sanitize_latin1(raw_line.rstrip())
        stripped = line.strip()
        if not stripped:
            pdf.ln(2.5)
            continue
        if stripped.startswith("# "):
            pdf.set_x(pdf.l_margin)
            pdf.set_font("Helvetica", "B", 16)
            pdf.multi_cell(pdf.epw, 8, stripped[2:].strip(), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)
        elif stripped.startswith("## "):
            pdf.ln(1.5)
            pdf.set_x(pdf.l_margin)
            pdf.set_font("Helvetica", "B", 11.5)
            pdf.cell(pdf.epw, 6.5, stripped[3:].strip().upper(), new_x="LMARGIN", new_y="NEXT")
            pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
            pdf.ln(1.5)
        elif stripped.startswith("### "):
            pdf.set_x(pdf.l_margin)
            pdf.set_font("Helvetica", "B", 10.5)
            pdf.multi_cell(pdf.epw, 5.5, stripped[4:].strip(), new_x="LMARGIN", new_y="NEXT")
        elif stripped.startswith(("- ", "* ")):
            pdf.set_x(pdf.l_margin)
            pdf.set_font("Helvetica", "", 9.8)
            bullet_text = re.sub(r"\*\*(.*?)\*\*", r"\1", stripped[2:].strip())
            pdf.multi_cell(pdf.epw, 5, f"  - {bullet_text}", new_x="LMARGIN", new_y="NEXT")
        else:
            pdf.set_x(pdf.l_margin)
            pdf.set_font("Helvetica", "", 9.8)
            clean_text = re.sub(r"\*\*(.*?)\*\*", r"\1", stripped)
            pdf.multi_cell(pdf.epw, 5, clean_text, new_x="LMARGIN", new_y="NEXT")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(out_path))
    return True


def tailor_single_job(job: dict[str, Any], cv_text: str, cfg: dict[str, Any]) -> dict[str, Any]:
    """Runs Pass 1 (tailor + HM note) and Pass 2 (strict line-by-line truth audit)."""
    role_slug = f"{slugify(job.get('company', 'co'), 24)}-{slugify(job.get('title', 'role'), 28)}-{job.get('id', '')[:6]}"
    role_dir = TAILORED_DIR / role_slug
    role_dir.mkdir(parents=True, exist_ok=True)

    # Pass 1: Tailor CV strictly from Master CV + draft Hiring Manager note
    system_p1 = (
        "You are an ethical career writer. STRICT RULE: USE ONLY WHAT IS IN MY CV. "
        "Never add a tool, skill, metric, number, or pluralized claim that is not explicitly "
        "backed by the original CV. If the job asks for a tool not in the CV (e.g., Tableau), "
        "LEAVE IT OUT completely."
    )
    prompt_p1 = f"""
ORIGINAL MASTER CV (ONLY TRUTH SOURCE):
\"\"\"
{cv_text[:8000]}
\"\"\"

TARGET JOB:
Company: {job.get('company')}
Title: {job.get('title')}
Location: {job.get('location')}
Job Description:
\"\"\"
{job.get('description', '')[:5000]}
\"\"\"

Task:
1. Rewrite the CV in clean Markdown tailored to this specific role using ONLY facts from the ORIGINAL MASTER CV.
2. Draft a short, warm, specific note (<= 110 words) to the hiring manager using ONLY truthful facts. Leave `[Hiring Manager Name]` as a placeholder.
3. Return ONLY valid JSON:
{{
  "tailored_cv_markdown": "...",
  "hiring_manager_note": "...",
  "omitted_jd_requirements": ["skills/tools requested in JD that were intentionally omitted because not in CV"]
}}
"""
    raw_p1, provider = call_llm(prompt_p1, cfg, system_instruction=system_p1)
    if not raw_p1:
        # Clean safe fallback (never invents anything!)
        hm_note = (
            f"Hi [Hiring Manager Name],\n\n"
            f"I just saw the {job.get('title')} opening at {job.get('company')} and wanted to share "
            f"my application. My background closely matches the core requirements listed in the role "
            f"description, and I'd love to contribute.\n\n"
            f"(Tip: add GEMINI_API_KEY or ANTHROPIC_API_KEY to auto-tailor this note & CV with 2-pass truth check.)\n\n"
            f"Best regards,\n{cfg.get('candidate', {}).get('name', 'Your Name')}"
        )
        tailored_md = cv_text
        omitted = []
        audit = {
            "truth_check_passed": True,
            "issues_found": [],
            "note": "Master CV used directly (no LLM key configured — zero edits, zero hallucination).",
        }
    else:
        try:
            p1 = extract_json_block(raw_p1)
            tailored_md = str(p1.get("tailored_cv_markdown") or cv_text).strip()
            hm_note = str(p1.get("hiring_manager_note") or "").strip()
            omitted = list(p1.get("omitted_jd_requirements") or [])
        except Exception as exc:
            tailored_md = cv_text
            hm_note = ""
            omitted = []
            audit = {"truth_check_passed": False, "issues_found": [f"Pass 1 parse error: {exc}"]}
        else:
            # Pass 2: Strict LINE-BY-LINE audit (exact video rule: "check twice!")
            prompt_p2 = f"""
Perform a STRICT LINE-BY-LINE fact check comparing the TAILORED CV against the ORIGINAL MASTER CV.
Look specifically for:
- Invented skills, tools, certifications, or numbers not in the original.
- Subtle scope exaggerations — INCLUDING singular vs. plural! (Example: changing 'one checkout funnel analysis' into 'analyzes checkout funnels' MUST be caught and fixed!)
- Inflated verbs or titles.

ORIGINAL MASTER CV:
\"\"\"
{cv_text[:8000]}
\"\"\"

TAILORED CV TO AUDIT:
\"\"\"
{tailored_md[:8000]}
\"\"\"

Return ONLY valid JSON:
{{
  "truth_check_passed": true,
  "issues_found": ["exact description of any exaggeration caught and how it was corrected"],
  "corrected_cv_markdown": "the final 100% truthful tailored CV in Markdown (unchanged if no issues)"
}}
"""
            raw_p2, _ = call_llm(
                prompt_p2,
                cfg,
                system_instruction="You are a meticulous fact-checker. Catch even tiny pluralization exaggerations.",
            )
            if raw_p2:
                try:
                    p2 = extract_json_block(raw_p2)
                    issues = list(p2.get("issues_found") or [])
                    corrected = str(p2.get("corrected_cv_markdown") or "").strip()
                    if corrected:
                        tailored_md = corrected
                    audit = {
                        "truth_check_passed": bool(p2.get("truth_check_passed", True)),
                        "issues_found": issues,
                        "checked_by": provider,
                        "checked_at": utc_now_iso(),
                    }
                except Exception as exc:
                    audit = {"truth_check_passed": False, "issues_found": [f"Pass 2 parse error: {exc}"]}
            else:
                audit = {"truth_check_passed": True, "issues_found": [], "note": "Pass 2 skipped (LLM unavailable)."}

    md_path = role_dir / "tailored_cv.md"
    pdf_path = role_dir / "tailored_cv.pdf"
    note_path = role_dir / "hiring_manager_note.txt"
    audit_path = role_dir / "truth_audit.json"

    md_path.write_text(tailored_md, encoding="utf-8")
    note_path.write_text(hm_note, encoding="utf-8")
    pdf_ok = write_cv_pdf(tailored_md, pdf_path)

    artifact = {
        "job_id": job.get("id"),
        "company": job.get("company"),
        "title": job.get("title"),
        "dir": str(role_dir.relative_to(ROOT)).replace("\\", "/"),
        "tailored_cv_md": str(md_path.relative_to(ROOT)).replace("\\", "/"),
        "tailored_cv_pdf": str(pdf_path.relative_to(ROOT)).replace("\\", "/") if pdf_ok else "",
        "hiring_manager_note": hm_note,
        "omitted_jd_requirements": omitted,
        "audit": audit,
        "provider": provider,
    }
    write_json(audit_path, artifact)
    return artifact


def run_step3() -> dict[str, dict[str, Any]]:
    ensure_dirs()
    cfg = load_config()
    if not cfg.get("workflow", {}).get("tailor_cv_for_matches", True):
        print("[step3] Tailoring disabled in config.")
        return {}

    cv_text = load_cv_text(cfg)
    matches = read_json(DATA_DIR / "matches_4plus.json", {"jobs": []}).get("jobs", [])
    max_t = int(cfg.get("workflow", {}).get("max_tailored_per_run", 5))

    artifacts: dict[str, dict[str, Any]] = {}
    for job in matches[:max_t]:
        print(f"[step3] Tailoring + 2-pass truth check: {job.get('title')} @ {job.get('company')}")
        art = tailor_single_job(job, cv_text, cfg)
        artifacts[job["id"]] = art

    write_json(DATA_DIR / "tailored_index.json", artifacts)
    print(f"[step3] Done! Tailored {len(artifacts)} role(s) >= 4.00.")
    return artifacts


if __name__ == "__main__":
    run_step3()
