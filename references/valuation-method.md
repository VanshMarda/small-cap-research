# Valuation method (P5.3, `scripts/isr/analysis/valuation.py`)

**Return per share** over N years ≈ (EPS_N × exit P/E + dividends) ÷ today's price, annualised.
EPS_N comes from the scenario projections (after dilution); the exit P/E is set by rule, never chosen
to make the answer work.

| Input | Rule |
|---|---|
| Entry EPS | Normalised TTM EPS: P2.2 `normalised_earnings.normalised_pat` ÷ shares; else TTM PAT ÷ shares |
| Base exit P/E | min(today's normalised P/E, 10-year median P/E, peer median P/E): no re-rating in the base case |
| Bear exit P/E | 25th percentile of the company's own 10-year P/E history |
| Bull exit P/E | today's P/E |
| Probabilities | from `assumptions.json` (default 25/50/25) |

**Outputs**
- 5- and 10-year annual return per scenario; probability-weighted 5-year return.
- Bear 3-year price change (EPS_3 × bear P/E ÷ price − 1).
- Upside / downside = base 5-year price gain ÷ |bear 3-year fall|.
- Reverse DCF: EPS growth needed for the hurdle = ((price × (1 + hurdle)^N ÷ exit P/E) ÷ EPS_0)^(1/N) − 1.
  Test case: 60× entry, 25× exit, 15% hurdle, 10 years → 25.5%.
- Entry price for the hurdle: the lower of (base EPS_5 × base exit P/E + dividends) ÷ (1 + hurdle)^5
  and bear price_3 ÷ (1 − max drawdown).
- Liquidity: average daily traded value (60 trading days), days to exit the policy position at 20%
  participation; free float = 100 − promoter %.

**Gates using these** (policy.yaml): base 5y return ≥ hurdle; bear 3y change ≥ −35%;
probability-weighted ≥ hurdle and upside/downside ≥ 2.5; exit within 10 days.

**Why P/E on normalised EPS and not a DCF on free cash flow?** Small-cap FCF is lumpy (capex
cycles), so a DCF's answer is mostly the terminal value. The scenario EPS already includes the
capital the growth needs (funding and dilution), and the exit multiple is capped by history and
peers. Report FCF yield and EV/EBITDA alongside as sanity checks.
