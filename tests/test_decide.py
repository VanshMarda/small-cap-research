"""The four failure cases from the framework review are fixed regression tests: each must get
the verdict a careful investor would give, whatever the growth story looks like."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import pytest  # noqa: E402

from isr import config  # noqa: E402
from isr.analysis import decide, project, valuation  # noqa: E402

TH, POL = config.load("thresholds"), config.load("policy")
OKV = {"ok": True}


def cards(moat=4, proven=1, integrity="CLEAR", execution=4, visible=False, quarters=8, flags_p22=None, flags_p31=None):
    return {
        "P2.2": {"flags": flags_p22 or [], "payload": {}},
        "P3.1": {"flags": flags_p31 or [], "payload": {"integrity_status": integrity}},
        "P3.2": {"flags": [], "payload": {"quarters_covered": quarters}},
        "P3.4": {"flags": [], "payload": {"integrity": {"status": integrity}, "execution": {"score": execution}}},
        "P4.3": {"flags": [], "payload": {"moat_score": moat, "proven_sources": ["x"] * proven}},
        "P5.1": {"flags": [], "payload": {"failure_paths": [{"path": "demand slump", "visible_now": visible}]}},
        "P5.3": {"flags": [], "payload": {}},
    }


def metrics(roce=0.22, inc=0.25, cfo_e=0.85, nd=0.2, ic=12):
    return {"years": ["FY21", "FY22", "FY23", "FY24", "FY25", "FY26"],
            "summary": {"roce_pretax_5y_avg": roce, "incremental_roce_3y": inc, "cfo_to_ebitda_5y": cfo_e,
                        "net_debt_to_ebitda_latest": nd, "interest_cover_3y_min": ic, "market": {"price": 100}}}


def val(base_r=0.24, bear=-0.20, pw=0.22, ud=3.5, dte=3, entry=140):
    return {"price": 100, "scenarios": {"base": {"return_5y": base_r}}, "bear_change_3y": bear,
            "probability_weighted_return_5y": pw, "upside_downside": ud, "liquidity": {"days_to_exit": dte}, "entry_price_for_hurdle": entry}


MANIFEST = {"coverage": {"sufficient": True, "missing": []}}
GATE = {"status": "IN_SCOPE", "classification": "Industrials"}


def run(tmp_path, c, m, v, forensics=None):
    (tmp_path / "data").mkdir(exist_ok=True)
    if forensics:
        (tmp_path / "data" / "forensics.json").write_text(json.dumps({"flags": forensics}))
    vals = {k: OKV for k in c}
    return decide.decide(tmp_path, c, vals, MANIFEST, m, v, GATE, TH, POL)


def test_case1_cyclical_at_peak_is_not_bought(tmp_path):
    # High trailing growth and peak ROCE, but no proven moat: the old rules said BUY.
    r = run(tmp_path, cards(moat=2, proven=0), metrics(roce=0.30), val(base_r=0.30))
    assert r["verdict"] == "PASS"


def test_case2_fluent_promoter_with_no_cash_is_avoided(tmp_path):
    kill = [{"id": "F-CFO-NEG", "severity": "KILL", "card": "P2.2", "check": "Negative 5y CFO with profits", "citations": ["S:metrics.cfo_cum_5y"], "resolved": False}]
    r = run(tmp_path, cards(moat=5, proven=2, integrity="CLEAR", execution=5), metrics(cfo_e=-0.2), val(base_r=0.40), forensics=kill)
    assert r["verdict"] == "AVOID"


def test_case3_quality_at_any_price_waits(tmp_path):
    r = run(tmp_path, cards(moat=5, proven=2), metrics(), val(base_r=0.05, pw=0.04, ud=0.6, entry=55))
    assert r["verdict"] == "WATCHLIST"
    assert r["entry_price_for_hurdle"] == 55


def test_case4_capacity_inflection_is_not_blocked_by_low_history(tmp_path):
    # Low past growth does not appear anywhere in the gates; driver-based returns do.
    r = run(tmp_path, cards(moat=3, proven=1, quarters=8), metrics(roce=0.17), val(base_r=0.26))
    assert r["verdict"] == "BUY"


def test_red_flags(tmp_path):
    red = lambda i: {"id": f"R{i}", "severity": "RED", "check": f"red {i}", "citations": ["S:metrics.x"], "resolved": False}  # noqa: E731
    assert run(tmp_path, cards(flags_p22=[red(1), red(2)]), metrics(), val())["verdict"] == "PASS"
    assert run(tmp_path, cards(flags_p22=[red(1)]), metrics(), val())["verdict"] == "WATCHLIST"


def test_visible_failure_path_caps(tmp_path):
    assert run(tmp_path, cards(visible=True), metrics(), val())["verdict"] == "WATCHLIST"


def test_missing_critical_card_is_insufficient(tmp_path):
    c = cards()
    del c["P3.1"]
    assert run(tmp_path, c, metrics(), val())["verdict"] == "INSUFFICIENT DATA"


def test_model_can_downgrade_but_never_upgrade(tmp_path):
    r = run(tmp_path, cards(), metrics(), val())
    assert r["verdict"] == "BUY"
    down = decide.apply_downgrade(dict(r), {"payload": {"downgrade": {"to": "WATCHLIST", "reason": "x"}}})
    assert down["verdict"] == "WATCHLIST"
    w = run(tmp_path, cards(moat=5, proven=2), metrics(), val(base_r=0.05, pw=0.04, ud=0.6))
    up = decide.apply_downgrade(dict(w), {"payload": {"downgrade": {"to": "BUY", "reason": "trust me"}}})
    assert up["verdict"] == "WATCHLIST" and "rejected_upgrade" in up


def test_reverse_dcf_example_from_review():
    # 60x entry, 25x exit, 15% hurdle, 10 years -> EPS must compound ~25.5%
    assert valuation.implied_eps_cagr(60, 1, 25, 0.15, 10) == pytest.approx(0.2552, abs=5e-4)


def test_growth_fades_to_terminal():
    g = project.growth_path([0.30, 0.28, 0.25], 0.10, 4)
    assert g[:3] == [0.30, 0.28, 0.25]
    assert g[6] == pytest.approx(0.10)       # year 7 = 3 + 4 fade years
    assert g[9] == pytest.approx(0.10)
    assert g[3] == pytest.approx(0.25 - 0.15 / 4)
