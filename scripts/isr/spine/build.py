"""Stage 0.6: the financial spine — one table of canonical line items per fiscal year (₹ crore),
from Screener's 10-12 years, overlaid with annual-report figures where a stage worker has
transcribed them (data/ar_statements.json). The annual report wins where both exist; every
difference above tolerance is recorded by reconcile.py.

Each value carries its source: "screener" or "D:<doc_id>#p<page>".
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from .. import paths
from ..util import fy_sort_key, read_json, write_json

PL = {"Sales": "revenue", "Revenue": "revenue", "Expenses": "expenses", "Operating Profit": "ebitda",
      "OPM %": "opm_pct", "Other Income": "other_income", "Interest": "interest", "Depreciation": "depreciation",
      "Profit before tax": "pbt", "Tax %": "tax_pct", "Net Profit": "net_profit", "EPS in Rs": "eps",
      "Dividend Payout %": "dividend_payout_pct"}
BS = {"Equity Capital": "equity_capital", "Reserves": "reserves", "Borrowings": "borrowings",
      "Other Liabilities": "other_liabilities", "Total Liabilities": "total_liabilities", "Fixed Assets": "net_block",
      "CWIP": "cwip", "Investments": "investments", "Other Assets": "other_assets", "Total Assets": "total_assets"}
CF = {"Cash from Operating Activity": "cfo", "Cash from Investing Activity": "cfi",
      "Cash from Financing Activity": "cff", "Net Cash Flow": "net_cash_flow"}
RATIOS = {"Debtor Days": "debtor_days_scr", "Inventory Days": "inventory_days_scr", "Days Payable": "days_payable_scr",
          "Cash Conversion Cycle": "ccc_scr", "Working Capital Days": "wc_days_scr", "ROCE %": "roce_pct_scr"}
SCHED = {
    "profit-loss:Expenses": {"Material Cost %": "material_cost_pct", "Manufacturing Cost %": "manufacturing_cost_pct",
                             "Employee Cost %": "employee_cost_pct", "Other Expenses %": "other_expenses_pct",
                             "Other Cost %": "other_expenses_pct", "Selling and admin Cost %": "selling_admin_pct",
                             "Power and Fuel Cost %": "power_fuel_pct"},
    "profit-loss:Other Income": {"Exceptional items": "exceptional_items", "Other income normal": "other_income_normal"},
    "profit-loss:Net Profit": {"Profit from Associates": "profit_from_associates", "Minority share": "minority_share",
                               "Exceptional items AT": "exceptional_items_at", "Profit excl Excep": "profit_excl_exceptional",
                               "Profit for PE": "profit_for_pe", "Profit for EPS": "profit_for_eps"},
    "balance-sheet:Borrowings": {"Long term Borrowings": "lt_borrowings", "Short term Borrowings": "st_borrowings",
                                 "Lease Liabilities": "lease_liabilities", "Other Borrowings": "other_borrowings"},
    "balance-sheet:Other Liabilities": {"Non controlling int": "minority_interest", "Trade Payables": "trade_payables",
                                        "Advance from Customers": "advance_from_customers", "Other liability items": "other_liability_items"},
    "balance-sheet:Fixed Assets": {"Gross Block": "gross_block", "Accumulated Depreciation": "accumulated_depreciation",
                                   "Intangible Assets": "intangible_assets", "Goodwill": "goodwill"},
    "balance-sheet:Other Assets": {"Inventories": "inventories", "Trade receivables": "trade_receivables",
                                   "Receivables over 6m": "receivables_over_6m", "Receivables under 6m": "receivables_under_6m",
                                   "Cash Equivalents": "cash", "Loans n Advances": "loans_advances", "Other asset items": "other_asset_items"},
    "cash-flow:Cash from Operating Activity": {"Profit from operations": "cfo_profit_from_ops", "Receivables": "cfo_receivables",
                                               "Inventory": "cfo_inventory", "Payables": "cfo_payables",
                                               "Working capital changes": "cfo_wc_changes", "Direct taxes": "taxes_paid"},
    "cash-flow:Cash from Investing Activity": {"Fixed assets purchased": "capex_outflow", "Fixed assets sold": "asset_sales",
                                              "Investments purchased": "investments_purchased", "Investments sold": "investments_sold",
                                              "Interest received": "interest_received", "Dividends received": "dividends_received",
                                              "Acquisition of companies": "acquisitions", "Investment in group cos": "investment_in_group",
                                              "Loans to group cos": "loans_to_group", "Investment income": "investment_income",
                                              "Other investing items": "other_investing"},
    "cash-flow:Cash from Financing Activity": {"Proceeds from shares": "equity_raised", "Proceeds from borrowings": "borrowings_raised",
                                               "Repayment of borrowings": "borrowings_repaid", "Interest paid fin": "interest_paid",
                                               "Dividends paid": "dividends_paid", "Financial liabilities": "lease_payments",
                                               "Share application money": "share_application_money",
                                               "Other financing items": "other_financing"},
}

# Annual-report line names (as transcribed by the stage-0.5 worker) -> spine names.
AR_TO_SPINE = {
    "revenue_from_operations": "revenue", "other_income": "other_income", "finance_costs": "interest",
    "depreciation_amortisation": "depreciation", "profit_before_tax": "pbt", "profit_after_tax": "net_profit",
    "equity_share_capital": "equity_capital", "trade_receivables": "trade_receivables", "inventories": "inventories",
    "cash_and_equivalents": "cash", "total_assets": "total_assets", "capital_work_in_progress": "cwip",
    "trade_payables": "trade_payables", "lease_liabilities": "lease_liabilities", "cfo": "cfo", "cfi": "cfi", "cff": "cff",
    "interest_paid": "interest_paid", "dividends_paid": "dividends_paid", "proceeds_from_share_issue": "equity_raised",
    "income_taxes_paid": "taxes_paid", "exceptional_items": "exceptional_items",
}
AR_ONLY = ("cost_of_materials_consumed", "purchases_of_stock_in_trade", "changes_in_inventories", "employee_benefits_expense",
           "other_expenses", "current_tax", "deferred_tax", "total_tax", "goodwill", "other_intangibles", "other_equity",
           "non_controlling_interest", "long_term_borrowings", "short_term_borrowings", "current_investments",
           "non_current_investments", "other_bank_balances", "purchase_of_ppe", "profit_attributable_to_owners",
           "total_equity_and_liabilities", "net_change_in_cash", "total_income", "total_expenses", "contingent_liabilities")


def _series(table: dict | None, mapping: dict, quarterly: bool = False) -> dict:
    out: dict[str, dict] = {}
    if not table or "_error" in table:
        return out
    periods = table.get("periods", [])
    for label, vals in (table.get("rows") or {}).items():
        name = mapping.get(label)
        if not name:
            continue
        for p, v in zip(periods, vals):
            if v is None or (not quarterly and not (p.startswith("FY") or p == "TTM")):
                continue
            out.setdefault(name, {})[p] = v
    return out


def _put(lines, sources, name, period, value, src):
    if value is None:
        return
    lines.setdefault(name, {})[period] = value
    sources.setdefault(name, {})[period] = src


def build(key: str, run_id: str | None = None) -> dict:
    rd = paths.run_dir(key, run_id)
    scr = read_json(rd / "data" / "screener.json")
    if not scr:
        raise SystemExit("data/screener.json missing; run `isr collect` first")
    basis = scr.get("primary_basis") or "standalone"
    t = scr["tables"].get(basis) or {}
    lines: dict[str, dict] = {}
    sources: dict[str, dict] = {}
    for table, mapping in ((t.get("profit_loss"), PL), (t.get("balance_sheet"), BS), (t.get("cash_flow"), CF), (t.get("ratios"), RATIOS)):
        for name, ser in _series(table, mapping).items():
            for p, v in ser.items():
                _put(lines, sources, name, p, v, "screener")
    for sched_key, mapping in SCHED.items():
        data = (scr.get("schedules") or {}).get(sched_key) or {}
        if "_error" in data:
            continue
        for label, ser in data.items():
            name = mapping.get(label) or f"x_{sched_key.split(':')[1].lower().replace(' ', '_')}__{label.lower().replace(' ', '_')}"
            for p, v in (ser or {}).items():
                if p.startswith("FY"):
                    _put(lines, sources, name, p, v, "screener")

    ident = scr.get("identity") or {}
    fv = (ident.get("top_ratios") or {}).get("face_value")
    if fv:
        for p, ec in lines.get("equity_capital", {}).items():
            _put(lines, sources, "shares_cr", p, round(ec / fv, 4), f"S:spine.equity_capital.{p}/face_value")

    # ----- annual-report overlay
    ar = read_json(rd / "data" / "ar_statements.json", {}) or {}
    overlay_log = []
    for fy, rec in ar.items():
        mult = rec.get("multiplier_to_crore", 1.0)
        for raw_name, item in (rec.get("lines") or {}).items():
            if not isinstance(item, dict) or item.get("value") is None:
                continue
            value = round(item["value"] * mult, 4)
            src = f"D:{rec.get('doc_id')}#p{item.get('page')}"
            name = AR_TO_SPINE.get(raw_name, raw_name if raw_name in AR_ONLY else None)
            if not name:
                continue
            prev = lines.get(name, {}).get(fy)
            _put(lines, sources, name, fy, value, src)
            if prev is not None:
                overlay_log.append({"line": name, "period": fy, "screener": prev, "annual_report": value, "source": src})
        # Borrowings comparable to Screener's (which includes lease liabilities)
        lt, st = rec.get("lines", {}).get("long_term_borrowings", {}), rec.get("lines", {}).get("short_term_borrowings", {})
        if isinstance(lt, dict) and isinstance(st, dict) and (lt.get("value") is not None or st.get("value") is not None):
            lease = (rec.get("lines", {}).get("lease_liabilities") or {}).get("value") or 0
            total = round(((lt.get("value") or 0) + (st.get("value") or 0) + lease) * mult, 4)
            prev = lines.get("borrowings", {}).get(fy)
            _put(lines, sources, "borrowings", fy, total, f"D:{rec.get('doc_id')}#p{lt.get('page') or st.get('page')}")
            if prev is not None:
                overlay_log.append({"line": "borrowings", "period": fy, "screener": prev, "annual_report": total})

    years = sorted({p for ser in lines.values() for p in ser if p.startswith("FY")}, key=fy_sort_key)
    quarters = {"periods": (t.get("quarters") or {}).get("periods", []), "lines": _series(t.get("quarters"), PL, quarterly=True)}
    shp = ((t.get("shareholding") or {}).get("quarterly")) or {}
    shareholding = {"periods": shp.get("periods", []), "rows": shp.get("rows", {})}

    standalone = {}
    if basis == "consolidated" and scr["tables"].get("standalone"):
        st_t = scr["tables"]["standalone"]
        standalone = {**_series(st_t.get("profit_loss"), PL), **_series(st_t.get("balance_sheet"), BS), **_series(st_t.get("cash_flow"), CF)}

    tr = ident.get("top_ratios") or {}
    market = {"price": tr.get("current_price"), "market_cap_cr": tr.get("market_cap"), "face_value": fv,
              "book_value_per_share": tr.get("book_value"), "pe_screener": tr.get("stock_p_e"),
              "dividend_yield_pct": tr.get("dividend_yield"), "high_low": tr.get("high_low"),
              "as_of": scr.get("fetched", "")[:10]}
    if market["price"] and market["market_cap_cr"]:
        market["shares_cr_market"] = round(market["market_cap_cr"] / market["price"], 4)

    spine = {"company": key, "basis": basis, "unit": "INR crore", "years": years, "lines": lines, "sources": sources,
             "quarters": quarters, "standalone": standalone, "shareholding": shareholding, "market": market,
             "charts": scr.get("charts", {}), "segments": scr.get("segments", {}), "ar_overlay": overlay_log}
    asof = (read_json(rd / "run.json") or {}).get("as_of")
    if asof and asof < dt.date.today().isoformat():
        spine = point_in_time(spine, dt.date.fromisoformat(asof))
        years = spine["years"]
    write_json(rd / "data" / "spine.json", spine)
    return {"basis": basis, "years": years, "lines": len(lines), "ar_years": sorted(ar.keys()), "overlaid_values": len(overlay_log)}


# ---------------------------------------------------------------- point in time (backtests)
# Only what was public on the as-of date: annual figures once results season is over (FY ending
# March Y -> visible from 31 May Y), quarters after their filing deadline (45 days, 60 for Q4),
# shareholding 21 days after quarter end, prices and multiples up to that day.


def _fy_visible(label: str, asof: dt.date) -> bool:
    import re
    m = re.match(r"FY(\d{2})$", label)
    return bool(m) and asof >= dt.date(2000 + int(m.group(1)), 5, 31)


def _q_end(label: str) -> dt.date | None:
    import re
    m = re.match(r"Q([1-4])FY(\d{2})$", label)
    if not m:
        return None
    q, fy = int(m.group(1)), 2000 + int(m.group(2))
    return {1: dt.date(fy - 1, 6, 30), 2: dt.date(fy - 1, 9, 30), 3: dt.date(fy - 1, 12, 31), 4: dt.date(fy, 3, 31)}[q]


def point_in_time(spine: dict, asof: dt.date) -> dict:
    keep = lambda ser: {p: v for p, v in ser.items() if _fy_visible(p, asof)}  # noqa: E731
    spine["lines"] = {k: keep(v) for k, v in spine["lines"].items()}
    spine["lines"] = {k: v for k, v in spine["lines"].items() if v}
    spine["sources"] = {k: keep(v) for k, v in spine["sources"].items()}
    spine["standalone"] = {k: keep(v) for k, v in (spine.get("standalone") or {}).items()}
    spine["years"] = [y for y in spine["years"] if _fy_visible(y, asof)]
    q = spine.get("quarters") or {}
    ok_q = [p for p in q.get("periods", []) if _q_end(p) and _q_end(p) + dt.timedelta(days=60 if p.startswith("Q4") else 45) <= asof]
    idx = [i for i, p in enumerate(q.get("periods", [])) if p in ok_q]
    spine["quarters"] = {"periods": ok_q, "lines": {k: {p: v for p, v in ser.items() if p in ok_q} for k, ser in (q.get("lines") or {}).items()}}
    sh = spine.get("shareholding") or {}
    ok_s = [i for i, p in enumerate(sh.get("periods", [])) if _q_end(p) and _q_end(p) + dt.timedelta(days=21) <= asof]
    spine["shareholding"] = {"periods": [sh["periods"][i] for i in ok_s], "rows": {k: [v[i] for i in ok_s if i < len(v)] for k, v in (sh.get("rows") or {}).items()}}
    charts = {}
    for name, ch in (spine.get("charts") or {}).items():
        if isinstance(ch, dict) and "_error" not in ch:
            charts[name] = {m: [r for r in rows if isinstance(r, list) and str(r[0]) <= asof.isoformat()] for m, rows in ch.items()}
    hist = charts.pop("price_volume_hist", None)
    if hist:
        charts["price_volume_1y"] = {m: [r for r in rows if str(r[0]) >= (asof - dt.timedelta(days=365)).isoformat()] for m, rows in hist.items()}
    spine["charts"] = charts
    price = None
    for r in reversed((charts.get("price_volume_1y") or {}).get("Price", [])):
        if r[1]:
            price = r[1]
            break
    last = spine["years"][-1] if spine["years"] else None
    eps, pfe = (spine["lines"].get("eps") or {}).get(last), (spine["lines"].get("profit_for_eps") or spine["lines"].get("net_profit") or {}).get(last)
    shares = pfe / eps if eps and pfe and eps > 0.5 else (spine["lines"].get("shares_cr") or {}).get(last)
    spine["market"] = {"price": price, "market_cap_cr": round(price * shares, 2) if price and shares else None, "shares_cr_market": shares,
                       "face_value": spine["market"].get("face_value"), "dividend_yield_pct": None, "as_of": asof.isoformat(), "point_in_time": True}
    spine["segments"] = {}
    spine["point_in_time"] = asof.isoformat()
    return spine


def load(key: str, run_id: str | None = None) -> dict:
    s = read_json(paths.run_dir(key, run_id) / "data" / "spine.json")
    if not s:
        raise SystemExit("spine.json missing; run `isr spine` first")
    return s
