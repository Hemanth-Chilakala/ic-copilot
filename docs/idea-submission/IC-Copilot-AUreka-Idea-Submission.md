# IC Copilot — AUreka idea submission

**Participant:** Hemanth Chilakala (solo)
**Problem statement:** PS2, AI-Powered IPO Note and Investment Working Automation
**Reference case:** Tonbo Imaging India Limited

> **One-line pitch:** IC Copilot drafts the IPO Working, IC note, exception report and audit trail.
> Every material fact cites its source page, every calculated metric shows its formula and inputs,
> and a human approves every output. The demo runs on Tonbo's public advertisement; the prototype
> adds the RHP, anchor and AU policy inputs.

---

## 1. The problem

AU Bank's Debt Capital Markets (DCM) team appraises IPO investments manually. An analyst reads offer
documents such as Tonbo's 554-page red herring prospectus (RHP), gathers anchor and market data,
applies the Investment Policy clause by clause, and drafts the IPO Working in Excel and the
Investment Committee (IC) note in Word.

A reviewer has to be able to answer three questions about that draft:

- Can two analysts reproduce the same figures?
- Can each figure be traced to its source?
- Was every applicable limit tested?

AU asked for decision support that extracts facts with page-level citations, runs deterministic
calculations and policy checks, flags exceptions, and generates the IPO Working, IC note draft,
exception report and audit trail. Humans review and approve every output, and the system never makes
or executes an investment decision.

## 2. The idea

Sections 2, 4 and 5 describe the planned prototype. Section 8 lists what the proof of concept already
runs: there, extraction uses layout locators instead of a model, and narrative uses template sentences.

In both drafts, every entry carries one of three labels:

1. **Extracted fact.** The model proposes a value only together with the text span it came from. The
   value is stored with its file, page, unit, period, confidence score and validation status. Missing
   mandatory fields are flagged as critical or non-critical, never filled in.
2. **System calculation.** Python computes each derived metric on unrounded values and shows the
   formula, inputs, unit, period and sources. The model does no arithmetic.
3. **Narrative.** Prose is written only from verified facts and calculations. The proof of concept
   uses template sentences; in the prototype a model drafts them, labelled as AI-generated.

The recommendation fields stay with the human reviewer.

## 3. Worked examples on Tonbo's public data

Tonbo figures cite its price-band advertisement (page numbers in brackets refer to the 6-page copy
listed under Sources). The bank holdings and the
swapped value are hypothetical test inputs, and the holding limit comes from AU's brief.

- **Which 1.00% passes?** Tonbo has 57,282,100 post-offer shares (p. 1), so 1% is exactly 572,821
  shares. A hypothetical bank holding of 572,820 shares is approximately 0.99999825%, and one of 572,821
  shares is exactly 1%. Both display as 1.00%, but only the first meets "bank holding below 1%". IC Copilot
  tests the unrounded value and shows the formula and the clause.
- **Basic or diluted?** At the ₹700 cap, FY2026 basic EPS of ₹9.19 gives a P/E of 76.17×, and diluted
  EPS of ₹8.88 gives 78.83× (p. 5). The two bases differ by 2.66×. IC Copilot stores both values with
  their column and page, recomputes each printed ratio as a cross-check, and the draft names the basis
  it uses.
- **A swapped value.** FY2024 basic EPS is ₹62.61 and diluted EPS is ₹13.63 (p. 5). If extraction put
  62.61 in the diluted field, the weighted-average diluted EPS would recompute to ₹19.11 against the
  printed ₹10.95, so the conflict goes to the reviewer. With the correct value, the recomputation
  (8.88 × 3 + 12.70 × 2 + 13.63 × 1) ÷ 6 gives exactly 10.945. Rounding half-up matches the printed
  ₹10.95; half-even rounding would give ₹10.94, so the rounding rule is tested too.
- **A loss in the latest quarter.** The three-year profitability check uses positive FY2024–FY2026 EPS
  as a proxy, pending restated profit after tax and AU's policy definition, so it reports conditional
  rather than pass. The quarter ended 30 June 2026 shows EPS of −₹3.20 (p. 5, not annualised), which
  the demo raises as a risk for the reviewer.

## 4. Features, mapped to AU's tasks (planned prototype)

Already built for the advertisement: the document register with checksums, cited extraction,
deterministic calculations and policy checks, the exception report, the four outputs, corrections,
versioning, approval and the hash-chained audit log. Everything that needs the RHP, AU's files, OCR or
a model is planned.

- **Task 1, ingestion and parsing.** The reviewer uploads the RHP, anchor allocation file, redacted
  Investment Policy extract, approved public-data snapshots and output templates. Each file is logged
  with an ID, file name, type, version or date, source owner, confidentiality level, checksum and
  ingestion timestamp. Scanned pages go through OCR: the
  policy extract and the price-band advertisements, including the Hindi Jansatta edition. Market
  snapshots keep their retrieval timestamp, which is shown on every changeable market figure.
- **Task 2, field extraction with citations.** All mandatory issuer, issue, financial, valuation,
  market, risk, objects-of-issue and anchor fields, each with unit, period, source file, page or
  section, confidence score and validation status. Where table extraction is uncertain, the page image
  or source excerpt is shown.
- **Task 3, source validation and exceptions.** The source hierarchy is applied: the RHP first, then
  official exchange, issuer or lead-manager filings, the anchor filing, the Investment Policy, approved
  public snapshots, and finally previous notes, which guide format and logic only. Conflicts are never
  silently resolved. Each one becomes an exception that records the reviewer's selected value,
  rationale, source and timestamp. The exception report covers missing fields, conflicting values,
  stale market data, unsupported calculations, low-confidence items and policy breaches.
- **Task 4, calculation and policy compliance.** Margins, growth, leverage, returns, valuation
  multiples, anchor concentration and exposure are computed on unrounded values, with division by
  zero, negative denominators and non-comparable periods flagged. Configurable rules with exact clause
  references cover the seven mandatory checks: BBB− stable rating; ₹2,000 crore post-issue market cap;
  profitability for the preceding three years; 10% post-issue free float; bank holding below 1%;
  ₹50 crore industry/group allotment concentration; and 5% stop-loss from acquisition price. Issuer,
  instrument, annual and exposure limits are tested with utilisation and headroom. Operators and applicability are
  transcribed from AU's dated policy extract. Each check returns pass, fail, conditional or manual
  review, and an automated conclusion is blocked when the policy version or inputs are uncertain.
- **Task 5, IPO Working and IC note generation.** The IPO Working (Excel) and draft IC note
  (Word/PDF) come from configurable, reusable templates for Mainboard and SME IPOs, to be checked
  against AU's samples on receipt. Each output labels extracted facts, system calculations and AI
  narrative, cites a source and page for every material fact, and marks unavailable or non-applicable
  fields without affecting the rest.
- **Task 6, reviewer workflow, versioning and audit trail.** Reviewers comment, correct values with a
  captured reason, approve and regenerate without overwriting source data. The system keeps
  version and approval history, each note section's review status, each metric's exception status, and
  each policy test's threshold, actual value and reviewer note. The audit log records the actor,
  action, source file and page or section, before and after values, rationale, timestamp and version. Access controls and masking apply by
  confidentiality level.

## 5. Architecture and data handling (planned prototype)

The prototype will be a single Python application: FastAPI, SQLite and a background extraction worker.
The proof of concept is a command-line tool built on PyMuPDF layout locators, Python decimal
arithmetic, openpyxl and python-docx.

- **Parsing:** pdfplumber for text and table coordinates, Tesseract OCR (English and Hindi) for scanned
  pages, and PDF.js for the in-app source viewer with highlighting.
- **Extraction and narrative:** a local language model via Ollama proposes fields under a strict JSON
  schema and drafts narrative from verified records. Each field needs a cited text span, and table
  fields also need a matching row and column. The model is benchmarked on the demo laptop first, and a bank-approved
  hosted model can replace it.
- **Calculations and rules:** Python decimal arithmetic with unit tests; policy rules as declarative
  files carrying clause references.
- **Outputs:** openpyxl for the IPO Working, python-docx for the IC note, plus the exception report and
  an append-only, hash-chained audit log.

**Data handling:** the demo uses public filings and synthetic holdings. AU's internal files stay with
authorised reviewers on an approved host, the model sees only the excerpts it needs, and exports are
masked by confidentiality level. Out of scope: investment decisions, trading, return forecasts and live
scraping.

## 6. Evaluation plan against AU's acceptance targets

| Area | Weight | AU's acceptance target | How we will test it |
|---|---:|---|---|
| Extraction accuracy | 20% | At least 95% for mandatory fields | Correct fields ÷ all mandatory fields, scored before any human edits; a missed field counts as wrong |
| Numerical accuracy | 20% | 100% for formula-driven calculations | Recalculate the exported Excel and compare every result with a hand-built answer key frozen before testing |
| Source traceability | 15% | 100% of material facts linked to source and page | Check every material fact for a citation and verify it against the cited page |
| Policy compliance | 15% | All applicable limits tested; breaches and uncertainty flagged | Inputs just below, at and above each threshold, plus a missing input and an outdated policy version |
| Output completeness | 10% | At least 90% of standard note sections populated | Count populated sections against AU's sample IC note once received |
| Productivity | 10% | At least 60% less first-draft preparation time | Time manual and assisted drafts to the same review standard, corrections included: (manual − assisted) ÷ manual |
| Usability and auditability | 10% | Reviewer can correct, approve, regenerate and inspect version history | Scripted reviewer session; check that the audit export records every change |

Numerical accuracy, traceability and policy compliance carry 50% of the score combined
(20% + 15% + 15%). The deterministic design targets these three directly.

## 7. Feasibility: a solo build, 10–20 December

The proof of concept in section 8 already runs the deterministic core. The prototype phase adds:

- **12 Dec:** English and Hindi OCR for scanned pages, and one cited valuation from them.
- **15 Dec:** RHP extraction, where a local model proposes fields and code accepts only cited spans;
  policy boundary tests.
- **17 Dec:** AU's templates and policy, an interactive review screen, and four versioned outputs.
- **20 Dec:** deployed and offline builds, a fresh-case rehearsal and a timed comparison against
  manual drafting.

A second issuer is added only after the core works. If the model fails during a demo, the source
viewer, the deterministic checks and manual entry with attribution still work.

## 8. Working proof of concept

The deterministic core already runs on Tonbo's public price-band advertisement:
[github.com/Hemanth-Chilakala/ic-copilot](https://github.com/Hemanth-Chilakala/ic-copilot).

- 54 fields extracted, each cited to its page and bounding box; table values also to their row and
  column. 7 required inputs (anchor book, rating, restated profit after tax, free float and others)
  are flagged and left blank in this run.
- 12 of 14 printed figures match at the printed precision. The other two, the offer-for-sale amounts, carry a
  footnote about the ₹65 employee discount; the engine raises them as exceptions instead of accepting
  a number it cannot reproduce.
- Risks are raised from the data: a loss in the June 2026 quarter and negative operating cash flow
  in FY2025 and FY2026.
- Microsoft Excel recalculates all 26 formulas in the exported IPO Working to the engine's values.
- The swapped-EPS scenario is caught, corrected with a reason, saved as version 2 and logged in a
  hash-chained audit trail that detects tampering. A correction that is not printed at the field's
  own source location is kept as an uncited override, and everything that depends on it is held for
  review. Approval leaves the reviewed files unchanged and records their hashes.
- 40 tests pass on Windows and Ubuntu, run automatically by GitHub Actions.

Limits: public data only; extraction uses layout locators rather than a language model; OCR is not
built yet; the policy file is a labelled representative, not AU's Investment Policy.

## 9. The ask

A shadow pilot on three completed DCM cases. DCM chooses the cases and checks our answer key. Figures
are verified against the filings, and policy results against dated clauses. The pilot runs alongside
the normal process, so no live decision depends on it.

---

**Sources:** AU Small Finance Bank, PS2 problem statement, "AI-Powered IPO Note and Investment Working
Automation" (HackerEarth); Tonbo Imaging India Limited, price-band advertisement, pp. 1 and 5
([copy](https://live.jmfl.com/od/UploadedFiles/1ACACE31-A0DB-415D-B763-B1A5992D36D6.pdf)).
