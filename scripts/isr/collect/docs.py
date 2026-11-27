"""Build the list of candidate documents, pick the target set, download it, and keep the
company's document index (docs/index.json) that every citation resolves against.

Flow:  candidates (Screener + company site + browser URLs + inbox)
       -> select (targets per type, newest first, respecting --as-of)
       -> acquire (script download; refusals go to blocked.json for the Chrome layer / inbox)
       -> extract (per-page text) -> index
"""
from __future__ import annotations

import datetime as dt
import hashlib
import re
import shutil
import urllib.parse
from pathlib import Path

from bs4 import BeautifulSoup

from .. import config, fetch, paths
from ..extract import classify, pdf_pages
from ..util import fy_sort_key, log_event, read_json, write_json

# ------------------------------------------------------------------ index


def load_index(key: str) -> dict:
    return read_json(paths.docs_index_path(key), {})


def save_index(key: str, idx: dict) -> None:
    write_json(paths.docs_index_path(key), idx)


def register(key: str, doc_id: str, rec: dict) -> str:
    """Add a document to the company index; returns the (possibly de-duplicated) doc_id."""
    idx = load_index(key)
    for existing_id, r in idx.items():
        if rec.get("sha256") and r.get("sha256") == rec["sha256"]:
            return existing_id
    base, n = doc_id, 2
    while doc_id in idx and idx[doc_id].get("url") != rec.get("url"):
        doc_id, n = f"{base}-{n}", n + 1
    idx[doc_id] = {**idx.get(doc_id, {}), **rec, "doc_id": doc_id}
    save_index(key, idx)
    return doc_id


# ------------------------------------------------------------------ candidates


def candidates_from_screener(scr: dict) -> list[dict]:
    out = []
    docs = scr.get("documents", {})
    bse = (scr.get("identity") or {}).get("bse_code")
    for ar in docs.get("annual_reports", []):
        url = ar["url"]
        if "/AnnualReport//" in url:  # Screener drops the BSE code for suspended/delisted companies
            code = bse
            if not code:  # old-style names start with it: 5392070317.pdf -> 539207
                m = re.search(r"/AnnualReport//(\d{6})\d{4}\.pdf", url)
                code = m.group(1) if m else None
            if code:
                url = url.replace("/AnnualReport//", f"/AnnualReport/{code}/")
        out.append({"type": "annual_report", "period": ar.get("fy"), "title": ar["title"], "url": url, "source": "screener"})
    for c in docs.get("concalls", []):
        if c.get("transcript"):
            out.append({"type": "transcript", "period": c.get("quarter"), "title": f"Transcript {c['label']}", "url": c["transcript"], "source": "screener", "call_month": c["label"]})
        if c.get("ppt"):
            out.append({"type": "presentation", "period": c.get("quarter"), "title": f"Presentation {c['label']}", "url": c["ppt"], "source": "screener"})
    for r in docs.get("ratings", []):
        out.append({"type": "rating_rationale", "period": r.get("date"), "date": r.get("date"), "title": f"{r.get('agency') or ''} rating {r.get('date') or ''}".strip(), "url": r["url"], "source": "screener", "agency": r.get("agency")})
    # Screener's "Raw PDF" result links need a login, so quarterly results come from the company
    # site or the exchange (Chrome layer) instead.
    seen = set()
    for a in scr.get("announcements", []):
        if a["url"] in seen:
            continue
        seen.add(a["url"])
        out.append({"type": "announcement", "period": a.get("date"), "date": a.get("date"), "title": a["title"], "summary": a.get("summary"), "url": a["url"], "source": "screener"})
    return out


def _date_in_name(name: str) -> str | None:
    """'Completionofextinguishment16062026.pdf' -> '2026-06-16' (ddmmyyyy or ddmmyy)."""
    m = re.search(r"(?<!\d)(\d{2})(\d{2})(20\d{2}|\d{2})(?!\d)", name)
    if not m:
        return None
    d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    y = y + 2000 if y < 100 else y
    try:
        return dt.date(y, mo, d).isoformat()
    except ValueError:
        return None


def candidates_from_site(crawl: dict) -> list[dict]:
    out = []
    for p in crawl.get("pdfs", []):
        fname = urllib.parse.unquote(p["url"].rsplit("/", 1)[-1])
        t, ev = classify.guess_type(fname, p.get("context"))
        period, how = classify.guess_period(t, fname, p.get("context") or "")
        date = _date_in_name(fname)
        if not t and date:
            t, period, ev = "announcement", date, "dated filing on the company site"
        out.append({"type": t or "unknown", "period": period, "date": date, "title": (p.get("context") or fname)[:160], "url": p["url"],
                    "source": "company_site", "type_evidence": ev, "period_evidence": how})
    return out


def candidates_from_browser(items: list[dict]) -> list[dict]:
    """Items written by the Chrome layer: {url, title, date?, type?, period?, source}."""
    out = []
    for it in items:
        t = it.get("type") or classify.guess_type(it.get("title"), it.get("url"))[0] or "unknown"
        period = it.get("period") or classify.guess_period(t, it.get("title") or "", date=it.get("date"))[0]
        out.append({**it, "type": t, "period": period, "source": it.get("source") or "browser"})
    return out


# ------------------------------------------------------------------ selection


def _within(cand: dict, as_of: dt.date, years: int) -> bool:
    d = cand.get("date")
    if not d:
        return True
    try:
        dd = dt.date.fromisoformat(d[:10])
    except ValueError:
        return True
    return as_of - dt.timedelta(days=365 * years) <= dd <= as_of


def _period_end(period: str | None) -> dt.date | None:
    import re
    if not period:
        return None
    m = re.match(r"FY(\d{2})$", period)
    if m:
        return dt.date(2000 + int(m.group(1)), 3, 31)
    m = re.match(r"Q([1-4])FY(\d{2})$", period)
    if m:
        q, fy = int(m.group(1)), 2000 + int(m.group(2))
        return {1: dt.date(fy - 1, 6, 30), 2: dt.date(fy - 1, 9, 30), 3: dt.date(fy - 1, 12, 31), 4: dt.date(fy, 3, 31)}[q]
    try:
        return dt.date.fromisoformat(period[:10])
    except ValueError:
        return None


def select(cands: list[dict], as_of: str | None = None) -> list[dict]:
    """Pick the newest N per type (targets in sources.yaml), one per period, nothing after as_of.
    Period-based documents are published after their period ends; the filing lag is allowed
    for (results within ~60 days, annual reports within ~6 months)."""
    targets = config.get("sources", "targets") or {}
    today = dt.date.today()
    asof = dt.date.fromisoformat(as_of) if as_of else today
    backtest = asof < today
    # Typical filing lag after period end; in a backtest a document counts only once it would have been public.
    lag = {"annual_report": 200, "quarterly_result": 60, "transcript": 75, "presentation": 75, "shareholding": 25}
    chosen: list[dict] = []
    by_type: dict[str, list[dict]] = {}
    for c in cands:
        by_type.setdefault(c["type"], []).append(c)
    for t, items in by_type.items():
        if t in ("announcement", "rating_rationale"):
            keep = [c for c in items if _within(c, asof, 3)]
            keep.sort(key=lambda c: c.get("date") or "", reverse=True)
            n = (targets.get(t) or {}).get("target", 40 if t == "announcement" else 10)
            chosen.extend(keep[: max(n, 8)])
            continue
        if t == "unknown":
            continue
        if t in ("policy", "agm_notice", "drhp", "subsidiary_financials"):
            chosen.extend(items[:20])
            continue
        if t == "agm_transcript":
            chosen.extend(sorted(items, key=lambda c: c.get("period") or "", reverse=True)[:3])
            continue
        n = (targets.get(t) or {}).get("target", 8)
        groups: dict[str, list[dict]] = {}
        for c in items:
            p, end = c.get("period"), _period_end(c.get("period"))
            if not p or not end:
                continue
            visible_from = end + dt.timedelta(days=lag.get(t, 0)) if backtest else end
            if visible_from > asof:
                continue
            groups.setdefault(p, []).append(c)
        best = []
        for p, cs in groups.items():
            cs.sort(key=lambda c: 0 if c.get("source") == "company_site" else 1)  # company's own copy first
            best.append({**cs[0], "alternates": [c["url"] for c in cs[1:] if c["url"] != cs[0]["url"]]})
        best.sort(key=lambda c: fy_sort_key(c["period"]), reverse=True)
        chosen.extend(best[:n])
    return chosen


# ------------------------------------------------------------------ acquisition


def acquire(key: str, items: list[dict], run_dir: Path | None = None) -> dict:
    """Download each selected item (trying alternates), extract text, register in the index."""
    got, blocked, failed = [], [], []
    for it in items:
        doc_id = classify.doc_id_for(it["type"], it.get("period"), it.get("agency") or "")
        if it["type"] == "announcement":
            doc_id = classify.doc_id_for("announcement", it.get("date"), hashlib.sha1(it["url"].encode()).hexdigest()[:6])
        idx = load_index(key)
        if doc_id in idx and idx[doc_id].get("text_ok"):
            got.append(doc_id)
            continue
        urls = [it["url"]] + list(it.get("alternates") or [])
        ok, last = False, None
        for url in urls:
            try:
                is_pdf_hint = url.lower().split("?")[0].endswith(".pdf") or "AnnPdfOpen" in url or "AttachHis" in url or "AttachLive" in url
                if it["type"] == "rating_rationale" and not is_pdf_hint:
                    r = fetch.get(url, kind="pdf")
                    if not r.content.startswith(b"%PDF"):
                        r = _embedded_pdf(r) or r
                    if r.content.startswith(b"%PDF"):
                        dest = paths.raw_dir(key) / f"{doc_id}.pdf"
                        dest.write_bytes(r.content)
                        meta = pdf_pages.extract_pdf(key, doc_id, dest)
                        fmt = "pdf"
                    else:
                        dest = paths.raw_dir(key) / f"{doc_id}.html"
                        dest.write_bytes(r.content)
                        meta = pdf_pages.extract_html(key, doc_id, dest)
                        fmt = "html"
                    info = {"bytes": len(r.content), "sha256": hashlib.sha256(r.content).hexdigest()}
                else:
                    dest = paths.raw_dir(key) / f"{doc_id}.pdf"
                    info = fetch.download_pdf(url, dest)
                    meta = pdf_pages.extract_pdf(key, doc_id, dest)
                    fmt = "pdf"
                final_id = register(key, doc_id, {
                    "type": it["type"], "period": it.get("period"), "date": it.get("date"), "title": it.get("title"),
                    "summary": it.get("summary"), "url": url, "source": it.get("source"), "format": fmt,
                    "file": dest.name, "pages": meta["pages"], "ocr_pages": meta["ocr_pages"],
                    "text_ok": meta["chars"] > (1500 if fmt == "html" else 200) or bool(meta["ocr_pages"]), "fetched": dt.datetime.now().isoformat(timespec="seconds"),
                    **info,
                })
                got.append(final_id)
                ok = True
                log_event(run_dir, "doc_acquired", doc_id=final_id, url=url, pages=meta["pages"])
                break
            except fetch.FetchError as e:
                last = e
                continue
        if not ok:
            rec = {**{k: v for k, v in it.items() if k != "alternates"}, "doc_id": doc_id, "reason": last.reason if last else "unknown", "status": last.status if last else None}
            (blocked if last and last.reason in ("blocked", "not_pdf") else failed).append(rec)
            log_event(run_dir, "doc_blocked" if rec in blocked else "doc_failed", **rec)
    return {"acquired": got, "blocked": blocked, "failed": failed}


def _embedded_pdf(r: "fetch.Response") -> "fetch.Response | None":
    """Rating agencies often show the rationale in an iframe/embed on a public page. Fetch that
    embedded document the way a browser displays it. Never submits the page's forms."""
    soup = BeautifulSoup(r.text, "lxml")
    srcs = []
    for tag in soup.find_all(["iframe", "embed", "object"]):
        for attr in ("data-pdf-url", "src", "data"):
            if tag.get(attr):
                srcs.append(tag[attr])
    srcs += [a["href"] for a in soup.find_all("a", href=True) if re.search(r"\.pdf($|\?)|pdf", a["href"], re.I) and "Content/assets" not in a["href"]]
    for s in srcs[:4]:
        try:
            emb = fetch.get(urllib.parse.urljoin(r.url, s), kind="pdf")
        except fetch.FetchError:
            continue
        if emb.content.startswith(b"%PDF"):
            return emb
    return None


def ingest_inbox(key: str, run_dir: Path | None = None) -> dict:
    """Classify files dropped into inbox/ and move them into the index."""
    added, unclear = [], []
    for f in sorted(paths.inbox_dir(key).iterdir()):
        if f.name.startswith(".") or f.is_dir():
            continue
        raw = f.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        tmp_id = f"INBOX-{sha[:8]}"
        if raw.startswith(b"%PDF"):
            dest = paths.raw_dir(key) / f"{tmp_id}.pdf"
            shutil.copyfile(f, dest)
            meta = pdf_pages.extract_pdf(key, tmp_id, dest)
            fmt = "pdf"
        elif f.suffix.lower() in (".html", ".htm"):
            dest = paths.raw_dir(key) / f"{tmp_id}.html"
            shutil.copyfile(f, dest)
            meta = pdf_pages.extract_html(key, tmp_id, dest)
            fmt = "html"
        elif f.suffix.lower() in (".txt", ".md"):
            dest = paths.raw_dir(key) / f"{tmp_id}{f.suffix.lower()}"
            shutil.copyfile(f, dest)
            meta = pdf_pages.extract_text_file(key, tmp_id, dest)
            fmt = "text"
        else:
            unclear.append({"file": f.name, "reason": "unsupported format (use PDF, HTML, TXT or MD)"})
            continue
        first = " ".join(pdf_pages.read_page(key, tmp_id, p) for p in range(1, min(4, meta["pages"]) + 1))
        t, ev = classify.guess_type(f.name, first[:4000])
        period, how = classify.guess_period(t, f.name, first[:6000])
        doc_id = classify.doc_id_for(t or "unknown", period, "" if (t and period) else sha[:6])
        if doc_id != tmp_id:
            _rename_doc(key, tmp_id, doc_id, dest)
        final = register(key, doc_id, {"type": t or "unknown", "period": period, "title": f.name, "url": f"inbox:{f.name}",
                                       "source": "inbox", "format": fmt, "file": f"{doc_id}{dest.suffix}", "pages": meta["pages"],
                                       "ocr_pages": meta["ocr_pages"], "text_ok": meta["chars"] > 200 or bool(meta["ocr_pages"]),
                                       "sha256": sha, "type_evidence": ev, "period_evidence": how,
                                       "needs_label": not (t and period), "fetched": dt.datetime.now().isoformat(timespec="seconds")})
        (paths.inbox_dir(key) / ".ingested").mkdir(exist_ok=True)
        f.rename(paths.inbox_dir(key) / ".ingested" / f.name)
        (unclear if not (t and period) else added).append({"file": f.name, "doc_id": final, "type": t, "period": period})
        log_event(run_dir, "inbox_ingested", file=f.name, doc_id=final)
    return {"added": added, "needs_label": unclear}


def _rename_doc(key: str, old: str, new: str, raw_file: Path) -> None:
    raw_file.rename(raw_file.with_name(f"{new}{raw_file.suffix}"))
    old_t, new_t = paths.docs_dir(key) / "text" / old, paths.docs_dir(key) / "text" / new
    if new_t.exists():
        shutil.rmtree(new_t)
    old_t.rename(new_t)
    meta = read_json(new_t / "meta.json", {})
    meta["doc_id"] = new
    write_json(new_t / "meta.json", meta)


def relabel(key: str, doc_id: str, doc_type: str, period: str | None) -> str:
    idx = load_index(key)
    rec = idx.pop(doc_id, None)
    if not rec:
        raise SystemExit(f"{doc_id} not in index")
    save_index(key, idx)
    new_id = classify.doc_id_for(doc_type, period)
    raw = paths.raw_dir(key) / rec["file"]
    if new_id != doc_id:
        _rename_doc(key, doc_id, new_id, raw)
    rec.update({"type": doc_type, "period": period, "needs_label": False, "file": f"{new_id}{raw.suffix}"})
    return register(key, new_id, rec)
