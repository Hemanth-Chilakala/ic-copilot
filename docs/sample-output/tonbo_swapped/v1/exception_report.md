# Exception report: Tonbo Imaging India Limited

_DRAFT FOR REVIEW - version 1 - awaiting approval at generation (an approval is recorded in approval_receipt.json and the audit log; this file is not rewritten) | TEST DATA (scenario swapped_eps; synthetic inputs: existing_holding_shares, existing_industry_exposure_cr, proposed_allotment_shares) | decision support only; no investment decision is made by this system | policy REPRESENTATIVE-2026-12 is representative, not AU's_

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
| E08 | critical | unsupported calculation | Weighted-average diluted EPS (weights 3, 2, 1) (TEST DATA) | Recomputed 19.108333 ((eps_diluted_fy2026 * weight_fy2026 + eps_diluted_fy2025 * weight_fy2025 + eps_diluted_fy2024 * weight_fy2024) / (weight_fy2026 + weight_fy2025 + weight_fy2024)) does not reproduce the printed 10.95 (D2 p. 5, Basis for Offer Price: EPS > Weighted Average > Diluted EPS). |
| E09 | major | calculation flag | Diluted EPS change, FY2024 to FY2025 (TEST DATA) | depends on unverified input: eps_diluted_fy2024 has confidence 0.62 |
| E10 | major | low confidence | Diluted EPS, FY2024 (TEST DATA) | Confidence 0.62 is below 0.90. |
| E11 | major | policy check needs review | Annual IPO investment limit | Limit value and year-to-date utilisation are in AU's files, not yet received. |
| E12 | major | policy check needs review | Capital-market exposure limit | Needs the capital-market exposure summary as on 30 Sep 2026. |
| E13 | major | policy check needs review | Credit rating | Rating rationale not ingested (AU data package; use subject to licence). |
| E14 | major | policy check needs review | Instrument limit | Limit value is in AU's policy extract, not yet received. |
| E15 | major | policy check needs review | Issuer limit | Limit value is in AU's policy extract and the 30 Sep 2026 exposure summary, not yet received. |
| E16 | major | policy check needs review | Post-issue free float | Post-issue public shareholding needs the RHP capital structure, which is not ingested. |
| E17 | major | risk flag | Loss in the latest reported quarter | Diluted EPS for the three months ended 30 June 2026 is -3.20 (not annualised, D2 p. 5, Basis for Offer Price: EPS > June 30, 2026 > Diluted EPS). The three-year profitability check uses fiscal years, so this does not fail it, but the reviewer should weigh it. |
| E18 | major | risk flag | Negative operating cash flow | Net cash flow from operating activities is -632.16 in FY2026 (D2 p. 3, Risk factor 11: cash flow summary > Net cash flow from operating activities > Fiscal 2026) while profit before tax is positive (699.59, D2 p. 3, Risk factor 11: cash flow summary > Net Profit before tax > Fiscal 2026); the advertisement lists negative operating cash flow as risk factor 11. |
| E19 | major | unsupported calculation | Offer for sale amount at cap (shares x price) | Recomputed 8521.8322 (ofs_shares * price_cap / 1000000) does not reproduce the printed 8520.92 (D2 p. 1, Offer for Sale and post-Offer market capitalization > Offer for Sale > At cap: amount). The printed value carries footnote '*'. Footnote on p. 1: the offer size is calculated considering the employee discount of Rs 65 per share. Reproducing it needs the employee reservation size from the RHP. |
| E20 | major | unsupported calculation | Offer for sale amount at floor (shares x price) | Recomputed 8095.74059 (ofs_shares * price_floor / 1000000) does not reproduce the printed 8094.83 (D2 p. 1, Offer for Sale and post-Offer market capitalization > Offer for Sale > At floor: amount). The printed value carries footnote '*'. Footnote on p. 1: the offer size is calculated considering the employee discount of Rs 65 per share. Reproducing it needs the employee reservation size from the RHP. |
| E21 | minor | incomplete extraction | Risk factor headings | Extracted 12 of 19 headings; numbers 12, 13, 14, 15, 16, 18, 19 were not found in the expected layout and need a manual read. |
| E22 | minor | missing field | Borrowings and net debt | Not in the ingested documents. Expected source: RHP, Restated Consolidated Financial Statements. Left blank; no value was inferred. |

Covered types: missing fields, conflicting values, unsupported calculations, low-confidence items, cell-placement errors, policy breaches and checks needing review. Stale market data: no market snapshot is ingested in this case, so no staleness check applies.
