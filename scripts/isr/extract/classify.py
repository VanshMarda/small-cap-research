"""Guess a document's type and period from its title, file name, URL and (after extraction) the
text of its first pages. Every guess carries the evidence it used; a low-confidence guess is
listed for the agent to confirm with `isr label`."""
from __future__ import annotations

import calendar
import datetime as dt
import re

from ..util import MONTHS, fy_label, parse_month_year, quarter_of_period_end, quarter_reported_in_month

TYPE_PATTERNS: list[tuple[str, str]] = [
    ("agm_transcript", r"agm.{0,60}transcript|transcript.{0,60}(annual\s*general\s*meeting|agm)"),
    ("subsidiary_financials", r"subsidiar(y|ies).{0,40}(financial|accounts|statements)|financials?\s*(statements\s*)?of\s*(the\s*)?subsidiar"),
    ("drhp", r"draft\s*red\s*herring|\bdrhp\b|red\s*herring\s*prospectus|\brhp\b"),
    ("transcript", r"transcript|earnings\s*call|conference\s*call|con-?call|analysts?\s*call|investors?\s*call"),
    ("presentation", r"investor\s*presentation|earnings\s*presentation|results?\s*presentation|corporate\s*presentation|\bppt\b|presentation"),
    ("shareholding", r"share\s*-?\s*holding\s*pattern"),
    ("rating_rationale", r"rating\s*rationale|credit\s*rating|rationale|press\s*release.*rating"),
    ("agm_notice", r"notice\s*of\s*(the\s*)?[\w\-]*\s*annual\s*general\s*meeting|agm\s*notice|postal\s*ballot|e-?voting"),
    ("annual_report", r"annual\s*report|integrated\s*(annual\s*)?report"),
    ("quarterly_result", r"financial\s*results?|results?\s*for\s*the\s*(quarter|half|year)|unaudited|audited\s*(standalone|consolidated)?\s*financial|quarterly\s*results?|outcome\s*of\s*(the\s*)?board\s*meeting"),
    ("policy", r"\bpolicy\b|code\s*of\s*conduct"),
]


def split_words(text: str) -> str:
    """'VotingResults08092026SEUpload' -> 'Voting Results 08092026 SE Upload'; '30September2026' -> '30 September 2026'."""
    t = re.sub(r"%20|[_+]", " ", text or "")
    t = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", t)
    t = re.sub(r"(?<=[A-Za-z])(?=\d)|(?<=\d)(?=[A-Za-z])", " ", t)
    return t


def guess_type(*texts: str) -> tuple[str | None, str | None]:
    blob = " ".join(split_words(t) for t in texts if t).lower().replace("-", " ")
    for t, pat in TYPE_PATTERNS:
        m = re.search(pat, blob)
        if m:
            return t, m.group(0)
    return None, None


def _fy_from_range(text: str) -> str | None:
    """'2024-25', 'FY 2024-2025', 'F.Y. 2024-25' -> FY25 ; 'FY25' / 'FY 2025' -> FY25."""
    m = re.search(r"(20\d{2})\s*[-–/]\s*(20)?(\d{2})\b", text)
    if m and (int(m.group(3)) == (int(m.group(1)) + 1) % 100):
        return fy_label(int(m.group(1)) + 1)
    m = re.search(r"\bf\.?\s*y\.?\s*'?(20)?(\d{2})\b", text, re.I)
    if m:
        return fy_label(2000 + int(m.group(2)))
    return None


def _quarter_from_text(text: str) -> str | None:
    t = text.lower()
    m = re.search(r"\bq\s*([1-4])\s*[-' ]?\s*f\.?y\.?\s*'?(20)?(\d{2})\b", t)
    if m:
        return f"Q{m.group(1)}{fy_label(2000 + int(m.group(3)))}"
    m = re.search(r"(quarter|three\s*months|half\s*year|six\s*months|nine\s*months|year)\s*(and\s*[\w\s]{0,30}?)?ended\s*(on\s*)?(\d{1,2})?\s*(st|nd|rd|th)?\s*([a-z]{3,9})[\s,.]*(\d{1,2})?(st|nd|rd|th)?[\s,]*(20\d{2})", t)
    if m:
        mon = m.group(6)[:3]
        if mon in MONTHS:
            y = int(m.group(9))
            mo = MONTHS[mon]
            return quarter_of_period_end(dt.date(y, mo, calendar.monthrange(y, mo)[1]))
    m = re.search(r"\b(\d{1,2})\s*(st|nd|rd|th)?\s*(march|june|september|december|mar|jun|sep|sept|dec)[a-z]*[\s,]*(20\d{2})\b", t)
    if m and int(m.group(1)) >= 28:  # a bare quarter-end date: '30 September 2026'
        y, mo = int(m.group(4)), MONTHS[m.group(3)[:3]]
        return quarter_of_period_end(dt.date(y, mo, calendar.monthrange(y, mo)[1]))
    m = re.search(r"(\d{1,2})[./-](\d{1,2})[./-](20\d{2})", t)  # 30.09.2025
    if m and int(m.group(2)) in (3, 6, 9, 12) and int(m.group(1)) >= 28:
        y, mo = int(m.group(3)), int(m.group(2))
        return quarter_of_period_end(dt.date(y, mo, calendar.monthrange(y, mo)[1]))
    return None


def guess_period(doc_type: str | None, *texts: str, date: str | None = None) -> tuple[str | None, str]:
    blob = " ".join(split_words(t) for t in texts if t)
    if doc_type in ("agm_transcript", "subsidiary_financials"):
        fy = _fy_from_range(blob)
        m = re.search(r"\b(20\d{2})\b", blob)
        if fy:
            return fy, "fy-range"
        if m:  # an AGM held in 2026 approves the FY26 accounts
            return fy_label(int(m.group(1))), "year"
        return None, "none"
    if doc_type in ("annual_report", "agm_notice"):
        fy = _fy_from_range(blob)
        if fy:
            return fy, "fy-range"
        m = re.search(r"annual\s*report\s*(20\d{2})", blob, re.I)
        if m:
            return fy_label(int(m.group(1))), "title-year"
        return None, "none"
    if doc_type in ("quarterly_result", "transcript", "presentation", "shareholding"):
        q = _quarter_from_text(blob)
        if q:
            return q, "text"
        my = parse_month_year(blob)
        if my and doc_type in ("transcript", "presentation"):
            return quarter_reported_in_month(*my), "call-month"
        if date and doc_type in ("transcript", "presentation", "quarterly_result"):
            d = dt.date.fromisoformat(date[:10])
            return quarter_reported_in_month(d.month, d.year), "filing-date"
        return None, "none"
    if date:
        return date[:10], "date"
    return None, "none"


def doc_id_for(doc_type: str, period: str | None, extra: str = "") -> str:
    prefix = {
        "annual_report": "AR", "quarterly_result": "QR", "transcript": "TR", "presentation": "PPT",
        "shareholding": "SHP", "rating_rationale": "CR", "announcement": "ANN", "agm_notice": "NOTICE",
        "drhp": "DRHP", "policy": "POL", "web": "WEB", "unknown": "DOC",
        "agm_transcript": "AGMTR", "subsidiary_financials": "SUBFIN",
    }.get(doc_type, "DOC")
    parts = [prefix]
    if period:
        parts.append(period.replace("-", ""))
    if extra:
        parts.append(re.sub(r"[^A-Za-z0-9]+", "", extra)[:16])
    return "-".join(parts)
