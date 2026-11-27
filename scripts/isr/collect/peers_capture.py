"""Two helpers that turn outside information into citable evidence.

peers:   fetch chosen peers' Screener pages and compute a comparable table into data/peers.json
         (cited as S:peers.<SLUG>.<metric>). Peers get numbers, not full research.
capture: save a web page (fetched by script, or text the agent obtained with WebFetch / the
         browser) as a document WEB-nnnn so it can be cited as D:WEB-nnnn#p1.
"""
from __future__ import annotations

import datetime as dt
import hashlib
from pathlib import Path

from .. import fetch, paths
from ..extract import pdf_pages
from ..util import read_json, write_json
from . import docs, screener


def _cagr(a, b, n):
    if not a or not b or a <= 0 or b <= 0:
        return None
    return round((b / a) ** (1 / n) - 1, 4)


def peers(key: str, slugs: list[str], run_id: str | None = None) -> dict:
    rd = paths.run_dir(key, run_id)
    out = read_json(rd / "data" / "peers.json", {}) or {}
    for slug in slugs:
        page = screener.company_page(slug, consolidated=True)
        ident = screener.parse_identity(page)
        if ident.get("basis") != "consolidated":
            page = screener.company_page(slug, consolidated=False)
            ident = screener.parse_identity(page)
        t = screener.all_tables(page)
        pl, bs, ratios = t.get("profit_loss") or {}, t.get("balance_sheet") or {}, t.get("ratios") or {}

        def series(tab, label):
            vals = dict(zip(tab.get("periods", []), (tab.get("rows") or {}).get(label, [])))
            return {k: v for k, v in vals.items() if k.startswith("FY") and v is not None}
        sales, op = series(pl, "Sales") or series(pl, "Revenue"), series(pl, "Operating Profit")
        ys = sorted(sales)
        last = ys[-1] if ys else None
        borrow = series(bs, "Borrowings")
        tr = ident.get("top_ratios") or {}
        out[slug.upper()] = {
            "name": ident.get("name"), "url": f"https://www.screener.in/company/{slug}/", "basis": ident.get("basis"), "year": last,
            "revenue_cr": sales.get(last), "rev_cagr_5y": _cagr(sales.get(ys[-6]) if len(ys) > 5 else None, sales.get(last), 5),
            "ebitda_margin": round(op[last] / sales[last], 4) if last in op and sales.get(last) else None,
            "roce": (series(ratios, "ROCE %").get(last) or 0) / 100 or None,
            "debtor_days": series(ratios, "Debtor Days").get(last), "inventory_days": series(ratios, "Inventory Days").get(last),
            "borrowings_cr": borrow.get(last), "ebitda_cr": op.get(last),
            "nd_to_ebitda_gross": round(borrow[last] / op[last], 2) if last in borrow and op.get(last) else None,
            "pe": tr.get("stock_p_e"), "market_cap_cr": tr.get("market_cap"), "fetched": dt.date.today().isoformat(),
        }
    write_json(rd / "data" / "peers.json", out)
    return {"peers": list(out), "file": str(rd / "data" / "peers.json")}


CHALLENGE = ("verify you are human", "are you a robot", "captcha", "just a moment", "checking your browser",
             "enable javascript and cookies", "access denied", "attention required", "request blocked", "cf-chl")


def _is_challenge(text: str, chars: int) -> bool:
    low = (text or "").lower()
    return chars < 4000 and any(c in low for c in CHALLENGE)


def capture(key: str, url: str, title: str | None = None, text_file: str | None = None) -> dict:
    idx = docs.load_index(key)
    n = 1 + max([int(k.split("-")[1]) for k in idx if k.startswith("WEB-") and k.split("-")[1].isdigit()] or [0])
    doc_id = f"WEB-{n:04d}"
    if text_file:
        src = Path(text_file)
        body = src.read_bytes()
        dest = paths.web_dir(key) / f"{doc_id}{src.suffix or '.md'}"
        dest.write_bytes(body)
        meta = pdf_pages.extract_text_file(key, doc_id, dest)
        fmt = "text"
    else:
        r = fetch.get(url)
        body = r.content
        if body.startswith(b"%PDF"):
            dest = paths.web_dir(key) / f"{doc_id}.pdf"
            dest.write_bytes(body)
            meta = pdf_pages.extract_pdf(key, doc_id, dest)
            fmt = "pdf"
        else:
            dest = paths.web_dir(key) / f"{doc_id}.html"
            dest.write_bytes(body)
            meta = pdf_pages.extract_html(key, doc_id, dest)
            fmt = "html"
    text = pdf_pages.read_page(key, doc_id, 1)
    if _is_challenge(text, meta["chars"]):
        import shutil
        shutil.rmtree(paths.docs_dir(key) / "text" / doc_id, ignore_errors=True)
        dest.unlink(missing_ok=True)
        raise SystemExit(f"{url} returned a bot-check or access-denied page, not content. Do not cite it. "
                         "If you can read the page another way (WebFetch, the browser), save that text with --text-file.")
    final = docs.register(key, doc_id, {"type": "web", "period": dt.date.today().isoformat(), "date": dt.date.today().isoformat(),
                                        "title": title or url, "url": url, "source": "web", "format": fmt, "file": f"../web/{dest.name}",
                                        "pages": meta["pages"], "ocr_pages": meta["ocr_pages"], "text_ok": meta["chars"] > 50,
                                        "sha256": hashlib.sha256(body).hexdigest(), "fetched": dt.datetime.now().isoformat(timespec="seconds")})
    return {"doc_id": final, "cite_as": f"D:{final}#p1", "chars": meta["chars"]}
