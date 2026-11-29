"""The validator must reject fabricated quotes, retyped numbers, bad page references and
silently dropped scripted flags, and accept a clean card."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import pytest  # noqa: E402


@pytest.fixture
def company(tmp_path, monkeypatch):
    monkeypatch.setenv("SMALLCAP_RESEARCH_DIR", str(tmp_path))
    from isr import paths
    key = "TESTCO"
    run = paths.new_run(key, "research")
    rd = paths.run_dir(key, run)
    t = paths.text_dir(key, "AR-FY26")
    (t / "page_0001.txt").write_text("Cover page")
    (t / "page_0002.txt").write_text("The Company has commissioned its new plant at Wai in March 2026 with a capacity of 12,000 tonnes per annum.")
    (paths.docs_dir(key) / "index.json").write_text(json.dumps({"AR-FY26": {"doc_id": "AR-FY26", "type": "annual_report", "period": "FY26", "pages": 2, "text_ok": True}}))
    (rd / "data" / "metrics.json").write_text(json.dumps({"summary": {"roce_pretax_5y_avg": 0.2262}, "per_year": {"ebitda_margin": {"FY26": 0.19}}}))
    (rd / "data" / "forensics.json").write_text(json.dumps({"flags": [{"id": "F-INV-DAYS", "severity": "AMBER", "card": "P2.1", "check": "x", "citations": ["S:metrics.roce_pretax_5y_avg"], "resolved": False}]}))
    return key, rd


def card(**over):
    c = {"stage": "P2.1", "company": "TESTCO", "run_id": "r", "as_of": "2026-11-25",
         "basis": {"statements": "consolidated", "unit": "INR crore", "periods": ["FY26"]},
         "key_metrics": [{"name": "ROCE", "value": 0.2262, "source": "S:metrics.roce_pretax_5y_avg"}],
         "findings": [{"id": "f1", "type": "CLAIM", "text": "New plant commissioned", "quote": "commissioned its new plant at Wai in March 2026",
                       "citations": ["D:AR-FY26#p2"]}],
         "flags": [{"id": "F-INV-DAYS", "severity": "AMBER", "check": "x", "citations": ["S:metrics.roce_pretax_5y_avg"], "resolved": False}],
         "score": {"value": 4, "rubric_row": "5y avg >= 18%"}, "unexplained": [], "data_gaps": [],
         "confidence": {"level": "MEDIUM", "reason": "test"}, "payload": {"explanations": []}}
    c.update(over)
    return c


def run_validate(company, c):
    key, rd = company
    (rd / "cards" / "P2.1.json").write_text(json.dumps(c))
    from isr.cards import validate
    return validate.validate(key, "P2.1")


def test_clean_card_passes(company):
    res = run_validate(company, card())
    assert res["ok"], res["errors"]


def test_fabricated_quote_fails(company):
    c = card(findings=[{"id": "f1", "type": "CLAIM", "text": "x", "quote": "we will triple revenue by FY28", "citations": ["D:AR-FY26#p2"]}])
    res = run_validate(company, c)
    assert not res["ok"] and any("quote not found" in e for e in res["errors"])


def test_retyped_number_fails(company):
    c = card(key_metrics=[{"name": "ROCE", "value": 0.31, "source": "S:metrics.roce_pretax_5y_avg"}])
    res = run_validate(company, c)
    assert any("ROCE" in e and "0.2262" in e for e in res["errors"])


def test_bad_page_and_missing_scripted_flag_fail(company):
    c = card(findings=[{"id": "f1", "type": "FACT", "text": "something", "citations": ["D:AR-FY26#p9"]}], flags=[])
    res = run_validate(company, c)
    assert any("outside 1..2" in e for e in res["errors"])
    assert any("F-INV-DAYS" in e for e in res["errors"])


def test_resolving_without_document_fails(company):
    c = card(flags=[{"id": "F-INV-DAYS", "severity": "AMBER", "check": "x", "citations": ["S:metrics.roce_pretax_5y_avg"], "resolved": True, "resolution": "management says it is fine"}])
    res = run_validate(company, c)
    assert any("resolved without" in e for e in res["errors"])


def test_p51_rules():
    from isr.cards.validate import _check_p51
    risks = [{"id": "r1", "category": "valuation"}, {"id": "r2", "category": "execution / capex", "gated_metric_only": True},
             {"id": "r3", "category": "governance"}]
    errs = []
    _check_p51({"risks": risks, "failure_paths": []}, [{"id": f"K-RISK-r{i}"} for i in (1, 2, 3)], errs)
    assert len(errs) == 2 and "G5" in errs[0] and "G4" in errs[1]
    vague = {"id": "fp1", "visible_now": True, "current_reading": "ACV trending down (C:P3.2#f6)"}
    errs = []
    _check_p51({"risks": [], "failure_paths": [vague]}, [], errs)
    assert errs and "numeric" in errs[0]
    crossed = {**vague, "trigger": "ACV below USD 150 mn", "current_value": 143}
    errs = []
    _check_p51({"risks": [], "failure_paths": [crossed]}, [], errs)
    assert errs == []
