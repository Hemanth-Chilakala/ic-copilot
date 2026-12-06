# Architecture: full build

This document describes the system proposed for the prototype phase (10-20 December 2026) and marks
what the proof of concept in this repository already implements.

## Principle

The language model never produces a number that reaches a calculation, and never makes a decision.

| Step | Who does it | Implemented here |
|---|---|---|
| Find candidate values in the documents | Local model, constrained to a JSON schema | No. The proof of concept uses layout locators (`cases/tonbo/fields.toml`). |
| Accept a value | Code: the value must appear in a cited text span; table values also need a matching row and column | Yes, for locator-based extraction |
| Calculate | Python `decimal`, unrounded, with formula and inputs recorded | Yes |
| Check policy | Declarative rules with clause references and four result states | Yes, on a representative policy |
| Write prose | Model drafts from verified records only; labelled as AI-drafted | Template sentences only |
| Decide | Authorised human reviewer | Recommendation fields are left blank |

## Components

```
 ┌───────────── ingestion ─────────────┐   ┌──────── extraction ────────┐   ┌──── analysis ────┐
 │ upload: RHP, anchor file, policy    │   │ text layer: PyMuPDF/       │   │ calculations      │
 │ extract, snapshots, templates       │──►│ pdfplumber coordinates     │──►│ duplicate checks  │
 │ ID, owner, class, SHA-256, time     │   │ scanned pages: Tesseract   │   │ source hierarchy  │
 │ hierarchy rank                      │   │ (eng + hin)                │   │ policy rules      │
 └─────────────────────────────────────┘   │ model proposes; code       │   │ exceptions        │
                                           │ verifies span + cell       │   └────────┬─────────┘
                                           └────────────────────────────┘            │
 ┌───────────── review ────────────────┐   ┌──────── outputs ───────────┐             │
 │ queue of exceptions; source viewer  │◄──│ IPO Working (openpyxl,     │◄────────────┘
 │ with highlights; correct with a     │   │ live formulas)             │
 │ reason; approve; version history    │──►│ IC note (python-docx,      │
 │ role- and classification-based      │   │ AU template)               │
 │ access; masking in exports          │   │ exception report, audit    │
 └─────────────────────────────────────┘   └────────────────────────────┘
```

## Source hierarchy

From AU's brief: the RHP first; then official exchange, issuer or lead-manager filings; the anchor
filing; the Investment Policy; approved public-data snapshots; and previous notes, which guide
format and logic only.

- **Built:** `ingest.py` records each document's hierarchy rank. `engine.consistency_checks` compares
  the same fact printed in two places within one document (four checks on Tonbo) and raises a critical
  exception when they differ. A reviewer correction records value, reason, reviewer, source and time.
- **Planned:** cross-document conflicts resolved by rank, with the reviewer confirming the selected
  source.

## Data handling

- **Built:** checksums on every source; synthetic inputs labelled TEST DATA through every output;
  confidentiality recorded per document; internal folders blocked by `.gitignore`.
- **Planned:** AU's internal files on an approved host with access by role and classification; the
  model receiving only the excerpts it needs, read-only; exports masking fields above the reader's
  classification; market data only as approved, timestamped snapshots with a stale-data exception.
- Out of scope: investment decisions, trading, return forecasts, live scraping.

## Review integrity (built)

- A correction needs a reason. It is accepted as `corrected` only if the revised value is printed at
  the field's own source location (table cell or labelled text line); otherwise it is an `uncited
  override`, and every calculation, printed-figure comparison and policy check that depends on it is
  held for manual review. Risk text uses cited, verified values only.
- Approval binds to the stored version and the exact reviewed bytes: each version's file hashes are
  written to the audit chain when it is published, approval checks the files against them, rewrites
  nothing and writes `approval_receipt.json`. It is refused if any configuration or source file changed
  since the run.
- Audit events and case state commit together (a failure rolls both back), under a per-case lock.
  Sources are read once, so the checksum covers the bytes that are extracted and previewed.
- The audit log is hash-chained; the case state records its head, so removing the last events is
  detected as well as editing them.

## Evaluation plan (AU's acceptance targets)

| Area | Weight | Target | Test |
|---|---|---|---|
| Extraction accuracy | 20% | at least 95% of mandatory fields | correct / all mandatory fields, before human edits; a missed field counts as wrong |
| Numerical accuracy | 20% | 100% of formula-driven calculations | unit tests compare calculations with a frozen hand-built key; `scripts/verify_excel.py` recalculates the exported workbook in Excel or LibreOffice and compares every formula with the engine's unrounded result |
| Source traceability | 15% | 100% of material facts | every material fact has a citation, and the cited page supports it |
| Policy compliance | 15% | all applicable limits tested; breaches and uncertainty flagged | inputs below, at and above each threshold; a missing input; an outdated policy version |
| Output completeness | 10% | at least 90% of standard note sections | count against AU's sample IC note |
| Productivity | 10% | at least 60% less first-draft time | (manual - assisted) / manual, both to the same review standard, corrections included |
| Usability and auditability | 10% | correct, approve, regenerate, inspect history | scripted reviewer session; audit export records every change |
