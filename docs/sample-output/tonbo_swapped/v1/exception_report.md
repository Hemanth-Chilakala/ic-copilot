# Exception report: Tonbo Imaging India Limited

_DRAFT FOR REVIEW - version 1 - awaiting approval | TEST DATA (scenario: swapped_eps) | decision support only; no investment decision is made by this system | policy REPRESENTATIVE-2026-12 is representative, not AU's_

Version 1, generated 2026-12-06T10:00:00+05:30. Policy: REPRESENTATIVE-2026-12.

**Compliance conclusion:** Automated conclusion blocked: 0 fail, 4 conditional, 6 manual review; policy version is representative, not AU's. The reviewer decides.

| ID | Severity | Type | Subject | Detail |
|---|---|---|---|---|
| E01 | critical | cell placement | Diluted EPS, FY2024 (TEST DATA) | Value 62.61 was read from a cell outside the 'Diluted EPS' column (x=263.0, column spans 310.9-417.9). |
| E02 | critical | missing field | Amount raised from anchor investors | Not in the ingested documents. Expected source: Anchor intimation letter (AU data package). Left blank; no value was inferred. |
| E03 | critical | missing field | Issuer credit rating and outlook | Not in the ingested documents. Expected source: Rating rationale (AU data package, use subject to licence). Left blank; no value was inferred. |
| E04 | critical | missing field | Number of anchor investors | Not in the ingested documents. Expected source: Anchor intimation letter (AU data package). Left blank; no value was inferred. |
| E05 | critical | missing field | Post-issue public shareholding | Not in the ingested documents. Expected source: RHP, Capital Structure. Left blank; no value was inferred. |
| E06 | critical | missing field | Restated profit after tax, FY2024 to FY2026 | Not in the ingested documents. Expected source: RHP, Restated Consolidated Financial Statements. Left blank; no value was inferred. |
| E07 | critical | missing field | Shares allotted to anchor investors | Not in the ingested documents. Expected source: Anchor intimation letter (AU data package). Left blank; no value was inferred. |
| E08 | critical | unsupported calculation | Weighted-average diluted EPS (weights 3, 2, 1) (TEST DATA) | Recomputed 19.108333 ((eps_diluted_fy2026 * weight_fy2026 + eps_diluted_fy2025 * weight_fy2025 + eps_diluted_fy2024 * weight_fy2024) / (weight_fy2026 + weight_fy2025 + weight_fy2024)) does not reproduce the printed 10.95 (p. 5, Basis for Offer Price: EPS > Weighted Average > Diluted EPS). |
| E09 | major | low confidence | Diluted EPS, FY2024 (TEST DATA) | Confidence 0.62 is below 0.90. |
| E10 | major | policy check needs review | Annual IPO investment limit | Limit value and year-to-date utilisation are in AU's files, not yet received. |
| E11 | major | policy check needs review | Capital-market exposure limit | Needs the capital-market exposure summary as on 30 Sep 2026. |
| E12 | major | policy check needs review | Credit rating | Rating rationale not ingested (AU data package; use subject to licence). |
| E13 | major | policy check needs review | Instrument limit | Limit value is in AU's policy extract, not yet received. |
| E14 | major | policy check needs review | Issuer limit | Limit value is in AU's policy extract and the 30 Sep 2026 exposure summary, not yet received. |
| E15 | major | policy check needs review | Post-issue free float | Post-issue public shareholding needs the RHP capital structure, which is not ingested. |
| E16 | major | risk flag | Loss in the latest reported quarter | Diluted EPS for the three months ended 30 June 2026 is -3.20 (not annualised, p. 5, Basis for Offer Price: EPS > June 30, 2026 > Diluted EPS). The three-year profitability check uses fiscal years, so this does not fail it, but the reviewer should weigh it. |
| E17 | major | unsupported calculation | Offer for sale amount at cap (shares x price) | Recomputed 8521.8322 (ofs_shares * price_cap / 1000000) does not reproduce the printed 8520.92 (p. 1, Offer for Sale and post-Offer market capitalization > Offer for Sale > At cap: amount). The printed value carries footnote '*'. Footnote on p. 1: the offer size is calculated considering the employee discount of Rs 65 per share. Reproducing it needs the employee reservation size from the RHP. |
| E18 | major | unsupported calculation | Offer for sale amount at floor (shares x price) | Recomputed 8095.74059 (ofs_shares * price_floor / 1000000) does not reproduce the printed 8094.83 (p. 1, Offer for Sale and post-Offer market capitalization > Offer for Sale > At floor: amount). The printed value carries footnote '*'. Footnote on p. 1: the offer size is calculated considering the employee discount of Rs 65 per share. Reproducing it needs the employee reservation size from the RHP. |
| E19 | minor | missing field | Borrowings and net debt | Not in the ingested documents. Expected source: RHP, Restated Consolidated Financial Statements. Left blank; no value was inferred. |
| E20 | minor | missing field | Revenue from operations, FY2024 to FY2026 | Not in the ingested documents. Expected source: RHP, Restated Consolidated Financial Statements. Left blank; no value was inferred. |

Covered types: missing fields, conflicting values, unsupported calculations, low-confidence items, cell-placement errors, policy breaches and checks needing review. Stale market data: no market snapshot is ingested in this case, so no staleness check applies.
