# 🎯 AI Job Hunt — Exact 7-Step Workflow (Cloud + Mobile + Laptop)

Built to follow **Vaibhav Sisinty's video** (*"Learn to Find a Job With AI in 20 Minutes (7 Steps, No Coding)"*) step-by-step, upgraded to run in the **cloud every morning at 8:00 AM IST** with **Telegram notifications** and a **mobile-friendly web tracker** you can open on your phone, laptop, or any device.

---

## How It Mirrors All 7 Steps From the Video

| Step | What it does | File |
|---|---|---|
| **Step 1** | Pulls openings from the 3 free tools: **Career-Ops** export, **Freehire / direct ATS boards** (Greenhouse, Lever, Ashby — no Docker needed), and **JobSpy** (LinkedIn, Indeed, Naukri, Glassdoor) | `src/step1_find_roles.py` |
| **Step 2** | Deduplicates strictly (preserves leading `"The "` so two companies aren't merged by mistake), **checks each URL is still open**, flags **staffing agencies**, catches **"same job title, wrong job"**, and scores strictly out of **5.00** — keeping **≥ 4.00 only** | `src/step2_score_roles.py` |
| **Step 3** | Rewrites CV **using ONLY what is in your CV**, runs a **2nd line-by-line truth audit** (catching subtle plural exaggerations like *"funnels"* vs *"funnel"*), exports a clean **ATS PDF**, and drafts a **Hiring Manager note** | `src/step3_tailor_cv.py` |
| **Step 4** | **Human-in-the-loop only — NEVER auto-applies!** Gives official direct apply link + drafted form answers (leaves unknown salary/start date **blank**) | `src/step4_5_tracker_and_drafts.py` |
| **Step 5** | Updates tracker (`tracker.csv` / `tracker.json` / web dashboard) with **3-day & 7-day follow-up reminders**, polite follow-up draft (`[Recruiter Name]`), and **referral request draft** | `src/step4_5_tracker_and_drafts.py` |
| **Step 6** | Interactive company briefing + **1-question-at-a-time mock interview** scored out of 10, warning if you invent any number not on your CV | `src/step6_interview_prep.py` |
| **Step 7** | **Daily 8:00 AM IST** cloud run via GitHub Actions (works even when your laptop is OFF!) → sends **Email notifications** (with tailored PDF CVs attached!) for new **≥ 4.00** matches + updates your mobile/laptop dashboard | `.github/workflows/daily_job_hunt.yml` + `src/step7_notify_email.py` |

---

## 5-Minute Cloud Setup (Works on Mobile, Laptop & Any Device)

### 1. Add your real CV & search preferences
1. Replace [`cv/master_cv.md`](cv/master_cv.md) with your real CV (text/markdown, or save `cv/master_cv.pdf`).
2. Edit [`config/profile.yaml`](config/profile.yaml):
   - `candidate.name`, `candidate.max_experience_years`
   - `search.target_titles` (e.g., `["Data Analyst", "Product Analyst"]`)
   - `search.locations` (e.g., `["Bengaluru", "Remote"]`)
   - `search.ats_boards` (add company slugs from Greenhouse/Lever/Ashby you want watched daily)
   - `scoring.min_score_to_notify: 4.00`

### 2. Create your free Gmail App Password (2 minutes)
1. Open your Google Account → **Security** → make sure **2-Step Verification** is ON.
2. Search for **App passwords** → create one named `AI Job Hunt`.
3. Copy the 16-character password (`EMAIL_APP_PASSWORD`). *(Never use your normal Gmail password!)*

### 3. Get a free AI API key for strict 5.00 scoring & CV truth-checking
- **Gemini API (recommended free/low-cost tier):** Create a key at https://aistudio.google.com/apikey → save as `GEMINI_API_KEY`
- **OR Claude API (optional):** Create a key at https://console.anthropic.com → save as `ANTHROPIC_API_KEY`

### 4. Push to a **Private** GitHub repo (keeps your CV private!)
1. Create a **Private** repository on GitHub (e.g., `my-ai-job-hunt`).
2. Push this folder to GitHub:
   ```powershell
   git init
   git add .
   git commit -m "Initial 7-step AI job hunt setup"
   git branch -M main
   git remote add origin https://github.com/<YOUR_USER>/my-ai-job-hunt.git
   git push -u origin main
   ```
3. In GitHub → **Settings → Secrets and variables → Actions → New repository secret**, add:
   - `EMAIL_USERNAME` → `ambigapathikavin2@gmail.com`
   - `EMAIL_APP_PASSWORD` → your 16-character Google App Password
   - `EMAIL_TO` → `ambigapathikavin2@gmail.com`
   - `GEMINI_API_KEY` (and/or `ANTHROPIC_API_KEY`)
   - `DASHBOARD_URL` (optional — URL of your tracker dashboard after enabling Pages)
4. *(Optional mobile web tracker)* Go to **Settings → Pages → Branch: `main` / Folder: `/docs` → Save**.
   - Note: GitHub Pages is public on free accounts; if your repo is **Private**, run the dashboard locally (`python -m http.server 8000 --directory docs`) or check your daily Email + `data/tracker.csv` inside the GitHub mobile app!
5. Go to **Actions → Daily AI Job Hunt (8:00 AM IST) → Run workflow** to test right now!
   From tomorrow onward, it runs automatically every morning at **8:00 AM IST (`02:30 UTC`)**, even when your laptop is shut down.

---

## Optional: Clone the 3 Original Video Repos Locally
```powershell
powershell -ExecutionPolicy Bypass -File scripts/setup_video_tools.ps1
```
This clones:
- `https://github.com/career-ops-hq/career-ops`
- `https://github.com/strelov1/freehire`
- `https://github.com/speedyapply/JobSpy`

## Run Locally Anytime
```powershell
pip install -r requirements.txt
python src/pipeline.py --dry-notify     # Full run + preview Telegram alert
python src/step6_interview_prep.py      # Interactive Step 6 mock interview
```
