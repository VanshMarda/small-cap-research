# Red-flag catalogue

Severity: **KILL** → AVOID whatever else is true. **RED** → two unresolved = PASS, one caps the
verdict at WATCHLIST. **AMBER** → reported; governance/forensic ambers block BUY (High).
Threshold values live in `config/thresholds.yaml` (key in brackets). "S" = scripted check
(`forensics.py`), "W" = worker check (needs reading).

## Earnings quality and accounts (P2.2)
| Id | Check | Severity | By |
|---|---|---|---|
| F-CFO-NEG | Cumulative 5y CFO negative while cumulative PAT positive | KILL | S |
| A-OPINION | Qualified, adverse or disclaimer audit opinion | KILL | W |
| A-CARO-BANK | CARO 3(ii)(b): quarterly statements to banks materially differ from books, unexplained | KILL | W |
| A-FRAUD | CARO 3(xi) / auditor: fraud by the company or its officers | KILL | W |
| A-RESTATE | Material restatement of prior-year accounts (`forensic.material_restatement`) | KILL | W |
| F-CFO-EBITDA | 5y CFO/EBITDA < 50% RED, < 70% AMBER (`forensic.cfo_to_ebitda_5y`) | RED/AMBER | S |
| F-CFO-PAT | 5y CFO/PAT < 80% (`forensic.cfo_to_pat_5y`) | AMBER | S |
| F-DEBTOR-DAYS | Debtor days up > 30 (RED) / > 15 (AMBER) in 3 years | RED/AMBER | S |
| F-INV-DAYS | Inventory days up > 30 in 3 years | AMBER | S |
| F-REC-GROWTH | Receivables CAGR > 1.5× sales CAGR (3y) | AMBER | S |
| F-OTHER-INC | Other income > 25% (RED) / 15% (AMBER) of PBT, 3y | RED/AMBER | S |
| F-TAX | Effective tax rate < 18% without a cited reason | AMBER | S |
| F-ACCRUALS | Accruals ratio > 10% | AMBER | S |
| F-DEP-RATE | Depreciation rate changed > 2 pp (useful-life change flatters profit) | AMBER | S |
| F-SUB-GAP | Standalone vs consolidated profit gap > 20% | AMBER | S |
| F-CASH-DEBT | Cash > 10% of assets while debt/equity > 0.5 | AMBER | S |
| F-CASH-YIELD | Yield on cash < 3% (AMBER); < 2% while cash and investments are ≥ 15% of assets (RED): is the cash real and free? | RED/AMBER | S |
| F-DEBT-COST | Implied cost of debt < 5% (capitalised interest, hidden debt?) | AMBER | S |
| F-CWIP | CWIP > 30% of net block in 2+ of 5 years | AMBER | S |
| F-ALTMAN / F-PIOTROSKI | Approximate distress / weakness screens | AMBER | S |
| A-EOM | Emphasis of matter on going concern, recoverability, litigation | RED | W |
| A-CONTINGENT | Contingent liabilities > 30% (RED) / 15% (AMBER) of net worth | RED/AMBER | W |
| A-RPT-REV | Related-party sales or purchases > 10% (RED) / 5% (AMBER) of revenue | RED/AMBER | W |
| A-ADVANCES | Capital or vendor advances > 10% of total assets with counterparties not named (a common route for cash to leave); pending more calibration | AMBER | W |
| A-CARO-SHORT | CARO 3(ix): short-term funds used for long-term purposes, or loan defaults | RED | W |

## Balance sheet and capital allocation (P2.3)
| Id | Check | Severity | By |
|---|---|---|---|
| B-LEVERAGE | Net debt / EBITDA > 3× | RED | S |
| B-COVER | Interest cover < 2× in any of 3 years | RED | S |
| B-DILUTION | Share count CAGR > 5% (RED) / 2% (AMBER), net of bonus/split | RED/AMBER | S |
| B-REFI | Debt due in 24 months > 1.5× TTM CFO, no committed refinancing | RED | W |
| B-RPT-ACQ | Acquisition from a related party at a price its profits do not support | RED | W |

## Governance (P3.1, P3.4)
| Id | Check | Severity |
|---|---|---|
| G-AUDITOR | Auditor resignation or mid-term change without a credible, documented reason | KILL |
| G-REGULATOR | SEBI / ED / SFIO / court order for fraud, manipulation or fund diversion (company or promoters) | KILL |
| G-RPT-LOANS | Loans, advances or guarantees to promoter-group entities beyond trade terms | KILL |
| G-PLEDGE | Pledge/encumbrance > 50% of promoter holding (KILL), > 20% (RED), any (AMBER) | KILL/RED/AMBER |
| G-PLEDGE-RISE | Pledge up in 2+ of the last 4 quarters | RED |
| G-PROMOTER-SELL | Promoter holding down > 10 pp (RED) / 5 pp (AMBER) in 3 years by sales | RED/AMBER |
| G-INC | Credit rating "Issuer Not Cooperating" or withdrawn after a downgrade | RED |
| G-REMUN | Promoter-family pay > 11% (RED) / 7% (AMBER) of net profit, or growing faster than profit | RED/AMBER |
| G-ID-EXITS | 2+ independent directors resigned in 3 years (RED if reasons cite governance) | AMBER/RED |
| G-PREF-CHEAP | Preferential shares or warrants to promoters well below market | RED |
| G-FUND-USE | Raised money not used for stated objects | RED |
| M-INTEGRITY | Integrity status DISQUALIFIED | KILL |

## Management, growth, valuation
| Id | Check | Severity |
|---|---|---|
| M-SAYDO | Say-do hit rate < 50% | RED |
| M-EVASION | > 25% of answers evasive (C) (RED), > 15% (AMBER) | RED/AMBER |
| G-TAM | Base case needs > 2× today's market share with no evidence | RED |
| G-BASERATE | Base 10y revenue CAGR > 20% (AMBER with a justification, RED without) | AMBER/RED |
| G-GUIDANCE | Base case above credibility-adjusted guidance | AMBER |
| V-SURVEILLANCE | Stock under ASM / GSM surveillance | AMBER |
| K-RISK-* | High-probability permanent-loss risk from the risk register (not valuation, not a metric G4 already tests) | RED |
