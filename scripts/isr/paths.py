"""Where the Skill and its research data live.

Skill files sit next to this package. Research data lives outside the Skill, by default in
~/stock-research (override with SMALLCAP_RESEARCH_DIR), one folder per company:

    companies/<KEY>/company.json, docs/{raw,text,web}, inbox/, runs/<run_id>/, reviews/
"""
from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[2]


def data_root() -> Path:
    root = Path(os.environ.get("SMALLCAP_RESEARCH_DIR", Path.home() / "stock-research")).expanduser()
    root.mkdir(parents=True, exist_ok=True)
    return root


def cache_dir() -> Path:
    d = data_root() / "_cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def registry_path() -> Path:
    return data_root() / "registry.json"


def comparisons_dir() -> Path:
    d = data_root() / "_comparisons"
    d.mkdir(parents=True, exist_ok=True)
    return d


def company_dir(key: str) -> Path:
    return data_root() / "companies" / key.upper()


def docs_dir(key: str) -> Path:
    return company_dir(key) / "docs"


def raw_dir(key: str) -> Path:
    d = docs_dir(key) / "raw"
    d.mkdir(parents=True, exist_ok=True)
    return d


def text_dir(key: str, doc_id: str | None = None) -> Path:
    d = docs_dir(key) / "text"
    if doc_id:
        d = d / doc_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def web_dir(key: str) -> Path:
    d = docs_dir(key) / "web"
    d.mkdir(parents=True, exist_ok=True)
    return d


def inbox_dir(key: str) -> Path:
    d = company_dir(key) / "inbox"
    d.mkdir(parents=True, exist_ok=True)
    return d


def docs_index_path(key: str) -> Path:
    return docs_dir(key) / "index.json"


def reviews_dir(key: str) -> Path:
    d = company_dir(key) / "reviews"
    d.mkdir(parents=True, exist_ok=True)
    return d


def runs_dir(key: str) -> Path:
    d = company_dir(key) / "runs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def new_run(key: str, mode: str, as_of: str | None = None) -> str:
    """Create an immutable run folder and make it the active run."""
    today = dt.date.today().isoformat()
    base = f"{today}-{mode}"
    run_id, n = base, 2
    while (runs_dir(key) / run_id).exists():
        run_id, n = f"{base}-{n}", n + 1
    rd = runs_dir(key) / run_id
    for sub in ("data", "cards"):
        (rd / sub).mkdir(parents=True, exist_ok=True)
    meta = {"run_id": run_id, "mode": mode, "as_of": as_of or today, "started": dt.datetime.now().isoformat(timespec="seconds")}
    (rd / "run.json").write_text(json.dumps(meta, indent=2))
    (company_dir(key) / "active_run").write_text(run_id)
    return run_id


def active_run(key: str) -> str:
    f = company_dir(key) / "active_run"
    if not f.exists():
        raise SystemExit(f"No active run for {key}. Start one with: isr new-run {key} --mode research")
    return f.read_text().strip()


def run_dir(key: str, run_id: str | None = None) -> Path:
    rd = runs_dir(key) / (run_id or active_run(key))
    if not rd.exists():
        raise SystemExit(f"Run folder not found: {rd}")
    return rd


def run_meta(key: str, run_id: str | None = None) -> dict:
    return json.loads((run_dir(key, run_id) / "run.json").read_text())
