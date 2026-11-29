"""Every financial ratio the Skill uses, computed in code from the spine (never by the model).
Definitions are in references/metrics-definitions.md; keep the two in step.

Output: data/metrics.json = {"per_year": {metric: {FY: value}}, "summary": {metric: value},
"notes": [...]} . Cards cite these as S:metrics.<metric>.<FY> or S:metrics.<metric>.
"""
from __future__ import annotations

import re

import statistics

from .. import config, paths
from ..spine import build as spine_mod
from ..util import fy_sort_key, write_json


def _div(a, b):
    if a is None or b is None or b == 0:
        return None
    return a / b


def _r(x, n=4):
    return None if x is None else round(x, n)


def cagr(start, end, years):
    if start is None or end is None or years <= 0 or start <= 0 or end <= 0:
        return None
    return (end / start) ** (1 / years) - 1


class Spine:
    def __init__(self, spine: dict):
        self.s = spine
        self.L = spine["lines"]
        self.years = [y for y in spine["years"] if y.startswith("FY")]

    def v(self, name, y):
        if y is None:
            return None
        return (self.L.get(name) or {}).get(y)

    def prev(self, y, n=1):
        i = self.years.index(y) if y in self.years else -1
        return self.years[i - n] if i - n >= 0 else None

    def avg(self, name, y):
        a, b = self.v(name, y), self.v(name, self.prev(y))
        if a is None:
            return None
        return a if b is None else (a + b) / 2

    def window(self, n):
        return self.years[-n:] if len(self.years) >= n else self.years[:]


def _capital_employed(S, y):
    parts = [S.v("equity_capital", y), S.v("reserves", y), S.v("borrowings", y)]
    return None if any(p is None for p in parts) else sum(parts)


def _operating_capital(S, y):
    nb, cw, inv, rec, pay = (S.v(k, y) for k in ("net_block", "cwip", "inventories", "trade_receivables", "trade_payables"))
    if nb is None or inv is None or rec is None or pay is None:
        return None
    return nb + (cw or 0) + inv + rec - pay - (S.v("advance_from_customers", y) or 0)


def _capex(S, y):
    c = S.v("capex_outflow", y)
    if c is not None:
        return -c if c < 0 else c
    nb, nb0, dep = S.v("net_block", y), S.v("net_block", S.prev(y)), S.v("depreciation", y)
    cw, cw0 = S.v("cwip", y) or 0, S.v("cwip", S.prev(y)) or 0
    if nb is None or nb0 is None or dep is None:
        return None
    return max(0.0, nb - nb0 + dep + cw - cw0)


def _qindex(p: str) -> int | None:
    m = re.fullmatch(r"Q([1-4])FY(\d{2,4})", p)
    return int(m.group(2)) * 4 + int(m.group(1)) if m else None


def ttm_periods(periods: list[str]) -> list[str]:
    """The periods that make up the last twelve months: four consecutive quarters, or for a
    half-yearly reporter (Screener lists its halves as Q2 and Q4) two consecutive halves.
    Anything else (a gap) gives no TTM rather than a sum of the wrong periods."""
    qs = [(i, p) for p in periods if (i := _qindex(p)) is not None]
    if len(qs) >= 4 and [i for i, _ in qs[-4:]] == list(range(qs[-4][0], qs[-4][0] + 4)):
        return [p for _, p in qs[-4:]]
    if len(qs) >= 2 and qs[-1][0] - qs[-2][0] == 2 and all(i % 4 in (2, 0) for i, _ in qs[-2:]):
        return [p for _, p in qs[-2:]]
    return []


def compute(spine: dict) -> dict:
    S = Spine(spine)
    th = config.load("thresholds")
    py: dict[str, dict] = {}
    notes: list[str] = []

    def put(name, y, val):
        if val is not None:
            py.setdefault(name, {})[y] = _r(val)

    for y in S.years:
        rev, ebitda, pat, pbt = S.v("revenue", y), S.v("ebitda", y), S.v("net_profit", y), S.v("pbt", y)
        oi, intr, dep = S.v("other_income", y), S.v("interest", y), S.v("depreciation", y)
        put("revenue_growth", y, _div(rev, S.v("revenue", S.prev(y))) - 1 if _div(rev, S.v("revenue", S.prev(y))) else None)
        put("ebitda_margin", y, _div(ebitda, rev))
        put("pat_margin", y, _div(pat, rev))
        put("other_income_share_pbt", y, _div(oi, pbt) if pbt and pbt > 0 else None)
        tax_pct = S.v("tax_pct", y)
        put("effective_tax_rate", y, tax_pct / 100 if tax_pct is not None else (_div(pbt - pat, pbt) if pbt and pat is not None else None))
        ebit = pbt + intr if pbt is not None and intr is not None else None
        put("ebit", y, ebit)
        ce = _capital_employed(S, y)
        put("capital_employed", y, ce)
        ce_prev = _capital_employed(S, S.prev(y))
        ce_avg = (ce + ce_prev) / 2 if ce is not None and ce_prev is not None else ce
        put("roce_pretax", y, _div(ebit, ce_avg))
        oc, oc_prev = _operating_capital(S, y), _operating_capital(S, S.prev(y))
        put("operating_capital", y, oc)
        oc_avg = (oc + oc_prev) / 2 if oc is not None and oc_prev is not None else oc
        put("return_on_operating_capital", y, _div(ebitda - dep, oc_avg) if ebitda is not None and dep is not None and oc_avg and oc_avg > 0 else None)
        eq = [S.v("equity_capital", y), S.v("reserves", y)]
        eq0 = [S.v("equity_capital", S.prev(y)), S.v("reserves", S.prev(y))]
        nw = sum(eq) if None not in eq else None
        nw0 = sum(eq0) if None not in eq0 else None
        put("net_worth", y, nw)
        put("roe", y, _div(pat, (nw + nw0) / 2 if nw is not None and nw0 is not None else nw))
        put("debtor_days", y, _div(S.v("trade_receivables", y), rev) * 365 if _div(S.v("trade_receivables", y), rev) is not None else None)
        put("receivables_over_6m_share", y, _div(S.v("receivables_over_6m", y), S.v("trade_receivables", y)))
        for k in ("debtor_days_scr", "inventory_days_scr", "days_payable_scr", "ccc_scr", "wc_days_scr"):
            put(k, y, S.v(k, y))
        cfo = S.v("cfo", y)
        put("cfo_to_ebitda", y, _div(cfo, ebitda) if ebitda and ebitda > 0 else None)
        put("cfo_to_pat", y, _div(cfo, pat) if pat and pat > 0 else None)
        capex = _capex(S, y)
        put("capex", y, capex)
        put("fcf", y, cfo - capex if cfo is not None and capex is not None else None)
        ip = S.v("interest_paid", y)
        ip = abs(ip) if ip is not None else intr
        put("fcf_after_interest", y, cfo - capex - ip if cfo is not None and capex is not None and ip is not None else None)
        put("capex_to_depreciation", y, _div(capex, dep))
        put("cwip_to_net_block", y, _div(S.v("cwip", y), S.v("net_block", y)))
        cash = S.v("cash", y)
        debt = S.v("borrowings", y)
        put("net_debt", y, debt - cash if debt is not None and cash is not None else None)
        nd = py.get("net_debt", {}).get(y)
        put("net_debt_to_ebitda", y, _div(nd, ebitda) if ebitda and ebitda > 0 else None)
        put("interest_cover", y, _div(ebit, intr) if intr and intr > 0 else None)
        put("implied_cost_of_debt", y, _div(intr, S.avg("borrowings", y)) if (S.avg("borrowings", y) or 0) > 1 else None)
        liquid_avg = None
        if cash is not None:
            c0 = S.v("cash", S.prev(y))
            inv_, inv0 = S.v("investments", y) or 0, S.v("investments", S.prev(y)) or 0
            liquid_avg = ((cash + inv_) + ((c0 or cash) + inv0)) / 2
        oin = S.v("other_income_normal", y) if S.v("other_income_normal", y) is not None else oi
        put("yield_on_cash", y, _div(oin, liquid_avg) if liquid_avg and liquid_avg > 1 else None)
        ta = S.v("total_assets", y)
        put("cash_to_assets", y, _div((cash or 0) + (S.v("investments", y) or 0), ta) if cash is not None else None)
        put("debt_to_equity", y, _div(debt, nw))
        put("accruals_ratio", y, _div(pat - cfo, S.avg("total_assets", y)) if pat is not None and cfo is not None else None)
        # Share count from profit / EPS: Screener's EPS history is restated for bonus issues and splits,
        # so this series shows real dilution. Falls back to equity capital / face value.
        eps_, pfe = S.v("eps", y), S.v("profit_for_eps", y) if S.v("profit_for_eps", y) is not None else pat
        put("shares_cr", y, pfe / eps_ if eps_ and eps_ > 0.5 and pfe and pfe > 0 else S.v("shares_cr", y))
        put("depreciation_rate", y, _div(dep, S.avg("gross_block", y)))
        put("fixed_asset_turnover", y, _div(rev, S.avg("net_block", y)))
        put("capital_turnover", y, _div(rev, ce_avg))
        put("operating_capital_turnover", y, _div(rev, oc_avg) if oc_avg and oc_avg > 0 else None)
        mat = S.v("material_cost_pct", y)
        cogs_ar = [S.v(k, y) for k in ("cost_of_materials_consumed", "purchases_of_stock_in_trade", "changes_in_inventories")]
        if rev and cogs_ar[0] is not None:
            put("gross_margin", y, 1 - sum(c or 0 for c in cogs_ar) / rev)
        elif mat is not None:
            put("gross_margin_approx", y, 1 - mat / 100)
        put("trading_revenue_share", y, _div(S.v("purchases_of_stock_in_trade", y), rev))
        put("eps", y, S.v("eps", y))

    sm: dict = {}
    Y = S.years
    last = Y[-1] if Y else None

    def series(name, ys):
        return [py.get(name, {}).get(y) for y in ys]

    # ---- growth (with base-year check)
    for name, line in (("revenue", "revenue"), ("ebitda", "ebitda"), ("pat", "net_profit"), ("eps", "eps")):
        for n in (3, 5, 10):
            if len(Y) > n:
                sm[f"{name}_cagr_{n}y"] = _r(cagr(S.v(line, Y[-1 - n]), S.v(line, last), n))
    g5 = [x for x in series("revenue_growth", Y[-5:]) if x is not None]
    sm["revenue_growth_median_5y"] = _r(statistics.median(g5)) if g5 else None
    if len(Y) > 5:
        start = Y[-6]
        sg = py.get("revenue_growth", {}).get(start)
        nxt = py.get("revenue_growth", {}).get(Y[-5])
        low = (sg is not None and sg < -0.10) or (nxt is not None and nxt > 0.30)
        high = (sg is not None and sg > 0.40) or (nxt is not None and nxt < -0.15)
        if low or high:
            sm["base_year_anomaly_5y"] = {"start": start, "kind": "low base (CAGR overstated)" if low else "high base (CAGR understated)",
                                          "start_year_growth": sg, "next_year_growth": nxt,
                                          "note": "The 5-year CAGR starts from an unusual year; read it with the median growth and 3-year CAGR"}

    # ---- returns
    for n in (3, 5, 10):
        r = [x for x in series("roce_pretax", Y[-n:]) if x is not None]
        if r:
            sm[f"roce_pretax_{n}y_avg"] = _r(sum(r) / len(r))
            sm[f"roce_pretax_{n}y_min"] = _r(min(r))
    roc = [x for x in series("return_on_operating_capital", Y[-5:]) if x is not None]
    sm["return_on_operating_capital_5y_avg"] = _r(sum(roc) / len(roc)) if roc else None
    coc = th.get("cost_of_capital", 0.14)
    r10 = [x for x in series("roce_pretax", Y[-10:]) if x is not None]
    sm["years_roce_above_coc_10y"] = sum(1 for x in r10 if x >= coc) if r10 else None
    sm["years_with_roce_data_10y"] = len(r10)
    for n in (3, 5):
        if len(Y) > n + 1:
            e1, e0 = py.get("ebit", {}).get(last), py.get("ebit", {}).get(Y[-1 - n])
            c1, c0 = py.get("capital_employed", {}).get(S.prev(last)), py.get("capital_employed", {}).get(Y[-2 - n])
            if None not in (e1, e0, c1, c0) and (c1 - c0) > 0:
                sm[f"incremental_roce_{n}y"] = _r((e1 - e0) / (c1 - c0))
            else:
                sm[f"incremental_roce_{n}y"] = None
                notes.append(f"incremental_roce_{n}y not meaningful (capital employed did not grow or data missing)")
    sm["roe_5y_avg"] = _r(statistics.mean([x for x in series("roe", Y[-5:]) if x is not None])) if any(x is not None for x in series("roe", Y[-5:])) else None

    # ---- cash conversion (cumulative)
    for n in (3, 5, 10):
        ys = Y[-n:]
        cfo = [S.v("cfo", y) for y in ys]
        eb = [S.v("ebitda", y) for y in ys]
        pat = [S.v("net_profit", y) for y in ys]
        if len(ys) == n and None not in cfo and None not in eb and sum(eb) > 0:
            sm[f"cfo_to_ebitda_{n}y"] = _r(sum(cfo) / sum(eb))
        if len(ys) == n and None not in cfo and None not in pat and sum(pat) > 0:
            sm[f"cfo_to_pat_{n}y"] = _r(sum(cfo) / sum(pat))
        if len(ys) == n and None not in cfo:
            sm[f"cfo_cum_{n}y"] = _r(sum(cfo), 2)
        if len(ys) == n and None not in pat:
            sm[f"pat_cum_{n}y"] = _r(sum(pat), 2)
        f = series("fcf", ys)
        if len(ys) == n and None not in f:
            sm[f"fcf_cum_{n}y"] = _r(sum(f), 2)
        fa = series("fcf_after_interest", ys)
        if len(ys) == n and None not in fa:
            sm[f"fcf_after_interest_cum_{n}y"] = _r(sum(fa), 2)

    # ---- earnings quality & working capital
    ys3 = Y[-3:]
    oi3, pbt3 = [S.v("other_income", y) for y in ys3], [S.v("pbt", y) for y in ys3]
    if None not in oi3 and None not in pbt3 and sum(pbt3) > 0:
        sm["other_income_share_pbt_3y"] = _r(sum(oi3) / sum(pbt3))
    pat3 = [S.v("net_profit", y) for y in ys3]
    if None not in pat3 and None not in pbt3 and sum(pbt3) > 0:
        sm["effective_tax_rate_3y"] = _r(1 - sum(pat3) / sum(pbt3))
    tp = [S.v("taxes_paid", y) for y in Y[-5:]]
    if len(Y) >= 5 and None not in tp:
        book_tax = sum((S.v("pbt", y) or 0) - (S.v("net_profit", y) or 0) for y in Y[-5:])
        sm["cash_tax_to_book_tax_5y"] = _r(_div(-sum(tp) if sum(tp) < 0 else sum(tp), book_tax)) if book_tax > 0 else None
    if len(Y) > 3:
        y0 = Y[-4]
        for k_out, k_in in (("debtor_days_change_3y", "debtor_days_scr"), ("inventory_days_change_3y", "inventory_days_scr"),
                            ("payable_days_change_3y", "days_payable_scr"), ("debtor_days_own_change_3y", "debtor_days")):
            a, b = py.get(k_in, {}).get(last), py.get(k_in, {}).get(y0)
            sm[k_out] = _r(a - b, 1) if a is not None and b is not None else None
        rc = cagr(S.v("trade_receivables", y0), S.v("trade_receivables", last), 3)
        sc = cagr(S.v("revenue", y0), S.v("revenue", last), 3)
        sm["receivables_cagr_3y"], sm["sales_cagr_3y"] = _r(rc), _r(sc)
        sm["receivables_vs_sales_growth_3y"] = _r(rc / sc) if rc is not None and sc and sc > 0.01 else None
        d1, d0 = py.get("depreciation_rate", {}).get(last), py.get("depreciation_rate", {}).get(y0)
        sm["depreciation_rate_change_3y"] = _r(d1 - d0) if d1 is not None and d0 is not None else None
    acc = [x for x in series("accruals_ratio", ys3) if x is not None]
    sm["accruals_ratio_3y_avg"] = _r(sum(acc) / len(acc)) if acc else None

    # ---- balance sheet & capital allocation
    for k in ("net_debt_to_ebitda", "interest_cover", "implied_cost_of_debt", "yield_on_cash", "cash_to_assets",
              "debt_to_equity", "cwip_to_net_block", "receivables_over_6m_share", "net_debt", "roce_pretax", "ebitda_margin",
              "debtor_days_scr", "inventory_days_scr", "ccc_scr", "gross_margin", "gross_margin_approx", "trading_revenue_share"):
        sm[f"{k}_latest"] = py.get(k, {}).get(last)
    ic3 = [x for x in series("interest_cover", ys3) if x is not None]
    sm["interest_cover_3y_min"] = _r(min(ic3)) if ic3 else None
    cw = series("cwip_to_net_block", Y[-5:])
    sm["cwip_years_above_30pct_5y"] = sum(1 for x in cw if x is not None and x > 0.30)
    if len(Y) > 5:
        sh = py.get("shares_cr", {})
        sm["share_count_cagr_5y"] = _r(cagr(sh.get(Y[-6]), sh.get(last), 5))
        jumps = [y for y in Y[-5:] if sh.get(y) and sh.get(S.prev(y)) and sh[y] / sh[S.prev(y)] > 1.2]
        if jumps:
            notes.append(f"share count jumped >20% in {jumps}: check the annual report for a bonus issue or split (not dilution) vs a fresh issue")
            sm["share_count_jumps"] = jumps
    eqr = [S.v("equity_raised", y) for y in Y[-5:]]
    sm["equity_raised_cum_5y"] = _r(sum(x for x in eqr if x), 2) if any(x is not None for x in eqr) else None
    cd = [py.get("capex_to_depreciation", {}).get(y) for y in Y[-5:]]
    capex5, dep5 = sum(py.get("capex", {}).get(y) or 0 for y in Y[-5:]), sum(S.v("depreciation", y) or 0 for y in Y[-5:])
    sm["capex_to_depreciation_5y"] = _r(_div(capex5, dep5))

    # standalone vs consolidated profit gap (subsidiaries absorbing or adding profit)
    st = spine.get("standalone") or {}
    if st.get("net_profit"):
        gaps = []
        for y in ys3:
            c, s_ = S.v("net_profit", y), (st.get("net_profit") or {}).get(y)
            if c is not None and s_ is not None:
                gaps.append((s_, c))
        if gaps and sum(abs(c) for _, c in gaps) > 0:
            sm["standalone_consolidated_profit_gap_3y"] = _r((sum(s_ for s_, _ in gaps) - sum(c for _, c in gaps)) / sum(abs(c) for _, c in gaps))

    # sources and uses of cash
    for n in (5, 10):
        ys = Y[-n:]
        if len(ys) < n:
            continue

        def tot(name, ys=ys):
            vals = [S.v(name, y) for y in ys]
            return _r(sum(v for v in vals if v is not None), 2) if any(v is not None for v in vals) else None
        sm[f"sources_uses_{n}y"] = {
            "sources": {"cfo": tot("cfo"), "equity_raised": tot("equity_raised"), "borrowings_raised": tot("borrowings_raised"),
                        "asset_sales": tot("asset_sales"), "investments_sold": tot("investments_sold")},
            "uses": {"capex": _r(sum(py.get("capex", {}).get(y) or 0 for y in ys), 2), "borrowings_repaid": tot("borrowings_repaid"),
                     "investments_purchased": tot("investments_purchased"), "acquisitions": tot("acquisitions"),
                     "dividends_paid": tot("dividends_paid"), "interest_paid": tot("interest_paid"),
                     "loans_to_group": tot("loans_to_group"), "investment_in_group": tot("investment_in_group"),
                     "other_investing": tot("other_investing"), "other_financing": tot("other_financing")},
            "net_cash_flow": tot("net_cash_flow"),
            "note": ("Screener signs: outflows are negative; capex is shown positive. 'other_financing' usually holds "
                     "share buybacks (and buyback tax); 'other_investing' often holds acquisitions: confirm in the cash-flow statement."),
        }

    # ---- quant screens (approximate on Screener data; flags only)
    sm["altman_z_double_prime_latest"] = _r(_altman_z2(S, last)) if last else None
    sm["piotroski_f_latest"] = _piotroski(S, py, last) if last else None

    # ---- TTM and market
    q = spine.get("quarters") or {}
    ql = q.get("lines") or {}
    qp = ttm_periods(q.get("periods", []))
    ttm = {}
    for k in ("revenue", "ebitda", "other_income", "interest", "depreciation", "pbt", "net_profit", "eps"):
        vals = [(ql.get(k) or {}).get(p) for p in qp]
        if qp and None not in vals:
            ttm[k] = _r(sum(vals), 2)
    sm["ttm"] = {**ttm, "quarters": qp}
    mk = spine.get("market") or {}
    mcap, price = mk.get("market_cap_cr"), mk.get("price")
    debt, cash = S.v("borrowings", last), S.v("cash", last)
    sm["market"] = {
        "price": price, "market_cap_cr": mcap, "as_of": mk.get("as_of"),
        "pe_ttm": _r(_div(mcap, ttm.get("net_profit"))) if ttm.get("net_profit", 0) > 0 else None,
        "ev_cr": _r(mcap + (debt or 0) - (cash or 0), 2) if mcap else None,
        "ev_to_ebitda_ttm": _r(_div(mcap + (debt or 0) - (cash or 0), ttm.get("ebitda"))) if mcap and ttm.get("ebitda", 0) > 0 else None,
        "price_to_book": _r(_div(mcap, py.get("net_worth", {}).get(last))) if mcap else None,
        "fcf_yield_5y_avg": _r(_div(sm.get("fcf_cum_5y"), 5 * mcap)) if mcap and sm.get("fcf_cum_5y") is not None else None,
        "dividend_yield": (mk.get("dividend_yield_pct") or 0) / 100,
        "shares_cr": mk.get("shares_cr_market"),
    }
    return {"company": spine.get("company"), "basis": spine.get("basis"), "years": Y, "per_year": py, "summary": sm, "notes": notes}


def _altman_z2(S: Spine, y: str):
    """Altman Z'' (no constant): 6.56 X1 + 3.26 X2 + 6.72 X3 + 1.05 X4. Approximate: working capital
    = inventories + receivables + cash - trade payables - short-term borrowings."""
    ta = S.v("total_assets", y)
    parts = [S.v(k, y) for k in ("inventories", "trade_receivables", "cash", "trade_payables")]
    if not ta or None in parts:
        return None
    wc = parts[0] + parts[1] + parts[2] - parts[3] - (S.v("st_borrowings", y) or 0)
    re_ = S.v("reserves", y)
    ebit = (S.v("pbt", y) or 0) + (S.v("interest", y) or 0)
    eq = (S.v("equity_capital", y) or 0) + (re_ or 0)
    liab = ta - eq
    if re_ is None or liab <= 0:
        return None
    return 6.56 * wc / ta + 3.26 * re_ / ta + 6.72 * ebit / ta + 1.05 * eq / liab


def _piotroski(S: Spine, py: dict, y: str):
    """Approximate F-score (8 of 9 signals; current ratio replaced by net-debt change). Returns
    {"score": n, "of": m, "signals": {...}}."""
    p = S.prev(y)
    if not p:
        return None
    sig = {}
    ta, ta0 = S.v("total_assets", y), S.v("total_assets", p)
    pat, pat0, cfo = S.v("net_profit", y), S.v("net_profit", p), S.v("cfo", y)
    if ta and pat is not None:
        sig["roa_positive"] = pat > 0
    if cfo is not None:
        sig["cfo_positive"] = cfo > 0
    if ta and ta0 and pat is not None and pat0 is not None:
        sig["roa_improving"] = pat / ta > pat0 / ta0
    if cfo is not None and pat is not None:
        sig["cfo_above_profit"] = cfo > pat
    d, d0 = py.get("debt_to_equity", {}).get(y), py.get("debt_to_equity", {}).get(p)
    if d is not None and d0 is not None:
        sig["leverage_falling"] = d <= d0
    s, s0 = py.get("shares_cr", {}).get(y), py.get("shares_cr", {}).get(p)
    if s and s0:
        sig["no_dilution"] = s <= s0 * 1.01
    m, m0 = py.get("ebitda_margin", {}).get(y), py.get("ebitda_margin", {}).get(p)
    if m is not None and m0 is not None:
        sig["margin_improving"] = m > m0
    t, t0 = py.get("capital_turnover", {}).get(y), py.get("capital_turnover", {}).get(p)
    if t is not None and t0 is not None:
        sig["turnover_improving"] = t > t0
    return {"score": sum(1 for v in sig.values() if v), "of": len(sig), "signals": sig}


def run(key: str, run_id: str | None = None) -> dict:
    spine = spine_mod.load(key, run_id)
    m = compute(spine)
    write_json(paths.run_dir(key, run_id) / "data" / "metrics.json", m)
    keys = ("revenue_cagr_5y", "revenue_cagr_10y", "roce_pretax_5y_avg", "cfo_to_ebitda_5y", "net_debt_to_ebitda_latest",
            "other_income_share_pbt_3y", "debtor_days_change_3y", "share_count_cagr_5y", "incremental_roce_3y")
    return {"years": m["years"], "headline": {k: m["summary"].get(k) for k in keys}, "notes": m["notes"]}
