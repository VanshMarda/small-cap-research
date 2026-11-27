# Rubrics (index and anchoring rules)

Each score lives in its stage module; this file lists them and the rules that keep scores
consistent across companies and runs.

| Score | Module | Scale | Used by |
|---|---|---|---|
| Returns | P2.1 | 1–5 on ROCE level, through-cycle floor and incremental ROCE | report |
| Earnings quality | P2.2 | 1–5 on audit, CFO/EBITDA, flags | report |
| Capital allocation | P2.3 | 1–5 on incremental ROCE, capex delivery, dilution, related-party use of cash | P3.4 |
| Integrity | P3.1 | CLEAR / CONCERNS / DISQUALIFIED | gate G4 (Q4); DISQUALIFIED = KILL |
| Execution | P3.2 | 1–5 on say-do hit rate and silent drops | gate G4 (Q4), conviction |
| Transparency | P3.3 | 1–5 on evasive-answer share and disclosure | P3.4 |
| Moat | P4.3 | 1–5 (WIDE / NARROW / NONE) on proven sources and ROCE vs cost of capital | gate G4 (Q1), fade length |

## Anchoring rules
1. Copy the rubric row you matched into `score.rubric_row`. If two rows partly apply, take the lower.
2. A score's evidence must be in the same card's findings or key metrics.
3. Never give a score the rubric does not reach because the story is good; never average dimensions.
4. Confidence LOW when the evidence base is thin (e.g., fewer than 4 resolved say-do targets),
   and say why.
5. Repeat runs on the same data should give the same score; a difference of more than one point
   between runs is a defect to investigate (calibration, Phase 6).
