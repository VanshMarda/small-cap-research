"""Assemble report.md from the run's data and cards. Numbers come from data/*.json; prose comes
from each stage's cards/<stage>.md (written by the stage worker) and the P6.1 card. Nothing here
invents content: a missing section says it is missing."""
from __future__ import annotations

from pathlib import Path

from .. import paths
from ..util import read_json

SECTIONS = [
    ("Business and industry", ["P1.1", "P1.2"]),
    ("Financial quality", ["P2.1"]),
    ("Forensic accounting", ["P2.2"]),
    ("Balance sheet and capital allocation", ["P2.3"]),
    ("Management and governance", ["P3.1", "P3.2", "P3.3", "P3.4"]),
    ("Moat and peers", ["P4.1", "P4.2", "P4.3"]),
    ("Risks and pre-mortem", ["P5.1"]),
    ("Growth scenarios", ["P5.2"]),
    ("Valuation", ["P5.3"]),
]


def pct(x, d=1):
    return "—" if x is None else f"{x * 100:.{d}f}%"


def num(x, d=1):
    if x is None:
        return "—"
    if isinstance(x, float) and x == float("inf"):
        return "∞"
    return f"{x:,.{d}f}"


def _table(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def _ten_year_table(M: dict) -> str:
    py = M["per_year"]
    ys = M["years"][-10:]
    spine_rows = [("Revenue growth", "revenue_growth", pct), ("EBITDA margin", "ebitda_margin", pct), ("PAT margin", "pat_margin", pct),
                  ("Pre-tax ROCE", "roce_pretax", pct), ("Return on operating capital", "return_on_operating_capital", pct),
                  ("CFO / EBITDA", "cfo_to_ebitda", pct), ("FCF (₹ cr)", "fcf", lambda x: num(x, 0)),
                  ("Debtor days", "debtor_days_scr", lambda x: num(x, 0)), ("Inventory days", "inventory_days_scr", lambda x: num(x, 0)),
                  ("Net debt / EBITDA", "net_debt_to_ebitda", lambda x: num(x, 2)), ("Other income / PBT", "other_income_share_pbt", pct),
                  ("Shares (cr)", "shares_cr", lambda x: num(x, 2))]
    rows = [[label] + [fmt(py.get(k, {}).get(y)) for y in ys] for label, k, fmt in spine_rows]
    return _table(["Metric"] + ys, rows)


def render(key: str, run_id: str | None = None) -> Path:
    rd = paths.run_dir(key, run_id)
    D = read_json(rd / "data" / "decision.json") or {}
    V = read_json(rd / "data" / "valuation.json") or {}
    P = read_json(rd / "data" / "projections.json") or {}
    M = read_json(rd / "data" / "metrics.json") or {}
    man = read_json(rd / "data" / "manifest.json") or {}
    ident = read_json(paths.company_dir(key) / "company.json") or {}
    p61 = (read_json(rd / "cards" / "P6.1.json") or {}).get("payload", {})
    L = []
    name = ident.get("name") or key
    L.append(f"# {name} ({key}) — research report")
    L.append(f"Run `{rd.name}` · data as of {man.get('as_of') or '—'} · framework {D.get('framework_version', '—')} · config {D.get('config_hash', '—')}")
    L.append("")
    verdict = D.get("verdict", "NOT DECIDED")
    conv = f" ({D['conviction']} conviction)" if D.get("conviction") else ""
    L.append(f"## Verdict: **{verdict}{conv}**")
    if D.get("downgraded_from"):
        L.append(f"Downgraded from {D['downgraded_from']} by the analyst step: {D.get('downgrade_reason')}")
    if D.get("message"):
        L.append(D["message"])
    sc = V.get("scenarios", {})
    L.append(_table(["", "Value"], [
        ["Price at decision", num(D.get("price_at_decision"), 2)],
        ["Position band (your policy)", D.get("position_band") or "—"],
        ["Entry price for the hurdle", num(D.get("entry_price_for_hurdle"), 2)],
        ["Base / bear / bull 5-year return", " / ".join(pct((sc.get(n) or {}).get("return_5y")) for n in ("base", "bear", "bull"))],
        ["Probability-weighted 5-year return", pct(V.get("probability_weighted_return_5y"))],
        ["Bear case, 3-year price change", pct(V.get("bear_change_3y"))],
        ["Flags (unresolved KILL / RED / AMBER)", " / ".join(str((D.get("flag_counts") or {}).get(s, 0)) for s in ("KILL", "RED", "AMBER"))],
    ]))
    L.append("")
    if p61.get("reasons"):
        L.append("**Why**")
        L += [f"- {r}" for r in p61["reasons"]]
    if D.get("reasons"):
        L.append("**What the gates found**")
        L += [f"- {r}" for r in D["reasons"]]
    if D.get("early_stop"):
        es = D["early_stop"]
        L.append(f"**Early stop.** The verdict was settled by gates before these stages ran: {', '.join(es.get('skipped') or [])}. "
                 "Later stages can only add flags or downgrade, so they could not have raised it. Re-run with `--full` for the complete analysis.")
    if p61.get("change_my_mind"):
        L.append("**What would change this view**")
        L += [f"- {r}" for r in p61["change_my_mind"]]
    L.append("")
    L.append("## Gate table")
    L.append(_table(["Gate", "Rule", "Result", "Value"], [[g["gate"], g["rule"], g["result"], str(g.get("value"))[:120]] for g in D.get("gates", [])]))
    L.append("")
    if D.get("flags"):
        L.append("## Flags")
        L.append(_table(["Severity", "Card", "Check", "Value", "Resolved"],
                        [[f["severity"], f.get("card"), f["check"], str(f.get("value"))[:40], "yes: " + (f.get("resolution") or "")[:60] if f.get("resolved") else "no"]
                         for f in sorted(D["flags"], key=lambda f: {"KILL": 0, "RED": 1, "AMBER": 2}[f["severity"]])]))
        L.append("")
    if M:
        L.append("## Ten-year financials (computed)")
        L.append(_ten_year_table(M))
        L.append("")
    for title, stages in SECTIONS:
        L.append(f"## {title}")
        for st in stages:
            md = rd / "cards" / f"{st}.md"
            v = read_json(rd / "cards" / f"{st}.validation.json") or {}
            if md.exists():
                tag = "" if v.get("ok") else " _(card failed validation; read with care)_"
                L.append(f"### {st}{tag}")
                L.append(md.read_text().strip())
            else:
                L.append(f"### {st}\n_Not produced in this run._")
        if title == "Growth scenarios" and P:
            s = P["scenarios"]
            L.append(_table(["Scenario", "Prob.", "Rev CAGR 5y", "Rev CAGR 10y", "EPS ×5y", "EPS ×10y", "Dilution 10y"],
                            [[n, pct(s[n].get("probability"), 0), pct(s[n]["revenue_cagr_5y"]), pct(s[n]["revenue_cagr_10y"]),
                              num(s[n]["eps_multiple_5y"], 2), num(s[n]["eps_multiple_10y"], 2), pct(s[n]["dilution_10y"])] for n in ("bear", "base", "bull")]))
            fails = [c for c in P.get("checks", []) if c.get("ok") is False]
            if fails:
                L.append("Checks that failed: " + "; ".join(c["check"] for c in fails))
        if title == "Valuation" and V:
            L.append(_table(["Scenario", "Exit P/E", "Price in 5y", "5y return", "10y return", "3y change"],
                            [[n, num((sc.get(n) or {}).get("exit_pe")), num((sc.get(n) or {}).get("price_5y"), 0), pct((sc.get(n) or {}).get("return_5y")),
                              pct((sc.get(n) or {}).get("return_10y")), pct((sc.get(n) or {}).get("change_3y"))] for n in ("bear", "base", "bull")]))
            rdcf = V.get("reverse_dcf", {})
            L.append(f"Reverse DCF: to earn {pct(rdcf.get('hurdle'), 0)} a year with exit P/E {num(rdcf.get('exit_pe'))}, EPS must compound "
                     f"{pct(rdcf.get('eps_cagr_needed_5y'))} for 5 years (base case assumes {pct(rdcf.get('base_case_eps_cagr_5y'))}).")
            liq = V.get("liquidity", {})
            L.append(f"Liquidity: average daily traded value ₹{num(liq.get('adtv_cr_60d'), 2)} cr; exiting ₹{num((liq.get('intended_position_inr') or 0) / 1e5, 0)} lakh takes ~{num(liq.get('days_to_exit'))} days; free float {num(liq.get('free_float_pct'))}%.")
        L.append("")
    if p61.get("monitor"):
        L.append("## What to monitor each quarter")
        L.append(_table(["KPI", "Threshold", "Current", "Source"],
                        [[k.get("kpi"), k.get("threshold"), k.get("current"), k.get("source")] for k in p61["monitor"]]))
        L.append("")
    L.append("## Data coverage and gaps")
    cov = man.get("coverage", {})
    L.append(_table(["Document type", "Have", "Target", "Minimum"], [[t, r["have"], r["target"], r["minimum"]] for t, r in cov.get("by_type", {}).items()]))
    if man.get("blocked"):
        L.append(f"{len(man['blocked'])} documents could not be downloaded by script (see data/blocked.json).")
    L.append("")
    L.append("## Sources")
    L += [f"- `{d['doc_id']}` {d.get('title') or ''} ({d.get('period') or d.get('date') or ''}) — {d.get('url')}" for d in man.get("docs", [])]
    L.append("")
    L.append("_Research output generated by the india-smallcap-research Skill from public filings. It applies your policy settings; it is not personalised investment advice._")
    out = rd / "report.md"
    out.write_text("\n".join(L))
    return out
