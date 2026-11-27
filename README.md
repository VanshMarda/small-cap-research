# india-smallcap-research

A Claude Code Skill that researches an Indian listed small-cap company from its name or ticker
and returns an evidence-backed **BUY / WATCHLIST / PASS / AVOID** verdict.

- **Collects** annual reports, quarterly results, call transcripts, presentations, shareholding,
  credit-rating rationales and exchange filings (Screener public pages, the company website, and
  BSE/NSE pages through Claude in Chrome).
- **Computes** a 10-year financial spine and every ratio in code, checked against the annual reports.
- **Analyses** in validated stages: industry, business model, returns, forensic accounting, balance
  sheet and capital allocation, governance, say-do, transcripts, moat, risk and pre-mortem,
  driver-based growth scenarios, valuation.
- **Decides** with gates in code (KILL flags → AVOID, red flags, quality floor, price test,
  pre-mortem); the model can only downgrade.
- **Guards against hallucination**: every claim cites a page or a computed number; quotes are
  fuzzy-matched against the page; numbers are re-checked against the computed values.
- **Token economy**: early stop when gates already settle the verdict (`--full` to override),
  compact per-stage input packs (`isr pack`), Sonnet for mechanical stages and Opus for judgment
  (`config/models.yaml`), and a Chrome layer that reads links rather than whole pages.
- Quarterly `review`, `compare`, `triage`, `status`, and point-in-time `backtest` modes.

Version 1 covers non-financial companies; banks, NBFCs, insurers and other financials stop at the
sector gate.

## Install

```bash
git clone <this repo> ~/.claude/skills/india-smallcap-research
```
Needs `uv`, poppler (`pdftotext`) and `tesseract`. Python dependencies are declared inline and
fetched by `uv` on first run. Research data is written to `~/stock-research`
(override with `SMALLCAP_RESEARCH_DIR`).

## Use (in Claude Code)

```
/india-smallcap-research <company name or ticker>
/india-smallcap-research review <ticker>
/india-smallcap-research compare <t1> <t2>
```

Set your hurdle rate, drawdown limit and position bands in `config/policy.yaml`.
Thresholds live in `config/thresholds.yaml`; see `references/calibration-log.md` for how they were
checked against historical cases.

## Tests

```bash
uv run --with pytest --with pyyaml --with httpx --with beautifulsoup4 --with lxml --with jsonschema --with rapidfuzz pytest tests -q
```

Research output from this Skill is not investment advice.
