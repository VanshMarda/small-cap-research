"""Document classification and crawler domain rules."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from isr.collect import company_site  # noqa: E402
from isr.extract import classify  # noqa: E402


def test_sibling_domains():
    # the company moved from garwareropes.com to garwarefibres.com
    assert company_site._sibling("www.garwarefibres.com", "garwareropes", ["garware"])
    assert not company_site._sibling("www.bseindia.com", "garwareropes", ["garware"])
    assert not company_site._sibling("www.garwareropes.com", "garwareropes", ["garware"])
    assert company_site._registrable("investor.example.co.in") == "example.co.in"


def test_classify_types_and_periods():
    t, _ = classify.guess_type("Outcome Of Board Meeting - Unaudited Financial Results For The Quarter Ended 30th June 2026")
    assert t == "quarterly_result"
    assert classify.guess_period(t, "Results for the quarter ended 30th June, 2026")[0] == "Q1FY27"
    assert classify.guess_type("Transcript of Q2 FY26 Earnings Conference Call")[0] == "transcript"
    assert classify.guess_period("transcript", "Q2 FY26 earnings call")[0] == "Q2FY26"
    assert classify.guess_period("annual_report", "Annual Report 2024-25")[0] == "FY25"
    assert classify.guess_type("Shareholding Pattern as on 30.09.2026")[0] == "shareholding"
    assert classify.doc_id_for("quarterly_result", "Q2FY27") == "QR-Q2FY27"


def test_joined_filenames_and_new_types():
    assert classify.guess_period("quarterly_result", "30September2026")[0] == "Q2FY27"
    assert classify.guess_type("GTFL AGM PROGRAMME 2026-Transcript")[0] == "agm_transcript"
    assert classify.guess_period("agm_transcript", "GTFL AGM PROGRAMME 2026-Transcript")[0] == "FY26"
    assert classify.guess_type("VotingResults08092026SEUpload", "Financials of Subsidiaries")[0] == "subsidiary_financials"


def test_bot_check_pages_are_not_evidence():
    from isr.collect import peers_capture
    assert peers_capture._is_challenge("Just a moment... Checking your browser before accessing", 300)
    assert not peers_capture._is_challenge("The geosynthetics market in India was valued at USD 677 million in 2024.", 80)
