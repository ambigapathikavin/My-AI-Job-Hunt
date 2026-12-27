"""Shared helpers for the 7-step AI Job Hunt pipeline."""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "output"
TAILORED_DIR = OUTPUT_DIR / "tailored"
DOCS_DIR = ROOT / "docs"
CONFIG_PATH = ROOT / "config" / "profile.yaml"
SECRETS_ENV_PATH = ROOT / "config" / "secrets.env"


def _load_local_env() -> None:
    """Loads key=value pairs from gitignored config/secrets.env into os.environ."""
    for env_path in (ROOT / ".env", SECRETS_ENV_PATH):
        if not env_path.exists():
            continue
        for raw in env_path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val


_load_local_env()


def ensure_dirs() -> None:
    for d in (DATA_DIR, OUTPUT_DIR, TAILORED_DIR, DOCS_DIR):
        d.mkdir(parents=True, exist_ok=True)


def load_config(path: Path | None = None) -> dict[str, Any]:
    cfg_path = path or CONFIG_PATH
    with cfg_path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_cv_text(cfg: dict[str, Any]) -> str:
    """Reads master CV from markdown/txt or PDF."""
    rel = cfg.get("candidate", {}).get("cv_path", "cv/master_cv.md")
    cv_path = ROOT / rel
    if not cv_path.exists():
        # Check common alternatives
        for alt in (ROOT / "cv" / "master_cv.pdf", ROOT / "cv" / "master_cv.txt"):
            if alt.exists():
                cv_path = alt
                break
    if not cv_path.exists():
        raise FileNotFoundError(f"Master CV not found at {cv_path}. Add your CV first.")

    if cv_path.suffix.lower() == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(cv_path))
        return "\n\n".join(page.extract_text() or "" for page in reader.pages).strip()

    return cv_path.read_text(encoding="utf-8").strip()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def normalize_company(name: str) -> str:
    """Strict company normalization.

    Avoids the bug noted in the video where two different companies both
    starting with 'The ' get collapsed into one! Only strips legal suffixes.
    """
    if not name:
        return ""
    s = re.sub(r"[^\w\s&]", " ", name.lower()).strip()
    s = re.sub(r"\s+", " ", s)
    # Remove trailing legal suffixes only (preserve leading words like 'the')
    s = re.sub(
        r"\b(inc|incorporated|llc|ltd|limited|pvt|private|corp|corporation|co|llp|plc|gmbh|sa)\b$",
        "",
        s,
    ).strip()
    s = re.sub(r"\s+", " ", s)
    return s


def normalize_title(title: str) -> str:
    if not title:
        return ""
    s = re.sub(r"[^\w\s+#/]", " ", title.lower()).strip()
    return re.sub(r"\s+", " ", s)


def job_id(company: str, title: str, url: str = "") -> str:
    key = f"{normalize_company(company)}|{normalize_title(title)}"
    if key == "|":
        key = url.strip().lower()
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


def slugify(text: str, max_len: int = 50) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return (s[:max_len].strip("-")) or "role"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def today_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def is_staffing_agency(company: str, description: str, keywords: list[str]) -> bool:
    hay_company = (company or "").lower()
    hay_desc = (description or "").lower()[:1500]
    for kw in keywords:
        k = kw.lower().strip()
        if not k:
            continue
        if k in hay_company:
            return True
    # Extra check for explicit third-party phrasing in description
    agency_phrases = (
        "on behalf of our client",
        "hiring for our client",
        "our client is looking",
        "staffing agency",
        "recruitment agency",
    )
    return any(p in hay_desc for p in agency_phrases)


def extract_json_block(text: str) -> Any:
    """Safely extracts a JSON object or array from LLM text output."""
    if not text:
        raise ValueError("Empty LLM response")
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    # Try finding outermost {...} or [...]
    match = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", cleaned)
    if match:
        return json.loads(match.group(1))
    raise ValueError(f"Could not parse JSON from LLM output: {cleaned[:300]}")


def call_llm(
    prompt: str,
    cfg: dict[str, Any],
    system_instruction: str = "",
) -> tuple[str | None, str]:
    """Calls Gemini (google-genai) or Anthropic depending on available keys.

    Returns (response_text_or_None, provider_name).
    """
    scoring_cfg = cfg.get("scoring", {})
    provider = (scoring_cfg.get("provider") or "auto").lower()
    gemini_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    anthropic_key = os.environ.get("ANTHROPIC_API_KEY")

    order: list[str]
    if provider == "gemini":
        order = ["gemini"]
    elif provider == "anthropic":
        order = ["anthropic"]
    elif provider == "fallback":
        return None, "fallback"
    else:
        order = ["gemini", "anthropic"]

    for p in order:
        if p == "gemini" and gemini_key:
            try:
                from google import genai

                model = os.environ.get("GEMINI_MODEL") or scoring_cfg.get("gemini_model") or "gemini-3.5-flash-lite"
                client = genai.Client(api_key=gemini_key, http_options={"timeout": 30000})
                kwargs: dict[str, Any] = {
                    "model": model,
                    "input": prompt,
                    "store": False,
                }
                if system_instruction:
                    kwargs["system_instruction"] = system_instruction
                interaction = client.interactions.create(**kwargs)
                return (interaction.output_text or "").strip(), f"gemini:{model}"
            except Exception as exc:
                print(f"[warn] Gemini call failed ({exc}); trying next provider...")

        if p == "anthropic" and anthropic_key:
            try:
                import anthropic

                model = (
                    os.environ.get("ANTHROPIC_MODEL")
                    or scoring_cfg.get("anthropic_model")
                    or "claude-sonnet-4-20250514"
                )
                client = anthropic.Anthropic(api_key=anthropic_key)
                msg = client.messages.create(
                    model=model,
                    max_tokens=4096,
                    system=system_instruction or "You are a strict, honest career coach and job evaluator.",
                    messages=[{"role": "user", "content": prompt}],
                )
                text_parts = [b.text for b in msg.content if getattr(b, "type", "") == "text"]
                return "\n".join(text_parts).strip(), f"anthropic:{model}"
            except Exception as exc:
                print(f"[warn] Anthropic call failed ({exc}); trying next provider...")

    return None, "fallback"


def title_excluded(title: str, exclude_keywords: list[str]) -> bool:
    t = (title or "").lower()
    return any(kw.lower().strip() in t for kw in exclude_keywords if kw.strip())
