# Triage mode (`triage <ticker>`): a cheap screen before full research

**Purpose.** Reject obvious problems in minutes, so full runs are spent on companies that might pass.
Output: **PROCEED**, **AVOID** or **INSUFFICIENT DATA**. Triage never produces BUY.

## Steps
1. `isr resolve`, `isr gate` (stop if out of scope), `isr new-run KEY --mode triage`.
2. `isr collect KEY --no-site` (Screener data and its document links only).
3. `isr spine`, `isr metrics`, `isr forensics`.
4. Quick governance read, no full card: promoter holding trend and pledge from `spine.json →
   shareholding`, the latest annual report's auditor opinion and CARO (`isr sections` → `caro`,
   `auditor_report_consolidated`), and a web search for SEBI orders / auditor resignation /
   fraud allegations against the company and promoters (save hits with `isr capture`).
5. Verdict:
   - **AVOID**: any scripted KILL, a qualified/adverse opinion, a CARO bank-statement mismatch or
     fraud finding, an auditor resignation without reason, a regulatory order for fraud or
     diversion, pledge > 50%.
   - **INSUFFICIENT DATA**: fewer than 5 years of financials or no annual report available.
   - **PROCEED**: otherwise. List the RED/AMBER items the full run must examine first.
6. Write `<run>/triage.md` (10–20 lines, each with a citation). Triage does not update the registry.
