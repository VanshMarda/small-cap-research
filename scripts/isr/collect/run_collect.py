"""Stage 0.3: scripted collection for one run.

1. Screener: both statement bases, breakdown rows, price/PE/EV history, segments,
   announcements, industry peers -> data/screener.json
2. Company website crawl -> data/site_crawl.json
3. Candidates -> selection -> download -> data/manifest.json
Anything a script cannot fetch is written to data/blocked.json; JS-only IR pages to
needs_browser. The Chrome layer (modules/browser-collect.md) works from those two lists.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from .. import config, fetch, paths
from ..util import log_event, read_json, write_json
from . import company_site, docs, screener

CHART_QUERIES = {
    "pe": "Price to Earning-Median PE-EPS",
    "ev_ebitda": "EV Multiple-Median EV Multiple-EBITDA",
    "pb": "Price to book value-Median PBV-Book value",
    "mcap_sales": "Market Cap to Sales-Median Market Cap to Sales-Sales",
}


def pull_screener(key: str, rd: Path) -> dict:
    ident = read_json(paths.company_dir(key) / "company.json")
    sid, slug = ident["screener_id"], ident["slug"]
    out: dict = {"fetched": dt.datetime.now().isoformat(timespec="seconds"), "identity": ident, "tables": {}}
    pages = {}
    for basis, cons in (("consolidated", True), ("standalone", False)):
        try:
            pages[basis] = screener.company_page(slug, consolidated=cons)
            t = screener.all_tables(pages[basis])
            # Screener shows standalone on the consolidated URL when no consolidated accounts exist.
            pl_note = ((t.get("profit_loss") or {}).get("basis_note") or "")
            if cons and "Consolidated" not in pl_note:
                out["tables"]["consolidated"] = None
                continue
            out["tables"][basis] = t
        except fetch.FetchError as e:
            out["tables"][basis] = {"_error": str(e)}
    main = "consolidated" if out["tables"].get("consolidated") else "standalone"
    out["primary_basis"] = main
    # Price and market cap as of this run (company.json keeps the ratios from the day the company
    # was first resolved). The consolidated URL of a standalone-only company shows them empty.
    for b in (main, "standalone", "consolidated"):
        tr = screener.parse_top_ratios(screener._soup(pages[b])) if pages.get(b) else {}
        if tr.get("current_price"):
            ident = {**ident, "top_ratios": tr}
            out["identity"] = ident
            break
    out["documents"] = screener.parse_documents(pages.get(main) or pages.get("standalone") or "")
    out["schedules"] = screener.all_schedules(sid, consolidated=(main == "consolidated"))
    out["charts"] = {"price_volume_1y": _safe(lambda: screener.chart(sid, "Price-DMA50-DMA200-Volume", days=365, consolidated=(main == "consolidated")))}
    asof = (read_json(rd / "run.json") or {}).get("as_of")
    if asof and asof < dt.date.today().isoformat():  # backtest: price history back past the as-of date
        days = (dt.date.today() - dt.date.fromisoformat(asof)).days + 400
        out["charts"]["price_volume_hist"] = _safe(lambda: screener.chart(sid, "Price-DMA50-DMA200-Volume", days=days, consolidated=(main == "consolidated")))
        out["charts"]["pe"] = _safe(lambda: screener.chart(sid, "Price to Earning-Median PE-EPS", days=days + 3652, consolidated=(main == "consolidated")))
    for k, q in CHART_QUERIES.items():
        out["charts"][k] = _safe(lambda q=q: screener.chart(sid, q, consolidated=(main == "consolidated")))
    out["segments"] = {"product": _safe(lambda: screener.segments(sid, "profit-loss", "1")),
                       "geography": _safe(lambda: screener.segments(sid, "profit-loss", "2"))}
    ann = []
    for which in ("important", "recent"):
        ann.extend(_safe(lambda w=which: screener.announcements(sid, w)) or [])
    out["announcements"] = ann
    industry = next((c for c in reversed(ident.get("classification", [])) if c.get("path")), None)
    out["industry_peers"] = _safe(lambda: screener.industry_peers(industry["path"])) if industry else []
    write_json(rd / "data" / "screener.json", out)
    log_event(rd, "screener_pulled", basis=main, docs={k: len(v) for k, v in out["documents"].items()})
    return out


def _safe(fn):
    try:
        return fn()
    except Exception as e:
        return {"_error": f"{type(e).__name__}: {e}"}


def collect(key: str, run_id: str | None = None, site: bool = True) -> dict:
    rd = paths.run_dir(key, run_id)
    meta = read_json(rd / "run.json")
    ident = read_json(paths.company_dir(key) / "company.json")
    scr = pull_screener(key, rd)
    cands = docs.candidates_from_screener(scr)
    crawl = {"pdfs": [], "needs_browser": [], "skipped": True}
    if site and ident.get("website"):
        crawl = _safe(lambda: company_site.crawl(ident["website"], ident.get("name")))
        if "_error" in crawl:
            crawl = {"pdfs": [], "needs_browser": [ident["website"]], "error": crawl["_error"]}
        write_json(rd / "data" / "site_crawl.json", crawl)
        cands += docs.candidates_from_site(crawl)
    browser_file = rd / "data" / "browser_urls.json"
    if browser_file.exists():
        cands += docs.candidates_from_browser(read_json(browser_file, []))
    write_json(rd / "data" / "doc_candidates.json", cands)
    chosen = docs.select(cands, meta.get("as_of"))
    result = docs.acquire(key, chosen, rd)
    inbox = docs.ingest_inbox(key, rd)
    write_json(rd / "data" / "blocked.json", result["blocked"])
    manifest = build_manifest(key, rd, extra={"failed": result["failed"], "needs_browser": crawl.get("needs_browser", []),
                                              "inbox_needs_label": inbox["needs_label"]})
    return {"run_id": rd.name, "candidates": len(cands), "selected": len(chosen), "acquired": len(result["acquired"]),
            "blocked": len(result["blocked"]), "failed": len(result["failed"]), "needs_browser": crawl.get("needs_browser", []),
            "coverage": manifest["coverage"]}


def download_urls(key: str, items: list[dict], run_id: str | None = None) -> dict:
    """Used after the Chrome layer has listed filings: merge, select, download."""
    rd = paths.run_dir(key, run_id)
    meta = read_json(rd / "run.json")
    existing = read_json(rd / "data" / "browser_urls.json", [])
    seen = {i["url"] for i in existing}
    existing += [i for i in items if i.get("url") and i["url"] not in seen]
    write_json(rd / "data" / "browser_urls.json", existing)
    chosen = docs.select(docs.candidates_from_browser(items), meta.get("as_of"))
    result = docs.acquire(key, chosen, rd)
    blocked = read_json(rd / "data" / "blocked.json", [])
    acquired_urls = {docs.load_index(key)[d]["url"] for d in result["acquired"] if d in docs.load_index(key)}
    blocked = [b for b in blocked if b["url"] not in acquired_urls] + result["blocked"]
    write_json(rd / "data" / "blocked.json", blocked)
    manifest = build_manifest(key, rd)
    return {"acquired": len(result["acquired"]), "blocked": len(result["blocked"]), "failed": len(result["failed"]), "coverage": manifest["coverage"]}


def build_manifest(key: str, rd: Path, extra: dict | None = None) -> dict:
    """The run's view of the document index, plus coverage against the targets."""
    meta = read_json(rd / "run.json")
    asof = meta.get("as_of")
    idx = docs.load_index(key)
    selected = []
    for doc_id, r in idx.items():
        if not r.get("text_ok"):
            continue
        d = r.get("date") or (docs._period_end(r.get("period")).isoformat() if docs._period_end(r.get("period")) else None)
        if asof and d and d > asof:
            continue
        selected.append({k: r.get(k) for k in ("doc_id", "type", "period", "date", "title", "pages", "ocr_pages", "source", "url", "format")})
    old = read_json(rd / "data" / "manifest.json", {})
    manifest = {
        "run_id": rd.name, "as_of": asof, "company": key,
        "framework_version": config.framework_version(), "config_hash": config.config_hash(),
        "docs": sorted(selected, key=lambda r: (r["type"], r.get("period") or "")),
        "blocked": read_json(rd / "data" / "blocked.json", []),
        **{k: v for k, v in old.items() if k in ("failed", "needs_browser", "inbox_needs_label", "no_calls_held", "unrated")},
        **(extra or {}),
    }
    manifest["coverage"] = coverage(manifest, read_json(rd / "data" / "screener.json", {}))
    write_json(rd / "data" / "manifest.json", manifest)
    return manifest


def coverage(manifest: dict, scr: dict) -> dict:
    targets = config.get("sources", "targets") or {}
    counts: dict[str, int] = {}
    for d in manifest["docs"]:
        counts[d["type"]] = counts.get(d["type"], 0) + 1
    shp = ((scr.get("tables", {}).get(scr.get("primary_basis") or "standalone") or {}).get("shareholding") or {}).get("quarterly") or {}
    counts["shareholding"] = max(counts.get("shareholding", 0), len(shp.get("periods", [])))
    pl = (scr.get("tables", {}).get(scr.get("primary_basis") or "standalone") or {}).get("profit_loss") or {}
    years = len([p for p in pl.get("periods", []) if p.startswith("FY")])
    rows = {}
    for t, spec in targets.items():
        have = counts.get(t, 0)
        minimum = spec.get("minimum", 0)
        if t == "transcript" and manifest.get("no_calls_held"):
            minimum = 0
        if t == "rating_rationale" and manifest.get("unrated"):
            minimum = 0
        rows[t] = {"have": have, "target": spec.get("target"), "minimum": minimum, "ok": have >= minimum}
    rows["screener_annual_years"] = {"have": years, "target": 10, "minimum": 5, "ok": years >= 5}
    missing = [f"{t}: have {r['have']}, need at least {r['minimum']}" for t, r in rows.items() if not r["ok"]]
    return {"by_type": rows, "sufficient": not missing, "missing": missing}
