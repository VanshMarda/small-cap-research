# Calibration log

Point-in-time backtests: each case is run "as of" a date before its outcome was public, with
`isr backtest KEY --as-of YYYY-MM-DD`. The spine keeps only what was public on that date:
annual figures from 31 May after the fiscal year, quarters after their filing deadline,
shareholding 21 days after quarter-end, and prices up to the date. Thresholds are changed only
when a pattern holds across cases, never to rescue a single name.

## Round 1 (2026-11-27, framework 0.1.0): scripted tier

| Case | As of | Outcome later | Scripted result | RED / KILL that fired |
|---|---|---|---|---|
| Gensol Engineering | 2024-12-31 | rating defaults, SEBI order on fund diversion (2025) | **AVOID** | KILL F-CFO-NEG; RED CFO/EBITDA, other income, leverage, cover, dilution |
| Kwality | 2017-12-31 | loan defaults, bank-fraud case (2018) | **PASS** | CFO/EBITDA 0.19, net debt/EBITDA 3.4x |
| Brightcom Group | 2022-12-31 | SEBI order on misstated accounts (2023) | **PASS** | CFO/EBITDA 0.36, idle cash, dilution 15%/yr |
| Vakrangee | 2017-12-31 | collapse; auditor resignation (2018) | **WATCHLIST cap** | idle cash (27% of assets earning -0.3%); only 3 years visible |
| Manpasand Beverages | 2018-04-30 | auditor resignation (2018); GST fraud case | **WATCHLIST cap** | dilution 9.2%/yr (numbers otherwise clean) |
| Garware Technical Fibres | 2020-06-30 | strong performer | PROCEED | none |
| Ratnamani Metals | 2020-06-30 | strong performer | PASS | CFO/EBITDA 0.599 vs 0.60 floor (miss by 0.001) |
| Caplin Point | 2020-06-30 | strong performer | PASS | CFO/EBITDA 0.35, debtor days +67 |
| Shilchar Technologies | 2020-06-30 | multibagger after a sector inflection | PASS | debtor days, other income, leverage, dilution |

**Result.** 5 of 5 blow-ups were stopped (AVOID or PASS) or capped at WATCHLIST before the
event. 0 of 4 later winners were marked AVOID. 3 of 4 winners were PASSed, which is the cost of
avoiding loss: Caplin on real receivable concerns, Shilchar as a shrinking business before its
inflection, and Ratnamani by a hair.

**Changes made**
1. `forensic.yield_on_cash` gained a RED level (yield < 2% when cash and investments are ≥ 15% of
   assets). Both accounting-fraud cases (Vakrangee, Brightcom) held 20%+ of assets as "cash"
   earning about nothing; no winner did.
2. Backtest gates report `unknown` instead of `fail` when too few years are visible.

**Not changed (deliberately)**
- `quality_floor.cfo_to_ebitda_5y_min` 0.60: Ratnamani's 0.599 is one data point.
- Debtor-days and other-income RED levels: they hit two winners, but on real concerns.

**Limits of this round**
- 9 cases is far too few to tune thresholds statistically; treat these as sanity checks.
- Screener shows only ~12 years, so cases before ~2018 have short histories.
- Survivorship: winners were chosen knowing they won. Add random small caps per year to
  measure base rates properly.

## Round 1 reading tier (2026-11-27)

The two capped cases were read from their pre-event annual reports only (no web search, no
later knowledge). All 8 flag quotes matched their cited pages (fuzzy score 100/100).

| Case | Reading result | Effect on the gate |
|---|---|---|
| Manpasand (AR FY15–FY17) | RED B-RPT-ACQ: whole business of a key-management firm bought for ₹8 cr, no valuation disclosed, booked inconsistently across two years; AMBER pay growth; dilution confirmed as real equity (IPO + ₹500 cr QIP) | 2 RED → **PASS** (was WATCHLIST cap); judgment call |
| Vakrangee (AR FY13–FY17) | Idle cash confirmed: ₹517 cr in non-interest current accounts while borrowing ₹144 cr of cash credit; AMBER MD pay up 300% vs profit up 34% | stays **WATCHLIST cap** |

Neither filing set would have produced an AVOID: clean audit opinions, unchanged auditors, clean
CARO. The auditor resignations came later. Both companies carried large advances to unnamed
counterparties (Manpasand up to ₹153 cr of capital advances; Vakrangee ₹282 cr of vendor advances).

**Changes made**
3. New worker check `A-ADVANCES` (AMBER): advances > 10% of assets with counterparties not named.
   Kept AMBER until Round 2 shows whether healthy companies also trip it; promote to RED if not.
4. Catalogue updated to show the RED level of F-CASH-YIELD (code already had it).

**Takeaway.** For accounting fraud that keeps the books internally consistent, the numbers and
the filings at best cap the verdict; they rarely give a clean AVOID before the auditor or
regulator acts. That is why the price test and the WATCHLIST cap matter, and why the quarterly
review treats an auditor resignation or a new KILL as an immediate exit.

## Round 2 (2026-11-29, framework 0.3.0): bug fixes, no threshold changes

Six live research runs had produced no BUY. Their gate tables showed verdicts pushed down by
defects, not evidence. Fixed:
1. **One flag, counted once.** The same flag id raised by two cards (B-RPT-ACQ in P2.3 and P3.1)
   was counted as two RED, which gave PASS and an early stop. Flags now dedupe on id.
2. **One governance RED, penalised once.** P3.1 sets integrity CONCERNS for one RED, and the
   quality floor (Q4) then failed it again. CONCERNS that rests only on a RED counted at G3 now
   caps at WATCHLIST. CONCERNS from anything else still fails Q4, so BUY stays impossible.
3. **K-RISK does not restate gated metrics.** P5.1 RED flags for a high P/E or low incremental
   ROCE repeated what G4/G5 test. The validator rejects K-RISK on a valuation (or
   `gated_metric_only`) risk.
4. **`visible_now` needs a crossed numeric trigger.** All four runs that reached P5.1 marked a
   failure path visible from narrative alone (none had a numeric trigger), capping at WATCHLIST.
5. **Peer P/E from chosen peers.** The base-case exit P/E used Screener's raw industry list
   (micro-caps at 3.7-5.8x pulled eClerx's peer median to 15.9x). It now uses P4.1's peers
   (eClerx: 20.6x); the fallback drops peers under 10% of the company's market cap.
6. **Market data.** For standalone-only companies the price came from Screener's empty
   consolidated page (Tips Music: hand-filled). Each run now takes price and ratios fresh from
   the page it uses. TTM no longer sums the wrong periods for half-yearly reporters.

**Live runs re-decided on the same cards** (P5.1 cards were written under the old rules):

| Company | Before | After | What changed |
|---|---|---|---|
| eClerx | WATCHLIST | WATCHLIST | base exit P/E 15.9x → 17.8x, base 5y return 8.5% → 10.7%, entry ₹1,018 → ₹1,124; still below the 18% hurdle |
| Tips Music | PASS | WATCHLIST | one RED (promoter selling) no longer also fails Q4 |
| Fine Organic | PASS (early stop) | INSUFFICIENT DATA | one RED, not two: the early stop no longer applies; stages P3.4-P5.3 must be run |
| Vinati Organics | AVOID | AVOID | KILL G-RPT-LOANS (promoter-group loans) unchanged |
| Happy Forgings | PASS | PASS | K-RISK-r11 (valuation) now rejected; tax-search RED and moat 1 still fail it |
| Freshara | INSUFFICIENT DATA | INSUFFICIENT DATA | 2 annual reports (recent listing) |

**Scripted backtests** (same 9 cases, same dates): all 9 outcomes unchanged from Round 1
(Gensol AVOID; Kwality, Brightcom PASS; Vakrangee, Manpasand WATCHLIST cap; Garware PROCEED;
Ratnamani, Caplin, Shilchar PASS). No blow-up moved toward BUY. These runs exercise the scripted
tier only (spine, metrics, forensic flags, Q2/Q3/Q5), so fixes 1-5 above, which act on cards and
valuation, are tested by the live re-decisions and the unit tests instead.

**Reading.** The fixes change labels (PASS → WATCHLIST, wrong early stops) but produce no BUY
on these six: the companies that clear the quality floor (eClerx, Tips Music) fail the price
test. The price test is strict by design: base return ≥ 18% *and* probability-weighted ≥ 18%,
with the bear case at the 25th-percentile P/E and no re-rating in the base case, so the base case
needs roughly 23%+. That is a policy choice for `config/policy.yaml`, deliberately not changed
here.

**Policy change (user decision, 2026-11-29).** V3 now asks the probability-weighted 5y return
to clear `policy.weighted_return_min` = 14% (the cost of capital) instead of the 18% hurdle. The
base case must still clear 18%, and the bear-drawdown and 2.5x skew limits are unchanged. With
25% weight on a negative bear case, the old rule needed a base case of about 23%. Re-deciding the
six live runs gives the same verdicts: none of them failed on V3 alone.

## Next round (suggested)
- 10–20 random small caps per year (2016–2021) as of mid-year, to measure how often each flag fires
  on ordinary companies (base rates), and so how much a RED really means.
- Run the reading tier on two of the winners to see whether A-ADVANCES fires on healthy companies.
- Repeat-run consistency: run P2.2 and P4.3 twice on the same data; scores should match within ±1.
