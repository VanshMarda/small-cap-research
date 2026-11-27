# Growth models (P5.2)

Years 1–3 come from the business's drivers; years 4–10 fade toward terminal growth; the script
enforces the fade, margin bounds, funding and dilution. These templates say how to build years 1–3.

## By business type
| Type | Build revenue from | Evidence to cite | Watch for |
|---|---|---|---|
| `capacity_manufacturing` | installed capacity × utilisation × realisation; new capacity with commissioning date and ramp (typically 2–3 years to peak utilisation) | capacity and utilisation (presentations, ARs), capex approvals, commissioning announcements | ramp optimism; realisation tied to raw-material prices |
| `order_book` | opening order book × execution rate + new orders (book-to-bill) | order book, inflows, execution history (transcripts) | lumpy orders; receivables and retention money rising with growth |
| `consumer_distribution` | outlets / reach × throughput per outlet × price | distribution count, same-store or per-outlet growth, price increases | ad spend needed; channel stuffing (receivables up faster than sales) |
| `client_services` | clients × revenue per client; top-client growth; deal wins | client buckets, deal TCV, attrition | concentration in top clients; pricing pressure |
| `cyclical_commodity` | mid-cycle volume × mid-cycle spread; never extrapolate the current spread | 10-year margin history, industry capacity additions | peak-margin extrapolation is the classic trap |

## Discipline
- **Guidance**: credible growth = guidance × delivery ratio from P3.2 (≤ 1).
- **Terminal growth**: cited industry growth (P1.1) or `nominal_gdp_growth` (10%). Never above
  industry growth unless share gains have evidence.
- **Fade length** by moat score: 5 → 7 years, 4 → 5, 3 → 4, ≤ 2 → 2 years.
- **Margins**: base and bull stay within the company's 10-year range and the best peer.
- **Base rates**: sustaining > 20% revenue growth for a decade is rare even in high-growth
  economies (Mauboussin's base-rate work finds a low single-digit share of companies do; Indian
  nominal growth raises this somewhat). A base case above 20% needs a written justification.
- **Market share**: year-10 revenue ÷ year-10 addressable market; more than 2× today's share
  needs evidence of why share will be won.
- **Funding**: growth needs capital (Δrevenue ÷ capital turnover). A company with 12% returns
  growing 25% must raise money; the script adds debt up to 2× EBITDA, then new shares.
- **Bear case** = a P5.1 failure path playing out, not "base minus 5%".
