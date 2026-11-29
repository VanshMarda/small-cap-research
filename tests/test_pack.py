import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from isr.extract import pack, sections  # noqa: E402


def test_toc_match_is_detected():
    assert sections.is_toc({"match": "02 From the Chairman's Desk 14 Directors' Report 127 Independent Auditors' Report 28"})
    assert not sections.is_toc({"match": "INDEPENDENT AUDITORS' REPORT To the Members of X Limited Report on the Audit of the Consolidated Financial Statements"})


def test_catalogue_rows_are_sliced_by_stage():
    rows = pack._catalogue_rows(["P2.2"])
    assert "F-CFO-NEG" in rows and "G-PLEDGE" not in rows
    gov = pack._catalogue_rows(["P3.1"])
    assert "G-PLEDGE" in gov and "F-CFO-NEG" not in gov
    assert pack._catalogue_rows(["P1.1"]) == ""


def test_merged_stage_pack_spec_unions_sections():
    secs, n_ar, per_year, parts = pack._spec("P4.1+P4.2")
    assert parts == ["P4.1", "P4.2"] and "mdna" in secs and n_ar == 2
    assert pack._spec("P2.2")[3] == ["P2.2"]
    assert all(" " not in q for qs in pack.PACK_SEARCHES.values() for q in qs)  # search splits on spaces


def test_flow_groups_cover_every_stage_once():
    from isr.analysis.decide import STAGES
    from isr.ops import flow
    listed = [p for _, stages in flow.GROUPS for st in stages for p in st.split("+")]
    assert sorted(listed) == sorted(STAGES + ["P0.5"])
    assert flow._model("P4.1+P4.2") == "sonnet" and flow._model("P5.2+P5.3") == "opus"
