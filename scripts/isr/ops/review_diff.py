"""Quarterly review: compare this run with the previous decision and label every change
THESIS-BREAKING / MATERIAL / NOISE. Writes reviews/<quarter>.md (the agent adds the narrative
"does it matter / action" section from modules/review.md)."""
from __future__ import annotations

from .. import config, paths
from ..util import read_json

SEV_RANK = {"KILL": 3, "RED": 2, "AMBER": 1}


def _prev_run(key: str, current: str) -> str | None:
    runs = sorted(p.name for p in paths.runs_dir(key).iterdir() if p.is_dir() and p.name != current and (p / "data" / "decision.json").exists())
    return runs[-1] if runs else None


def diff(key: str, run_id: str | None = None, against: str | None = None) -> dict:
    cur = paths.run_dir(key, run_id)
    prev_id = against or _prev_run(key, cur.name)
    if not prev_id:
        raise SystemExit("No earlier decided run to compare with")
    prev = paths.run_dir(key, prev_id)
    th = config.load("thresholds")["materiality"]
    D1, D0 = read_json(cur / "data" / "decision.json") or {}, read_json(prev / "data" / "decision.json") or {}
    M1, M0 = (read_json(cur / "data" / "metrics.json") or {}).get("summary", {}), (read_json(prev / "data" / "metrics.json") or {}).get("summary", {})
    V1, V0 = read_json(cur / "data" / "valuation.json") or {}, read_json(prev / "data" / "valuation.json") or {}
    changes = []

    def add(level, what, before, after, why):
        changes.append({"level": level, "what": what, "before": before, "after": after, "why": why})

    if D1.get("verdict") != D0.get("verdict"):
        add("THESIS-BREAKING" if D1.get("verdict") in ("AVOID", "PASS") else "MATERIAL", "verdict", D0.get("verdict"), D1.get("verdict"), "the gate outcome changed")
    f0 = {(f["id"], f.get("card")): f for f in D0.get("flags", [])}
    f1 = {(f["id"], f.get("card")): f for f in D1.get("flags", [])}
    for k, f in f1.items():
        if k not in f0 and not f.get("resolved"):
            add("THESIS-BREAKING" if f["severity"] == "KILL" else ("MATERIAL" if f["severity"] == "RED" else "NOISE"), f"new {f['severity']} flag {f['id']}", None, f.get("value"), f["check"])
        elif k in f0 and SEV_RANK[f["severity"]] > SEV_RANK[f0[k]["severity"]]:
            add("MATERIAL", f"flag {f['id']} worsened", f0[k]["severity"], f["severity"], f["check"])
    for k, f in f0.items():
        if k not in f1:
            add("NOISE", f"flag {f['id']} cleared", f["severity"], None, f["check"])
    for name, tol, kind in (("ebitda_margin_latest", th["margin_move_pp"] / 100, "pp"), ("roce_pretax_latest", th["roce_move_pp"] / 100, "pp"),
                            ("debtor_days_scr_latest", th["days_move"], "days"), ("inventory_days_scr_latest", th["days_move"], "days"),
                            ("cfo_to_ebitda_3y", 0.15, "pp"), ("net_debt_to_ebitda_latest", 0.75, "x")):
        a, b = M0.get(name), M1.get(name)
        if a is not None and b is not None and abs(b - a) > tol:
            add("MATERIAL", name, a, b, f"moved more than {tol} {kind}")
    p0, p1 = V0.get("price"), V1.get("price")
    if p0 and p1 and abs(p1 / p0 - 1) > th["price_move"]:
        add("MATERIAL" if D1.get("verdict") != D0.get("verdict") else "NOISE", "price", p0, p1, "price moved; valuation re-run")
    for n in ("base",):
        a, b = (V0.get("scenarios", {}).get(n) or {}).get("return_5y"), (V1.get("scenarios", {}).get(n) or {}).get("return_5y")
        if a is not None and b is not None and abs(b - a) > 0.04:
            add("MATERIAL", f"{n} 5y return", a, b, "expected return moved more than 4 points")
    # monitored KPIs from the previous decision
    kpis = ((read_json(prev / "cards" / "P6.1.json") or {}).get("payload", {}) or {}).get("monitor", [])
    breached = [k for k in ((read_json(cur / "cards" / "P6.1.json") or {}).get("payload", {}) or {}).get("monitor", []) if k.get("status") == "breached"]
    for k in breached:
        add("THESIS-BREAKING" if k.get("severity") == "exit" else "MATERIAL", f"KPI breached: {k.get('kpi')}", k.get("threshold"), k.get("current"), "monitoring threshold crossed")
    order = {"THESIS-BREAKING": 0, "MATERIAL": 1, "NOISE": 2}
    changes.sort(key=lambda c: order[c["level"]])
    full_rerun = any(c["level"] == "THESIS-BREAKING" for c in changes) or any(c["what"].startswith("new RED") for c in changes)
    return {"current": cur.name, "previous": prev_id, "verdict_before": D0.get("verdict"), "verdict_now": D1.get("verdict"),
            "changes": changes, "kpis_tracked": len(kpis), "full_rerun_recommended": full_rerun}
