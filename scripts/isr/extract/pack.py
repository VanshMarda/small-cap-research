"""Stage input pack: one compact file with what a stage worker needs to start, so it does not
read whole reference files, the full metrics dump or long stretches of annual-report text.

The pack holds verbatim page text with its D: citation, so quotes copied from it still pass
the validator's fuzzy match against the page. It is a starting point, not a fence: the worker
still searches and reads other pages when the pack does not settle a question.
"""
from __future__ import annotations

import json
import re

from .. import paths
from ..util import read_json, write_json
from .pdf_pages import doc_pages, read_page
from .sections import is_toc

# stage -> (annual-report sections, how many latest ARs, include metrics per_year)
STAGE_SECTIONS: dict[str, tuple[list[str], int, bool]] = {
    "P0.5": (["pl_consolidated", "bs_consolidated", "cf_consolidated", "pl_standalone", "bs_standalone", "cf_standalone"], 3, False),
    "P1.1": (["mdna", "risk"], 2, False),
    "P1.2": (["mdna", "segment_note", "boards_report"], 2, False),
    "P2.1": (["mdna"], 1, True),
    "P2.2": (["auditor_report_consolidated", "auditor_report_standalone", "caro", "related_parties", "contingent_liabilities",
              "receivables_ageing", "cwip_ageing", "other_income_note", "schedule3_ratios"], 3, False),
    "P2.3": (["borrowings_note", "aoc1", "related_parties"], 2, True),
    "P3.1": (["related_parties", "aoc2", "aoc1", "corporate_governance", "remuneration_rule5", "secretarial_audit_mr3",
              "auditor_change", "agm_notice"], 3, False),
    "P4.2": (["mdna", "segment_note"], 2, False),
    "P5.1": (["risk"], 1, False),
}
# pages to take from a section's start page (multi-page sections)
# (an auditor's report's opinion, EoM and KAMs sit on its first pages; the rest is boilerplate)
SPAN = {"auditor_report_consolidated": 2, "auditor_report_standalone": 2, "caro": 4, "mdna": 4, "corporate_governance": 3,
        "boards_report": 2, "related_parties": 2, "agm_notice": 1}
# red-flag catalogue headings that belong to a stage
CATALOGUE = {"P2.2": ["(P2.2)"], "P2.3": ["(P2.3)"], "P3.1": ["(P3.1"], "P3.2": ["Management"], "P3.3": ["Management"],
             "P3.4": ["(P3.1", "Management"], "P5.1": ["(P2.2)", "(P2.3)", "(P3.1", "Management"], "P5.2": ["Management"]}


def _catalogue_rows(stage: str) -> str:
    keys = CATALOGUE.get(stage)
    if not keys:
        return ""
    text = (paths.SKILL_ROOT / "references" / "red-flag-catalogue.md").read_text()
    head, *parts = re.split(r"(?m)^## ", text)
    keep = [p for p in parts if any(k in p.splitlines()[0] for k in keys)]
    legend = "\n".join(head.strip().splitlines()[1:])
    return legend + "\n\n" + "\n".join("## " + p.strip() + "\n" for p in keep)


def _sections(key: str, doc_id: str) -> dict:
    f = paths.docs_dir(key) / "text" / doc_id / "sections.json"
    if f.exists():
        return json.loads(f.read_text())
    from .sections import map_sections  # noqa: PLC0415
    return map_sections(key, doc_id)["sections"]


# stages that read many sections get a larger default budget
MAX_CHARS = {"P2.2": 90000, "P3.1": 90000}


def build(key: str, stage: str, run_id: str | None = None, max_chars: int | None = None) -> dict:
    max_chars = max_chars or MAX_CHARS.get(stage, 60000)
    rd = paths.run_dir(key, run_id)
    m = read_json(rd / "data" / "manifest.json", {}) or {}
    docs = m.get("docs", [])
    metrics = read_json(rd / "data" / "metrics.json", {}) or {}
    forensics = read_json(rd / "data" / "forensics.json", {}) or {}
    secs, n_ar, per_year = STAGE_SECTIONS.get(stage, ([], 0, False))

    L = [f"# Input pack: {stage} for {key} (run {rd.name})",
         "Verbatim page text below is citable as shown (D:<doc>#p<n>). Numbers: cite S:metrics.summary.<key>.", ""]
    L.append("## Documents")
    L += [f"- {d['doc_id']} | {d['type']} | {d.get('period') or ''} | {d.get('date') or ''} | {d.get('pages')}p" for d in docs]
    flags = [f for f in forensics.get("flags", []) if f.get("card") == stage]
    if flags:
        L += ["", "## Scripted flags for this stage (carry every one)", json.dumps(flags, ensure_ascii=False)]
    cat = _catalogue_rows(stage)
    if cat:
        L += ["", "## Red-flag catalogue rows for this stage", cat]
    L += ["", "## metrics.summary", json.dumps(metrics.get("summary", {}), ensure_ascii=False, separators=(",", ":"))]
    if per_year:
        L += ["", "## metrics.per_year", json.dumps(metrics.get("per_year", {}), ensure_ascii=False, separators=(",", ":"))]

    ars = sorted((d for d in docs if d["type"] == "annual_report"), key=lambda d: d.get("period") or "", reverse=True)[:n_ar]
    used = sum(len(x) for x in L)
    included, left_out = [], []
    if secs and ars:
        L += ["", "## Annual-report pages"]
        seen = set()
        # latest annual report in full first; older ones only for the first 3 sections (year-on-year checks)
        order = [(d, sec) for i, d in enumerate(ars) for sec in (secs if i == 0 else secs[:3])]
        for d, sec in order:
            cands = [c for c in _sections(key, d["doc_id"]).get(sec) or [] if not is_toc(c)]
            if not cands:
                continue
            start, n = cands[0]["page"], doc_pages(key, d["doc_id"])
            for pg in range(start, min(start + SPAN.get(sec, 2), n + 1)):
                if (d["doc_id"], pg) in seen:
                    continue
                # spacing collapsed: the validator compares quotes on whitespace-normalised text
                text = re.sub(r"[ \t]+", " ", read_page(key, d["doc_id"], pg)).strip()
                block = f"\n### D:{d['doc_id']}#p{pg} ({sec})\n{text}\n"
                if used + len(block) > max_chars:
                    left_out.append(f"D:{d['doc_id']}#p{pg} ({sec})")
                    continue
                seen.add((d["doc_id"], pg))
                L.append(block)
                used += len(block)
                included.append(f"D:{d['doc_id']}#p{pg}")
        if left_out:
            L += ["", "## Not included (size cap): read with `isr page` if needed", ", ".join(left_out)]
    out = rd / "packs" / f"{stage}.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(L))
    res = {"pack": str(out), "chars": out.stat().st_size, "pages_included": len(included), "pages_left_out": len(left_out)}
    write_json(rd / "packs" / f"{stage}.json", res)
    return res
