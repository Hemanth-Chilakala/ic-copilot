"""End-to-end and unit tests. Run with:  python -m unittest discover -s tests -v"""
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

from ic_copilot import pipeline  # noqa: E402
from ic_copilot.audit import AuditLog  # noqa: E402
from ic_copilot.numbers import (  # noqa: E402
    DivisionByZero, evaluate, parse_number, round_half_even, round_half_up)

CASE = ROOT / "cases" / "tonbo" / "case.toml"
POLICY = ROOT / "policy" / "representative_policy.toml"
with open(ROOT / "tests" / "answer_key.toml", "rb") as fh:
    KEY = tomllib.load(fh)


def latest(state):
    return state["versions"][-1]


class NumberTests(unittest.TestCase):
    def test_parse_printed_numbers(self):
        self.assertEqual(parse_number("(3.20)*"), (Decimal("-3.20"), "*"))
        self.assertEqual(parse_number("8,094.83*"), (Decimal("8094.83"), "*"))
        self.assertEqual(parse_number("`665.00"), (Decimal("665.00"), ""))
        self.assertEqual(parse_number("20.40%"), (Decimal("20.40"), ""))

    def test_rounding_rule_matters_at_10_945(self):
        exact, _ = evaluate("(8.88 * 3 + 12.70 * 2 + 13.63 * 1) / 6", {})
        self.assertEqual(exact, Decimal("10.945"))
        self.assertEqual(round_half_up(exact), Decimal("10.95"))      # what the advertisement prints
        self.assertEqual(round_half_even(exact), Decimal("10.94"))    # what banker's rounding would give
        self.assertEqual(round(float(exact), 2), 10.95)

    def test_division_by_zero_and_negative_denominator(self):
        with self.assertRaises(DivisionByZero):
            evaluate("{a} / {b}", {"a": Decimal(1), "b": Decimal(0)})
        _, flags = evaluate("{a} / {b}", {"a": Decimal(1), "b": Decimal(-2)})
        self.assertIn("negative-denominator", flags)


class BaselineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.state = pipeline.run(CASE, POLICY, cls.tmp / "base")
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
                 if Decimal(self.fields[k]["value"]) != Decimal(v)}
        self.assertEqual(wrong, {}, "extracted value differs from the hand-built answer key")
        for k, v in KEY["dates"].items():
            self.assertEqual(self.fields[k]["value"], v)

    def test_every_extracted_value_has_a_page_citation(self):
        for f in self.fields.values():
            if f["value"] is not None:
                self.assertIsNotNone(f["citation"], f["field_id"])
                self.assertGreater(f["citation"]["page"], 0)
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
            got = round_half_up(Decimal(self.metrics[mid]["result"]))
            self.assertEqual(got, Decimal(expected), mid)

    def test_printed_figures_reproduced_except_footnoted_offer_size(self):
        not_reproduced = {m["metric_id"] for m in self.metrics.values() if m["matches_printed"] is False}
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

    def test_latest_quarter_loss_raised_as_risk(self):
        self.assertTrue(any(e["kind"] == "risk flag" and "-3.20" in e["detail"] for e in self.exceptions))

    def test_no_conflicts_between_duplicate_printings(self):
        self.assertFalse(any(e["kind"] == "conflicting value" for e in self.exceptions))

    def test_workbook_has_live_formulas(self):
        wb = load_workbook(self.tmp / "base" / "v1" / "IPO_Working.xlsx")
        ws = wb["Calculations"]
        row = next(r for r in ws.iter_rows(min_row=2) if r[0].value == "pe_diluted_cap")
        self.assertTrue(str(row[3].value).startswith("=Fields!"))
        self.assertEqual(set(wb.sheetnames), {"Cover", "Sources", "Fields", "Inputs", "Calculations",
                                              "Policy tests", "Exceptions", "Audit"})

    def test_all_outputs_written(self):
        for name in ("IPO_Working.xlsx", "IC_Note_draft.docx", "exception_report.md", "audit_trail.md",
                     "review.html", "exceptions.json"):
            self.assertTrue((self.tmp / "base" / "v1" / name).exists(), name)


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
        wavg = next(m for m in self.v1["metrics"] if m["metric_id"] == "eps_diluted_wavg_calc")
        self.assertFalse(wavg["matches_printed"])
        self.assertEqual(round_half_up(Decimal(wavg["result"])), Decimal("19.11"))

    def test_correction_creates_version_2_and_keeps_original(self):
        v2 = latest(self.state)
        self.assertEqual(v2["version"], 2)
        f = next(x for x in v2["fields"] if x["field_id"] == "eps_diluted_fy2024")
        self.assertEqual((f["value"], f["original_value"], f["status"]), ("13.63", "62.61", "corrected"))
        wavg = next(m for m in v2["metrics"] if m["metric_id"] == "eps_diluted_wavg_calc")
        self.assertTrue(wavg["matches_printed"])
        self.assertFalse(any(e["kind"] == "cell placement" for e in v2["exceptions"]))
        self.assertTrue((self.out / "v1" / "IPO_Working.xlsx").exists())  # version 1 is not overwritten

    def test_audit_chain_records_change_and_detects_tampering(self):
        log = AuditLog(self.out / "audit_log.jsonl")
        self.assertTrue(log.verify()[0])
        ev = next(e for e in log.events() if e["action"] == "correct value")
        self.assertEqual((ev["before"], ev["after"], ev["actor"]), ("62.61", "13.63", "reviewer"))
        copy = self.tmp / "tampered"
        copy.mkdir()
        lines = (self.out / "audit_log.jsonl").read_text(encoding="utf-8").splitlines()
        e = json.loads(lines[-2])
        e["after"] = "99.99"
        lines[-2] = json.dumps(e)
        (copy / "audit_log.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.assertFalse(AuditLog(copy / "audit_log.jsonl").verify()[0])

    def test_approval_is_reset_by_a_later_correction(self):
        state = pipeline.approve(self.out, "reviewer")
        self.assertTrue(latest(state)["approval"]["status"].startswith("approved"))
        state = pipeline.correct(self.out, "eps_diluted_fy2024", "13.63", "re-confirmed", "reviewer")
        self.assertEqual(state["versions"][1]["approval"]["status"], "superseded")
        self.assertEqual(latest(state)["approval"]["status"], "awaiting approval")


class HoldingAtLimitTests(unittest.TestCase):
    def test_572821_shares_fails_below_1_percent(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            v = latest(pipeline.run(CASE, POLICY, tmp / "limit", scenario="holding_at_limit"))
            p5 = next(p for p in v["policy"] if p["rule_id"] == "P5")
            self.assertEqual(p5["status"], "FAIL")
            self.assertTrue(p5["actual"].startswith("1.00 %"))
            self.assertTrue(any(e["kind"] == "policy breach" for e in v["exceptions"]))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
