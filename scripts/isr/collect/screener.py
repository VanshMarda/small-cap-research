"""Screener.in public pages and endpoints (no login).

Used for: company identity and classification, 10-12 years of annual statements, 13 quarters,
ratios, shareholding, breakdown rows (schedules), price/PE/EPS history (chart), product
segments, industry peer lists, and the document list (annual reports, concall transcripts,
presentations, rating updates, announcements, quarterly result PDFs).

Screener is a tier-2 source: it is the history backbone and the document finder, and every
number it supplies is cross-checked against the annual reports where they overlap.
"""
from __future__ import annotations

import datetime as dt
import html as htmllib
import re
import urllib.parse

from bs4 import BeautifulSoup

from .. import config, fetch
from ..util import parse_month_year, parse_number, period_label_from_header, quarter_label_from_header, quarter_reported_in_month

BASE = "https://www.screener.in"


def _soup(text: str) -> BeautifulSoup:
    return BeautifulSoup(text, "lxml")


def _clean(s: str | None) -> str:
    return " ".join(htmllib.unescape(s or "").replace("\xa0", " ").replace("+", " ").split())


# ------------------------------------------------------------------ search & page


def search(query: str) -> list[dict]:
    url = f"{BASE}/api/company/search/?q={urllib.parse.quote(query)}&v=3&fts=1"
    try:
        items = fetch.get(url).json()
    except Exception:
        items = fetch.get(f"{BASE}/api/company/search/?q={urllib.parse.quote(query)}").json()
    out = []
    for it in items:
        u = it.get("url") or ""
        m = re.match(r"/company/([^/]+)/", u)
        if m:
            out.append({"name": it.get("name"), "slug": m.group(1), "url": u, "id": it.get("id")})
    return out


def company_page(slug: str, consolidated: bool = True) -> str:
    path = f"/company/{slug}/consolidated/" if consolidated else f"/company/{slug}/"
    return fetch.get(BASE + path).text


def parse_identity(page: str) -> dict:
    s = _soup(page)
    info = s.find(attrs={"data-company-id": True})
    ident: dict = {
        "screener_id": info.get("data-company-id") if info else None,
        "warehouse_id": info.get("data-warehouse-id") if info else None,
        "name": _clean(s.find("h1").get_text()) if s.find("h1") else None,
    }
    for a in s.select(".company-links a, .company-profile a"):
        href = a.get("href") or ""
        label = _clean(a.get_text()).lower()
        if "website" in label and href.startswith("http") and "screener" not in href:
            ident["website"] = href
        m = re.search(r"bseindia\.com/stock-share-price/[^/]+/[^/]+/(\d{6})", href)
        if m:
            ident["bse_code"] = m.group(1)
        m = re.search(r"nseindia\.com/get-quotes/equity\?symbol=([^&\"]+)", href)
        if m:
            ident["nse_symbol"] = urllib.parse.unquote(m.group(1))
    # Classification: links under the peers heading
    cls = []
    peers = s.find("section", id="peers")
    if peers:
        for a in peers.select("p.sub a[href^='/market/']"):
            code = [p for p in a["href"].split("/") if p.startswith("IN")]
            cls.append({"level": a.get("title"), "name": _clean(a.get_text()), "path": a["href"], "codes": code})
    ident["classification"] = cls
    ident["market_codes"] = sorted({c for x in cls for c in x["codes"]})
    # Statement basis shown on the page
    pl = s.find("section", id="profit-loss")
    sub = _clean(pl.find("p", class_="sub").get_text()) if pl and pl.find("p", class_="sub") else ""
    ident["basis"] = "consolidated" if "Consolidated" in sub else "standalone"
    about = s.select_one(".company-profile .about")
    ident["about"] = _clean(about.get_text()) if about else None
    ident["top_ratios"] = parse_top_ratios(s)
    return ident


def parse_top_ratios(s: BeautifulSoup) -> dict:
    out = {}
    for li in s.select("#top-ratios li"):
        name = _clean(li.select_one(".name").get_text()) if li.select_one(".name") else None
        nums = [parse_number(n.get_text()) for n in li.select(".number")]
        if not name:
            continue
        key = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
        out[key] = nums[0] if len(nums) == 1 else nums
    return out


# ------------------------------------------------------------------ tables


def _parse_table(table, quarterly: bool = False) -> dict:
    heads = table.select("thead th")[1:]
    labels = [quarter_label_from_header(h.get_text()) if quarterly else period_label_from_header(h.get_text()) for h in heads]
    date_keys = [h.get("data-date-key") for h in heads]
    rows: dict[str, list] = {}
    links: dict[str, list] = {}
    for tr in table.select("tbody tr"):
        tds = tr.find_all("td")
        if not tds:
            continue
        label = _clean(tds[0].get_text())
        if not label:
            continue
        cells = tds[1:]
        hrefs = [(c.find("a") or {}).get("href") if c.find("a") else None for c in cells]
        if any(hrefs):
            links[label] = hrefs
        rows[label] = [parse_number(c.get_text()) for c in cells]
    return {"periods": labels, "date_keys": date_keys, "rows": rows, "links": links}


def parse_section_table(page: str, section_id: str) -> dict | None:
    s = _soup(page)
    sec = s.find("section", id=section_id)
    if not sec:
        return None
    table = sec.select_one("[data-result-table] table") or sec.find("table")
    if not table:
        return None
    sub = sec.find("p", class_="sub")
    t = _parse_table(table, quarterly=(section_id == "quarters"))
    t["basis_note"] = _clean(sub.get_text()) if sub else None
    t["unit"] = "INR crore"
    return t


def parse_shareholding(page: str) -> dict:
    s = _soup(page)
    out = {}
    for div_id, quarterly in (("quarterly-shp", True), ("yearly-shp", False)):
        d = s.find(id=div_id)
        if d and d.find("table"):
            out["quarterly" if quarterly else "yearly"] = _parse_table(d.find("table"), quarterly=quarterly)
    return out


def all_tables(page: str) -> dict:
    return {
        "quarters": parse_section_table(page, "quarters"),
        "profit_loss": parse_section_table(page, "profit-loss"),
        "balance_sheet": parse_section_table(page, "balance-sheet"),
        "cash_flow": parse_section_table(page, "cash-flow"),
        "ratios": parse_section_table(page, "ratios"),
        "shareholding": parse_shareholding(page),
    }


# ------------------------------------------------------------------ documents


def _rating_date(text: str) -> str | None:
    m = re.search(r"(\d{1,2})\s+([A-Za-z]{3})(?:\s+(\d{4}))?", text or "")
    if not m:
        return None
    day, mon = int(m.group(1)), m.group(2).lower()
    months = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
    if mon not in months:
        return None
    today = dt.date.today()
    year = int(m.group(3)) if m.group(3) else today.year
    d = dt.date(year, months.index(mon) + 1, min(day, 28) if day > 28 else day)
    if not m.group(3) and d > today:
        d = d.replace(year=year - 1)
    return d.isoformat()


def parse_documents(page: str) -> dict:
    s = _soup(page)
    sec = s.find("section", id="documents")
    out = {"annual_reports": [], "ratings": [], "concalls": [], "announcements": []}
    if not sec:
        return out
    for h3 in sec.find_all("h3"):
        title = _clean(h3.get_text()).lower()
        box = h3.find_next("ul")
        if not box:
            continue
        if title.startswith("annual reports"):
            for a in box.select("li > a"):
                t = _clean(a.get_text())
                m = re.search(r"(20\d{2})", t)
                src = a.find_next("span", class_="smaller")
                out["annual_reports"].append({
                    "title": t, "url": a.get("href"),
                    "fy": f"FY{int(m.group(1)) % 100:02d}" if m else None,
                    "source": _clean(src.get_text()) if src else None,
                })
        elif title.startswith("credit ratings"):
            for a in box.select("li > a"):
                meta = _clean(a.select_one(".smaller").get_text()) if a.select_one(".smaller") else ""
                agency = meta.split(" from ")[-1] if " from " in meta else None
                out["ratings"].append({"title": _clean(a.find(string=True)), "url": a.get("href"),
                                       "date": _rating_date(meta.split(" from ")[0]), "agency": agency})
        elif title.startswith("concalls"):
            for li in box.select("li"):
                label_div = li.find("div")
                label = _clean(label_div.get_text()) if label_div else ""
                my = parse_month_year(label)
                item = {"label": label, "quarter": quarter_reported_in_month(*my) if my else None}
                for a in li.find_all("a"):
                    kind = _clean(a.get_text()).lower()
                    if "transcript" in kind:
                        item["transcript"] = a.get("href")
                    elif kind == "ppt":
                        item["ppt"] = a.get("href")
                    elif kind == "rec":
                        item["recording"] = a.get("href")
                out["concalls"].append(item)
    out["announcements"] = _parse_announcement_list(sec)
    return out


def _parse_announcement_list(node) -> list[dict]:
    items = []
    for li in node.select("ul.list-links li"):
        a = li.find("a")
        t = li.find("time")
        if not a or not t:
            continue
        summary = li.select_one(".smaller")
        title = _clean(a.find(string=True))
        items.append({
            "title": title,
            "url": a.get("href"),
            "date": (t.get("datetime") or "")[:10],
            "summary": _clean(summary.get_text().split(" - ", 1)[-1]) if summary else None,
        })
    return items


def announcements(screener_id: str, which: str = "important") -> list[dict]:
    """which: 'recent' | 'important'. Returns the list Screener shows (links point to BSE PDFs)."""
    page = fetch.get(f"{BASE}/announcements/{which}/{screener_id}/").text
    return _parse_announcement_list(_soup(page))


# ------------------------------------------------------------------ JSON endpoints


def schedules(screener_id: str, parent: str, section: str, consolidated: bool = True) -> dict:
    q = urllib.parse.urlencode({"parent": parent, "section": section, "consolidated": "true" if consolidated else ""})
    data = fetch.get(f"{BASE}/api/company/{screener_id}/schedules/?{q}").json()
    out = {}
    for label, series in (data or {}).items():
        if not isinstance(series, dict):
            continue
        out[_clean(label)] = {period_label_from_header(k): parse_number(v) for k, v in series.items()}
    return out


def all_schedules(screener_id: str, consolidated: bool = True) -> dict:
    spec = config.get("sources", "screener.schedules") or {}
    out = {}
    for section, parents in spec.items():
        for parent in parents:
            try:
                out[f"{section}:{parent}"] = schedules(screener_id, parent, section, consolidated)
            except Exception as e:  # a missing breakdown is a data gap, not a failure
                out[f"{section}:{parent}"] = {"_error": str(e)}
    return out


def chart(screener_id: str, metrics: str, days: int | None = None, consolidated: bool = True) -> dict:
    days = days or config.get("sources", "screener.chart_days") or 3652
    q = urllib.parse.urlencode({"q": metrics, "days": days, "consolidated": "true" if consolidated else ""})
    data = fetch.get(f"{BASE}/api/company/{screener_id}/chart/?{q}").json()
    out = {}
    for ds in data.get("datasets", []):
        rows = []
        for v in ds.get("values", []):
            rows.append([v[0]] + [parse_number(x) if isinstance(x, str) else x for x in v[1:]])
        out[ds.get("metric") or ds.get("label")] = rows
    return out


def segments(screener_id: str, section: str = "profit-loss", segtype: str = "1") -> dict | None:
    """Product (1) or geographic (2) segment table, when Screener has one."""
    try:
        page = fetch.get(f"{BASE}/api/segments/{screener_id}/{section}/{segtype}/").text
    except fetch.FetchError:
        return None
    s = _soup(page)
    table = s.find("table")
    if not table:
        return None
    heads = [period_label_from_header(h.get_text()) for h in table.select("thead th")[1:]]
    out: dict = {"periods": heads, "segments": {}}
    for body in table.select("tbody[data-segment-line]"):
        metric = body.get("data-segment-line")
        for tr in body.select("tr"):
            tds = tr.find_all("td")
            if len(tds) < 2:
                continue
            name = _clean(tds[0].get_text())
            vals = [parse_number(td.get_text()) for td in tds[1:]]
            if name and any(v is not None for v in vals):
                out["segments"].setdefault(metric, {})[name] = vals
    return out


# ------------------------------------------------------------------ peers via industry page


def industry_peers(market_path: str, limit: int = 15) -> list[dict]:
    """Companies listed on Screener's public industry page, largest first."""
    page = fetch.get(BASE + market_path).text
    s = _soup(page)
    table = s.find("table", class_="data-table")
    if not table:
        return []
    heads = [_clean(th.get_text()) for th in table.select("tr th")]
    out = []
    for tr in table.select("tr"):
        tds = tr.find_all("td")
        a = tr.find("a", href=re.compile(r"^/company/"))
        if not tds or not a:
            continue
        m = re.match(r"/company/([^/]+)/", a["href"])
        vals = [_clean(td.get_text()) for td in tds]
        row = {"name": _clean(a.get_text()), "slug": m.group(1) if m else None}
        for h, v in zip(heads, vals):
            if h and h not in ("S.No.", "Name"):
                row[h] = parse_number(v) if parse_number(v) is not None else v
        out.append(row)
    key = next((h for h in heads if h.lower().startswith("mar cap")), None)
    if key:
        out.sort(key=lambda r: r.get(key) or 0, reverse=True)
    return out[:limit]
