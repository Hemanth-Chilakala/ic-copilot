"""End-to-end and unit tests. Run with:  python -m unittest discover -s tests -v

The public source document must be present first:  python scripts/fetch_sources.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import tomllib
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("IC_COPILOT_NOW", "2026-12-06T10:00:00+05:30")

from openpyxl import load_workbook  # noqa: E402

from ic_copilot import engine, pipeline  # noqa: E402
from ic_copilot.audit import AuditLog  # noqa: E402
from ic_copilot.extract import extract_fields  # noqa: E402
from ic_copilot.ingest import sha256_of  # noqa: E402
from ic_copilot.models import field_from_plain  # noqa: E402
from ic_copilot.numbers import (  # noqa: E402
    DivisionByZero, evaluate, parse_number, round_half_even, round_half_up)

CASE = ROOT / "cases" / "tonbo" / "case.toml"
POLICY = ROOT / "policy" / "representative_policy.toml"
SOURCE = ROOT / "data" / "public" / "Tonbo_PriceBand_Advertisement.pdf"
with open(ROOT / "tests" / "answer_key.toml", "rb") as fh:
    KEY = tomllib.load(fh)


def setUpModule():
    if not SOURCE.exists():
        raise RuntimeError(f"{SOURCE.name} is missing: run  python scripts/fetch_sources.py  first")


def latest(state):
    return state["versions"][-1]


def by(items, key, val):
    return next(x for x in items if x[key] == val)


class NumberTests(unittest.TestCase):
    def test_parse_printed_numbers(self):
        self.assertEqual(parse_number("(3.20)*"), (Decimal("-3.20"), "*"))
        self.assertEqual(parse_number("8,094.83*"), (Decimal("8094.83"), "*"))
        self.assertEqual(parse_number("`665.00"), (Decimal("665.00"), ""))
        self.assertEqual(parse_number("20.40%"), (Decimal("20.40"), ""))
        self.assertEqual(parse_number("1,23,45,678"), (Decimal("12345678"), ""))

    def test_malformed_numbers_are_rejected(self):
        for bad in ("12,34", "(3.20", "3.20)", "NaN", "1e5", "--3", "", "12.3.4", "1\u20b92", "12\n%", "*12"):
            with self.assertRaises(ValueError, msg=bad):
                parse_number(bad)

    def test_rounding_rule_matters_at_10_945(self):
        exact, _ = evaluate("(8.88 * 3 + 12.70 * 2 + 13.63 * 1) / 6", {})
        self.assertEqual(exact, Decimal("10.945"))
        self.assertEqual(round_half_up(exact), Decimal("10.95"))      # what the advertisement prints
        self.assertEqual(round_half_even(exact), Decimal("10.94"))    # what banker's rounding would give

    def test_division_by_zero_and_negative_denominator(self):
        with self.assertRaises(DivisionByZero):
            evaluate("{a} / {b}", {"a": Decimal(1), "b": Decimal(0)})
        _, flags = evaluate("{a} / {b}", {"a": Decimal(1), "b": Decimal(-2)})
        self.assertIn("negative-denominator", flags)


class BaselineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.out = cls.tmp / "base"
        cls.state = pipeline.run(CASE, POLICY, cls.out)
        v = latest(cls.state)
        cls.fields = {f["field_id"]: f for f in v["fields"]}
        cls.metrics = {m["metric_id"]: m for m in v["metrics"]}
        cls.policy = {p["rule_id"]: p for p in v["policy"]}
        cls.exceptions = v["exceptions"]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_extraction_matches_answer_key(self):
        wrong = {k: (self.fields[k]["value"], v) for k, v in KEY["fields"].items()
                 if self.fields[k]["value"] is None or Decimal(self.fields[k]["value"]) != Decimal(v)}
        self.assertEqual(wrong, {}, "extracted value differs from the hand-built answer key")
        for k, v in KEY["dates"].items():
            self.assertEqual(self.fields[k]["value"], v)

    def test_every_extracted_value_has_a_page_citation(self):
        for f in self.fields.values():
            if f["value"] is not None:
                self.assertIsNotNone(f["citation"], f["field_id"])
                self.assertEqual(len(f["citation"]["bbox"]), 4)
        for k, page in KEY["pages"].items():
            self.assertEqual(self.fields[k]["citation"]["page"], page)

    def test_missing_mandatory_fields_are_flagged_not_filled(self):
        for fid in ("anchor_investor_count", "anchor_shares_allotted", "anchor_amount", "credit_rating"):
            self.assertIsNone(self.fields[fid]["value"])
            self.assertEqual(self.fields[fid]["status"], "missing")
        crit = {e["subject"] for e in self.exceptions if e["kind"] == "missing field" and e["severity"] == "critical"}
        self.assertIn("Number of anchor investors", crit)

    def test_calculations_match_hand_worked_values(self):
        for mid, expected in KEY["metrics"].items():
            self.assertEqual(round_half_up(Decimal(self.metrics[mid]["result"])), Decimal(expected), mid)

    def test_printed_figures_reproduced_except_footnoted_offer_size(self):
        compared = [m for m in self.metrics.values() if m["printed_value"] is not None]
        self.assertEqual(len(compared), 14)
        not_reproduced = {m["metric_id"] for m in compared if m["matches_printed"] is False}
        self.assertEqual(not_reproduced, {"ofs_amount_floor_mn", "ofs_amount_cap_mn"})
        ofs = [e for e in self.exceptions if e["kind"] == "unsupported calculation"]
        self.assertTrue(all(e["severity"] == "major" and "employee discount" in e["detail"] for e in ofs))

    def test_holding_boundary_572820_passes(self):
        p5 = self.policy["P5"]
        self.assertEqual(p5["status"], "PASS")
        self.assertIn("0.9999982543", p5["actual"])

    def test_assumed_operators_never_give_a_hard_pass(self):
        for rid in ("P2", "P3", "P6"):
            self.assertEqual(self.policy[rid]["status"], "CONDITIONAL", rid)
        self.assertEqual(self.policy["P6"]["utilisation"], "96.2%")
        self.assertIn("blocked", latest(self.state)["conclusion"])

    def test_stop_loss_trigger_follows_the_policy_rule(self):
        self.assertIn("policy_stop_loss_pct", self.metrics["stop_loss_trigger_at_cap"]["inputs"])
        self.assertEqual(latest(self.state)["inputs"]["policy_stop_loss_pct"]["value"], "5")

    def test_risks_flagged(self):
        kinds = {(e["kind"], e["subject"]) for e in self.exceptions}
        self.assertIn(("risk flag", "Loss in the latest reported quarter"), kinds)
        self.assertIn(("risk flag", "Negative operating cash flow"), kinds)
        gap = by(self.exceptions, "subject", "Risk factor headings")
        self.assertIn("of 19 headings", gap["detail"])

    def test_no_conflicts_between_duplicate_printings(self):
        self.assertFalse(any(e["kind"] == "conflicting value" for e in self.exceptions))

    def test_synthetic_inputs_mark_outputs_as_test_data(self):
        data = json.loads((self.out / "v1" / "exceptions.json").read_text(encoding="utf-8"))
        self.assertIn("TEST DATA", data["banner"])
        self.assertTrue(self.policy["P5"]["uses_test_data"])

    def test_workbook_has_live_formulas_and_protection(self):
        wb = load_workbook(self.out / "v1" / "IPO_Working.xlsx")
        ws = wb["Calculations"]
        row = next(r for r in ws.iter_rows(min_row=2) if r[0].value == "pe_diluted_cap")
        self.assertTrue(str(row[3].value).startswith("=Fields!"))
        self.assertTrue(ws.protection.sheet)
        self.assertEqual(set(wb.sheetnames), {"Cover", "Sources", "Fields", "Inputs", "Calculations",
                                              "Policy tests", "Exceptions", "Audit"})

    def test_all_outputs_written_and_audit_head_matches(self):
        for name in ("IPO_Working.xlsx", "IC_Note_draft.docx", "exception_report.md", "audit_trail.md",
                     "review.html", "exceptions.json"):
            self.assertTrue((self.out / "v1" / name).exists(), name)
        self.assertTrue(pipeline.verify(self.out)[0])

    def test_reusing_a_case_folder_is_refused(self):
        with self.assertRaises(FileExistsError):
            pipeline.run(CASE, POLICY, self.out)


class SwappedEpsTests(unittest.TestCase):
    """A labelled extraction error is caught, corrected with a reason, logged and versioned."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.out = cls.tmp / "swap"
        cls.v1 = latest(pipeline.run(CASE, POLICY, cls.out, scenario="swapped_eps"))
        cls.state = pipeline.correct(cls.out, "eps_diluted_fy2024", "13.63", "62.61 sits in the Basic EPS column",
                                     "reviewer")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_error_detected_two_ways(self):
        kinds = {e["kind"] for e in self.v1["exceptions"]}
        self.assertIn("cell placement", kinds)
        wavg = by(self.v1["metrics"], "metric_id", "eps_diluted_wavg_calc")
        self.assertFalse(wavg["matches_printed"])
        self.assertEqual(round_half_up(Decimal(wavg["result"])), Decimal("19.11"))

    def test_correction_creates_version_2_and_keeps_original(self):
        v2 = latest(self.state)
        self.assertEqual(v2["version"], 2)
        f = by(v2["fields"], "field_id", "eps_diluted_fy2024")
        self.assertEqual((f["value"], f["original_value"], f["status"]), ("13.63", "62.61", "corrected"))
        self.assertEqual(f["citation"]["column"], "Diluted EPS")
        self.assertIsNotNone(f["original_citation"])
        self.assertTrue(by(v2["metrics"], "metric_id", "eps_diluted_wavg_calc")["matches_printed"])
        self.assertFalse(any(e["kind"] == "cell placement" for e in v2["exceptions"]))
        self.assertTrue((self.out / "v1" / "IPO_Working.xlsx").exists())  # version 1 is not overwritten

    def test_audit_chain_records_change_and_detects_tampering(self):
        self.assertTrue(pipeline.verify(self.out)[0])
        ev = by(AuditLog(self.out / "audit_log.jsonl").events(), "action", "correct value")
        self.assertEqual((ev["before"], ev["after"], ev["actor"], ev["source_doc"], ev["source_page"]),
                         ("62.61", "13.63", "reviewer", "D2", 5))
        self.assertEqual((ev["before_test_data"], ev["after_test_data"]), (True, False))  # lineage kept
        lines = (self.out / "audit_log.jsonl").read_text(encoding="utf-8").splitlines()
        copy = self.tmp / "tampered"
        copy.mkdir()
        e = json.loads(lines[-2])
        e["after"] = "99.99"
        (copy / "audit_log.jsonl").write_text("\n".join(lines[:-2] + [json.dumps(e), lines[-1]]) + "\n",
                                              encoding="utf-8")
        self.assertFalse(AuditLog(copy / "audit_log.jsonl").verify()[0])
        (copy / "audit_log.jsonl").write_text("\n".join(lines[:-1]) + "\n", encoding="utf-8")  # tail removed
        head = json.loads((self.out / "state.json").read_text(encoding="utf-8"))["audit_head"]
        self.assertTrue(AuditLog(copy / "audit_log.jsonl").verify()[0])         # chain alone cannot tell
        self.assertFalse(AuditLog(copy / "audit_log.jsonl").verify(head)[0])    # the recorded head can
        self.assertFalse(AuditLog(self.tmp / "nowhere.jsonl").verify()[0])

    def test_approval_binds_to_stored_version_and_is_reset_by_a_later_correction(self):
        before = {n: sha256_of(self.out / "v2" / n) for n in pipeline.ARTIFACTS}
        state = pipeline.approve(self.out, "reviewer")
        appr = latest(state)["approval"]
        self.assertTrue(appr["status"].startswith("approved"))
        self.assertEqual(appr["content_sha256"], pipeline.entry_hash(latest(state)))
        after = {n: sha256_of(self.out / "v2" / n) for n in pipeline.ARTIFACTS}
        self.assertEqual(before, after)                         # the reviewed bytes are the approved bytes
        receipt = json.loads((self.out / "v2" / pipeline.RECEIPT).read_text(encoding="utf-8"))
        self.assertEqual(receipt["reviewed_files_sha256"], before)
        ev = by(AuditLog(self.out / "audit_log.jsonl").events(), "action", "approve draft")
        self.assertEqual((ev["seq"], ev["hash"]), (receipt["audit_event"]["seq"], receipt["audit_event"]["hash"]))
        with self.assertRaises(ValueError):
            pipeline.approve(self.out, "reviewer")            # already approved
        state = pipeline.correct(self.out, "eps_diluted_fy2024", "13.63", "re-confirmed", "reviewer")
        self.assertEqual(state["versions"][1]["approval"]["status"], "superseded")
        self.assertEqual(latest(state)["approval"]["status"], "awaiting approval")


class ReviewerSafeguardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_uncited_override_is_held_for_review(self):
        out = self.tmp / "ovr"
        pipeline.run(CASE, POLICY, out)
        v2 = latest(pipeline.correct(out, "price_cap", "701", "typo check", "reviewer"))
        f = by(v2["fields"], "field_id", "price_cap")
        self.assertEqual(f["status"], "override-uncited")
        self.assertIsNone(f["citation"])                       # the old citation no longer supports the value
        self.assertEqual(f["original_citation"]["page"], 1)
        self.assertTrue(any(e["kind"] == "uncited override" for e in v2["exceptions"]))
        self.assertEqual(by(v2["metrics"], "metric_id", "pe_diluted_cap")["status"], "provisional")
        for rid in ("P6", "P7"):
            self.assertEqual(by(v2["policy"], "rule_id", rid)["status"], "MANUAL_REVIEW", rid)

    def test_a_number_printed_elsewhere_is_not_evidence(self):
        out = self.tmp / "evid"
        pipeline.run(CASE, POLICY, out, scenario="swapped_eps")
        v = latest(pipeline.correct(out, "eps_diluted_fy2024", "62.61", "basic value", "reviewer"))
        self.assertEqual(by(v["fields"], "field_id", "eps_diluted_fy2024")["status"], "override-uncited")
        v = latest(pipeline.correct(out, "ronw_wavg", "76.17", "the P/E on p. 5", "reviewer"))
        f = by(v["fields"], "field_id", "ronw_wavg")
        self.assertEqual(f["status"], "override-uncited")    # 76.17 is printed on p. 5, but as a P/E
        self.assertIsNone(f["citation"])

    def test_uncited_overrides_of_compared_values_are_held_not_crashed(self):
        out = self.tmp / "held"
        pipeline.run(CASE, POLICY, out)
        v = latest(pipeline.correct(out, "post_offer_shares", "57282101", "check", "reviewer"))
        self.assertEqual(by(v["policy"], "rule_id", "P5")["status"], "MANUAL_REVIEW")
        self.assertTrue(any(e["kind"] == "conflicting value" and "uncited" in e["detail"] for e in v["exceptions"]))
        v = latest(pipeline.correct(out, "eps_diluted_wavg", "11.00", "check", "reviewer"))
        m = by(v["metrics"], "metric_id", "eps_diluted_wavg_calc")
        self.assertEqual((m["status"], m["matches_printed"]), ("provisional", None))
        self.assertTrue(pipeline.verify(out)[0])

    def test_uncited_cash_flow_override_is_kept_out_of_risk_text(self):
        out = self.tmp / "cfo"
        pipeline.run(CASE, POLICY, out)
        v = latest(pipeline.correct(out, "cfo_fy2026", "100", "check", "reviewer"))
        self.assertFalse(any(e["subject"] == "Negative operating cash flow" for e in v["exceptions"]))
        from docx import Document
        doc = Document(str(out / "v2" / "IC_Note_draft.docx"))
        text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("Not used in the cash-flow commentary", text)
        self.assertIn("cfo_fy2026", text)
        cells = [c.text for t in doc.tables for r in t.rows for c in r.cells]
        self.assertTrue(any(c.startswith("100.00") and c.endswith("[not cited]") for c in cells))

    def test_force_replaces_only_an_intact_case_and_only_its_own_files(self):
        out = self.tmp / "force"
        pipeline.run(CASE, POLICY, out)
        (out / "v1" / "my_notes.txt").write_text("mine", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            pipeline.run(CASE, POLICY, out, force=True)
        self.assertTrue((out / "v1" / "my_notes.txt").exists())
        (out / "v1" / "my_notes.txt").unlink()
        pipeline.run(CASE, POLICY, out, force=True)
        self.assertTrue(pipeline.verify(out)[0])
        fake = self.tmp / "fake"
        fake.mkdir()
        (fake / "state.json").write_text("{}", encoding="utf-8")
        (fake / "keep.txt").write_text("mine", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            pipeline.run(CASE, POLICY, fake, force=True)
        self.assertTrue((fake / "keep.txt").exists())

    def test_failed_approval_leaves_log_state_and_files_unchanged(self):
        out = self.tmp / "rollback"
        pipeline.run(CASE, POLICY, out)
        log_before = (out / "audit_log.jsonl").read_bytes()
        state_before = (out / "state.json").read_bytes()
        real = pipeline._save_state

        def boom(*a, **k):
            raise OSError("disk full (injected)")
        pipeline._save_state = boom
        try:
            with self.assertRaises(OSError):
                pipeline.approve(out, "reviewer")
        finally:
            pipeline._save_state = real
        self.assertEqual((out / "audit_log.jsonl").read_bytes(), log_before)
        self.assertEqual((out / "state.json").read_bytes(), state_before)
        self.assertFalse((out / "v1" / pipeline.RECEIPT).exists())
        self.assertFalse((out / ".lock").exists())
        self.assertTrue(pipeline.approve(out, "reviewer"))     # the case is still usable

    def test_grouped_inputs_are_normalised_once(self):
        case = pipeline.Case(CASE, POLICY)
        case.case["inputs"]["proposed_allotment_shares"]["value"] = "5,72,820"
        inputs = case.inputs_for(None)
        self.assertEqual(inputs["proposed_allotment_shares"]["value"], "572820")
        fields = extract_fields(case.field_spec, case.doc_bytes)
        m = next(x for x in engine.compute_metrics(case.metric_spec, fields, inputs) if x.metric_id == "bank_holding_pct")
        self.assertEqual(m.status, "ok")
        case.case["inputs"]["proposed_allotment_shares"]["value"] = "572820*"
        with self.assertRaises(ValueError):
            case.inputs_for(None)

    def test_approval_refused_when_a_generated_file_changed(self):
        out = self.tmp / "edit"
        pipeline.run(CASE, POLICY, out)
        report = out / "v1" / "exception_report.md"
        report.write_text(report.read_text(encoding="utf-8") + "\nedited by hand\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            pipeline.approve(out, "reviewer")

    def test_changes_refused_on_a_broken_audit_log(self):
        out = self.tmp / "trunc"
        pipeline.run(CASE, POLICY, out)
        log = out / "audit_log.jsonl"
        log.write_text("\n".join(log.read_text(encoding="utf-8").splitlines()[:-1]) + "\n", encoding="utf-8")
        self.assertFalse(pipeline.verify(out)[0])
        with self.assertRaises(ValueError):
            pipeline.approve(out, "reviewer")
        (out / "state.json").unlink()
        self.assertFalse(pipeline.verify(out)[0])          # no state, no trusted head
        log.write_text("null\n", encoding="utf-8")
        self.assertFalse(AuditLog(log).verify()[0])

    def test_run_never_deletes_a_folder_that_is_not_a_case(self):
        other = self.tmp / "notes"
        other.mkdir()
        (other / "keep.txt").write_text("mine", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            pipeline.run(CASE, POLICY, other, force=True)
        self.assertTrue((other / "keep.txt").exists())

    def test_fractional_or_nan_holdings_are_rejected(self):
        case = pipeline.Case(CASE, POLICY)
        fields = extract_fields(case.field_spec, case.doc_paths)
        inputs = case.inputs_for(None)
        inputs["proposed_allotment_shares"]["value"] = "572820.5"
        m = next(x for x in engine.compute_metrics(case.metric_spec, fields, inputs) if x.metric_id == "bank_holding_pct")
        self.assertEqual(m.status, "error")
        case.case["inputs"]["proposed_allotment_shares"]["value"] = "NaN"
        with self.assertRaises(ValueError):
            case.inputs_for(None)

    def test_negative_exposure_inputs_send_p6_to_manual_review(self):
        case = pipeline.Case(CASE, POLICY)
        fields = extract_fields(case.field_spec, case.doc_paths)
        inputs = case.inputs_for(None)
        inputs["proposed_allotment_shares"]["value"] = "-100"
        inputs["existing_industry_exposure_cr"]["value"] = "-50"
        metrics = engine.compute_metrics(case.metric_spec, fields, inputs)
        status = {m.metric_id: m.status for m in metrics}
        self.assertEqual(status["proposed_investment_cr"], "error")
        self.assertNotEqual(status["industry_exposure_after_cr"], "ok")
        results, _ = engine.evaluate_policy(case.policy, fields, metrics, inputs)
        self.assertEqual(next(p for p in results if p.rule_id == "P6").status, "MANUAL_REVIEW")

    def test_rejected_calculation_has_no_live_formula(self):
        out = self.tmp / "nf"
        case = pipeline.Case(CASE, POLICY)
        fields = extract_fields(case.field_spec, case.doc_paths)
        inputs = case.inputs_for(None)
        inputs["existing_holding_shares"]["value"] = "-600000"
        result = pipeline.analyse(case, fields, inputs, {})
        from ic_copilot import outputs as out_mod
        state = {"issuer": "x", "case_id": "x", "issue_type": "Mainboard", "appraisal_cutoff": "", "scenario": None,
                 "policy_version": "v", "policy_representative": True, "documents": [], "versions": []}
        entry = {"version": 1, "created_at": "", "created_by": "", "change_note": "", "inputs": inputs,
                 "approval": {"status": "awaiting approval"}, "conclusion": result["conclusion"], "exceptions": []}
        state["versions"].append(entry)
        out.mkdir()
        out_mod.write_workbook(out_mod._Context(case, state, entry, result, fields, {}, []), out / "w.xlsx")
        ws = load_workbook(out / "w.xlsx")["Calculations"]
        row = next(r for r in ws.iter_rows(min_row=2) if r[0].value == "bank_holding_pct")
        self.assertEqual(row[3].value, "n/a")

    def test_correction_needs_a_reason_and_a_typed_value(self):
        out = self.tmp / "typed"
        pipeline.run(CASE, POLICY, out)
        with self.assertRaises(ValueError):
            pipeline.correct(out, "price_cap", "700.00", "  ", "reviewer")
        with self.assertRaises(ValueError):
            pipeline.correct(out, "bid_open_date", "15 Oct", "wrong format", "reviewer")
        v2 = latest(pipeline.correct(out, "bid_open_date", "2026-10-15", "confirmed", "reviewer"))
        self.assertEqual(by(v2["fields"], "field_id", "bid_open_date")["status"], "corrected")

    def test_approval_refused_after_configuration_change(self):
        work = self.tmp / "repo"
        shutil.copytree(ROOT / "cases", work / "cases")
        shutil.copytree(ROOT / "policy", work / "policy")
        (work / "data" / "public").mkdir(parents=True)
        shutil.copy(SOURCE, work / "data" / "public" / SOURCE.name)
        out = self.tmp / "cfg"
        pipeline.run(work / "cases" / "tonbo" / "case.toml", work / "policy" / "representative_policy.toml", out)
        pol = work / "policy" / "representative_policy.toml"
        pol.write_text(pol.read_text(encoding="utf-8").replace('threshold = "1"', 'threshold = "0.5"'),
                       encoding="utf-8")
        with self.assertRaises(pipeline.ConfigChanged):
            pipeline.approve(out, "reviewer")

    def test_invalid_holding_inputs_go_to_manual_review(self):
        case = pipeline.Case(CASE, POLICY)
        fields = extract_fields(case.field_spec, case.doc_paths)
        inputs = case.inputs_for(None)
        inputs["existing_holding_shares"]["value"] = "-600000"
        metrics = engine.compute_metrics(case.metric_spec, fields, inputs)
        m = next(x for x in metrics if x.metric_id == "bank_holding_pct")
        self.assertEqual(m.status, "error")
        results, _ = engine.evaluate_policy(case.policy, fields, metrics, inputs)
        self.assertEqual(next(p for p in results if p.rule_id == "P5").status, "MANUAL_REVIEW")

    def test_locator_failure_is_recorded_not_raised(self):
        spec = {"field": [{"id": "x", "name": "Nothing", "locator": {"type": "line_pattern", "doc_id": "D2",
                                                                      "page": 1, "pattern": "NO SUCH TEXT (\\d+)"}},
                          {"id": "y", "name": "Twice", "locator": {"type": "line_pattern", "doc_id": "D2", "page": 1,
                                                                    "pattern": "(\\d+\\.\\d\\d)"}}]}
        fields = extract_fields(spec, {"D2": SOURCE})
        self.assertEqual([f.status for f in fields], ["not-located", "not-located"])
        self.assertIn("found", fields[1].note)
        self.assertIsNone(field_from_plain({"field_id": "z", "name": "z", "value": None, "unit": "", "period": "",
                                            "citation": None, "confidence": 0, "status": "missing"}).value)


class HoldingAtLimitTests(unittest.TestCase):
    def test_572821_shares_fails_below_1_percent(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            v = latest(pipeline.run(CASE, POLICY, tmp / "limit", scenario="holding_at_limit"))
            p5 = by(v["policy"], "rule_id", "P5")
            self.assertEqual(p5["status"], "FAIL")
            self.assertTrue(p5["actual"].startswith("1.00 %"))
            breach = by(v["exceptions"], "kind", "policy breach")
            self.assertTrue(breach["test_data"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
