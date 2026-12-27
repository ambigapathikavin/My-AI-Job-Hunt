"""STEP 1: Find the right roles across the 3 free video sources.

Sources:
  1. Career-Ops export (https://github.com/career-ops-hq/career-ops) — reads local JSON/CSV if present.
  2. Freehire-style direct ATS boards (Greenhouse, Lever, Ashby) + optional Freehire API URL.
     Zero Docker required; hits official public company career boards directly!
  3. JobSpy (https://github.com/speedyapply/JobSpy) — LinkedIn, Indeed, Naukri, Glassdoor, ZipRecruiter.

Outputs:
  data/raw_jobs.json
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from utils import (
    DATA_DIR,
    ensure_dirs,
    load_config,
    read_json,
    title_excluded,
    utc_now_iso,
    write_json,
)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    )
}


def fetch_career_ops_jobs(cfg: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
    """Loads jobs exported by Career-Ops if the user also runs career-ops locally."""
    rel_path = cfg.get("search", {}).get("career_ops_export", "")
    if not rel_path:
        return [], 0
    path = ROOT / rel_path
    if not path.exists():
        print(f"[career-ops] No export found at {rel_path} (optional — skipping).")
        return [], 0

    jobs: list[dict[str, Any]] = []
    raw_items: list[dict[str, Any]] = []
    if path.suffix.lower() == ".json":
        data = read_json(path, [])
        raw_items = data if isinstance(data, list) else data.get("jobs", [])
    elif path.suffix.lower() == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            raw_items = list(csv.DictReader(f))

    for item in raw_items:
        jobs.append(
            {
                "source": "career-ops",
                "company": str(item.get("company") or item.get("employer") or "").strip(),
                "title": str(item.get("title") or item.get("role") or "").strip(),
                "location": str(item.get("location") or "").strip(),
                "url": str(item.get("url") or item.get("apply_url") or item.get("link") or "").strip(),
                "description": str(item.get("description") or item.get("summary") or "").strip(),
                "date_posted": str(item.get("date_posted") or item.get("posted") or "").strip(),
                "is_remote": bool(item.get("is_remote", False)),
            }
        )
    print(f"[career-ops] Loaded {len(jobs)} jobs from {rel_path}.")
    return jobs, len(raw_items)


def _matches_target(title: str, location: str, cfg: dict[str, Any]) -> bool:
    search_cfg = cfg.get("search", {})
    exclude = cfg.get("filters", {}).get("exclude_title_keywords", [])
    target_titles = [t.lower() for t in search_cfg.get("target_titles", [])]
    locs = [loc.lower() for loc in search_cfg.get("locations", [])]

    t_low = (title or "").lower()
    if title_excluded(t_low, exclude):
        return False
    if target_titles and not any(
        all(w in t_low for w in target.split()) or target in t_low
        for target in target_titles
    ):
        return False

    if locs:
        loc_low = (location or "").lower()
        if loc_low and not any(loc in loc_low for loc in locs + ["remote", "anywhere", "worldwide"]):
            return False
    return True


def fetch_freehire_and_ats_jobs(cfg: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
    """Queries optional Freehire API plus direct Greenhouse/Lever/Ashby public boards."""
    search_cfg = cfg.get("search", {})
    jobs: list[dict[str, Any]] = []
    checked = 0

    # Optional Freehire API endpoint
    fh_url = (search_cfg.get("freehire_api_url") or "").strip().rstrip("/")
    if fh_url:
        for title in search_cfg.get("target_titles", []):
            try:
                resp = requests.get(
                    f"{fh_url}/api/jobs",
                    params={"q": title, "limit": 50},
                    headers=HEADERS,
                    timeout=15,
                )
                if resp.ok:
                    data = resp.json()
                    items = data if isinstance(data, list) else data.get("jobs", data.get("results", []))
                    checked += len(items)
                    for item in items:
                        j_title = str(item.get("title") or "").strip()
                        j_loc = str(item.get("location") or "").strip()
                        if not _matches_target(j_title, j_loc, cfg):
                            continue
                        jobs.append(
                            {
                                "source": "freehire",
                                "company": str(item.get("company") or item.get("company_name") or "").strip(),
                                "title": j_title,
                                "location": j_loc,
                                "url": str(item.get("url") or item.get("apply_url") or "").strip(),
                                "description": str(item.get("description") or "").strip(),
                                "date_posted": str(item.get("date_posted") or item.get("published_at") or "").strip(),
                                "is_remote": "remote" in j_loc.lower(),
                            }
                        )
            except Exception as exc:
                print(f"[freehire] API error for '{title}': {exc}")

    # Direct public ATS boards (exact same boards Freehire indexes!)
    ats = search_cfg.get("ats_boards", {}) or {}

    # Greenhouse
    for slug in ats.get("greenhouse", []) or []:
        slug = slug.strip()
        if not slug:
            continue
        try:
            resp = requests.get(
                f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true",
                headers=HEADERS,
                timeout=15,
            )
            if not resp.ok:
                continue
            items = resp.json().get("jobs", [])
            checked += len(items)
            for item in items:
                j_title = str(item.get("title") or "").strip()
                j_loc = str((item.get("location") or {}).get("name") or "").strip()
                if not _matches_target(j_title, j_loc, cfg):
                    continue
                jobs.append(
                    {
                        "source": f"ats:greenhouse:{slug}",
                        "company": slug.replace("-", " ").title(),
                        "title": j_title,
                        "location": j_loc,
                        "url": str(item.get("absolute_url") or "").strip(),
                        "description": str(item.get("content") or "").strip(),
                        "date_posted": str(item.get("updated_at") or "").strip(),
                        "is_remote": "remote" in j_loc.lower(),
                    }
                )
        except Exception as exc:
            print(f"[ats:greenhouse] Failed for {slug}: {exc}")

    # Lever
    for slug in ats.get("lever", []) or []:
        slug = slug.strip()
        if not slug:
            continue
        try:
            resp = requests.get(
                f"https://api.lever.co/v0/postings/{slug}?mode=json",
                headers=HEADERS,
                timeout=15,
            )
            if not resp.ok:
                continue
            items = resp.json() if isinstance(resp.json(), list) else []
            checked += len(items)
            for item in items:
                j_title = str(item.get("text") or "").strip()
                j_loc = str((item.get("categories") or {}).get("location") or "").strip()
                if not _matches_target(j_title, j_loc, cfg):
                    continue
                jobs.append(
                    {
                        "source": f"ats:lever:{slug}",
                        "company": slug.replace("-", " ").title(),
                        "title": j_title,
                        "location": j_loc,
                        "url": str(item.get("hostedUrl") or item.get("applyUrl") or "").strip(),
                        "description": str(item.get("descriptionPlain") or item.get("description") or "").strip(),
                        "date_posted": "",
                        "is_remote": "remote" in j_loc.lower(),
                    }
                )
        except Exception as exc:
            print(f"[ats:lever] Failed for {slug}: {exc}")

    # Ashby
    for slug in ats.get("ashby", []) or []:
        slug = slug.strip()
        if not slug:
            continue
        try:
            resp = requests.get(
                f"https://api.ashbyhq.com/posting-api/job-board/{slug}",
                headers=HEADERS,
                timeout=15,
            )
            if not resp.ok:
                continue
            items = resp.json().get("jobs", [])
            checked += len(items)
            for item in items:
                j_title = str(item.get("title") or "").strip()
                j_loc = str(item.get("location") or "").strip()
                if not _matches_target(j_title, j_loc, cfg):
                    continue
                jobs.append(
                    {
                        "source": f"ats:ashby:{slug}",
                        "company": slug.replace("-", " ").title(),
                        "title": j_title,
                        "location": j_loc,
                        "url": str(item.get("jobUrl") or item.get("applyUrl") or "").strip(),
                        "description": str(item.get("descriptionPlain") or item.get("descriptionHtml") or "").strip(),
                        "date_posted": str(item.get("publishedAt") or "").strip(),
                        "is_remote": bool(item.get("isRemote")) or ("remote" in j_loc.lower()),
                    }
                )
        except Exception as exc:
            print(f"[ats:ashby] Failed for {slug}: {exc}")

    print(f"[freehire/ats] Checked {checked} postings → kept {len(jobs)} matching roles.")
    return jobs, checked


def fetch_jobspy_jobs(cfg: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
    """Pulls recent postings from LinkedIn, Indeed, Naukri, Glassdoor, etc. via JobSpy."""
    try:
        from jobspy import scrape_jobs
    except ImportError:
        print("[jobspy] python-jobspy not installed. Run: pip install -r requirements.txt")
        return [], 0

    search_cfg = cfg.get("search", {})
    sites = search_cfg.get("jobspy_sites", ["linkedin", "indeed"])
    titles = search_cfg.get("target_titles", [])
    locations = search_cfg.get("locations", ["Remote"])
    hours_old = int(search_cfg.get("hours_old", 48))
    results_wanted = int(search_cfg.get("results_per_query", 25))
    country_indeed = search_cfg.get("country_indeed", "india")
    exclude = cfg.get("filters", {}).get("exclude_title_keywords", [])

    jobs: list[dict[str, Any]] = []
    checked = 0

    for title in titles:
        for location in locations:
            is_remote_query = location.strip().lower() == "remote"
            try:
                print(f"[jobspy] Searching '{title}' in '{location}' ({', '.join(sites)})...")
                df = scrape_jobs(
                    site_name=sites,
                    search_term=title,
                    location="" if is_remote_query else location,
                    is_remote=is_remote_query,
                    results_wanted=results_wanted,
                    hours_old=hours_old,
                    country_indeed=country_indeed,
                    linkedin_fetch_description=False,
                )
            except Exception as exc:
                print(f"[jobspy] Query failed for '{title}' @ '{location}': {exc}")
                continue

            if df is None or len(df) == 0:
                continue
            checked += len(df)

            for _, row in df.iterrows():
                j_title = str(row.get("title") or "").strip()
                if title_excluded(j_title, exclude):
                    continue
                url = str(row.get("job_url_direct") or row.get("job_url") or "").strip()
                if not url or url.lower() == "nan":
                    url = str(row.get("job_url") or "").strip()
                desc = str(row.get("description") or "").strip()
                if desc.lower() == "nan":
                    desc = ""
                comp = str(row.get("company") or "").strip()
                if comp.lower() == "nan":
                    comp = "Unknown"
                loc = str(row.get("location") or "").strip()
                if loc.lower() == "nan":
                    loc = location
                dp = str(row.get("date_posted") or "").strip()
                if dp.lower() in ("nan", "nat", "none"):
                    dp = ""
                jobs.append(
                    {
                        "source": f"jobspy:{row.get('site', 'board')}",
                        "company": comp,
                        "title": j_title,
                        "location": loc,
                        "url": url,
                        "description": desc,
                        "date_posted": dp,
                        "is_remote": bool(row.get("is_remote", False)) or is_remote_query,
                    }
                )

    print(f"[jobspy] Checked {checked} postings → kept {len(jobs)} after title filter.")
    return jobs, checked


def run_step1() -> dict[str, Any]:
    ensure_dirs()
    cfg = load_config()

    co_jobs, co_checked = fetch_career_ops_jobs(cfg)
    fh_jobs, fh_checked = fetch_freehire_and_ats_jobs(cfg)
    js_jobs, js_checked = fetch_jobspy_jobs(cfg)

    all_jobs = co_jobs + fh_jobs + js_jobs
    payload = {
        "fetched_at": utc_now_iso(),
        "stats": {
            "career_ops_checked": co_checked,
            "career_ops_kept": len(co_jobs),
            "freehire_ats_checked": fh_checked,
            "freehire_ats_kept": len(fh_jobs),
            "jobspy_checked": js_checked,
            "jobspy_kept": len(js_jobs),
            "total_checked": co_checked + fh_checked + js_checked,
            "total_raw_kept": len(all_jobs),
        },
        "jobs": all_jobs,
    }
    write_json(DATA_DIR / "raw_jobs.json", payload)
    print(
        f"[step1] Done! Total checked: {payload['stats']['total_checked']} → "
        f"raw candidates: {len(all_jobs)}."
    )
    return payload


if __name__ == "__main__":
    run_step1()
