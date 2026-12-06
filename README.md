# IC Copilot

[![tests](https://github.com/Hemanth-Chilakala/ic-copilot/actions/workflows/tests.yml/badge.svg)](https://github.com/Hemanth-Chilakala/ic-copilot/actions/workflows/tests.yml)

Evidence-first decision support for IPO appraisal, built for **AUreka by AU Small Finance Bank**,
Problem Statement 2 (*AI-Powered IPO Note and Investment Working Automation*). Reference case:
Tonbo Imaging India Limited.

IC Copilot drafts the IPO Working, the Investment Committee (IC) note, the exception report and the
audit trail. Extracted facts carry their source page; table values also carry their row and column.
Every calculated metric shows its formula and inputs. A reviewer corrects and approves drafts; the
system never makes or executes an investment decision.

> **Status: proof of concept on public data.** The deterministic core runs on Tonbo's 6-page
> price-band advertisement. Not built yet: OCR, language-model extraction, the 554-page RHP and AU's
> data package (policy extract, exposure summary, templates). The policy file is a labelled
> representative, not AU's Investment Policy.

**Look first:** [sample outputs](docs/sample-output/README.md) ·
[idea deck (PDF)](docs/idea-submission/IC-Copilot-AUreka-Idea-Submission.pdf) ·
[written submission](docs/idea-submission/IC-Copilot-AUreka-Idea-Submission.md) ·
[3-minute video walkthrough](https://drive.google.com/file/d/1Du6w_btThrrZPk9BK9NAadyn1gKoeU9R/view?usp=sharing)
([script](docs/video/script.md))

## Two examples from the run

**Which EPS?** At the Rs 700 cap, FY2026 diluted EPS of Rs 8.88 gives a P/E of **78.83x**; basic EPS
of Rs 9.19 gives **76.17x** (advertisement p. 5). The engine stores both with their column and
reproduces both printed ratios. If FY2024 basic EPS (62.61) is planted in the diluted field, it is
caught twice: the value sits outside its column, and the weighted-average diluted EPS recomputes to
**19.11** against the printed **10.95**.

**Which 1.00%?** With 57,282,100 post-offer shares (p. 1), a holding of 572,820 shares is
0.99999825% and passes "bank holding below 1%". A holding of 572,821 shares is exactly 1% and fails.
Both display as 1.00%. The holdings are synthetic test inputs.

## What the run produces

| Case | Result |
|---|---|
| Baseline | 54 fields extracted with citations. 7 required inputs (anchor book, rating, restated profit after tax, free float and others) are flagged and left blank in this run. 12 of 14 printed figures match at printed precision; the 2 that are not (offer-for-sale amounts) carry a footnote about the Rs 65 employee discount and are raised as exceptions. Risks flagged: a loss in the latest quarter and negative operating cash flow. |
| Swapped EPS (test data) | Caught by cell placement and by the weighted-average check. A reviewer corrects it with a reason; the value is re-found in its cell, version 2 is generated, version 1 is kept, and the audit log records the change with its source page. |
| Holding at the limit (test data) | 572,821 shares fails P5; the breach is marked TEST DATA. |

Policy checks report **PASS, FAIL, CONDITIONAL or MANUAL REVIEW**. AU's brief gives the thresholds
for the seven mandatory checks but, apart from "below 1%", not the operators; where an operator is
assumed the result is CONDITIONAL and the automated conclusion stays blocked. Limits whose values are
in AU's private files go to manual review.

Reviewer safeguards: a correction needs a reason and is accepted as `corrected` only if the revised
value is printed at the field's own source location (its table cell, or its labelled text line). The
same number printed elsewhere is not evidence. Otherwise it is an `uncited override`: its old citation
moves to history, and every calculation, printed-figure comparison and policy check that uses it is held
for review. Risk text is generated only from cited, verified values.

Approval binds to the stored version and to the exact bytes the reviewer saw. Each version's file
hashes are recorded in the audit chain when it is published; approval checks the files against them,
rewrites nothing, and adds an audit event plus `approval_receipt.json`. It is refused if a generated
file, a configuration file or the source changed since the run, or if the audit chain does not match
the case state. Audit events and the case state are committed together: a failure rolls both back.
One command at a time can change a case. Sources are read once, so extraction, evidence checks and
previews use the same bytes as the recorded checksum. `--force` replaces a prior run only if it is an
intact case holding nothing but generated files, and only after the new run is complete.

## How it works

```
 source PDF ──► ingest ──► extract + cite ──► validate ──► calculate + check ──► generate
 (checksum)     doc ID,    value, unit,       duplicate    Decimal on unrounded   IPO Working (.xlsx)
                owner,     period, page,      printings,   values; printed        IC note draft (.docx)
                class,     bbox; tables:      column       figures re-derived;    exception report (.md)
                hierarchy  row + column       placement,   policy rules with      audit trail (.md/.jsonl)
                                              missing      clauses                review page (.html)
                                                  │
                     reviewer: correct with a reason ─► new version, original kept, approval reset
                     reviewer: approve ─► receipt + audit event; reviewed files unchanged
```

| Label in the outputs | Produced by | Rule |
|---|---|---|
| Extracted fact | `extract.py` | Accepted only with a citation. A locator that matches nothing, or more than once, records the field as not located. |
| System calculation | `engine.py` | Python `decimal` on unrounded values; written to the workbook as a live Excel formula. |
| Template narrative | `outputs.py` | Sentences assembled only from verified fields and calculations. A local model drafts this text in the full build. |

## Quickstart

Requires Python 3.11 or later.

```bash
git clone https://github.com/Hemanth-Chilakala/ic-copilot.git
cd ic-copilot
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -e .

python scripts/fetch_sources.py      # downloads the advertisement and checks its SHA-256
python scripts/run_demo.py           # all three cases, outputs under out/ (add --force to rerun)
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
`exception_report.md`, `audit_trail.md`, `exceptions.json` and `review.html`, plus
`approval_receipt.json` once approved. Open `review.html` in a
browser and expand a field to see its highlighted source excerpt. The workbook is a protected,
versioned snapshot: its calculations are live formulas, but policy results do not update if a cell is
edited. Set `IC_COPILOT_NOW` to an ISO timestamp for reproducible outputs.

## Project structure

```
ic-copilot/
├── src/ic_copilot/
│   ├── ingest.py        # register documents: ID, owner, classification, SHA-256, hierarchy rank
│   ├── extract.py       # layout locators -> values with page and bbox (tables: row and column)
│   ├── numbers.py       # strict printed-number parsing, rounding, a Decimal expression evaluator
│   ├── engine.py        # calculations, guards, duplicate-printing checks, policy rules, exceptions
│   ├── pipeline.py      # runs, source-checked corrections, approval receipts, versioning, rollback
│   ├── outputs.py       # Excel working, Word note, exception report, audit trail, HTML review page
│   ├── audit.py         # append-only, hash-chained audit log with a recorded head
│   └── cli.py           # command-line interface
├── cases/tonbo/
│   ├── case.toml        # documents, checksums, reviewer inputs (synthetic values labelled)
│   ├── fields.toml      # 61 field specifications; 7 have no source in the advertisement
│   ├── metrics.toml     # 26 calculations and 4 duplicate-printing checks
│   └── scenarios.toml   # labelled test scenarios
├── policy/representative_policy.toml   # 11 rules; representative, not AU's policy
├── data/public/SOURCES.md              # where the source comes from (the PDF itself is fetched)
├── tests/               # 40 tests and a hand-typed answer key
├── scripts/             # fetch_sources.py, run_demo.py, verify_excel.py
└── docs/                # architecture, idea submission, sample outputs, video
```

## Verification

| Check | How | Result |
|---|---|---|
| Tests | `python -m unittest discover -s tests -v`, also run by GitHub Actions on Ubuntu and Windows with Python 3.11 and 3.13 | 40 tests pass |
| Extraction | `tests/answer_key.toml`, typed by hand from the advertisement, compared field by field | 50 numeric fields and 3 dates match |
| Calculations | hand-worked values in the answer key | 21 of 21 match after rounding |
| Workbook formulas | `python scripts/verify_excel.py <workbook>` recalculates in Microsoft Excel (needs `pywin32`) or LibreOffice (`soffice` on PATH) and compares with the engine's unrounded results; every computed row must hold a live formula | 26 of 26 equal, in each of the four sample workbooks |
| Audit log | tests edit one logged value and remove the last line | both detected (the second through the head recorded in the case state) |

Not yet tested: scanned pages (no OCR), the RHP, AU's policy extract and templates, Mainboard versus
SME template switching, and drafting time against a manual baseline.

Known limitations: table locators check the row label and the column's position but not the column
header text, so a re-laid-out table needs its locator updated. Risk-factor items 12 to 16, 18 and 19
are printed without the heading pattern the extractor uses and are listed for a manual read.

## Security and privacy

- Only public material is used. The advertisement is fetched from the publisher and checksum-checked
  rather than redistributed, because it is marked not for distribution outside India. The sample
  outputs include short excerpts of it as citation evidence.
- `.gitignore` blocks `data/private/`, `data/internal/`, run state, `.env` files, keys and databases.
- Holdings and exposure figures are synthetic and marked TEST DATA in every output that uses them.
- No external API, no secrets, no network access except `fetch_sources.py`.

## Roadmap (prototype phase, 10-20 December 2026)

See [architecture.md](docs/architecture.md): OCR for scanned pages (English and Hindi), RHP ingestion
with model-proposed fields that must carry a cited span, AU's templates and policy clauses, a browser
review screen over the same state, and a timed comparison against manual drafting.

## License

MIT. See [LICENSE](LICENSE). Source documents are not included and are not covered by the licence.
