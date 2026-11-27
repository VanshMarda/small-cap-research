"""Map where things live inside an Indian annual report, so stage workers read the right pages.

For each section we return candidate start pages, best first, with the heading line that matched.
Headings are matched near the top of a page (statements and reports start on a fresh page);
note-level items (related parties, contingent liabilities...) are matched anywhere.
"""
from __future__ import annotations

import re

from .. import paths
from ..util import write_json
from .pdf_pages import doc_pages, read_page

# (section, pattern, top_of_page_only)
SECTIONS: list[tuple[str, str, bool]] = [
    ("auditor_report_consolidated", r"independent\s+auditor['’`s]*\s+report.{0,200}consolidated|consolidated.{0,120}independent\s+auditor", True),
    ("auditor_report_standalone", r"independent\s+auditor['’`s]*\s+report(?!.{0,200}consolidated)", True),
    ("caro", r"companies\s*\(\s*auditor['’`s]*\s+report\s*\)\s*order", False),
    ("ifc_annexure", r"internal\s+financial\s+controls?\s+(with\s+reference\s+to|over)\s+financial", False),
    ("bs_consolidated", r"consolidated\s+balance\s+sheet\s+as\s+at", True),
    ("pl_consolidated", r"consolidated\s+statement\s+of\s+profit\s+(and|&)\s+loss", True),
    ("cf_consolidated", r"consolidated\s+(statement\s+of\s+)?cash\s+flows?", True),
    ("bs_standalone", r"(?<!consolidated\s)(standalone\s+)?balance\s+sheet\s+as\s+at", True),
    ("pl_standalone", r"(?<!consolidated\s)(standalone\s+)?statement\s+of\s+profit\s+(and|&)\s+loss", True),
    ("cf_standalone", r"(?<!consolidated\s)(standalone\s+)?(statement\s+of\s+)?cash\s+flows?\s+statement|^\s*(standalone\s+)?statement\s+of\s+cash\s+flows?", True),
    ("related_parties", r"related\s+party\s+(disclosures|transactions)", False),
    ("contingent_liabilities", r"contingent\s+liabilit", False),
    ("segment_note", r"(operating\s+)?segment\s+(information|reporting)", False),
    ("receivables_ageing", r"trade\s+receivables?\s+ageing|ageing\s+(schedule|of)\s+trade\s+receivables?", False),
    ("cwip_ageing", r"(capital[\s-]+work[\s-]+in[\s-]+progress|cwip).{0,80}ageing|ageing.{0,60}(capital[\s-]+work|cwip)", False),
    ("borrowings_note", r"(non[\s-]*current|long[\s-]*term)\s+borrowings", False),
    ("other_income_note", r"^\s*\d*\.?\s*other\s+income\s*$", False),
    ("schedule3_ratios", r"(analytical\s+)?ratios.{0,80}(variance|reason)|current\s+ratio.{0,200}debt[\s-]+equity\s+ratio", False),
    ("boards_report", r"(board['’`s]*|directors['’`s]*)\s+report", True),
    ("aoc1", r"form\s*(no\.?\s*)?aoc[\s-]*1", False),
    ("aoc2", r"form\s*(no\.?\s*)?aoc[\s-]*2", False),
    ("secretarial_audit_mr3", r"form\s*(no\.?\s*)?mr[\s-]*3|secretarial\s+audit\s+report", False),
    ("corporate_governance", r"report\s+on\s+corporate\s+governance|corporate\s+governance\s+report", True),
    ("mdna", r"management\s+discussion\s+(and|&)\s+analysis", True),
    ("remuneration_rule5", r"rule\s*5\s*\(\s*1\s*\)|ratio\s+of\s+the\s+remuneration\s+of\s+each\s+director", False),
    ("risk", r"risk\s+management|risks?\s+(and|&)\s+concerns|threats", False),
    ("agm_notice", r"notice\s+(of|is\s+hereby\s+given).{0,80}annual\s+general\s+meeting", True),
    ("auditor_change", r"(resignation|appointment|re-?appointment)\s+of\s+(the\s+)?statutory\s+auditors?", False),
    ("pledge_encumbrance", r"pledge|encumb", False),
]


def is_toc(cand: dict) -> bool:
    """The match comes from a table of contents (several bare page numbers around the heading)."""
    return len(re.findall(r"(?<![\d,.])\d{1,3}(?![\d,.%])", cand.get("match", ""))) >= 3


def map_sections(key: str, doc_id: str, max_candidates: int = 4) -> dict:
    n = doc_pages(key, doc_id)
    found: dict[str, list[dict]] = {}
    compiled = [(s, re.compile(p, re.I | re.S), top) for s, p, top in SECTIONS]
    for page in range(1, n + 1):
        text = read_page(key, doc_id, page)
        if not text.strip():
            continue
        head = "\n".join(text.splitlines()[:18])
        for name, pat, top in compiled:
            hay = head if top else text
            m = pat.search(hay)
            if m and len(found.get(name, [])) < max_candidates * 3:
                line = " ".join(hay[max(0, m.start() - 40): m.end() + 40].split())
                found.setdefault(name, []).append({"page": page, "match": line, "top": top})
    out = {}
    for name, cands in found.items():
        # a contents page lists the heading next to page numbers: keep it, but last
        cands.sort(key=lambda c: is_toc(c))
        # statements: the real statement page has many numbers; prefer those
        if name.startswith(("bs_", "pl_", "cf_")):
            cands.sort(key=lambda c: -len(re.findall(r"\d[\d,]{3,}", read_page(key, doc_id, c["page"]))))
        out[name] = cands[:max_candidates]
    write_json(paths.docs_dir(key) / "text" / doc_id / "sections.json", out)
    return {"doc_id": doc_id, "pages": n, "sections": out}
