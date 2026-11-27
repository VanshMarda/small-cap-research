"""Side-by-side comparison of researched companies from their latest decisions. Ranking:
verdict tier, then probability-weighted 5-year return minus a downside penalty, then quality.
Warns when the comparison is unfair (different framework/config, or stale data)."""
from __future__ import annotations

import datetime as dt

from .. import config, paths
from ..util import read_json

TIER = {"BUY": 0, "WATCHLIST": 1, "PASS": 2, "AVOID": 3, "INSUFFICIENT DATA": 4, "OUT OF SCOPE": 5}


def _pct(x):
    return "—" if x is None else f"{x * 100:.1f}%"


def compare(keys: list[str]) -> dict:
    reg = read_json(paths.registry_path(), {}) or {}
    rows, warnings = [], []
    stale_days = config.get("policy", "data_staleness_days_for_compare") or 120
    for k in keys:
        r = reg.get(k.upper())
        if not r:
            warnings.append(f"{k}: not researched yet")
            continue
        rows.append(r)
    versions = {(r.get("framework_version"), r.get("config_hash")) for r in rows}
    if len(versions) > 1:
        warnings.append(f"different framework/config versions {sorted(versions)}: re-run the older ones before relying on the ranking")
    for r in rows:
        try:
            age = (dt.date.today() - dt.date.fromisoformat((r.get("as_of") or r["last_run"])[:10])).days
            if age > stale_days:
                warnings.append(f"{r['key']}: data is {age} days old; run `review` first")
        except (ValueError, KeyError):
            pass

    def score(r):
        pw = r.get("prob_weighted_return_5y") or -1
        bear = r.get("bear_change_3y") or -1
        return (TIER.get(r.get("verdict"), 9), -(pw + 0.5 * min(0, bear)), -(r.get("moat") or 0), -(r.get("roce_5y_avg") or 0))
    rows.sort(key=score)
    cols = ["Rank", "Company", "Verdict", "Prob-wtd 5y", "Base 5y", "Bear 3y", "Up/Down", "Integrity", "Execution", "Moat", "ROCE 5y", "CFO/EBITDA 5y", "Flags K/R/A", "Price", "Entry price"]
    table = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for i, r in enumerate(rows, 1):
        fc = r.get("flag_counts") or {}
        table.append("| " + " | ".join(str(x) for x in [
            i, f"{r.get('name')} ({r['key']})", f"{r.get('verdict')}{' ' + r['conviction'] if r.get('conviction') else ''}",
            _pct(r.get("prob_weighted_return_5y")), _pct(r.get("base_return_5y")), _pct(r.get("bear_change_3y")), r.get("upside_downside") or "—",
            r.get("integrity") or "—", r.get("execution") or "—", r.get("moat") or "—", _pct(r.get("roce_5y_avg")), _pct(r.get("cfo_to_ebitda_5y")),
            f"{fc.get('KILL', 0)}/{fc.get('RED', 0)}/{fc.get('AMBER', 0)}", r.get("price_at_decision") or "—", r.get("entry_price_for_hurdle") or "—"]) + " |")
    md = "\n".join(table) + ("\n\nWarnings:\n" + "\n".join(f"- {w}" for w in warnings) if warnings else "")
    out = paths.comparisons_dir() / f"{dt.date.today().isoformat()}-{'-'.join(r['key'] for r in rows)}.md"
    out.write_text(md)
    return {"ranking": [r["key"] for r in rows], "warnings": warnings, "table_md": md, "file": str(out)}
