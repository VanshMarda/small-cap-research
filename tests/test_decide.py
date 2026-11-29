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


RED = lambda i: {"id": i, "severity": "RED", "check": i, "value": None}  # noqa: E731


def test_early_stop_pass_on_two_reds_without_later_cards(tmp_path):
    (tmp_path / "data").mkdir()
    partial = {"P2.2": {"flags": [RED("F-CFO-EBITDA"), RED("F-OTHER-INC")], "payload": {}},
               "P2.3": {"flags": [], "payload": {}}, "P3.1": {"flags": [], "payload": {}}}
    v = {k: OKV for k in partial}
    early = {"verdict": "PASS", "skipped": ["P3.2", "P5.3"]}
    r = decide.decide(tmp_path, partial, v, {}, metrics(), None, None, TH, POL, early)
    assert r["verdict"] == "PASS" and r["early_stop"] == early
    # without the early-stop record the same partial run is INSUFFICIENT DATA, never a better verdict
    assert decide.decide(tmp_path, partial, v, {}, metrics(), None, None, TH, POL)["verdict"] == "INSUFFICIENT DATA"


def test_early_stop_record_cannot_rescue_one_red(tmp_path):
    (tmp_path / "data").mkdir()
    partial = {"P2.2": {"flags": [RED("F-CFO-EBITDA")], "payload": {}}}
    r = decide.decide(tmp_path, partial, {"P2.2": OKV}, {}, metrics(), None, None, TH, POL, {"skipped": []})
    assert r["verdict"] == "INSUFFICIENT DATA"


def _run_with(tmp_path, monkeypatch, stage_flags):
    from isr import paths
    rd = tmp_path / "run"
    (rd / "data").mkdir(parents=True)
    (rd / "cards").mkdir()
    for st, fl in stage_flags.items():
        (rd / "cards" / f"{st}.json").write_text(json.dumps({"flags": fl, "payload": {}}))
        (rd / "cards" / f"{st}.validation.json").write_text(json.dumps({"ok": True}))
    monkeypatch.setattr(paths, "run_dir", lambda key, run_id=None: rd)
    return rd


def test_checkpoint_asks_for_governance_before_pass(tmp_path, monkeypatch):
    rd = _run_with(tmp_path, monkeypatch, {"P2.2": [RED("F-CFO-EBITDA")], "P2.3": [RED("B-LEVERAGE")]})
    c = decide.checkpoint("X")
    assert not c["stop"] and "P3.1" in c["next"]
    (rd / "cards" / "P3.1.json").write_text(json.dumps({"flags": [], "payload": {}}))
    (rd / "cards" / "P3.1.validation.json").write_text(json.dumps({"ok": True}))
    c = decide.checkpoint("X")
    assert c["stop"] and c["verdict"] == "PASS" and (rd / "data" / "early_stop.json").exists()
    assert not decide.checkpoint("X", full=True)["stop"]


def test_checkpoint_kill_stops_and_clean_run_continues(tmp_path, monkeypatch):
    _run_with(tmp_path, monkeypatch, {"P2.2": [{"id": "A-OPINION", "severity": "KILL", "check": "qualified"}]})
    assert decide.checkpoint("X")["verdict"] == "AVOID"
    rd = _run_with(tmp_path / "b", monkeypatch, {"P2.2": [], "P2.3": [RED("B-LEVERAGE")]})
    assert not decide.checkpoint("X")["stop"] and not (rd / "data" / "early_stop.json").exists()


def test_same_flag_in_two_cards_counts_once(tmp_path):
    # FINEORG: B-RPT-ACQ raised by P2.3 and P3.1 is one problem: 1 RED caps at WATCHLIST, not PASS.
    acq = {"id": "B-RPT-ACQ", "severity": "RED", "check": "related-party acquisition", "citations": ["S:metrics.x"], "resolved": False}
    c = cards(flags_p31=[acq])
    c["P2.3"] = {"flags": [dict(acq)], "payload": {}}
    r = run(tmp_path, c, metrics(), val())
    assert r["verdict"] == "WATCHLIST" and r["flag_counts"]["RED"] == 1
    assert sorted(next(f for f in r["flags"] if f["id"] == "B-RPT-ACQ")["cards"]) == ["P2.3", "P3.1"]


def test_flag_copy_resolved_in_one_card_stays_unresolved(tmp_path):
    a = {"id": "B-X", "severity": "RED", "check": "x", "resolved": True, "resolution": "r"}
    b = {"id": "B-X", "severity": "RED", "check": "x", "resolved": False}
    flags = decide.collect_flags(tmp_path, {"P2.3": {"flags": [a]}, "P3.1": {"flags": [b]}})
    assert len(flags) == 1 and not flags[0]["resolved"]


def test_one_governance_red_with_concerns_caps_at_watchlist(tmp_path):
    # TIPSMUSIC: the RED already caps at WATCHLIST; integrity CONCERNS from that RED must not also give PASS.
    sell = {"id": "G-PROMOTER-SELL", "severity": "RED", "check": "promoter selling", "citations": ["S:metrics.x"], "resolved": False}
    r = run(tmp_path, cards(integrity="CONCERNS", flags_p31=[sell]), metrics(), val())
    assert r["verdict"] == "WATCHLIST"
    q4 = next(g for g in r["gates"] if g["gate"] == "G4 Q4 management")
    assert q4["result"] == "CAP"


def test_concerns_without_a_red_or_beyond_flags_still_fails_q4(tmp_path):
    assert run(tmp_path, cards(integrity="CONCERNS"), metrics(), val())["verdict"] == "PASS"
    sell = {"id": "G-PROMOTER-SELL", "severity": "RED", "check": "promoter selling", "resolved": False}
    c = cards(integrity="CONCERNS", flags_p31=[sell])
    c["P3.4"]["payload"]["integrity"]["concerns_beyond_flags"] = True
    assert run(tmp_path, c, metrics(), val())["verdict"] == "PASS"


def test_peer_pe_prefers_chosen_peers_and_drops_microcaps():
    peers_json = {"FSL": {"pe": 23.6}, "SAGILITY": {"pe": 20.6}, "DATAMATICS": {"pe": 15.9}}
    scr = {"industry_peers": [{"slug": "ECLERX", "P/E": 20.0, "Mar Cap Rs.Cr.": 14560}, {"slug": "FSL", "P/E": 23.6, "Mar Cap Rs.Cr.": 20108},
                              {"slug": "NSB", "P/E": 5.8, "Mar Cap Rs.Cr.": 40}, {"slug": "CAD", "P/E": 3.7, "Mar Cap Rs.Cr.": 60},
                              {"slug": "DATAMATICS", "P/E": 15.9, "Mar Cap Rs.Cr.": 4193}]}
    assert valuation.peer_median_pe(peers_json, scr, "ECLERX", 14560) == (20.6, "S:peers")
    pe, src = valuation.peer_median_pe({}, scr, "ECLERX", 14560)
    assert src == "S:screener.industry_peers" and pe == pytest.approx((23.6 + 15.9) / 2)


def test_weighted_return_is_held_to_cost_of_capital_not_the_hurdle(tmp_path):
    # base clears the 18% hurdle; the bear case drags the weighted average to 15%: that is enough
    assert run(tmp_path, cards(), metrics(), val(base_r=0.19, pw=0.15))["verdict"] == "BUY"
    assert run(tmp_path, cards(), metrics(), val(base_r=0.19, pw=0.13))["verdict"] == "WATCHLIST"
    assert run(tmp_path, cards(), metrics(), val(base_r=0.17, pw=0.16))["verdict"] == "WATCHLIST"
