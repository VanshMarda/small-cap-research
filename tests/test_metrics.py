"""Hand-checked numbers for the metrics and forensic checks. Run:
    uv run --with pytest --with pyyaml --with httpx --with beautifulsoup4 --with lxml --with jsonschema --with rapidfuzz \
        pytest ~/.claude/skills/india-smallcap-research/tests -q
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import pytest  # noqa: E402

from isr import config  # noqa: E402
from isr.analysis import forensics, metrics  # noqa: E402
from isr.util import parse_number, period_label_from_header, quarter_label_from_header, quarter_reported_in_month  # noqa: E402


def make_spine(years, **lines):
    return {"company": "TEST", "basis": "consolidated", "years": years,
            "lines": {k: dict(zip(years, v)) for k, v in lines.items()},
            "quarters": {"periods": [], "lines": {}}, "standalone": {}, "market": {"market_cap_cr": 1000, "price": 100}}


YEARS = ["FY20", "FY21", "FY22", "FY23", "FY24", "FY25"]
BASE = dict(
    revenue=[100, 80, 120, 140, 160, 180],
    ebitda=[20, 14, 24, 28, 32, 36],
    other_income=[1, 1, 2, 2, 3, 3],
    interest=[2, 2, 2, 2, 2, 2],
    depreciation=[4, 4, 5, 5, 6, 6],
    pbt=[15, 9, 19, 23, 27, 31],
    net_profit=[11, 7, 14, 17, 20, 23],
    eps=[11, 7, 14, 17, 20, 23],
    equity_capital=[10] * 6,
    reserves=[60, 67, 81, 98, 118, 141],
    borrowings=[20, 20, 20, 20, 20, 20],
    cfo=[15, 12, 18, 22, 25, 28],
    cash=[5, 6, 7, 8, 9, 10],
    total_assets=[120, 125, 140, 160, 180, 200],
    trade_receivables=[20, 18, 24, 28, 32, 36],
    net_block=[40, 40, 45, 50, 55, 60],
    inventories=[15, 14, 18, 20, 22, 24],
    trade_payables=[10, 9, 12, 14, 16, 18],
    capex_outflow=[-6, -4, -10, -10, -11, -11],
)


def test_cagr_and_parsing():
    assert metrics.cagr(100, 200, 5) == pytest.approx(0.148698, rel=1e-4)
    assert metrics.cagr(-1, 200, 5) is None
    assert parse_number("1,23,456.7") == 123456.7
    assert parse_number("(12)") == -12
    assert parse_number("") is None
    assert period_label_from_header("Mar 2024") == "FY24"
    assert quarter_label_from_header("Sep 2025") == "Q2FY26"
    assert quarter_reported_in_month(11, 2026) == "Q2FY27"
    assert quarter_reported_in_month(5, 2026) == "Q4FY26"


def test_core_metrics_hand_checked():
    m = metrics.compute(make_spine(YEARS, **BASE))
    py, sm = m["per_year"], m["summary"]
    # EBIT FY25 = PBT 31 + interest 2 = 33 ; CE FY25 = 10+141+20 = 171, FY24 = 148 -> avg 159.5
    assert py["roce_pretax"]["FY25"] == pytest.approx(33 / 159.5, rel=1e-3)
    # 5y revenue CAGR FY20 100 -> FY25 180
    assert sm["revenue_cagr_5y"] == pytest.approx((180 / 100) ** (1 / 5) - 1, rel=1e-3)
    # window starts FY20; FY21 then fell 20% => FY20 is a high base and the 5y CAGR is understated
    assert sm["base_year_anomaly_5y"]["kind"].startswith("high base")
    # cumulative CFO / EBITDA over FY21-FY25: (12+18+22+25+28)/(14+24+28+32+36)
    assert sm["cfo_to_ebitda_5y"] == pytest.approx(105 / 134, rel=1e-3)
    # net debt FY25 = 20 - 10 = 10 ; / EBITDA 36
    assert sm["net_debt_to_ebitda_latest"] == pytest.approx(10 / 36, rel=1e-3)
    # other income share of PBT, last 3 years: (2+3+3)/(23+27+31)
    assert sm["other_income_share_pbt_3y"] == pytest.approx(8 / 81, rel=1e-3)
    # capex from cash-flow outflow, FCF FY25 = 28 - 11
    assert py["fcf"]["FY25"] == pytest.approx(17)
    # share count from profit / EPS = 1 crore every year -> no dilution
    assert sm["share_count_cagr_5y"] == pytest.approx(0.0, abs=1e-9)


def test_forensic_flags_fire_on_bad_cash_conversion():
    bad = dict(BASE, cfo=[-5, -4, -6, -3, -2, -1])
    m = metrics.compute(make_spine(YEARS, **bad))
    flags = forensics.run_checks(m, config.load("thresholds"))
    ids = {f["id"]: f["severity"] for f in flags}
    assert ids.get("F-CFO-NEG") == "KILL"
    assert ids.get("F-CFO-EBITDA") == "RED"


def test_clean_company_has_no_red_or_kill():
    m = metrics.compute(make_spine(YEARS, **BASE))
    flags = forensics.run_checks(m, config.load("thresholds"))
    assert not [f for f in flags if f["severity"] in ("KILL", "RED")]


def test_point_in_time_hides_the_future():
    import datetime as dt
    from isr.spine.build import point_in_time
    sp = make_spine(YEARS, **BASE)
    sp["sources"] = {}
    sp["quarters"] = {"periods": ["Q3FY24", "Q4FY24", "Q1FY25"], "lines": {"revenue": {"Q3FY24": 1, "Q4FY24": 2, "Q1FY25": 3}}}
    sp["shareholding"] = {"periods": ["Q3FY24", "Q4FY24"], "rows": {"Promoters": [50, 51]}}
    sp["charts"] = {"price_volume_hist": {"Price": [["2024-03-28", 100], ["2024-06-28", 120], ["2025-01-01", 150]]}}
    out = point_in_time(sp, dt.date(2024, 6, 30))
    assert out["years"][-1] == "FY24"              # FY25 results only from 31 May 2025
    assert "FY25" not in out["lines"]["revenue"]
    assert out["quarters"]["periods"] == ["Q3FY24", "Q4FY24"]   # Q1FY25 due mid-Aug 2024
    assert out["market"]["price"] == 120           # last price on or before the as-of date


def test_idle_cash_is_red_when_large():
    m = metrics.compute(make_spine(YEARS, **BASE))
    m["summary"].update({"cash_to_assets_latest": 0.25, "yield_on_cash_latest": -0.003, "debt_to_equity_latest": 0.0})
    ids = {f["id"]: f["severity"] for f in forensics.run_checks(m, config.load("thresholds"))}
    assert ids.get("F-CASH-YIELD") == "RED"
    m["summary"].update({"cash_to_assets_latest": 0.12})
    ids = {f["id"]: f["severity"] for f in forensics.run_checks(m, config.load("thresholds"))}
    assert ids.get("F-CASH-YIELD") == "AMBER"


def test_ttm_periods_quarterly_half_yearly_and_gaps():
    from isr.analysis.metrics import ttm_periods
    assert ttm_periods(["Q3FY26", "Q4FY26", "Q1FY27", "Q2FY27"]) == ["Q3FY26", "Q4FY26", "Q1FY27", "Q2FY27"]
    assert ttm_periods(["Q2FY26", "Q4FY26", "Q2FY27"]) == ["Q4FY26", "Q2FY27"]       # half-yearly
    assert ttm_periods(["Q2FY25", "Q4FY25", "Q2FY26", "Q2FY27"]) == []               # FRESHARA: a half missing
