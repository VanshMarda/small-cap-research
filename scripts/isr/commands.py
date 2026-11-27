"""Every `isr` subcommand. Each returns a dict that the CLI prints as JSON."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Callable

from . import config, paths
from .util import read_json, write_json

REGISTRY: dict[str, tuple[Callable, Callable, str]] = {}


def command(name: str, help_text: str):
    def deco(configure: Callable):
        def wrap(fn: Callable):
            REGISTRY[name] = (fn, configure, help_text)
            return fn
        return wrap
    return deco


def _key(p):
    p.add_argument("key", help="company key (NSE symbol or BSE code, as resolved)")


def _key_run(p):
    _key(p)
    p.add_argument("--run", help="run id (default: the active run)")


# ------------------------------------------------------------------ setup


@command("resolve", "Resolve a company name or ticker to one listed company (stage 0.1)")(lambda p: (p.add_argument("query", nargs="+"), p.add_argument("--refresh", action="store_true")))
def cmd_resolve(a):
    from . import resolve
    res = resolve.resolve(" ".join(a.query))
    if res["status"] == "resolved" and a.refresh:
        res["company"] = resolve.load_identity(res["company"]["slug"], refresh=True)
    return res


@command("pick", "Use a specific Screener slug after an ambiguous resolve")(lambda p: p.add_argument("slug"))
def cmd_pick(a):
    from . import resolve
    return {"status": "resolved", "company": resolve.load_identity(a.slug, refresh=True)}


@command("gate", "Sector gate: is this company in scope? (stage 0.2)")(_key)
def cmd_gate(a):
    from . import sector_gate
    res = sector_gate.check_key(a.key)
    if (paths.company_dir(a.key) / "active_run").exists():
        write_json(paths.run_dir(a.key) / "data" / "gate.json", res)
    return res


@command("new-run", "Start a new immutable run folder and make it active")(lambda p: (_key(p), p.add_argument("--mode", default="research", choices=["research", "review", "triage", "backtest"]), p.add_argument("--as-of", help="YYYY-MM-DD point-in-time (backtests)")))
def cmd_new_run(a):
    run_id = paths.new_run(a.key, a.mode, a.as_of)
    rd = paths.run_dir(a.key, run_id)
    meta = read_json(rd / "run.json")
    meta.update({"framework_version": config.framework_version(), "config_hash": config.config_hash()})
    write_json(rd / "run.json", meta)
    return {"run_id": run_id, "run_dir": str(rd)}


# ------------------------------------------------------------------ collection


@command("collect", "Scripted collection: Screener data + company website + downloads (stage 0.3)")(lambda p: (_key_run(p), p.add_argument("--no-site", action="store_true")))
def cmd_collect(a):
    from .collect import run_collect
    return run_collect.collect(a.key, a.run, site=not a.no_site)


@command("add-urls", "Download filings listed by the Chrome layer (JSON list of {url,title,date,type?,period?,source})")(lambda p: (_key_run(p), p.add_argument("--file", required=True)))
def cmd_add_urls(a):
    from .collect import run_collect
    items = json.loads(Path(a.file).read_text())
    return run_collect.download_urls(a.key, items, a.run)


@command("inbox", "Ingest files dropped into the company's inbox/ folder")(_key_run)
def cmd_inbox(a):
    from .collect import docs, run_collect
    rd = paths.run_dir(a.key, a.run)
    res = docs.ingest_inbox(a.key, rd)
    m = run_collect.build_manifest(a.key, rd)
    return {**res, "coverage": m["coverage"], "inbox_path": str(paths.inbox_dir(a.key))}


@command("label", "Set a document's type and period by hand (after an unclear inbox file)")(lambda p: (_key(p), p.add_argument("doc_id"), p.add_argument("--type", required=True), p.add_argument("--period")))
def cmd_label(a):
    from .collect import docs
    return {"doc_id": docs.relabel(a.key, a.doc_id, a.type, a.period)}


@command("note-flag", "Record a run-level fact such as no_calls_held or unrated (affects coverage minimums)")(lambda p: (_key_run(p), p.add_argument("flag", choices=["no_calls_held", "unrated"]), p.add_argument("--evidence", required=True)))
def cmd_note_flag(a):
    from .collect import run_collect
    rd = paths.run_dir(a.key, a.run)
    m = read_json(rd / "data" / "manifest.json", {})
    m[a.flag] = {"value": True, "evidence": a.evidence}
    write_json(rd / "data" / "manifest.json", m)
    return {"coverage": run_collect.build_manifest(a.key, rd)["coverage"]}


@command("coverage", "Document coverage vs targets, blocked downloads, pages that need the browser")(_key_run)
def cmd_coverage(a):
    from .collect import run_collect
    rd = paths.run_dir(a.key, a.run)
    m = run_collect.build_manifest(a.key, rd)
    return {"coverage": m["coverage"], "blocked": [{k: b.get(k) for k in ("type", "period", "title", "url", "reason")} for b in m.get("blocked", [])],
            "needs_browser": m.get("needs_browser", []), "inbox_path": str(paths.inbox_dir(a.key))}


@command("docs", "List documents in the run manifest")(lambda p: (_key_run(p), p.add_argument("--type")))
def cmd_docs(a):
    rd = paths.run_dir(a.key, a.run)
    m = read_json(rd / "data" / "manifest.json", {})
    rows = [d for d in m.get("docs", []) if not a.type or d["type"] == a.type]
    return {"count": len(rows), "docs": [{k: d.get(k) for k in ("doc_id", "type", "period", "date", "pages", "title")} for d in rows]}


# ------------------------------------------------------------------ reading


@command("search", "Search document pages (terms ANDed; \"phrases\"; re:regex)")(lambda p: (_key(p), p.add_argument("query"), p.add_argument("--type", action="append"), p.add_argument("--doc", action="append"), p.add_argument("--any", action="store_true"), p.add_argument("--limit", type=int, default=20)))
def cmd_search(a):
    from .extract import search
    return {"hits": search.search(a.key, a.query, a.type, a.doc, a.any, a.limit)}


@command("sections", "Map annual-report sections to pages")(lambda p: (_key(p), p.add_argument("doc_id")))
def cmd_sections(a):
    from .extract import sections
    return sections.map_sections(a.key, a.doc_id)


@command("page", "Print one page's text (path also returned for the Read tool)")(lambda p: (_key(p), p.add_argument("doc_id"), p.add_argument("page", type=int)))
def cmd_page(a):
    from .extract import pdf_pages
    f = paths.docs_dir(a.key) / "text" / a.doc_id / f"page_{a.page:04d}.txt"
    return {"path": str(f), "text": pdf_pages.read_page(a.key, a.doc_id, a.page)}


# ------------------------------------------------------------------ status


@command("paths", "Show where this company's files are")(_key)
def cmd_paths(a):
    return {"company_dir": str(paths.company_dir(a.key)), "inbox": str(paths.inbox_dir(a.key)),
            "active_run": (paths.company_dir(a.key) / "active_run").read_text().strip() if (paths.company_dir(a.key) / "active_run").exists() else None,
            "skill_root": str(paths.SKILL_ROOT)}


# ------------------------------------------------------------------ numbers


@command("spine", "Build the financial spine from Screener + transcribed annual-report statements (stage 0.6)")(_key_run)
def cmd_spine(a):
    from .spine import build
    return build.build(a.key, a.run)


@command("reconcile", "Check transcribed annual-report statements: identities and agreement with Screener")(_key_run)
def cmd_reconcile(a):
    from .spine import reconcile
    return reconcile.run(a.key, a.run)


@command("metrics", "Compute every ratio from the spine into data/metrics.json")(_key_run)
def cmd_metrics(a):
    from .analysis import metrics
    return metrics.run(a.key, a.run)


@command("forensics", "Run the scripted red-flag checks into data/forensics.json")(_key_run)
def cmd_forensics(a):
    from .analysis import forensics
    return forensics.run(a.key, a.run)


# ------------------------------------------------------------------ cards


@command("validate-card", "Validate cards/<stage>.json: schema, citations, numbers, quotes, flags")(lambda p: (_key_run(p), p.add_argument("stage")))
def cmd_validate_card(a):
    from .cards import validate
    res = validate.validate(a.key, a.stage, a.run)
    return {"valid": res.pop("ok"), **res}


@command("card-template", "Print an empty card envelope for a stage, pre-filled with run metadata and scripted flags")(lambda p: (_key_run(p), p.add_argument("stage")))
def cmd_card_template(a):
    from .cards import validate
    rd = paths.run_dir(a.key, a.run)
    meta = read_json(rd / "run.json")
    spine = read_json(rd / "data" / "spine.json", {}) or {}
    scripted = [f for f in (read_json(rd / "data" / "forensics.json", {}) or {}).get("flags", []) if f.get("card") == a.stage]
    tpl = {"stage": a.stage, "company": a.key, "run_id": meta["run_id"], "as_of": meta.get("as_of"),
           "framework_version": config.framework_version(),
           "basis": {"statements": spine.get("basis", "consolidated"), "unit": "INR crore", "periods": spine.get("years", [])[-5:]},
           "key_metrics": [], "findings": [], "flags": scripted, "score": None, "unexplained": [], "data_gaps": [],
           "confidence": {"level": "MEDIUM", "reason": ""},
           "payload": {k: None for k in validate.REQUIRED_PAYLOAD.get(a.stage, [])}}
    return {"template": tpl, "write_to": str(rd / "cards" / f"{a.stage}.json")}


# ------------------------------------------------------------------ future, price, decision


@command("project", "Growth scenarios from data/assumptions.json into data/projections.json (P5.2)")(_key_run)
def cmd_project(a):
    from .analysis import project
    return project.run(a.key, a.run)


@command("valuation", "Valuation, returns, reverse DCF, entry price, liquidity into data/valuation.json (P5.3)")(_key_run)
def cmd_valuation(a):
    from .analysis import valuation
    return valuation.run(a.key, a.run)


@command("decide", "Apply the gates and write data/decision.json (re-run after P6.1 to apply a downgrade)")(_key_run)
def cmd_decide(a):
    from .analysis import decide
    return decide.run(a.key, a.run)


@command("checkpoint", "Between stage groups: does a KILL or >= 2 RED already settle the verdict? (early stop)")(lambda p: (_key_run(p), p.add_argument("--full", action="store_true", help="never stop early")))
def cmd_checkpoint(a):
    from .analysis import decide
    return decide.checkpoint(a.key, a.run, a.full)


@command("pack", "Write a compact input pack for one stage: its metrics, flags, catalogue rows and the relevant AR pages")(lambda p: (_key_run(p), p.add_argument("stage"), p.add_argument("--max-chars", type=int, help="size cap (default 60000; 90000 for P2.2 and P3.1)")))
def cmd_pack(a):
    from .extract import pack
    return pack.build(a.key, a.stage, a.run, a.max_chars)


@command("report", "Render report.md from data and cards, and update the registry")(_key_run)
def cmd_report(a):
    from .ops import registry
    from .report import render
    out = render.render(a.key, a.run)
    row = registry.update(a.key, a.run)
    return {"report": str(out), "verdict": row.get("verdict"), "next_review": row.get("next_review")}


# ------------------------------------------------------------------ operations


@command("status", "All researched companies, verdicts, and reviews that are due")(lambda p: None)
def cmd_status(a):
    from .ops import registry
    return registry.status()


@command("compare", "Compare researched companies side by side")(lambda p: p.add_argument("keys", nargs="+"))
def cmd_compare(a):
    from .ops import compare
    return compare.compare(a.keys)


@command("review-diff", "What changed since the previous decided run (quarterly review)")(lambda p: (_key_run(p), p.add_argument("--against")))
def cmd_review_diff(a):
    from .ops import review_diff
    return review_diff.diff(a.key, a.run, a.against)


@command("carry-cards", "Copy cards from the previous decided run into the active run (review mode, for stages not re-run)")(lambda p: (_key_run(p), p.add_argument("--from-run"), p.add_argument("stages", nargs="+")))
def cmd_carry_cards(a):
    import shutil
    from .ops import review_diff
    cur = paths.run_dir(a.key, a.run)
    src = paths.run_dir(a.key, a.from_run or review_diff._prev_run(a.key, cur.name))
    copied = []
    for st in a.stages:
        for suffix in (".json", ".md"):
            f = src / "cards" / f"{st}{suffix}"
            if f.exists():
                shutil.copyfile(f, cur / "cards" / f.name)
                copied.append(f.name)
        c = read_json(cur / "cards" / f"{st}.json")
        if c:
            c["run_id"], c["carried_from"] = cur.name, src.name
            write_json(cur / "cards" / f"{st}.json", c)
    return {"from": src.name, "copied": copied}


# ------------------------------------------------------------------ outside evidence


@command("peers", "Fetch chosen peers' Screener numbers into data/peers.json (cite S:peers.<SLUG>.<metric>)")(lambda p: (_key_run(p), p.add_argument("slugs", nargs="+")))
def cmd_peers(a):
    from .collect import peers_capture
    return peers_capture.peers(a.key, a.slugs, a.run)


@command("capture", "Save a web page as a citable document WEB-nnnn (fetch by URL, or --text-file with text you obtained)")(lambda p: (_key(p), p.add_argument("--url", required=True), p.add_argument("--title"), p.add_argument("--text-file")))
def cmd_capture(a):
    from .collect import peers_capture
    return peers_capture.capture(a.key, a.url, a.title, a.text_file)


# ------------------------------------------------------------------ calibration


@command("backtest", "Point-in-time scripted check: Screener data as of a date -> spine, metrics, forensic flags, scripted gates")(lambda p: (_key(p), p.add_argument("--as-of", required=True)))
def cmd_backtest(a):
    from .analysis import forensics, metrics
    from .collect import run_collect
    from .spine import build
    run_id = paths.new_run(a.key, "backtest", a.as_of)
    rd = paths.run_dir(a.key, run_id)
    run_collect.pull_screener(a.key, rd)
    build.build(a.key, run_id)
    metrics.run(a.key, run_id)
    f = forensics.run(a.key, run_id)
    m = read_json(rd / "data" / "metrics.json")
    sm = m["summary"]
    q = config.load("thresholds")["quality_floor"]
    unknown = lambda k: sm.get(k) is None  # noqa: E731  (not enough visible years: report, do not fail)
    gates = {
        "Q2 returns": None if unknown("roce_pretax_5y_avg") else sm.get("roce_pretax_5y_avg") is not None and (sm["roce_pretax_5y_avg"] >= q["roce_5y_avg_min"] or (sm["roce_pretax_5y_avg"] >= q["roce_5y_avg_alt_min"] and (sm.get("incremental_roce_3y") or 0) >= q["incremental_roce_3y_alt_min"])),
        "Q3 cash conversion": None if unknown("cfo_to_ebitda_5y") else sm["cfo_to_ebitda_5y"] >= q["cfo_to_ebitda_5y_min"],
        "Q5 balance sheet": (sm.get("net_debt_to_ebitda_latest") is None or sm["net_debt_to_ebitda_latest"] <= q["net_debt_to_ebitda_max"]) and (sm.get("interest_cover_3y_min") is None or sm["interest_cover_3y_min"] >= q["interest_cover_min"] or (sm.get("net_debt_to_ebitda_latest") or 0) <= 0),
    }
    kills = [x["id"] for x in f["flags"] if x["severity"] == "KILL"]
    reds = [x["id"] for x in f["flags"] if x["severity"] == "RED"]
    failed = [g for g, ok in gates.items() if ok is False]
    scripted = "AVOID" if kills else ("PASS" if len(reds) >= 2 or failed else ("WATCHLIST-cap" if reds else "PROCEED"))
    if scripted == "PROCEED" and any(ok is None for ok in gates.values()):
        scripted = "PROCEED (some gates unknown: too few visible years)"
    keys = ("revenue_cagr_5y", "roce_pretax_5y_avg", "cfo_to_ebitda_5y", "cfo_cum_5y", "pat_cum_5y", "debtor_days_change_3y",
            "receivables_vs_sales_growth_3y", "other_income_share_pbt_3y", "net_debt_to_ebitda_latest", "interest_cover_3y_min",
            "share_count_cagr_5y", "accruals_ratio_3y_avg", "effective_tax_rate_3y", "cash_to_assets_latest", "yield_on_cash_latest")
    out = {"run_id": run_id, "as_of": a.as_of, "years_visible": m["years"], "scripted_outcome": scripted,
           "flags": [{k: x[k] for k in ("id", "severity", "value")} for x in f["flags"]], "gates": gates,
           "metrics": {k: sm.get(k) for k in keys}, "market": sm.get("market")}
    write_json(rd / "data" / "backtest.json", out)
    return out
