# Metric definitions (what `scripts/isr/analysis/metrics.py` computes)

All values ₹ crore, Indian FY, consolidated unless the spine basis is standalone. "avg" = average
of the year-end and previous year-end balance. Cite per-year values as `S:metrics.<name>.<FY>`
and summaries as `S:metrics.<name>`.

## Spine lines (from Screener, overlaid by annual-report transcription where available)
- `revenue` = revenue from operations. `ebitda` = Screener "Operating Profit" = revenue − operating
  expenses, **excluding other income**. `other_income` includes treasury income and one-offs.
- `pbt`, `net_profit` (consolidated PAT incl. minority), `eps` (Screener, restated for bonus/split).
- `borrowings` includes lease liabilities (as Screener reports it). `cash` = cash equivalents.
- Schedules: `trade_receivables`, `inventories`, `trade_payables`, `gross_block`, `capex_outflow`
  (negative = cash out), `interest_paid`, `dividends_paid`, `equity_raised`, `taxes_paid`, …

## Per-year metrics
| Metric | Formula |
|---|---|
| `revenue_growth` | revenue / previous revenue − 1 |
| `ebitda_margin`, `pat_margin` | ebitda / revenue ; net_profit / revenue |
| `gross_margin` | 1 − (materials + purchases of stock-in-trade + change in inventories) / revenue (needs AR lines) ; `gross_margin_approx` = 1 − Screener material cost % |
| `ebit` | pbt + interest |
| `capital_employed` | equity capital + reserves + borrowings |
| `roce_pretax` | ebit / avg capital employed |
| `operating_capital` | net block + CWIP + inventories + receivables − payables − advances from customers (excludes cash and investments) |
| `return_on_operating_capital` | (ebitda − depreciation) / avg operating capital |
| `roe` | net_profit / avg (equity capital + reserves) |
| `debtor_days` | receivables / revenue × 365 ; Screener's own `debtor_days_scr`, `inventory_days_scr`, `days_payable_scr`, `ccc_scr` are kept for consistency |
| `cfo_to_ebitda`, `cfo_to_pat` | cfo / ebitda ; cfo / net_profit (positive denominators only) |
| `capex` | −capex_outflow (or Δnet block + depreciation + ΔCWIP when missing) |
| `fcf`, `fcf_after_interest` | cfo − capex ; − interest paid |
| `net_debt` | borrowings − cash |
| `net_debt_to_ebitda`, `interest_cover` | net debt / ebitda ; ebit / interest |
| `implied_cost_of_debt` | interest / avg borrowings |
| `yield_on_cash` | other income (normal) / avg (cash + investments) |
| `accruals_ratio` | (net_profit − cfo) / avg total assets |
| `shares_cr` | (profit for EPS) / EPS: real share count net of bonus/split restatements |
| `depreciation_rate` | depreciation / avg gross block |
| `fixed_asset_turnover`, `capital_turnover`, `operating_capital_turnover` | revenue / avg net block, capital employed, operating capital |

## Summary metrics
- Growth: `revenue/ebitda/pat/eps_cagr_{3,5,10}y`, `revenue_growth_median_5y`,
  `base_year_anomaly_5y` (5-year CAGR starts in an unusual year: read with the median).
- Returns: `roce_pretax_{3,5,10}y_avg/min`, `return_on_operating_capital_5y_avg`,
  `years_roce_above_coc_10y`, `incremental_roce_{3,5}y` = Δebit / Δcapital employed (lagged one
  year), `roe_5y_avg`.
- Cash: `cfo_to_ebitda_{3,5,10}y` and `cfo_to_pat_*` are **cumulative** (sum ÷ sum), `cfo_cum_*`,
  `pat_cum_*`, `fcf_cum_*`, `fcf_after_interest_cum_*`.
- Quality: `other_income_share_pbt_3y`, `effective_tax_rate_3y`, `cash_tax_to_book_tax_5y`,
  `debtor_days_change_3y` (Screener days), `inventory_days_change_3y`, `receivables_vs_sales_growth_3y`,
  `depreciation_rate_change_3y`, `accruals_ratio_3y_avg`, `standalone_consolidated_profit_gap_3y`.
- Balance sheet: `*_latest` values, `interest_cover_3y_min`, `cwip_years_above_30pct_5y`,
  `share_count_cagr_5y`, `equity_raised_cum_5y`, `capex_to_depreciation_5y`, `sources_uses_{5,10}y`.
- Screens (flags only, approximate on Screener data): `altman_z_double_prime_latest`
  (6.56 X1 + 3.26 X2 + 6.72 X3 + 1.05 X4; distress < 1.1), `piotroski_f_latest` (8 signals).
- `ttm` (last 4 quarters) and `market` (price, market cap, P/E TTM, EV, EV/EBITDA, P/B, FCF yield).

Note on `sources_uses_*`: Screener has no separate buyback or acquisition rows. Buybacks
(with buyback tax) usually appear in `other_financing` and acquisitions in `other_investing`;
P2.3 confirms the split from the cash-flow statement before describing them.
