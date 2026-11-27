import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from isr.extract import pack, sections  # noqa: E402


def test_toc_match_is_detected():
    assert sections.is_toc({"match": "02 From the Chairman's Desk 14 Directors' Report 127 Independent Auditors' Report 28"})
    assert not sections.is_toc({"match": "INDEPENDENT AUDITORS' REPORT To the Members of X Limited Report on the Audit of the Consolidated Financial Statements"})


def test_catalogue_rows_are_sliced_by_stage():
    rows = pack._catalogue_rows("P2.2")
    assert "F-CFO-NEG" in rows and "G-PLEDGE" not in rows
    gov = pack._catalogue_rows("P3.1")
    assert "G-PLEDGE" in gov and "F-CFO-NEG" not in gov
    assert pack._catalogue_rows("P1.1") == ""
