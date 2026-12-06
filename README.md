# IC Copilot

Evidence-first decision support for IPO appraisal. IC Copilot drafts the IPO Working, the Investment
Committee (IC) note, the exception report and the audit trail from the offer documents. Every
material fact cites its source page, every calculated metric shows its formula and inputs, and a
human approves every output. The system never makes or executes an investment decision.

Built for **AUreka by AU Small Finance Bank**, Problem Statement 2: *AI-Powered IPO Note and
Investment Working Automation*. Reference case: Tonbo Imaging India Limited.

**Idea submission:** [deck (PDF)](docs/idea-submission/IC-Copilot-AUreka-Idea-Submission.pdf) ·
[written submission](docs/idea-submission/IC-Copilot-AUreka-Idea-Submission.md) ·
[video walkthrough](docs/video/README.md)

> **Status: proof of concept on public data.** This repository implements the deterministic core
> (ingestion, cited extraction, calculations, policy checks, exceptions, versioned review and the
> four outputs) on Tonbo's public price-band advertisement. AU's data package has not been received,
> the language-model extraction and OCR described in the [architecture](docs/architecture.md) are
> not built yet, and the policy file is a labelled representative, not AU's Investment Policy.

---

## What it shows

Three cases run end to end on the 6-page price-band advertisement (doc `D2`):

| Case | What happens | Result |
|---|---|---|
| Baseline | 39 fields extracted, each with page, bounding box, table, row and column | 10 of 12 printed figures reproduced exactly. The two that are not (offer-for-sale amounts) carry a footnote about the Rs 65 employee discount, so they are raised as exceptions rather than accepted. 8 mandatory fields the document does not contain (anchor book, rating, restated profit and others) are left blank and flagged. |
| Swapped EPS (test data) | FY2024 basic EPS (62.61) is planted in the diluted EPS field | Caught two ways: the value sits outside its column, and the weighted-average diluted EPS recomputes to 19.11 against the printed 10.95. A reviewer corrects it with a reason, version 2 is generated, version 1 is kept, and the hash-chained audit log records the change. |
| Holding at the limit (test data) | Bank holding of 572,821 shares against 57,282,100 post-offer shares | Displays as 1.00%, equals the limit, and **fails** "bank holding below 1%". The baseline's 572,820 shares (0.99999825%) also displays as 1.00% and passes. |

Worked numbers from the advertisement, all reproduced by the engine:

- P/E at the Rs 700 cap: 700 / 8.88 = **78.83x** on diluted FY2026 EPS and 700 / 9.19 = **76.17x** on basic (p. 5).
- Weighted-average diluted EPS: (8.88 x 3 + 12.70 x 2 + 13.63 x 1) / 6 = **10.945** exactly. Half-up rounding gives the printed 10.95; half-even would give 10.94 (p. 5).
- Post-offer market capitalisation at the cap: 57,282,100 x 700 = **Rs 40,097.47 million** (p. 1).

## How it works

```
 source PDFs ──► ingest ──► extract + cite ──► validate ──► calculate + check ──► generate
 (checksummed)   doc ID,    value, unit,       duplicate    Decimal arithmetic    IPO Working (.xlsx)
                 owner,     period, page,      printings,   on unrounded values;  IC note draft (.docx)
                 class,     bbox, row,         column       printed figures       exception report (.md)
                 hierarchy  column,            placement,   re-derived; policy    audit trail (.md/.jsonl)
                            confidence         missing      rules with clauses    review page (.html)
                                                  │
                     reviewer: correct with a reason ─► new version, original kept, approval reset
```

Three labels run through every output:

| Label | Produced by | Rule |
|---|---|---|
| Extracted fact | `extract.py` | Accepted only with a citation (doc, page, bounding box; for tables also row and column). Missing fields are never filled in. |
| System calculation | `engine.py` | Python `decimal` on unrounded values. The same expression is written to the workbook as a live Excel formula. |
| Template narrative | `outputs.py` | Sentences assembled only from verified fields and calculations. In the full build a local model drafts this text from the same records. |

Policy checks report **PASS, FAIL, CONDITIONAL or MANUAL REVIEW**. AU's brief states the thresholds
for the seven mandatory checks but, apart from "below 1%", not the operators. Where an operator is
assumed, the engine reports CONDITIONAL and blocks an automated conclusion. Limits whose values are
in AU's private files (issuer, instrument, annual, exposure) go to manual review.

## Project structure

```
ic-copilot/
├── src/ic_copilot/
│   ├── ingest.py        # register documents: ID, owner, classification, SHA-256, hierarchy rank
│   ├── extract.py       # layout locators -> values with page, bbox, row and column citations
│   ├── numbers.py       # printed-number parsing, rounding, a small Decimal expression evaluator
│   ├── engine.py        # calculations, duplicate-printing checks, policy rules, exception register
│   ├── pipeline.py      # runs, reviewer corrections, approvals, versioning
│   ├── outputs.py       # Excel working, Word note, exception report, audit trail, HTML review page
│   ├── audit.py         # append-only, hash-chained audit log
│   └── cli.py           # command-line interface
├── cases/tonbo/
│   ├── case.toml        # documents, checksums, reviewer inputs (synthetic values labelled)
│   ├── fields.toml      # 47 field specifications with locators; 8 have no source and stay missing
│   ├── metrics.toml     # 24 calculations and 3 duplicate-printing checks
│   └── scenarios.toml   # labelled test scenarios
├── policy/representative_policy.toml   # 11 rules; representative, not AU's policy
├── data/public/         # the public advertisement and SOURCES.md
├── tests/               # 19 tests and a hand-typed answer key
├── scripts/
│   ├── run_demo.py      # run all three cases
│   └── verify_excel.py  # recalculate the workbook in Excel or LibreOffice and compare
└── docs/
    ├── architecture.md  # design for the full build
    ├── idea-submission/ # deck (PDF, PPTX) and written submission
    ├── sample-output/   # outputs from the demo run, committed for review without running anything
    └── video/           # walkthrough video and narration script
```

## Quickstart

Requires Python 3.11 or later.

```bash
git clone https://github.com/Hemanth-Chilakala/ic-copilot.git
cd ic-copilot
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -e .

python scripts/run_demo.py           # all three cases, outputs under out/
python -m unittest discover -s tests -v
```

Single steps:

```bash
python -m ic_copilot run --case cases/tonbo/case.toml --scenario swapped_eps --out out/swap
python -m ic_copilot correct --out out/swap --field eps_diluted_fy2024 --value 13.63 \
    --reason "62.61 sits in the Basic EPS column" --reviewer "DCM reviewer"
python -m ic_copilot approve --out out/swap --reviewer "DCM reviewer"
python -m ic_copilot verify-audit --out out/swap
```

Each version folder (`out/<case>/v<N>/`) holds `IPO_Working.xlsx`, `IC_Note_draft.docx`,
`exception_report.md`, `audit_trail.md`, `exceptions.json` and `review.html`. Open `review.html` in a
browser and expand any field to see the highlighted source excerpt.

Set `IC_COPILOT_NOW` (an ISO timestamp) to fix the clock for reproducible outputs.

## Verification

| Check | How | Result |
|---|---|---|
| Unit and end-to-end tests | `python -m unittest discover -s tests -v` | 19 tests pass on Windows 11 (Python 3.14) and Ubuntu 24.04 (Python 3.12) |
| Extraction accuracy | `tests/answer_key.toml`, typed by hand from the advertisement, compared field by field | 35 numeric fields and 3 dates match |
| Calculations | Hand-worked values in the answer key | 19 of 19 match after rounding |
| Workbook formulas | `python scripts/verify_excel.py out/tonbo/v1/IPO_Working.xlsx` recalculates in Microsoft Excel | 24 of 24 formula results equal the engine's unrounded results |
| Audit log | Tests edit one logged value and re-verify | Tampering is detected |

Not yet tested: any scanned page (OCR is not built), the 554-page RHP, AU's policy extract and
templates, Mainboard versus SME template switching, and drafting time against a manual baseline.

## Security and privacy

- Only public documents are in the repository. `.gitignore` blocks `data/private/`, `data/internal/`,
  `.env` files, keys and databases.
- Holdings and exposure figures in the demo are synthetic and labelled TEST DATA in every output.
- Every source file is checksummed at ingestion; a changed file fails the run.
- No network access, no external API and no secrets are used.

## Roadmap (prototype phase, 10-20 December 2026)

See [architecture.md](docs/architecture.md). In order: OCR for scanned pages (Tesseract, English and
Hindi), RHP ingestion with model-proposed fields that must carry a cited span, AU's templates and
policy clauses once received, a browser review screen over the same state, and a timed comparison
against manual drafting.

## License

MIT. See [LICENSE](LICENSE). The included advertisement is a public statutory document and is not
covered by the licence.
