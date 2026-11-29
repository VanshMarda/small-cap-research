"""P5.3: what the price implies and what each scenario returns per share, computed in code.

  entry       today's price, normalised EPS (from the P2.2 card when present), P/E, EV/EBITDA, FCF yield
  exit P/E    base = min(today's, 10-year median, peer median) -- no re-rating in the base case;
              peer median from P4.1's chosen peers (data/peers.json), else Screener's list
              without micro-caps
              bear = 25th percentile of the company's own 10-year P/E history
              bull = today's P/E
  returns     5- and 10-year annual return per share including dividends, per scenario;
              probability-weighted; bear 3-year drawdown; upside / downside
  reverse DCF EPS CAGR needed to earn the hurdle with the base exit P/E
  entry price highest price at which base 5y return >= hurdle and bear drawdown <= the limit
  liquidity   average daily traded value, days to exit the intended position, free float
"""
from __future__ import annotations

import statistics

from .. import config, paths
from ..util import read_json, write_json


def annual_return(p0: float, p_end: float, dividends: float, years: int) -> float | None:
    if not p0 or p0 <= 0 or p_end is None:
        return None
    total = p_end + (dividends or 0)
    if total <= 0:
        return -1.0
    return (total / p0) ** (1 / years) - 1


def implied_eps_cagr(price: float, eps0: float, exit_pe: float, hurdle: float, years: int) -> float | None:
    """EPS growth needed so that price grows at `hurdle` and ends at `exit_pe` times earnings."""
    if not (price and eps0 and exit_pe) or eps0 <= 0 or exit_pe <= 0:
        return None
    eps_needed = price * (1 + hurdle) ** years / exit_pe
    return (eps_needed / eps0) ** (1 / years) - 1


def _quantile(xs: list[float], q: float) -> float | None:
    xs = sorted(x for x in xs if x is not None and x > 0)
    if not xs:
        return None
    k = (len(xs) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def _pos(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0 else None


def peer_median_pe(peers_json: dict | None, scr: dict, company: str | None, mcap: float | None) -> tuple[float | None, str | None]:
    """Median P/E of the peers P4.1 chose (data/peers.json). Only without them, Screener's industry
    list, minus the company itself and minus peers under 10% of its market cap: that list mixes in
    micro-caps at 3-6x P/E, which would drag the base-case exit multiple down."""
    chosen = [_pos(v.get("pe")) for k, v in (peers_json or {}).items() if k != company and isinstance(v, dict)]
    chosen = [x for x in chosen if x]
    if chosen:
        return statistics.median(chosen), "S:peers"
    rows = []
    for p in scr.get("industry_peers") or []:
        if p.get("slug") == company:
            continue
        cap = _pos(p.get("Mar Cap Rs.Cr."))
        if mcap and cap is not None and cap < 0.10 * mcap:
            continue
        if _pos(p.get("P/E")):
            rows.append(p["P/E"])
    return (statistics.median(rows), "S:screener.industry_peers") if rows else (None, None)


def compute(P: dict, M: dict, spine: dict, scr: dict, policy: dict, card_p22: dict | None, peers_json: dict | None = None) -> dict:
    sm = M["summary"]
    mk = sm.get("market", {})
    price, shares = mk.get("price"), mk.get("shares_cr")
    hurdle = policy["hurdle_rate"]
    pe_hist = [r[1] for r in (spine.get("charts", {}).get("pe") or {}).get("Price to Earning", []) if isinstance(r, list) and len(r) > 1]
    median_pe_series = (spine.get("charts", {}).get("pe") or {}).get("Median PE", [])
    median_pe = median_pe_series[-1][1] if median_pe_series and isinstance(median_pe_series[-1], list) else (statistics.median([x for x in pe_hist if x and x > 0]) if pe_hist else None)
    peer_pe, peer_src = peer_median_pe(peers_json, scr, spine.get("company"), mk.get("market_cap_cr"))

    ne = ((card_p22 or {}).get("payload") or {}).get("normalised_earnings") or {}
    pat_norm = ne.get("normalised_pat") if isinstance(ne, dict) else None
    eps_norm = P["base"]["eps_norm"] if not pat_norm else pat_norm / shares
    pe_now = price / eps_norm if eps_norm and eps_norm > 0 else None

    exit_pe = {
        "base": min(x for x in (pe_now, median_pe, peer_pe) if x) if any((pe_now, median_pe, peer_pe)) else None,
        "bear": _quantile(pe_hist, 0.25) or (min(x for x in (pe_now, median_pe, peer_pe) if x) * 0.6 if any((pe_now, median_pe, peer_pe)) else None),
        "bull": pe_now,
    }
    S = P["scenarios"]
    out_sc = {}
    for n in ("bear", "base", "bull"):
        s = S[n]
        pe = exit_pe[n]
        r = {}
        for yrs in (5, 10):
            eps = s["eps"][yrs - 1]
            p_end = eps * pe if eps is not None and pe else None
            divs = sum(d or 0 for d in s["dps"][:yrs])
            r[f"price_{yrs}y"] = round(p_end, 2) if p_end is not None else None
            r[f"return_{yrs}y"] = round(annual_return(price, p_end, divs, yrs), 4) if p_end is not None else None
        eps3 = s["eps"][2]
        r["price_3y"] = round(eps3 * pe, 2) if eps3 is not None and pe else None
        r["change_3y"] = round(r["price_3y"] / price - 1, 4) if r["price_3y"] is not None else None
        r["exit_pe"] = round(pe, 2) if pe else None
        r["probability"] = s.get("probability")
        out_sc[n] = r

    pw = sum((out_sc[n]["return_5y"] or 0) * (out_sc[n]["probability"] or 0) for n in out_sc) if all(out_sc[n]["return_5y"] is not None for n in out_sc) else None
    bear_dd = out_sc["bear"]["change_3y"]
    base_up = (out_sc["base"]["price_5y"] / price - 1) if out_sc["base"]["price_5y"] else None
    ud = (base_up / abs(bear_dd)) if base_up is not None and bear_dd is not None and bear_dd < 0 else (float("inf") if bear_dd is not None and bear_dd >= 0 else None)

    # entry price: base 5y return >= hurdle and bear 3y drawdown within limit
    b, br = S["base"], S["bear"]
    entry = None
    if exit_pe["base"] and b["eps"][4] is not None:
        cap1 = (b["eps"][4] * exit_pe["base"] + sum(d or 0 for d in b["dps"][:5])) / (1 + hurdle) ** 5
        cap2 = (br["eps"][2] * exit_pe["bear"]) / (1 - policy["bear_drawdown_max_3y"]) if br["eps"][2] and exit_pe["bear"] and br["eps"][2] > 0 else None
        entry = round(min(x for x in (cap1, cap2) if x is not None), 2)

    # liquidity
    pv = (spine.get("charts", {}).get("price_volume_1y") or {})
    prices = {r[0]: r[1] for r in pv.get("Price", []) if isinstance(r, list)}
    vols = [(r[0], r[1]) for r in pv.get("Volume", []) if isinstance(r, list) and r[1] is not None]
    recent = vols[-60:]
    adtv = statistics.mean([v * (prices.get(d) or price) for d, v in recent]) / 1e7 if recent else None  # ₹ crore
    liq = policy["liquidity"]
    days_to_exit = (liq["intended_position_inr"] / 1e7) / (adtv * liq["adtv_participation"]) if adtv else None
    shp = (spine.get("shareholding") or {}).get("rows", {})
    promoters = (shp.get("Promoters") or [None])[-1]

    return {
        "price": price, "shares_cr": shares, "market_cap_cr": mk.get("market_cap_cr"),
        "eps_norm": round(eps_norm, 4) if eps_norm else None, "eps_norm_source": "C:P2.2" if pat_norm else "S:projections.base.eps_norm",
        "pe_now_normalised": round(pe_now, 2) if pe_now else None, "pe_median_10y": median_pe, "pe_peer_median": round(peer_pe, 2) if peer_pe else None, "pe_peer_source": peer_src,
        "pe_25th_pct_10y": round(_quantile(pe_hist, 0.25), 2) if pe_hist else None,
        "ev_to_ebitda_ttm": mk.get("ev_to_ebitda_ttm"), "fcf_yield_5y_avg": mk.get("fcf_yield_5y_avg"), "price_to_book": mk.get("price_to_book"),
        "scenarios": out_sc, "probability_weighted_return_5y": round(pw, 4) if pw is not None else None,
        "bear_change_3y": bear_dd, "upside_downside": (round(ud, 2) if ud not in (None, float("inf")) else ud),
        "reverse_dcf": {f"eps_cagr_needed_{y}y": (round(implied_eps_cagr(price, eps_norm, exit_pe["base"], hurdle, y), 4) if implied_eps_cagr(price, eps_norm, exit_pe["base"], hurdle, y) is not None else None) for y in (5, 10)}
        | {"hurdle": hurdle, "exit_pe": exit_pe["base"],
           "base_case_eps_cagr_5y": round(S["base"]["eps_multiple_5y"] ** (1 / 5) - 1, 4) if S["base"].get("eps_multiple_5y") and S["base"]["eps_multiple_5y"] > 0 else None},
        "entry_price_for_hurdle": entry,
        "liquidity": {"adtv_cr_60d": round(adtv, 3) if adtv else None, "days_to_exit": round(days_to_exit, 1) if days_to_exit else None,
                      "intended_position_inr": liq["intended_position_inr"], "free_float_pct": round(100 - promoters, 2) if promoters is not None else None},
        "hurdle": hurdle,
    }


def run(key: str, run_id: str | None = None) -> dict:
    rd = paths.run_dir(key, run_id)
    P = read_json(rd / "data" / "projections.json")
    if not P:
        raise SystemExit("projections.json missing; run `isr project` first")
    V = compute(P, read_json(rd / "data" / "metrics.json"), read_json(rd / "data" / "spine.json"),
                read_json(rd / "data" / "screener.json", {}), config.load("policy"), read_json(rd / "cards" / "P2.2.json"),
                read_json(rd / "data" / "peers.json", {}))
    write_json(rd / "data" / "valuation.json", V)
    return {k: V[k] for k in ("price", "pe_now_normalised", "probability_weighted_return_5y", "bear_change_3y", "upside_downside", "entry_price_for_hurdle")} | {"scenarios": V["scenarios"], "reverse_dcf": V["reverse_dcf"], "liquidity": V["liquidity"]}
