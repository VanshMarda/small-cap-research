"""P5.2: growth scenarios, computed in code from assumptions the stage worker writes (with
citations) to data/assumptions.json. Replaces the old "extrapolate the 5-year CAGR" rule.

Per scenario, for 10 years:
  growth   years 1-3 from the worker's driver-based numbers; then a linear fade to terminal
           growth over the moat-set fade length; terminal = cited industry growth or nominal GDP
  margin   EBITDA margin interpolated y1 -> y3 -> y10, clamped to the company's own 10-year
           range and the best peer
  capital  capital needed = Δrevenue / incremental capital turnover; funded by retained
           earnings, then debt up to the leverage ceiling, then new shares at today's price
  output   EPS and FCF per share (not revenue), plus the checks below

Checks: implied year-10 market share vs today; base-rate justification for >20% 10-year
revenue CAGR; base case vs credibility-adjusted guidance; bear case must name a P5.1
failure path; margin clamps; funding gap / dilution.
"""
from __future__ import annotations

from .. import config, paths
from ..util import read_json, write_json


def _interp(y1, y3, y10, t):
    if t <= 1:
        return y1
    if t <= 3:
        return y1 + (y3 - y1) * (t - 1) / 2
    return y3 + (y10 - y3) * (t - 3) / 7


def growth_path(g13: list[float], terminal: float, fade_years: int, years: int = 10) -> list[float]:
    g = list(g13[:3]) + [g13[-1]] * max(0, 3 - len(g13))
    last = g[2]
    for t in range(4, years + 1):
        k = t - 3
        g.append(last + (terminal - last) * min(1.0, k / max(1, fade_years)))
    return g[:years]


def project_scenario(name: str, sc: dict, base: dict, common: dict, bounds: dict) -> dict:
    years = 10
    g = growth_path(sc["growth_y1_3"], common["terminal_growth"], common["fade_years"], years)
    m = sc["ebitda_margin"]
    lo, hi = bounds["margin_min"], bounds["margin_max"]
    clamps = []
    rev, nd, shares = base["revenue"], base["net_debt"], base["shares_cr"]
    turnover = sc.get("capital_turnover") or common["capital_turnover"]
    price = base["price"]
    out = {k: [] for k in ("revenue", "growth", "ebitda_margin", "ebitda", "pat", "eps", "dps", "fcf_ps", "shares_cr", "net_debt", "equity_issued_cr", "nd_to_ebitda")}
    for t in range(1, years + 1):
        new_rev = rev * (1 + g[t - 1])
        margin = _interp(m["y1"], m["y3"], m["y10"], t)
        if lo is not None and margin < lo - 1e-9 and name != "bear":
            clamps.append(f"y{t} margin {margin:.3f} below own 10y min {lo:.3f}; clamped")
            margin = lo
        if hi is not None and margin > hi + 1e-9:
            clamps.append(f"y{t} margin {margin:.3f} above max(own 10y max, best peer) {hi:.3f}; clamped")
            margin = hi
        ebitda = new_rev * margin
        dep = new_rev * common["depreciation_pct_revenue"]
        ebit = ebitda - dep
        interest = common["interest_rate"] * max(nd, 0)
        oi = common["yield_on_cash"] * max(-nd, 0)
        pbt = ebit - interest + oi
        pat = pbt * (1 - common["tax_rate"]) if pbt > 0 else pbt
        need = (new_rev - rev) / turnover if turnover else 0
        payout = common["payout"] if pat > 0 else 0
        retained = pat * (1 - payout)
        nd_new = nd + need - retained
        issued = 0.0
        ceiling = common["leverage_ceiling"]
        if ebitda > 0 and nd_new > ceiling * ebitda:
            issued = nd_new - ceiling * ebitda
            nd_new = ceiling * ebitda
            shares += issued / price  # ₹ crore / ₹ per share = crore shares
        eps = pat / shares if shares else None
        out["revenue"].append(round(new_rev, 2))
        out["growth"].append(round(g[t - 1], 4))
        out["ebitda_margin"].append(round(margin, 4))
        out["ebitda"].append(round(ebitda, 2))
        out["pat"].append(round(pat, 2))
        out["eps"].append(round(eps, 4) if eps is not None else None)
        out["dps"].append(round(pat * payout / shares, 4) if shares else 0)
        out["fcf_ps"].append(round((pat - need) / shares, 4) if shares else None)
        out["shares_cr"].append(round(shares, 4))
        out["net_debt"].append(round(nd_new, 2))
        out["equity_issued_cr"].append(round(issued, 2))
        out["nd_to_ebitda"].append(round(nd_new / ebitda, 3) if ebitda > 0 else None)
        rev, nd = new_rev, nd_new
    eps0 = base["eps_norm"]
    out["revenue_cagr_5y"] = round((out["revenue"][4] / base["revenue"]) ** (1 / 5) - 1, 4)
    out["revenue_cagr_10y"] = round((out["revenue"][9] / base["revenue"]) ** (1 / 10) - 1, 4)
    out["eps_multiple_5y"] = round(out["eps"][4] / eps0, 3) if eps0 and eps0 > 0 and out["eps"][4] else None
    out["eps_multiple_10y"] = round(out["eps"][9] / eps0, 3) if eps0 and eps0 > 0 and out["eps"][9] else None
    out["dilution_10y"] = round(out["shares_cr"][9] / base["shares_cr"] - 1, 4)
    out["probability"] = sc.get("probability")
    out["clamps"] = clamps
    out["failure_path"] = sc.get("failure_path")
    return out


def run(key: str, run_id: str | None = None) -> dict:
    rd = paths.run_dir(key, run_id)
    A = read_json(rd / "data" / "assumptions.json")
    if not A:
        raise SystemExit("data/assumptions.json missing: the P5.2 worker writes it (see modules/P5.2-growth-scenarios.md)")
    M = read_json(rd / "data" / "metrics.json")
    th = config.load("thresholds")
    sm, py = M["summary"], M["per_year"]
    ys = M["years"]

    moat = A.get("moat_score") or (read_json(rd / "cards" / "P4.3.json", {}) or {}).get("payload", {}).get("moat_score") or 2
    fade = int(th["growth"]["fade_years_by_moat"].get(int(moat), 2))
    terminal = A.get("terminal_growth") if A.get("terminal_growth") is not None else th["nominal_gdp_growth"]
    margins = [v for y, v in py.get("ebitda_margin", {}).items() if y in ys[-10:] and v is not None]
    peer_best = A.get("best_peer_ebitda_margin")
    bounds = {"margin_min": min(margins) if margins else None,
              "margin_max": max([*margins, peer_best] if peer_best else margins) if margins else None}

    ttm = sm.get("ttm", {})
    last = ys[-1]
    shares = sm.get("market", {}).get("shares_cr") or py.get("shares_cr", {}).get(last)
    eps_norm = A.get("eps_norm") or (A["pat_norm"] / shares if A.get("pat_norm") and shares else (ttm.get("net_profit") / shares if ttm.get("net_profit") and shares else None))
    base = {
        "revenue": A.get("base_revenue") or ttm.get("revenue") or (M["per_year"].get("revenue", {}) or {}).get(last),
        "net_debt": A.get("base_net_debt") if A.get("base_net_debt") is not None else py.get("net_debt", {}).get(last, 0) or 0,
        "shares_cr": shares, "price": sm.get("market", {}).get("price"), "eps_norm": eps_norm,
    }
    if base["revenue"] is None:
        spine = read_json(rd / "data" / "spine.json")
        base["revenue"] = spine["lines"]["revenue"][last]
    dep_hist = [((read_json(rd / "data" / "spine.json")["lines"].get("depreciation") or {}).get(y) or 0) / v
                for y, v in (read_json(rd / "data" / "spine.json")["lines"].get("revenue") or {}).items() if y in ys[-3:] and v]
    common = {
        "terminal_growth": terminal, "fade_years": fade,
        "capital_turnover": A.get("capital_turnover") or sm.get("operating_capital_turnover_latest") or (py.get("operating_capital_turnover", {}).get(last)) or (py.get("capital_turnover", {}).get(last)) or 1.5,
        "depreciation_pct_revenue": A.get("depreciation_pct_revenue") or (sum(dep_hist) / len(dep_hist) if dep_hist else 0.03),
        "interest_rate": A.get("interest_rate") or sm.get("implied_cost_of_debt_latest") or 0.09,
        "yield_on_cash": A.get("yield_on_cash", 0.06),
        "tax_rate": A.get("tax_rate") or max(0.17, min(0.30, sm.get("effective_tax_rate_3y") or 0.252)),
        "payout": A.get("payout") if A.get("payout") is not None else 0.2,
        "leverage_ceiling": th["growth"]["leverage_ceiling_net_debt_to_ebitda"],
    }
    scen = {n: project_scenario(n, A["scenarios"][n], base, common, bounds) for n in ("bear", "base", "bull")}

    checks, flags = [], []
    probs = sum((A["scenarios"][n].get("probability") or 0) for n in scen)
    checks.append({"check": "probabilities sum to 1", "ok": abs(probs - 1) < 1e-6, "value": probs})
    fp = A["scenarios"]["bear"].get("failure_path")
    checks.append({"check": "bear case uses a P5.1 failure path", "ok": bool(fp and str(fp).startswith("C:P5.1")), "value": fp})
    tam = A.get("addressable_market") or {}
    if tam.get("current_cr") and tam.get("growth") is not None:
        share_now = base["revenue"] / tam["current_cr"]
        share_10 = scen["base"]["revenue"][9] / (tam["current_cr"] * (1 + tam["growth"]) ** 10)
        mult = share_10 / share_now if share_now else None
        ok = mult is None or mult <= th["growth"]["implied_share_multiple_red_above"] or bool(A.get("share_gain_evidence"))
        checks.append({"check": "implied year-10 market share", "ok": ok, "share_now": round(share_now, 4), "share_y10": round(share_10, 4), "multiple": round(mult, 2) if mult else None,
                       "source": tam.get("source")})
        if not ok:
            flags.append({"id": "G-TAM", "severity": "RED", "check": "Base case needs more than 2x today's market share with no cited evidence of share gains",
                          "value": round(mult, 2), "threshold_key": "growth.implied_share_multiple_red_above", "citations": ["S:projections.checks"], "resolved": False, "source": "script"})
    else:
        checks.append({"check": "implied year-10 market share", "ok": None, "note": "no addressable market given; P1.1 should supply one or record the gap"})
    bc = scen["base"]["revenue_cagr_10y"]
    lim = th["growth"]["base_case_10y_cagr_justify_above"]
    if bc > lim:
        ok = bool(A.get("base_rate_justification"))
        checks.append({"check": f"base-case 10y revenue CAGR {bc:.1%} above {lim:.0%} needs a base-rate justification", "ok": ok})
        flags.append({"id": "G-BASERATE", "severity": "AMBER" if ok else "RED", "check": "Base case assumes a decade of growth that few companies achieve",
                      "value": bc, "threshold_key": "growth.base_case_10y_cagr_justify_above", "citations": ["S:projections.scenarios.base.revenue_cagr_10y"], "resolved": False, "source": "script"})
    gd = A.get("guidance") or {}
    if gd.get("revenue_growth") is not None and gd.get("delivery_ratio") is not None:
        credible = gd["revenue_growth"] * min(1.0, gd["delivery_ratio"])
        base_g = sum(scen["base"]["growth"][:3]) / 3
        ok = base_g <= credible + 0.02
        checks.append({"check": "base y1-3 growth vs credibility-adjusted guidance", "ok": ok, "base_avg_growth": round(base_g, 4),
                       "guidance": gd["revenue_growth"], "delivery_ratio": gd["delivery_ratio"], "credible_growth": round(credible, 4)})
        if not ok:
            flags.append({"id": "G-GUIDANCE", "severity": "AMBER", "check": "Base case is above guidance discounted by management's delivery record",
                          "value": round(base_g, 4), "threshold_key": None, "citations": ["S:projections.checks"], "resolved": False, "source": "script"})
    for n, s in scen.items():
        if s["clamps"]:
            checks.append({"check": f"{n} margin within bounds", "ok": False, "notes": s["clamps"][:3]})
        if s["dilution_10y"] > 0.05:
            checks.append({"check": f"{n} needs new equity", "ok": True, "dilution_10y": s["dilution_10y"]})

    out = {"base": base, "common": common, "bounds": bounds, "moat_score": moat, "scenarios": scen, "checks": checks, "flags": flags,
           "assumption_citations": A.get("citations", {})}
    write_json(rd / "data" / "projections.json", out)
    return {"eps_multiple_5y": {n: s["eps_multiple_5y"] for n, s in scen.items()},
            "revenue_cagr_10y": {n: s["revenue_cagr_10y"] for n, s in scen.items()},
            "checks_failed": [c["check"] for c in checks if c.get("ok") is False], "flags": [f["id"] for f in flags]}
