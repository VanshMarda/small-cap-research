"""The registry: one row per researched company, updated after every decision, used by
`status`, `compare` and the quarterly review schedule."""
from __future__ import annotations

import datetime as dt

from .. import config, paths
from ..util import read_json, write_json

# Results are due within 45 days of quarter end (60 for Q4) under SEBI LODR Reg 33.
REVIEW_WINDOWS = [(8, 15), (11, 15), (2, 15), (5, 31)]


def next_review(after: dt.date) -> str:
    cands = []
    for y in (after.year, after.year + 1):
        for m, d in REVIEW_WINDOWS:
            day = dt.date(y, m, d)
            if day > after:
                cands.append(day)
    return min(cands).isoformat()


def update(key: str, run_id: str | None = None) -> dict:
    rd = paths.run_dir(key, run_id)
    D = read_json(rd / "data" / "decision.json") or {}
    V = read_json(rd / "data" / "valuation.json") or {}
    M = (read_json(rd / "data" / "metrics.json") or {}).get("summary", {})
    meta = read_json(rd / "run.json") or {}
    ident = read_json(paths.company_dir(key) / "company.json") or {}
    card = lambda s: (read_json(rd / "cards" / f"{s}.json") or {}).get("payload", {})  # noqa: E731
    p34, p43 = card("P3.4"), card("P4.3")
    sc = V.get("scenarios", {})
    row = {
        "key": key, "name": ident.get("name"), "sector": " > ".join(c.get("name", "") for c in ident.get("classification", [])),
        "verdict": D.get("verdict"), "conviction": D.get("conviction"), "position_band": D.get("position_band"),
        "price_at_decision": D.get("price_at_decision"), "entry_price_for_hurdle": D.get("entry_price_for_hurdle"),
        "base_return_5y": (sc.get("base") or {}).get("return_5y"), "bear_change_3y": V.get("bear_change_3y"),
        "prob_weighted_return_5y": V.get("probability_weighted_return_5y"), "upside_downside": V.get("upside_downside"),
        "integrity": (p34.get("integrity") or {}).get("status"), "execution": (p34.get("execution") or {}).get("score"),
        "moat": p43.get("moat_score"), "roce_5y_avg": M.get("roce_pretax_5y_avg"), "cfo_to_ebitda_5y": M.get("cfo_to_ebitda_5y"),
        "revenue_cagr_5y": M.get("revenue_cagr_5y"), "flag_counts": D.get("flag_counts"),
        "last_run": rd.name, "mode": meta.get("mode"), "as_of": meta.get("as_of"),
        "last_full_run": rd.name if meta.get("mode") == "research" else None,
        "next_review": next_review(dt.date.today()), "framework_version": config.framework_version(), "config_hash": config.config_hash(),
    }
    reg = read_json(paths.registry_path(), {}) or {}
    old = reg.get(key, {})
    if not row["last_full_run"]:
        row["last_full_run"] = old.get("last_full_run")
    row["history"] = (old.get("history") or []) + [{"run": rd.name, "verdict": row["verdict"], "price": row["price_at_decision"], "date": dt.date.today().isoformat()}]
    reg[key] = row
    write_json(paths.registry_path(), reg)
    return row


def status() -> dict:
    reg = read_json(paths.registry_path(), {}) or {}
    today = dt.date.today().isoformat()
    full_after = config.get("policy", "full_rerun_after_days") or 365
    rows = []
    for k, r in sorted(reg.items(), key=lambda kv: (kv[1].get("verdict") or "", kv[0])):
        due = r.get("next_review") and r["next_review"] <= today
        stale = False
        if r.get("last_full_run"):
            try:
                stale = (dt.date.today() - dt.date.fromisoformat(r["last_full_run"][:10])).days > full_after
            except ValueError:
                pass
        rows.append({**{x: r.get(x) for x in ("key", "name", "verdict", "conviction", "price_at_decision", "entry_price_for_hurdle", "next_review", "last_run")},
                     "review_due": bool(due), "full_rerun_due": stale})
    return {"companies": rows, "count": len(rows)}
