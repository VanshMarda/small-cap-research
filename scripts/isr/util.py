"""Small helpers shared across the package: JSON I/O, run logging, number and period parsing."""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

# ---------------------------------------------------------------- JSON / logging


def read_json(path: Path, default=None):
    path = Path(path)
    if not path.exists():
        return default
    return json.loads(path.read_text())


def write_json(path: Path, data) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str))
    return path


def log_event(run_dir: Path | None, event: str, **fields) -> None:
    if run_dir is None:
        return
    rec = {"ts": dt.datetime.now().isoformat(timespec="seconds"), "event": event, **fields}
    with open(Path(run_dir) / "run.log.jsonl", "a") as f:
        f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")


# ---------------------------------------------------------------- numbers

_NUM = re.compile(r"^\(?-?[\d,]*\.?\d+\)?$")


def parse_number(text: str | None) -> float | None:
    """'1,23,456.7' -> 123456.7 ; '(12)' -> -12 ; '12%' -> 12.0 ; '' / '-' -> None."""
    if text is None:
        return None
    s = str(text).replace("₹", "").replace("%", "").replace("\xa0", " ").strip()
    s = s.replace("Cr.", "").replace("Cr", "").strip()
    if s in {"", "-", "--", "—", "NA", "N/A", "nan"}:
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()").replace(",", "").replace(" ", "")
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


# ---------------------------------------------------------------- Indian fiscal periods
# Indian FY runs April-March. FY26 = 1 Apr 2025 - 31 Mar 2026. Q1 = Apr-Jun ... Q4 = Jan-Mar.

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def fy_label(year_end: int) -> str:
    return f"FY{year_end % 100:02d}"


def fy_of_date(d: dt.date) -> int:
    """Fiscal year (by its ending calendar year) that contains date d."""
    return d.year + 1 if d.month >= 4 else d.year


def quarter_of_period_end(d: dt.date) -> str:
    """Period-end date of a quarter -> 'Q2FY26'."""
    q = {6: 1, 9: 2, 12: 3, 3: 4}.get(d.month)
    if q is None:
        return f"P{d.isoformat()}"
    return f"Q{q}{fy_label(fy_of_date(d))}"


def quarter_reported_in_month(month: int, year: int) -> str:
    """A results/earnings call held in (month, year) usually covers the quarter that ended before it.
    Nov 2026 -> Q2FY27 ; May 2026 -> Q4FY26 ; Feb 2027 -> Q3FY27 ; Aug 2026 -> Q1FY27."""
    if month in (1, 2, 3):
        return f"Q3{fy_label(year)}"
    if month in (4, 5, 6):
        return f"Q4{fy_label(year)}"
    if month in (7, 8, 9):
        return f"Q1{fy_label(year + 1)}"
    return f"Q2{fy_label(year + 1)}"


def parse_month_year(text: str) -> tuple[int, int] | None:
    m = re.search(r"([A-Za-z]{3})[a-z]*[\s\-']+(\d{2,4})", text or "")
    if not m or m.group(1).lower() not in MONTHS:
        return None
    y = int(m.group(2))
    y = y + 2000 if y < 100 else y
    return MONTHS[m.group(1).lower()], y


def period_label_from_header(text: str) -> str:
    """Screener column headers: 'Mar 2024' -> 'FY24' ; 'Dec 2023' -> 'Dec2023' ; 'TTM' -> 'TTM'."""
    t = " ".join((text or "").split())
    if t.upper() == "TTM":
        return "TTM"
    my = parse_month_year(t)
    if not my:
        return t
    month, year = my
    if month == 3:
        return fy_label(year)
    return f"{t.split()[0][:3]}{year}"


def quarter_label_from_header(text: str) -> str:
    """Quarterly headers: 'Sep 2025' -> 'Q2FY26'."""
    my = parse_month_year(text)
    if not my:
        return " ".join((text or "").split())
    month, year = my
    import calendar
    return quarter_of_period_end(dt.date(year, month, calendar.monthrange(year, month)[1]))


def fy_sort_key(label: str) -> tuple:
    m = re.match(r"FY(\d{2})$", label)
    if m:
        return (2000 + int(m.group(1)), 0)
    m = re.match(r"Q(\d)FY(\d{2})$", label)
    if m:
        return (2000 + int(m.group(2)), int(m.group(1)))
    if label == "TTM":
        return (9999, 0)
    return (0, label)


def today() -> dt.date:
    return dt.date.today()
