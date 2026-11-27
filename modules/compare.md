# Compare mode (`compare <t1> <t2> ...`)

1. `isr compare T1 T2 ...` builds the table from each company's latest decision in the registry
   and saves it under `_comparisons/`.
2. Read the warnings first. Different framework or config versions, or data older than
   `policy.data_staleness_days_for_compare` days, make the ranking unfair: offer to run `review`
   (or a full run) on the stale ones before relying on it.
3. Ranking order: verdict tier (BUY > WATCHLIST > PASS > AVOID), then probability-weighted 5-year
   return with a penalty for bear-case downside, then moat and ROCE.
4. Write 3–6 lines on why the top-ranked names lead, citing each company's cards
   (`<KEY>/C:P5.3`, etc.). Do not introduce facts that are not in their cards.
5. For screening many names before full research, use `triage` on each first.
