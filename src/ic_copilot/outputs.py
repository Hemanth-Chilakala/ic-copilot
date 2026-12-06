"""The four outputs: IPO Working (Excel), IC note draft (Word), exception report and audit trail.

A self-contained HTML review page is generated alongside them for the reviewer.
"""
from __future__ import annotations

import base64
import html
import json
import re
from decimal import Decimal
from pathlib import Path

import pymupdf
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .audit import AuditLog
from .extract import open_pdf
from .engine import LOW_CONFIDENCE, TRUSTED_STATUSES
from .models import Field
from .numbers import fmt, fmt_unrounded

PURPLE = "4C1D6E"
LABELS = {
    "fact": ("Extracted fact", RGBColor(0x9A, 0x5B, 0x00)),
    "calc": ("System calculation", RGBColor(0x7A, 0x2E, 0x8E)),
    "narr": ("Template narrative", RGBColor(0x4C, 0x1D, 0x6E)),
    "na": ("Not available", RGBColor(0x8A, 0x80, 0x90)),
    "nx": ("Not extracted yet", RGBColor(0x8A, 0x80, 0x90)),
    "rev": ("For the reviewer", RGBColor(0xB4, 0x23, 0x23)),
}


def write_all(case, state: dict, entry: dict, vdir: Path, result: dict, fields: list[Field], lists: dict,
              pending_event: bool = False) -> None:
    """Write every output for one version. With pending_event, the caller rewrites the audit trail after
    logging the generation event."""
    vdir.mkdir(parents=True, exist_ok=True)
    out_dir = vdir.parent
    audit = AuditLog(out_dir / "audit_log.jsonl").events()
    ctx = _Context(case, state, entry, result, fields, lists, audit)
    write_workbook(ctx, vdir / "IPO_Working.xlsx")
    write_note(ctx, vdir / "IC_Note_draft.docx")
    write_exception_report(ctx, vdir / "exception_report.md")
    write_audit_trail_file(state, out_dir, vdir / "audit_trail.md")
    with open(vdir / "exceptions.json", "w", encoding="utf-8") as fh:
        json.dump({"banner": ctx.banner(), "version": ctx.version, "exceptions": entry["exceptions"]}, fh, indent=1,
                  ensure_ascii=False)
    write_review_page(ctx, vdir / "review.html")


class _Context:
    def __init__(self, case, state, entry, result, fields, lists, audit):
        self.case, self.state, self.entry, self.result = case, state, entry, result
        self.fields, self.lists, self.audit = fields, lists, audit
        self.f = {x.field_id: x for x in fields}
        self.m = {x.metric_id: x for x in result["metrics"]}
        self.version = entry["version"]
        self.inputs = entry["inputs"]
        self.synthetic = sorted(k for k, v in self.inputs.items() if v.get("synthetic"))
        self.test = bool(state.get("scenario")) or any(x.test_data for x in fields) or bool(self.synthetic)
        self.suspect = {r for e in result["exceptions"] if e.kind in ("cell placement", "uncited override",
                                                                       "conflicting value", "extraction failure")
                        for r in e.refs}

    def cite(self, field_id: str) -> str:
        x = self.f.get(field_id)
        return f"[{x.citation.doc_id} p.{x.citation.page}]" if x and x.citation else "[not cited]"

    def v(self, field_id: str, places: int = 2) -> str:
        x = self.f.get(field_id)
        if x is None or x.value is None:
            return "n/a"
        text = fmt(x.value, places) if isinstance(x.value, Decimal) else str(x.value)
        return text + (" (SUSPECT, see exceptions)" if field_id in self.suspect else "")

    def mv(self, metric_id: str, places: int = 2) -> str:
        x = self.m.get(metric_id)
        if not x or x.result is None:
            return "n/a"
        tag = "" if x.status in ("ok", "mismatch") else f" ({x.status.upper()}, see exceptions)"
        return fmt(x.result, places) + tag

    def reproduces(self, *metric_ids: str) -> bool:
        return all(self.m.get(i) is not None and self.m[i].matches_printed for i in metric_ids)

    def trusted(self, field_id: str):
        """The value only if it is cited, confident and not suspect; otherwise None."""
        x = self.f.get(field_id)
        if (x is None or not isinstance(x.value, Decimal) or x.citation is None or x.status not in TRUSTED_STATUSES
                or x.confidence < LOW_CONFIDENCE or field_id in self.suspect):
            return None
        return x.value

    def banner(self) -> str:
        parts = [f"DRAFT FOR REVIEW - version {self.version} - {self.entry['approval']['status']} at generation "
                 "(an approval is recorded in approval_receipt.json and the audit log; this file is not rewritten)",
                 "decision support only; no investment decision is made by this system"]
        if self.test:
            what = [f"scenario {self.state['scenario']}"] if self.state.get("scenario") else []
            if self.synthetic:
                what.append("synthetic inputs: " + ", ".join(self.synthetic))
            parts.insert(1, "TEST DATA (" + "; ".join(what or ["labelled test values"]) + ")")
        if self.state.get("policy_representative"):
            parts.append(f"policy {self.state['policy_version']} is representative, not AU's")
        return " | ".join(parts)


# ---------------------------------------------------------------- Excel
HEAD = Font(bold=True, color="FFFFFF")
HEAD_FILL = PatternFill("solid", fgColor=PURPLE)
WRAP = Alignment(wrap_text=True, vertical="top")


def _sheet(wb, title, headers, widths):
    ws = wb.create_sheet(title)
    ws.append(headers)
    for c in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=c)
        cell.font, cell.fill, cell.alignment = HEAD, HEAD_FILL, WRAP
        ws.column_dimensions[get_column_letter(c)].width = widths[c - 1]
    ws.freeze_panes = "A2"
    return ws


def _excel_formula(expr: str, refs: dict[str, str]) -> str:
    return "=" + re.sub(r"\{([a-z0-9_]+)\}", lambda m: refs[m.group(1)], expr).replace(" ", "")


def write_workbook(ctx: _Context, path: Path) -> None:
    wb = Workbook()
    cover = wb.active
    cover.title = "Cover"
    rows = [
        ("IPO Working", ctx.state["issuer"]),
        ("Status", ctx.banner()),
        ("Case", ctx.state["case_id"]),
        ("Issue type / template", ctx.state["issue_type"]),
        ("Appraisal cutoff", ctx.state["appraisal_cutoff"]),
        ("Version", ctx.version),
        ("Created", f"{ctx.entry['created_at']} by {ctx.entry['created_by']}"),
        ("Change", ctx.entry["change_note"]),
        ("Policy version", ctx.state["policy_version"]),
        ("Compliance conclusion", ctx.entry["conclusion"]),
        ("How to read", "Fields: extracted facts with page citations. Calculations: live Excel formulas over "
                        "the Fields and Inputs sheets; column E holds the engine's unrounded Python result for "
                        "comparison. Nothing in this workbook is an investment decision."),
        ("Snapshot", "This workbook is a versioned snapshot. Sheets are protected without a password so they "
                     "are not changed by accident; policy results are not live formulas and do not update if an "
                     "input is edited. Make changes through a reviewer correction, which creates a new version. "
                     "Formula results appear when the file is opened in Excel, which recalculates on open."),
    ]
    for r in rows:
        cover.append(r)
    cover.column_dimensions["A"].width = 24
    cover.column_dimensions["B"].width = 120
    cover["A1"].font = Font(bold=True, size=14, color=PURPLE)
    for row in cover.iter_rows():
        for c in row:
            c.alignment = WRAP

    src = _sheet(wb, "Sources", ["Doc ID", "File", "Type", "Version/date", "Owner", "Confidentiality", "SHA-256",
                                 "Ingested", "Pages", "Hierarchy"], [8, 34, 30, 12, 34, 14, 66, 22, 7, 40])
    for d in ctx.state["documents"]:
        src.append([d["doc_id"], d["file_name"], d["doc_type"], d["version_date"], d["source_owner"],
                    d["confidentiality"], d["sha256"], d["ingested_at"], d["pages"],
                    f"{d['hierarchy_rank']}. {d['hierarchy_label']}"])

    refs: dict[str, str] = {}
    fs = _sheet(wb, "Fields", ["Field ID", "Field", "Value", "Unit", "Period", "Source", "Page",
                               "Table > row > column", "Confidence", "Status", "Critical", "Note"],
                [26, 44, 16, 13, 11, 8, 6, 70, 11, 13, 8, 60])
    for n, x in enumerate(ctx.fields, start=2):
        c = x.citation
        fs.append([x.field_id, x.name, x.value if x.value is not None else "MISSING", x.unit, x.period,
                   c.doc_id if c else "", c.page if c else "",
                   " > ".join(p for p in (c.table, c.row, c.column) if p) if c else "",
                   x.confidence, ("TEST DATA: " if x.test_data else "") + x.status, "yes" if x.critical else "",
                   (f"original {x.original_value}; " if x.original_value is not None else "") + x.note])
        refs[x.field_id] = f"Fields!$C${n}"
        if x.status in ("missing", "not-located", "override-uncited") or x.field_id in ctx.suspect:
            fs.cell(row=n, column=3).font = Font(color="B42323", bold=True)

    inp = _sheet(wb, "Inputs", ["Input", "Value", "Label", "Synthetic"], [30, 14, 60, 10])
    for n, (k, spec) in enumerate(ctx.inputs.items(), start=2):
        inp.append([k, Decimal(str(spec["value"])), spec.get("label", ""), "TEST DATA" if spec.get("synthetic") else ""])
        refs[k] = f"Inputs!$B${n}"

    calc = _sheet(wb, "Calculations", ["Metric ID", "Metric", "Formula", "Excel result", "Engine result (unrounded)",
                                       "Unit", "Printed value", "Reproduces printed?", "Status", "Inputs", "Note"],
                  [26, 46, 60, 16, 26, 11, 14, 20, 14, 70, 60])
    for n, m in enumerate(ctx.result["metrics"], start=2):
        refs[m.metric_id] = f"Calculations!$D${n}"
    for n, m in enumerate(ctx.result["metrics"], start=2):
        # A formula is written only where the engine produced a result; rejected calculations show n/a.
        formula = _excel_formula(m.expr, refs) if m.result is not None else "n/a"
        inputs = "; ".join(f"{i}={_input_text(ctx, i)}" for i in m.inputs)
        calc.append([m.metric_id, m.name, m.formula, formula,
                     fmt_unrounded(m.result, 12) if m.result is not None else "n/a", m.unit,
                     m.printed_value if m.printed_value is not None else "",
                     {True: "yes", False: "NO", None: ""}[m.matches_printed], m.status, inputs,
                     "; ".join(m.flags + ([m.note] if m.note else []))])
        calc.cell(row=n, column=4).number_format = "#,##0.0000"
        if m.matches_printed is False:
            calc.cell(row=n, column=8).font = Font(color="B42323", bold=True)

    pol = _sheet(wb, "Policy tests", ["Rule", "Check", "Policy clause", "Threshold", "Actual", "Status", "Operator",
                                      "Operator source", "Utilisation", "Headroom", "Note", "Reviewer note"],
                 [6, 34, 54, 34, 34, 15, 14, 14, 11, 14, 70, 30])
    for p in ctx.result["policy"]:
        pol.append([p.rule_id, p.name, p.clause, p.threshold, p.actual, p.status, p.operator, p.operator_source,
                    p.utilisation, p.headroom, p.note, p.reviewer_note])
    pol.append([])
    pol.append(["", "Conclusion", ctx.entry["conclusion"]])

    exc = _sheet(wb, "Exceptions", ["ID", "Severity", "Type", "Subject", "Detail", "References", "Test data"],
                 [6, 10, 24, 40, 100, 40, 10])
    for e in ctx.result["exceptions"]:
        exc.append([e.exc_id, e.severity, e.kind, e.subject, e.detail, ", ".join(e.refs), "yes" if e.test_data else ""])

    aud = _sheet(wb, "Audit", ["Seq", "Time", "Actor", "Action", "Version", "Detail", "Hash"],
                 [6, 24, 18, 22, 8, 90, 66])
    for ev in ctx.audit:
        aud.append([ev["seq"], ev["ts"], ev["actor"], ev["action"], ev["version"], _event_detail(ev), ev["hash"]])

    for ws in wb.worksheets[1:]:
        for row in ws.iter_rows(min_row=2):
            for c in row:
                c.alignment = WRAP
    for ws in wb.worksheets:
        ws.protection.sheet = True  # no password: a guard against accidental edits, not a security control
        ws.protection.formatColumns = False
    wb.calculation.fullCalcOnLoad = True
    wb.save(path)


def _input_text(ctx: _Context, key: str) -> str:
    if key in ctx.f:
        x = ctx.f[key]
        return f"{x.value} {ctx.cite(key)}"
    if key in ctx.inputs:
        return f"{ctx.inputs[key]['value']} [input{', TEST DATA' if ctx.inputs[key].get('synthetic') else ''}]"
    if key in ctx.m:
        return f"{fmt_unrounded(ctx.m[key].result, 8)} [calc]"
    return "?"


def _event_detail(ev: dict) -> str:
    skip = {"seq", "ts", "actor", "action", "version", "hash", "prev_hash"}
    return "; ".join(f"{k}={v}" for k, v in ev.items() if k not in skip)


# ---------------------------------------------------------------- Word
def _p(doc, kind: str, text: str):
    label, color = LABELS[kind]
    para = doc.add_paragraph()
    r = para.add_run(f"[{label}] ")
    r.bold = True
    r.font.size = Pt(8.5)
    r.font.color.rgb = color
    para.add_run(text)
    para.paragraph_format.space_after = Pt(4)
    return para


def _table(doc, headers, rows):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Light Grid Accent 4"
    for i, h in enumerate(headers):
        t.rows[0].cells[i].text = h
    for row in rows:
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = str(v)
    for row in t.rows:
        for c in row.cells:
            for p in c.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(8.5)
    doc.add_paragraph()
    return t


def write_note(ctx: _Context, path: Path) -> None:
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name = "Calibri"
    st.font.size = Pt(10)
    ban = doc.add_paragraph()
    br = ban.add_run(ctx.banner())
    br.bold = True
    br.font.size = Pt(8.5)
    br.font.color.rgb = RGBColor(0xB4, 0x23, 0x23)
    doc.add_heading(f"Investment Committee note (draft): {ctx.state['issuer']} IPO", level=0)
    leg = doc.add_paragraph()
    leg.add_run("Every body paragraph is labelled: Extracted fact (with source and page), System calculation "
                "(deterministic Python; the formula is in the IPO Working), Template narrative (generated only "
                "from verified records), Not available (the ingested documents do not contain it) or For the "
                "reviewer. Sources: ").italic = True
    leg.add_run("; ".join(f"{d['doc_id']} = {d['doc_type']} ({d['file_name']}, {d['confidentiality']})"
                          for d in ctx.state["documents"])).italic = True

    pol = ctx.result["policy"]
    counts = {s: sum(p.status == s for p in pol) for s in ("PASS", "FAIL", "CONDITIONAL", "MANUAL_REVIEW")}

    doc.add_heading("1. Executive summary", level=1)
    _p(doc, "narr",
       f"{ctx.state['issuer']} is offering {ctx.v('ofs_shares', 0)} equity shares entirely through an offer for sale "
       f"{ctx.cite('fresh_issue')} at a price band of Rs {ctx.v('price_floor')} to Rs {ctx.v('price_cap')} per share "
       f"{ctx.cite('price_cap')}. At the cap, post-offer market capitalisation is Rs {ctx.mv('mcap_cap_cr')} crore "
       f"[calc] and the issue is priced at {ctx.mv('pe_diluted_cap')}x FY2026 diluted EPS of Rs "
       f"{ctx.v('eps_diluted_fy2026')} {ctx.cite('eps_diluted_fy2026')}, against an industry peer-group average of "
       f"{ctx.v('peer_avg_pe')}x {ctx.cite('peer_avg_pe')}.")
    _p(doc, "calc", f"Policy checks: {counts['PASS']} pass, {counts['FAIL']} fail, {counts['CONDITIONAL']} conditional, "
                    f"{counts['MANUAL_REVIEW']} manual review. {ctx.entry['conclusion']}")
    crit = [e for e in ctx.result["exceptions"] if e.severity == "critical"]
    _p(doc, "calc", f"{len(ctx.result['exceptions'])} exceptions are open ({len(crit)} critical). See the exception report.")

    doc.add_heading("2. Company and industry profile", level=1)
    _p(doc, "nx", "The advertisement's risk-factor text describes the business in outline (D2 pp. 1-3), but this "
                  "proof of concept does not extract it. A full profile needs the RHP sections 'Our Business' and "
                  "'Industry Overview'.")

    doc.add_heading("3. Issue details", level=1)
    rows = []
    for fid in ("price_floor", "price_cap", "face_value", "min_bid_lot", "ofs_shares", "post_offer_shares",
                "employee_discount", "fresh_issue", "anchor_bid_date", "bid_open_date", "bid_close_date"):
        x = ctx.f[fid]
        rows.append([x.name, ctx.v(fid, 0 if x.unit in ("shares",) else 2), x.unit, ctx.cite(fid)])
    _table(doc, ["Item", "Value", "Unit", "Source"], rows)
    _p(doc, "calc", f"The offer for sale is {ctx.mv('ofs_pct_post_offer')}% of post-offer equity. The price band is "
                    f"{ctx.mv('band_width_pct')}% wide. The minimum application at the cap is Rs "
                    f"{ctx.mv('min_application_cap')}.")
    _p(doc, "fact", f"Objects of the issue: {ctx.f['fresh_issue'].note} {ctx.cite('fresh_issue')}")

    doc.add_heading("4. Financial analysis", level=1)
    rows = []
    for label, b, d in (("Q1 FY2027 (3 months to 30 Jun 2026, not annualised)", "eps_basic_q1fy27", "eps_diluted_q1fy27"),
                        ("FY2026", "eps_basic_fy2026", "eps_diluted_fy2026"),
                        ("FY2025", "eps_basic_fy2025", "eps_diluted_fy2025"),
                        ("FY2024", "eps_basic_fy2024", "eps_diluted_fy2024"),
                        ("Weighted average (printed)", "eps_basic_wavg", "eps_diluted_wavg")):
        rows.append([label, ctx.v(b), ctx.v(d), ctx.cite(d)])
    _table(doc, ["Period", "Basic EPS (Rs)", "Diluted EPS (Rs)", "Source"], rows)
    _p(doc, "calc", f"Diluted EPS changed {ctx.mv('eps_diluted_growth_fy2025')}% from FY2024 to FY2025 and "
                    f"{ctx.mv('eps_diluted_growth_fy2026')}% from FY2025 to FY2026. The weighted-average diluted EPS "
                    f"recomputes to Rs {ctx.mv('eps_diluted_wavg_calc')} "
                    f"({ {True: 'matches', False: 'does NOT match', None: 'cannot yet be compared with'}[ctx.m['eps_diluted_wavg_calc'].matches_printed]} the printed "
                    f"Rs {ctx.v('eps_diluted_wavg')}).")
    _p(doc, "fact", f"Weighted-average return on net worth over the last three fiscal years is "
                    f"{ctx.v('ronw_wavg')}% {ctx.cite('ronw_wavg')}.")
    _p(doc, "fact", f"The three months ended 30 June 2026 show diluted EPS of Rs {ctx.v('eps_diluted_q1fy27')}, not "
                    f"annualised {ctx.cite('eps_diluted_q1fy27')}.")
    rows = []
    for label, rev, pbt, cfo in (("Q1 FY2027 (3 months to 30 Jun 2026)", "revenue_q1fy27", "pbt_q1fy27", "cfo_q1fy27"),
                                 ("FY2026", "revenue_fy2026", "pbt_fy2026", "cfo_fy2026"),
                                 ("FY2025", "revenue_fy2025", "pbt_fy2025", "cfo_fy2025"),
                                 ("FY2024", "revenue_fy2024", "pbt_fy2024", "cfo_fy2024")):
        rows.append([label] + [f"{ctx.v(fid)} {ctx.cite(fid)}" for fid in (rev, pbt, cfo)])
    _table(doc, ["Period", "Revenue from operations (Rs million)", "Profit before tax",
                 "Net cash from operations"], rows)
    match = ("both reproduce the percentages printed on p. 1" if ctx.reproduces("revenue_growth_fy2025",
                                                                                "revenue_growth_fy2026")
             else "these do NOT both reproduce the percentages printed on p. 1; see the exception report")
    _p(doc, "calc", f"Revenue changed {ctx.mv('revenue_growth_fy2025')}% in FY2025 and "
                    f"{ctx.mv('revenue_growth_fy2026')}% in FY2026; {match}.")
    periods = (("FY2024", "cfo_fy2024", "pbt_fy2024"), ("FY2025", "cfo_fy2025", "pbt_fy2025"),
               ("FY2026", "cfo_fy2026", "pbt_fy2026"), ("the latest quarter", "cfo_q1fy27", "pbt_q1fy27"))
    # Risk prose uses trusted values only; uncited, low-confidence or suspect values go to the reviewer.
    held = [fid for _, c, b in periods for fid in (c, b) if ctx.f.get(fid) and ctx.f[fid].value is not None
            and ctx.trusted(fid) is None]
    neg_cfo = [p for p, c, _ in periods if ctx.trusted(c) is not None and ctx.trusted(c) < 0]
    gap = [p for p, c, b in periods if ctx.trusted(c) is not None and ctx.trusted(b) is not None
           and ctx.trusted(c) < 0 < ctx.trusted(b)]
    if held:
        _p(doc, "rev", "Not used in the cash-flow commentary because they are unverified (see the exception report): "
           + ", ".join(held) + ".")
    if neg_cfo:
        _p(doc, "calc", "Operating cash flow was negative in " + ", ".join(neg_cfo)
           + (" while profit before tax was positive in " + ", ".join(gap) if gap else "") + ".")
    _p(doc, "fact", "The p. 3 cash-flow table does not state its unit, so its figures are shown as printed and no "
                    "margin is computed against revenue.")
    _p(doc, "na", "EBITDA, leverage, borrowings and restated profit after tax need the RHP's restated financial "
                  "statements.")

    doc.add_heading("5. Strengths", level=1)
    _p(doc, "na", "Competitive strengths need the RHP section 'Our Business'; none are asserted here.")

    doc.add_heading("6. Risks", level=1)
    for it in ctx.lists.get("risk_factors", {}).get("items", []):
        _p(doc, "fact", f"Risk factor {it['number']}: {it['title']} [{it['citation'].doc_id} p.{it['citation'].page}]")
    for e in ctx.result["exceptions"]:
        if e.kind == "risk flag":
            _p(doc, "calc", f"{e.subject}: {e.detail}")

    doc.add_heading("7. Valuation", level=1)
    rows = []
    for mid in ("pe_basic_floor", "pe_basic_cap", "pe_diluted_floor", "pe_diluted_cap"):
        m = ctx.m[mid]
        rows.append([m.name, m.formula, m.display, m.printed_value, ctx.cite(m.printed_field),
                     {True: "yes", False: "NO", None: ""}[m.matches_printed]])
    _table(doc, ["Metric", "Formula", "Computed", "Printed", "Printed at", "Reproduced"], rows)
    _p(doc, "calc", f"At the cap, the diluted P/E is {ctx.mv('pe_vs_peer_pct')}% relative to the peer-group average "
                    f"of {ctx.v('peer_avg_pe')}x {ctx.cite('peer_avg_pe')}. The basis matters: on basic EPS the P/E at "
                    f"the cap is {ctx.mv('pe_basic_cap')}x, on diluted EPS {ctx.mv('pe_diluted_cap')}x. This note uses "
                    "diluted EPS.")

    doc.add_heading("8. Anchor assessment", level=1)
    _p(doc, "fact", f"Anchor bidding date: {ctx.v('anchor_bid_date')} {ctx.cite('anchor_bid_date')}.")
    _p(doc, "na", "Anchor investor count, shares allotted and amount need the anchor intimation letter, which is not "
                  "ingested. Recorded as critical missing fields; no values are inferred from news reports.")

    doc.add_heading("9. Compliance status", level=1)
    _table(doc, ["Rule", "Check", "Threshold", "Actual", "Status", "Note"],
           [[p.rule_id, p.name, p.threshold, p.actual, p.status, p.note] for p in pol])
    _p(doc, "calc", ctx.entry["conclusion"])

    doc.add_heading("10. Recommendation", level=1)
    _p(doc, "rev", "Recommendation: ____________________ (to be completed by the authorised reviewer)")
    _p(doc, "rev", "Proposed amount and conditions: ____________________")
    _p(doc, "rev", "Reviewer, date and approval: ____________________")
    end = doc.add_paragraph()
    end.alignment = WD_ALIGN_PARAGRAPH.CENTER
    er = end.add_run("This system supports the decision. It does not make or execute an investment decision.")
    er.italic = True
    er.font.size = Pt(8.5)
    doc.save(path)


# ---------------------------------------------------------------- exception report and audit trail
def write_exception_report(ctx: _Context, path: Path) -> None:
    lines = [f"# Exception report: {ctx.state['issuer']}", "", f"_{ctx.banner()}_", "",
             f"Version {ctx.version}, generated {ctx.entry['created_at']}. Policy: {ctx.state['policy_version']}.", "",
             f"**Compliance conclusion:** {ctx.entry['conclusion']}", "",
             "| ID | Severity | Type | Subject | Detail |", "|---|---|---|---|---|"]
    for e in ctx.result["exceptions"]:
        tag = " (TEST DATA)" if e.test_data else ""
        lines.append(f"| {e.exc_id} | {e.severity} | {e.kind} | {e.subject}{tag} | {e.detail.replace('|', '/')} |")
    lines += ["", "Covered types: missing fields, conflicting values, unsupported calculations, low-confidence "
                  "items, cell-placement errors, policy breaches and checks needing review. Stale market data: no "
                  "market snapshot is ingested in this case, so no staleness check applies."]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_audit_trail_file(state: dict, out_dir: Path, path: Path) -> None:
    log = AuditLog(out_dir / "audit_log.jsonl")
    ok, msg = log.verify(state.get("audit_head"))
    test = " (case uses TEST DATA)" if state.get("scenario") or any(
        v.get("synthetic") for v in state["versions"][-1]["inputs"].values()) else ""
    lines = [f"# Audit trail: {state['issuer']}{test}", "", f"Chain check: {'intact' if ok else 'BROKEN'} ({msg}).", "",
             "| Seq | Time | Actor | Action | Version | Detail |", "|---|---|---|---|---|---|"]
    for ev in log.events():
        lines.append(f"| {ev['seq']} | {ev['ts']} | {ev['actor']} | {ev['action']} | {ev['version']} | "
                     f"{_event_detail(ev).replace('|', '/')} |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- HTML review page
def _crop(source: bytes, page_no: int, bbox, column=None, pad=(70, 26)) -> str:
    with open_pdf(source) as pdf:
        page = pdf[page_no - 1]
        x0, y0, x1, y1 = bbox
        clip = pymupdf.Rect(max(0, x0 - pad[0] * 3), max(0, y0 - pad[1]), min(page.rect.x1, x1 + pad[0]),
                            min(page.rect.y1, y1 + pad[1]))
        clip = clip if column is None else pymupdf.Rect(max(0, min(clip.x0, column[0] - 160)), clip.y0,
                                                        min(page.rect.x1, max(clip.x1, column[1] + 20)), clip.y1)
        annot = page.add_rect_annot(pymupdf.Rect(x0 - 2, y0 - 1.5, x1 + 2, y1 + 1.5))
        annot.set_colors(stroke=(0.95, 0.57, 0.0))
        annot.set_border(width=1.4)
        annot.update()
        pix = page.get_pixmap(matrix=pymupdf.Matrix(2.4, 2.4), clip=clip)
        return base64.b64encode(pix.tobytes("png")).decode()


CSS = """
*{box-sizing:border-box}body{margin:0;font-family:Segoe UI,Calibri,Arial,sans-serif;background:#f6f1fa;color:#2a1033}
header{background:#4c1d6e;color:#fff;padding:14px 28px;border-bottom:5px solid #f39200}
header h1{margin:0;font-size:22px}header .sub{color:#f5c518;font-size:13px;font-weight:600;letter-spacing:.04em}
.banner{background:#fff3dc;color:#9a5b00;padding:8px 28px;font-size:13px;font-weight:600}
.test{background:#fbe9e9;color:#b42323}main{padding:18px 28px}
.kpis{display:flex;gap:12px;margin-bottom:16px}.kpi{flex:1;background:#fff;border:1px solid #d9d0e0;border-left:6px solid #7a2e8e;padding:10px 14px}
.kpi b{display:block;font-size:24px;color:#4c1d6e}.kpi span{font-size:12px;color:#5b5161}
section{background:#fff;border:1px solid #d9d0e0;margin-bottom:16px}section h2{margin:0;padding:10px 14px;font-size:16px;background:#4c1d6e;color:#fff}
table{border-collapse:collapse;width:100%;font-size:13px}th{background:#f6f1fa;text-align:left;padding:6px 8px;color:#4c1d6e}
td{padding:6px 8px;border-top:1px solid #eee;vertical-align:top}.mono{font-family:Consolas,monospace;font-size:12px}
.pill{display:inline-block;padding:1px 9px;border-radius:10px;font-size:11px;font-weight:700}
.PASS,.yes,.ok{background:#e5f4ea;color:#1e7e45}.FAIL,.NO,.critical,.mismatch{background:#fbe9e9;color:#b42323}
.CONDITIONAL,.major{background:#fff3dc;color:#9a5b00}.MANUAL_REVIEW,.minor,.missing{background:#efe7f5;color:#4c1d6e}
details summary{cursor:pointer;color:#7a2e8e;font-weight:600}details img{max-width:100%;border:1px solid #d9d0e0;margin-top:6px}
.small{font-size:12px;color:#5b5161}
"""


def write_review_page(ctx: _Context, path: Path) -> None:
    e = html.escape
    pol = ctx.result["policy"]
    metrics = ctx.result["metrics"]
    reproduced = [m for m in metrics if m.printed_value is not None]
    n_ok = sum(bool(m.matches_printed) for m in reproduced)
    cites = sum(1 for x in ctx.fields if x.citation and x.value is not None)
    missing_crit = sum(1 for x in ctx.fields if x.status == "missing" and x.critical)
    kpis = [
        (f"{cites}", "fields extracted, each with a page citation"),
        (f"{missing_crit}", "critical fields missing (left blank)"),
        (f"{n_ok} / {len(reproduced)}", "printed figures reproduced by the engine"),
        (" / ".join(str(sum(p.status == s for p in pol)) for s in ("PASS", "FAIL", "CONDITIONAL", "MANUAL_REVIEW")),
         "policy: pass / fail / conditional / manual review"),
        (f"{len(ctx.result['exceptions'])}", "exceptions open"),
    ]
    out = [f"<!doctype html><html lang='en'><head><meta charset='utf-8'><title>IC Copilot review: {e(ctx.state['issuer'])}"
           f"</title><style>{CSS}</style></head><body>",
           f"<header><div class='sub'>IC COPILOT  ·  REVIEW  ·  VERSION {ctx.version}  ·  {e(ctx.entry['approval']['status'].upper())} AT GENERATION</div>"
           f"<h1>{e(ctx.state['issuer'])}: IPO appraisal draft</h1></header>",
           f"<div class='banner{' test' if ctx.test else ''}'>{e(ctx.banner())}</div><main>",
           "<div class='kpis'>" + "".join(f"<div class='kpi'><b>{e(a)}</b><span>{e(b)}</span></div>" for a, b in kpis) + "</div>"]

    out.append("<section id='exceptions'><h2>Exceptions</h2><table><tr><th>ID</th><th>Severity</th><th>Type</th><th>Subject</th><th>Detail</th></tr>")
    test_badge = " <span class='pill critical'>TEST DATA</span>"
    for x in ctx.result["exceptions"]:
        badge = test_badge if x.test_data else ""
        out.append(f"<tr><td>{x.exc_id}</td><td><span class='pill {x.severity}'>{x.severity}</span></td><td>{e(x.kind)}</td>"
                   f"<td>{e(x.subject)}{badge}</td><td>{e(x.detail)}</td></tr>")
    out.append("</table></section>")

    out.append(f"<section id='policy'><h2>Policy checks  ·  {e(ctx.state['policy_version'])}</h2><table><tr><th>Rule</th><th>Check</th>"
               "<th>Clause</th><th>Threshold</th><th>Actual</th><th>Status</th><th>Note</th></tr>")
    for p in pol:
        util = f"<br><span class='small'>utilisation {p.utilisation}, headroom {p.headroom}</span>" if p.utilisation else ""
        out.append(f"<tr><td>{p.rule_id}</td><td><b>{e(p.name)}</b></td><td class='small'>{e(p.clause)}</td><td>{e(p.threshold)}</td>"
                   f"<td>{e(p.actual)}{util}</td><td><span class='pill {p.status}'>{p.status.replace('_', ' ')}</span></td>"
                   f"<td class='small'>{e(p.note)}</td></tr>")
    out.append(f"<tr><td colspan='7'><b>{e(ctx.entry['conclusion'])}</b></td></tr></table></section>")

    out.append("<section id='calculations'><h2>Calculations (deterministic, unrounded)</h2><table><tr><th>Metric</th><th>Formula</th>"
               "<th>Inputs</th><th>Result</th><th>Unrounded</th><th>Printed</th><th>Status</th></tr>")
    for m in metrics:
        inputs = "<br>".join(f"<span class='mono'>{e(i)}</span> = {e(_input_text(ctx, i))}" for i in m.inputs)
        st = "ok" if m.status == "ok" else m.status
        pill_cls, pill_txt = {True: ("yes", "reproduced"), False: ("NO", "not reproduced"),
                              None: ("MANUAL_REVIEW", "unverified")}[m.matches_printed]
        printed = "" if m.printed_value is None else (
            f"{m.printed_value} <span class='pill {pill_cls}'>{pill_txt}</span>")
        out.append(f"<tr><td><b>{e(m.name)}</b><br><span class='small'>{e(m.unit)}</span></td><td class='mono'>{e(m.formula)}</td>"
                   f"<td class='small'>{inputs}</td><td><b>{e(m.display)}</b></td><td class='mono'>{e(fmt_unrounded(m.result, 10))}</td>"
                   f"<td>{printed}</td><td><span class='pill {st}'>{e(m.status)}</span></td></tr>")
    out.append("</table></section>")

    out.append("<section id='fields'><h2>Extracted fields (open a row to see the source)</h2><table><tr><th>Field</th><th>Value</th>"
               "<th>Unit / period</th><th>Source</th><th>Confidence</th><th>Status</th></tr>")
    for x in ctx.fields:
        c = x.citation
        src = "<span class='pill missing'>not in ingested documents</span>"
        if x.status == "not-located":
            src = f"<span class='pill critical'>locator failed</span> <span class='small'>{e(x.note)}</span>"
        elif c and c.bbox:
            img = _crop(ctx.case.doc_bytes[c.doc_id], c.page, c.bbox, c.column_x_range)
            src = (f"<details><summary>{e(c.doc_id)} p.{c.page}{(' · ' + e(c.row) + ' › ' + e(c.column)) if c.row else ''}</summary>"
                   f"<img alt='source excerpt' src='data:image/png;base64,{img}'></details>")
        val = "MISSING" if x.value is None else str(x.value)
        orig = f"<br><span class='small'>original {e(str(x.original_value))}</span>" if x.original_value is not None else ""
        tag = " <span class='pill critical'>TEST DATA</span>" if x.test_data else ""
        tag += " <span class='pill critical'>SUSPECT</span>" if x.field_id in ctx.suspect else ""
        pill = {"missing": "missing", "not-located": "critical", "override-uncited": "critical"}.get(x.status, "ok")
        out.append(f"<tr><td><b>{e(x.name)}</b>{tag}<br><span class='small mono'>{e(x.field_id)}</span></td>"
                   f"<td><b>{e(val)}</b>{orig}</td><td class='small'>{e(x.unit)} {e(x.period)}</td><td>{src}</td>"
                   f"<td>{x.confidence:.2f}</td><td><span class='pill {pill}'>{e(x.status)}</span></td></tr>")
    out.append("</table></section>")

    out.append("<section id='sources'><h2>Sources</h2><table><tr><th>ID</th><th>Document</th><th>Owner</th><th>Classification</th>"
               "<th>Hierarchy</th><th>SHA-256</th><th>Ingested</th></tr>")
    for d in ctx.state["documents"]:
        out.append(f"<tr><td>{e(d['doc_id'])}</td><td>{e(d['doc_type'])}<br><span class='small'>{e(d['file_name'])}, {d['pages']} pages, "
                   f"dated {e(d['version_date'])}</span></td><td class='small'>{e(d['source_owner'])}</td><td>{e(d['confidentiality'])}</td>"
                   f"<td class='small'>{d['hierarchy_rank']}. {e(d['hierarchy_label'])}</td><td class='mono'>{d['sha256'][:16]}…</td>"
                   f"<td class='small'>{e(d['ingested_at'])}</td></tr>")
    out.append("</table></section>")

    out.append("<section id='audit'><h2>Audit trail (hash-chained)</h2><table><tr><th>#</th><th>Time</th><th>Actor</th><th>Action</th>"
               "<th>Version</th><th>Detail</th><th>Hash</th></tr>")
    for ev in ctx.audit:
        out.append(f"<tr><td>{ev['seq']}</td><td class='small'>{e(ev['ts'])}</td><td>{e(ev['actor'])}</td><td>{e(ev['action'])}</td>"
                   f"<td>{ev['version']}</td><td class='small'>{e(_event_detail(ev))}</td><td class='mono'>{ev['hash'][:12]}…</td></tr>")
    out.append("</table></section></main></body></html>")
    path.write_text("\n".join(out), encoding="utf-8")
