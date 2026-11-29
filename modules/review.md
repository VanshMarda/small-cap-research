# Quarterly review mode (`review <ticker>` or `review --all`)

**Purpose.** After each quarter's results, update a researched company cheaply and consistently,
and say whether the investment thesis changed. A full re-run happens only when the review says so.

**When.** Results are due within 45 days of quarter-end (60 for Q4): reviews around mid-Aug,
mid-Nov, mid-Feb and end-May. `isr status` lists companies with `review_due`.

## Steps
1. `isr new-run KEY --mode review` (new immutable run).
2. `isr collect KEY` (cached: only new documents download). Run the browser layer if the new
   quarter's results or transcript are missing. Then `isr spine`, `isr metrics`, `isr forensics`.
3. **Carry forward** stages that do not change quarterly:
   `isr carry-cards KEY P1.1 P1.2 P2.1 P2.3 P4.1 P4.2 P4.3`.
   (If a new annual report arrived since the last full run, do a full `research` run instead.)
4. **Re-run** these stage workers on the new evidence (same modules, same validation; spawn
   them as `subagent_type: isr-worker`, build each pack with `isr pack KEY <stage>` first, and
   use `isr scorecard KEY` for P3.4):
   - P2.2 (scripted flags change with the new numbers; check the new limited-review report)
   - P3.1 (shareholding, pledges, announcements, resignations, rating actions since last run)
   - P3.2 (score targets whose deadlines passed this quarter; add new targets)
   - P3.3 (the new transcript only, merged with the previous card's history)
   - P3.4, P5.1 (update indicators' current readings and `visible_now`)
   - P5.2 only if a driver changed materially; otherwise copy assumptions and re-run `isr project`
   - P5.3 (`isr valuation` at today's price: a price move alone can change the verdict)
5. **Monitor**: for each KPI in the previous P6.1 card, record the current value and status
   (`ok` / `watch` / `breached`) in the new P6.1 card's `monitor` list.
6. `isr decide KEY`, then `isr review-diff KEY` → changes labelled THESIS-BREAKING / MATERIAL / NOISE.
7. Write `reviews/<FY>Q<n>.md` (path from `isr paths KEY`):
   - **What changed** (from review-diff, with numbers)
   - **Does it matter** (one line per material change, citing cards)
   - **Action**: holdings Hold / Add / Trim / Exit; watchlist Upgrade / Keep / Drop
   - **Full re-run needed?** yes if review-diff says so, a new annual report arrived, the verdict
     changed, or it is more than 12 months since the last full run.
8. `isr report KEY` (updates the registry and next review date).

## Rules
- Same thresholds and rubrics as the full run; do not loosen them because the company is held.
- A new KILL flag means the review recommends Exit / Drop regardless of price.
