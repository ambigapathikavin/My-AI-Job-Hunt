"""STEP 6: Practice the interview with AI (interactive CLI).

Mirrors the video EXACTLY:
  1. Company briefing: 'What has this company launched lately & what might they ask me?'
  2. One question at a time mock interview tailored to that exact role & your CV.
  3. Scores every answer out of 10.
  4. Catches ANY invented numbers not on your CV ('Making up a number is far riskier!').
  5. Writes a stronger truthful version where you fill in only what's true.

Usage:
  python src/step6_interview_prep.py --job <job_id>
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from utils import DATA_DIR, call_llm, extract_json_block, load_config, load_cv_text, read_json


def main() -> None:
    parser = argparse.ArgumentParser(description="Step 6: AI Mock Interview Practice")
    parser.add_argument("--job", help="Job ID from tracker.json (omit to pick interactively)")
    args = parser.parse_args()

    cfg = load_config()
    cv_text = load_cv_text(cfg)
    tracker = read_json(DATA_DIR / "tracker.json", [])

    if not tracker:
        print("No jobs in tracker.json yet. Run `python src/pipeline.py` first.")
        return

    job = None
    if args.job:
        job = next((x for x in tracker if x["id"] == args.job), None)
    if not job:
        print("\n=== Tracked Roles (>= 4.00) ===")
        for i, item in enumerate(tracker[:15], start=1):
            print(f"  {i}. [{item['score']:.2f}] {item['title']} @ {item['company']} (id: {item['id']})")
        choice = input("\nPick a number to practice: ").strip()
        try:
            job = tracker[int(choice) - 1]
        except Exception:
            print("Invalid selection.")
            return

    print(f"\n=== Preparing interview for: {job['title']} @ {job['company']} ===")
    print(f"Biggest gap to expect: {job.get('biggest_gap') or 'N/A'}\n")

    brief_prompt = f"""
You are prepping a candidate for a {job['title']} interview at {job['company']}.
Give a short briefing:
1. What {job['company']} does & likely recent focus areas (be honest if unsure — don't invent fake news).
2. The top 5 realistic interview questions they might ask based on this gap: {job.get('biggest_gap')}.
Keep it concise and practical.
"""
    brief, provider = call_llm(brief_prompt, cfg)
    if not brief:
        print("Set GEMINI_API_KEY or ANTHROPIC_API_KEY to enable live AI mock interviews.")
        return
    print(f"--- Company Brief & Likely Questions ({provider}) ---\n{brief}\n")

    history: list[str] = []
    for q_num in range(1, 6):
        q_prompt = f"""
Role: {job['title']} at {job['company']}
CV: {cv_text[:4500]}
Biggest Gap: {job.get('biggest_gap')}
Previous Q&A: {history}

Ask ONE sharp, realistic interview question (#{q_num} of 5).
Include a mix of technical/role-specific, gap-probing, and behavioral questions.
Output ONLY the question.
"""
        question, _ = call_llm(q_prompt, cfg, system_instruction="You are a realistic hiring manager.")
        if not question:
            break
        print(f"\n[Q{q_num}/5] {question}")
        answer = input("Your answer (or 'q' to quit): ").strip()
        if answer.lower() == "q" or not answer:
            break

        eval_prompt = f"""
Evaluate this interview answer strictly out of 10.
CRITICAL CHECK: Flag ANY number, metric, tool, or claim the candidate mentioned that is NOT in their REAL CV!
("Making up a number is far riskier than giving a vaguer honest answer.")

REAL CV:
\"\"\"
{cv_text[:5000]}
\"\"\"

QUESTION: {question}
CANDIDATE ANSWER: {answer}

Return ONLY valid JSON:
{{
  "score_out_of_10": 7,
  "invented_claims_warning": "Empty if clean; otherwise quote exact unverified numbers/claims",
  "feedback": "Clear, direct critique including any logic/math errors",
  "stronger_truthful_version": "A better structured answer using [brackets] where the candidate should fill in ONLY true facts"
}}
"""
        raw_eval, _ = call_llm(eval_prompt, cfg)
        try:
            ev = extract_json_block(raw_eval or "")
            print(f"\n  Score: {ev.get('score_out_of_10')}/10")
            if ev.get("invented_claims_warning"):
                print(f"  WARNING (Unverified claim): {ev['invented_claims_warning']}")
            print(f"  Feedback: {ev.get('feedback')}")
            print(f"  Stronger truthful draft:\n  {ev.get('stronger_truthful_version')}\n")
        except Exception:
            print(raw_eval or "Could not parse evaluation.")

        history.append(f"Q: {question}\nA: {answer}")

    print("\nMock interview complete! Good luck — remember: only claim what you truly did.")


if __name__ == "__main__":
    main()
