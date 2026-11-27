"""Scripted red-flag checks over metrics.json (stage 0.6). Each check compares one computed
number with a threshold in config/thresholds.yaml and emits a flag in the card format.

These are only the checks that numbers alone can answer. The P2.2 / P2.3 / P3.1 workers add
checks that need reading (auditor report, CARO, related parties, pledges, contingent
liabilities) and must carry every scripted flag below into their card: a worker may mark a
RED/AMBER flag resolved only with a cited explanation, and can never resolve a KILL.
"""
from __future__ import annotations

from .. import config, paths
from ..util import read_json, write_json


def _flag(fid, severity, check, value, key, threshold, card, note, cite):
    return {"id": fid, "severity": severity, "check": check, "value": value, "threshold_key": key,
            "threshold": threshold, "card": card, "note": note, "citations": [cite], "resolved": False, "source": "script"}


def run_checks(m: dict, th: dict) -> list[dict]:
    s = m["summary"]
    F = []
    f = th["forensic"]
    b = th["balance_sheet"]

    def below(fid, metric, key, card, note, red=None, amber=None, kill=None):
        v = s.get(metric)
        if v is None:
            return
        cite = f"S:metrics.{metric}"
        if kill is not None and v < kill:
            F.append(_flag(fid, "KILL", note, v, key, kill, card, note, cite))
        elif red is not None and v < red:
            F.append(_flag(fid, "RED", note, v, key, red, card, note, cite))
        elif amber is not None and v < amber:
            F.append(_flag(fid, "AMBER", note, v, key, amber, card, note, cite))

    def above(fid, metric, key, card, note, red=None, amber=None, kill=None):
        v = s.get(metric)
        if v is None:
            return
        cite = f"S:metrics.{metric}"
        if kill is not None and v > kill:
            F.append(_flag(fid, "KILL", note, v, key, kill, card, note, cite))
        elif red is not None and v > red:
            F.append(_flag(fid, "RED", note, v, key, red, card, note, cite))
        elif amber is not None and v > amber:
            F.append(_flag(fid, "AMBER", note, v, key, amber, card, note, cite))

    # Cash conversion
    below("F-CFO-EBITDA", "cfo_to_ebitda_5y", "forensic.cfo_to_ebitda_5y", "P2.2",
          "5-year cumulative CFO / EBITDA is low: profits are not turning into cash",
          red=f["cfo_to_ebitda_5y"]["red_below"], amber=f["cfo_to_ebitda_5y"]["amber_below"])
    if (s.get("cfo_cum_5y") is not None and s["cfo_cum_5y"] < 0 and (s.get("pat_cum_5y") or 0) > 0):
        F.append(_flag("F-CFO-NEG", "KILL", "Negative cumulative 5-year CFO while reporting profits", s["cfo_cum_5y"],
                       "forensic.cfo_cum_5y_negative_with_profit", 0, "P2.2",
                       "Five years of reported profit with negative operating cash flow in total", "S:metrics.cfo_cum_5y"))
    below("F-CFO-PAT", "cfo_to_pat_5y", "forensic.cfo_to_pat_5y", "P2.2", "5-year cumulative CFO / PAT below 80%",
          amber=f["cfo_to_pat_5y"]["amber_below"])

    # Working capital
    above("F-DEBTOR-DAYS", "debtor_days_change_3y", "forensic.debtor_days_change_3y", "P2.2",
          "Debtor days rose sharply over 3 years", red=f["debtor_days_change_3y"]["red_above"], amber=f["debtor_days_change_3y"]["amber_above"])
    above("F-INV-DAYS", "inventory_days_change_3y", "forensic.inventory_days_change_3y", "P2.2",
          "Inventory days rose sharply over 3 years", amber=f["inventory_days_change_3y"]["amber_above"])
    above("F-REC-GROWTH", "receivables_vs_sales_growth_3y", "forensic.receivables_vs_sales_growth_3y", "P2.2",
          "Receivables grew much faster than sales over 3 years", amber=f["receivables_vs_sales_growth_3y"]["amber_ratio_above"])

    # Earnings composition
    above("F-OTHER-INC", "other_income_share_pbt_3y", "forensic.other_income_share_pbt_3y", "P2.2",
          "Other income is a large share of pre-tax profit", red=f["other_income_share_pbt_3y"]["red_above"], amber=f["other_income_share_pbt_3y"]["amber_above"])
    below("F-TAX", "effective_tax_rate_3y", "forensic.effective_tax_rate_3y", "P2.2",
          "Effective tax rate well below the ~25% statutory rate (needs a cited reason: SEZ, carried losses, incentives)",
          amber=f["effective_tax_rate_3y"]["amber_below"])
    above("F-ACCRUALS", "accruals_ratio_3y_avg", "forensic.accruals_ratio", "P2.2", "High accruals: profit well above cash flow relative to assets",
          amber=f["accruals_ratio"]["amber_above"])
    v = s.get("depreciation_rate_change_3y")
    if v is not None and abs(v) > f["depreciation_rate_change"]["amber_abs_change"]:
        F.append(_flag("F-DEP-RATE", "AMBER", "Depreciation rate changed materially (check useful-life or policy changes)", v,
                       "forensic.depreciation_rate_change", f["depreciation_rate_change"]["amber_abs_change"], "P2.2",
                       "A lower depreciation rate flatters profit", "S:metrics.depreciation_rate_change_3y"))
    gap = s.get("standalone_consolidated_profit_gap_3y")
    if gap is not None and abs(gap) > f["standalone_consolidated_profit_gap"]["amber_above"]:
        F.append(_flag("F-SUB-GAP", "AMBER", "Standalone and consolidated profit differ materially (subsidiaries adding or absorbing profit)", gap,
                       "forensic.standalone_consolidated_profit_gap", f["standalone_consolidated_profit_gap"]["amber_above"], "P2.2",
                       "Positive = standalone higher (subsidiaries lose money)", "S:metrics.standalone_consolidated_profit_gap_3y"))

    # Cash and debt sanity
    cta, de = s.get("cash_to_assets_latest"), s.get("debt_to_equity_latest")
    cd = f["cash_and_debt_both_high"]
    if cta is not None and de is not None and cta > cd["cash_to_assets_above"] and de > cd["debt_to_equity_above"]:
        F.append(_flag("F-CASH-DEBT", "AMBER", "Large cash and large debt held together", {"cash_to_assets": cta, "debt_to_equity": de},
                       "forensic.cash_and_debt_both_high", cd, "P2.2", "Why borrow when holding cash? Check where the cash sits and its yield",
                       "S:metrics.cash_to_assets_latest"))
    if cta is not None and cta > 0.10:
        yc = f["yield_on_cash"]
        big = cta >= yc.get("red_min_cash_to_assets", 1.0)
        below("F-CASH-YIELD", "yield_on_cash_latest", "forensic.yield_on_cash", "P2.2",
              "Low income on cash and investments (is the cash real and available?)",
              red=yc.get("red_below") if big else None, amber=yc["amber_below"])
    if de is not None and de > 0.2:
        below("F-DEBT-COST", "implied_cost_of_debt_latest", "forensic.implied_cost_of_debt", "P2.2",
              "Implied cost of debt implausibly low (capitalised interest or debt not on the balance sheet?)", amber=f["implied_cost_of_debt"]["amber_below"])
    if (s.get("cwip_years_above_30pct_5y") or 0) >= 2:
        F.append(_flag("F-CWIP", "AMBER", "Capital work in progress above 30% of net block in 2+ of the last 5 years",
                       s["cwip_years_above_30pct_5y"], "forensic.cwip_to_net_block", f["cwip_to_net_block"]["amber_above"], "P2.2",
                       "Check the CWIP ageing schedule for stuck projects", "S:metrics.cwip_years_above_30pct_5y"))

    # Quant screens (flags only)
    z = s.get("altman_z_double_prime_latest")
    if z is not None and z < f["altman_z_double_prime"]["amber_below"]:
        F.append(_flag("F-ALTMAN", "AMBER", "Altman Z'' in the distress zone (approximate)", z, "forensic.altman_z_double_prime",
                       f["altman_z_double_prime"]["amber_below"], "P2.3", "Approximation on Screener data", "S:metrics.altman_z_double_prime_latest"))
    pf = s.get("piotroski_f_latest")
    if isinstance(pf, dict) and pf.get("of", 0) >= 7 and pf["score"] < f["piotroski_f"]["amber_below"]:
        F.append(_flag("F-PIOTROSKI", "AMBER", "Weak Piotroski F-score (approximate)", pf["score"], "forensic.piotroski_f",
                       f["piotroski_f"]["amber_below"], "P2.2", f"{pf['score']}/{pf['of']} signals", "S:metrics.piotroski_f_latest"))

    # Balance sheet
    above("B-LEVERAGE", "net_debt_to_ebitda_latest", "balance_sheet.net_debt_to_ebitda", "P2.3", "Net debt / EBITDA high",
          red=b["net_debt_to_ebitda"]["red_above"])
    below("B-COVER", "interest_cover_3y_min", "balance_sheet.interest_cover", "P2.3", "Interest cover weak in at least one of the last 3 years",
          red=b["interest_cover"]["red_below"])
    above("B-DILUTION", "share_count_cagr_5y", "balance_sheet.share_count_cagr_5y", "P2.3",
          "Share count growing (check for bonus/split before treating as dilution)",
          red=b["share_count_cagr_5y"]["red_above"], amber=b["share_count_cagr_5y"]["amber_above"])
    return F


def run(key: str, run_id: str | None = None) -> dict:
    rd = paths.run_dir(key, run_id)
    m = read_json(rd / "data" / "metrics.json")
    if not m:
        raise SystemExit("metrics.json missing; run `isr metrics` first")
    flags = run_checks(m, config.load("thresholds"))
    if m["summary"].get("share_count_jumps"):
        for fl in flags:
            if fl["id"] == "B-DILUTION":
                fl["note"] += f"; share count jumped in {m['summary']['share_count_jumps']}"
    out = {"flags": flags, "counts": {sev: sum(1 for f in flags if f["severity"] == sev) for sev in ("KILL", "RED", "AMBER")}}
    write_json(rd / "data" / "forensics.json", out)
    return out
