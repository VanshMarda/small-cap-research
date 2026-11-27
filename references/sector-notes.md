# Sector notes (non-financial companies)

Version 1 stops for Financial Services (Screener macro sector IN05: banks, NBFCs, HFCs, MFIs,
insurers, AMCs, brokers, exchanges, holding and investment companies) and REITs/InvITs. For the
rest, these adjustments matter:

| Sector | Key drivers / KPIs | Adjust the method |
|---|---|---|
| Specialty and commodity chemicals | capacity, utilisation, spreads, China pricing, customer approvals (CDMO) | treat as cyclical unless spreads held through FY23–24 destocking; use mid-cycle margins |
| Pharma / API / CDMO | USFDA status (Form 483, warning letters, import alerts), ANDA/DMF filings, US price erosion | regulatory approvals are a moat source; an import alert is a KILL-level event for a single-plant exporter |
| Auto components | OEM mix, content per vehicle, PPAP approvals, EV transition exposure | switching costs from qualification; cyclical with vehicle volumes |
| Capital goods / EPC / defence | order book, book-to-bill, execution, receivables, retention money, government payment cycles | `order_book` model; debtor days and contract assets are the forensic focus |
| Consumer / FMCG / retail | distribution reach, volume vs price growth, A&P spend, same-store growth | `consumer_distribution` model; watch channel stuffing via receivables |
| IT services / ER&D | client concentration, deal wins, attrition, utilisation | `client_services`; low capital needs, so ROCE is high: compare with peers |
| Textiles | capacity, export markets, cotton/yarn prices, PLI | often cyclical; working capital heavy (inventory days) |
| Building materials (cement, pipes, tiles) | capacity, regional pricing, fuel costs | cyclical; EV/tonne is a useful sanity check |
| Real estate developers | pre-sales, collections, land bank | P&L lags cash; analyse collections and net debt rather than reported EBITDA |
| Hospitals / healthcare services | beds, occupancy, ARPOB | capacity model with long ramps |
| Logistics / shipping | volumes, freight rates | rates are cyclical: mid-cycle |

When a company is a **holding structure** inside a non-financial sector (most value in listed
subsidiaries), say so and value the parts separately in P5.3's interpretation; the gates still apply.
