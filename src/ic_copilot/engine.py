"""Deterministic calculations, cross-checks, policy checks and the exception register."""
from __future__ import annotations

import tomllib
from decimal import Decimal
from pathlib import Path

from .models import ExceptionItem, Field, Metric, PolicyResult
from .numbers import (
    CalcError,
    DivisionByZero,
    evaluate,
    fmt,
    fmt_unrounded,
    placeholders,
    round_half_up,
)

LOW_CONFIDENCE = 0.90


def load_toml(path: Path) -> dict:
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def _numeric(fields: list[Field], inputs: dict[str, dict]) -> dict[str, Decimal]:
    values = {f.field_id: f.value for f in fields if isinstance(f.value, Decimal)}
    for key, spec in inputs.items():
        values[key] = Decimal(str(spec["value"]))
    return values


# ---------------------------------------------------------------- calculations
def compute_metrics(spec: dict, fields: list[Field], inputs: dict[str, dict]) -> list[Metric]:
    values = _numeric(fields, inputs)
    by_id = {f.field_id: f for f in fields}
    metrics: list[Metric] = []
    for m in spec["metric"]:
        expr = m["expr"]
        names = placeholders(expr)
        formula = expr.replace("{", "").replace("}", "")
        missing = [n for n in names if n not in values]
        base = dict(metric_id=m["id"], name=m["name"], expr=expr, formula=formula, inputs=names,
                    unit=m.get("unit", ""), period=m.get("period", ""), note=m.get("note", ""))
        if missing:
            metrics.append(Metric(result=None, display="n/a", status="missing-input",
                                  flags=[f"missing: {', '.join(missing)}"], **base))
            continue
        periods = {by_id[n].period for n in names if n in by_id and by_id[n].period}
        flags: list[str] = []
        if m.get("same_period") and len(periods) > 1:
            flags.append("non-comparable periods: " + ", ".join(sorted(periods)))
        try:
            result, eval_flags = evaluate(expr, values)
        except DivisionByZero:
            metrics.append(Metric(result=None, display="n/a", status="error", flags=["division by zero"], **base))
            continue
        except CalcError as exc:
            metrics.append(Metric(result=None, display="n/a", status="error", flags=[str(exc)], **base))
            continue
        flags += eval_flags
        places = m.get("places", 2)
        metric = Metric(result=result, display=fmt(result, places), status="ok", flags=flags, **base)
        if "negative-denominator" in flags or any(f.startswith("non-comparable") for f in flags):
            metric.status = "not-meaningful"
        printed = m.get("printed_field")
        if printed:
            metric.printed_field = printed
            pf = by_id.get(printed)
            if pf is None or not isinstance(pf.value, Decimal):
                metric.matches_printed = None
                metric.flags.append(f"printed value {printed} not available")
            else:
                metric.printed_value = pf.value
                q = Decimal(1).scaleb(-m.get("compare_places", 2))
                metric.matches_printed = round_half_up(result, q) == pf.value
                if not metric.matches_printed:
                    metric.status = "mismatch"
        metrics.append(metric)
        values[m["id"]] = result  # later metrics may use earlier results
    return metrics


def consistency_checks(spec: dict, fields: list[Field]) -> list[ExceptionItem]:
    """Compare the same fact printed in two places. Never pick one silently."""
    by_id = {f.field_id: f for f in fields}
    out: list[ExceptionItem] = []
    for n, c in enumerate(spec.get("consistency", []), start=1):
        a, b = by_id.get(c["a"]), by_id.get(c["b"])
        if not a or not b or a.value is None or b.value is None:
            continue
        if a.value != b.value:
            out.append(ExceptionItem(
                exc_id="", kind="conflicting value", severity="critical", subject=c["name"],
                detail=f"{a.field_id} = {a.value} ({a.citation.short()}) but {b.field_id} = {b.value} "
                       f"({b.citation.short()}). Reviewer must select the value.",
                refs=[a.field_id, b.field_id]))
    return out


# ---------------------------------------------------------------- policy
def _compare(actual: Decimal, op: str, threshold: Decimal) -> bool:
    return {"<": actual < threshold, "<=": actual <= threshold, ">": actual > threshold,
            ">=": actual >= threshold}[op]


def evaluate_policy(policy: dict, fields: list[Field], metrics: list[Metric],
                    inputs: dict[str, dict]) -> tuple[list[PolicyResult], str]:
    fvals = {f.field_id: f for f in fields}
    mvals = {m.metric_id: m for m in metrics}
    results: list[PolicyResult] = []
    for r in policy["rule"]:
        base = dict(rule_id=r["id"], name=r["name"], clause=r["clause"], operator=r.get("operator", ""),
                    operator_source=r.get("operator_source", ""), threshold=r.get("threshold_text", ""))
        kind = r["kind"]
        synthetic = [k for k in r.get("uses_inputs", []) if inputs.get(k, {}).get("synthetic")]
        syn_note = (" Inputs " + ", ".join(synthetic) + " are synthetic test values.") if synthetic else ""

        if kind == "missing_input":
            src = fvals.get(r["field"])
            missing = src is None or src.value is None
            results.append(PolicyResult(actual="not available", status="MANUAL_REVIEW",
                                        note=r["note"] if missing else "input present; rule not automated", **base))
        elif kind == "limit_unknown":
            results.append(PolicyResult(actual="not available", status="MANUAL_REVIEW", note=r["note"], **base))
        elif kind == "compare":
            m = mvals.get(r["metric"])
            if m is None or m.result is None:
                results.append(PolicyResult(actual="not available", status="MANUAL_REVIEW",
                                            note="calculation unavailable", **base))
                continue
            threshold = Decimal(r["threshold"])
            ok = _compare(m.result, r["operator"], threshold)
            actual = f"{fmt(m.result, r.get('places', 2))} {r.get('unit', '')}".strip()
            if r.get("show_unrounded"):
                actual += f" (unrounded {fmt_unrounded(m.result, 10)})"
            res = PolicyResult(actual=actual, status="PASS" if ok else "FAIL", **base)
            if r.get("limit"):
                res.utilisation = f"{fmt(m.result / threshold * 100, 1)}%"
                res.headroom = f"{fmt(threshold - m.result, 2)} {r.get('unit', '')}".strip()
            if r["operator_source"] != "brief":
                res.note = (f"Evaluates {res.status} with an assumed operator '{r['operator']}'. "
                            "Confirm against AU's dated policy clause." + syn_note)
                res.status = "CONDITIONAL"
            else:
                res.note = "Operator taken from the wording in AU's brief." + syn_note
            results.append(res)
        elif kind == "all_positive":
            vals = [(fid, fvals[fid].value) for fid in r["fields"] if fid in fvals]
            if len(vals) != len(r["fields"]) or any(v is None for _, v in vals):
                results.append(PolicyResult(actual="not available", status="MANUAL_REVIEW",
                                            note="one or more years missing", **base))
                continue
            ok = all(v > 0 for _, v in vals)
            actual = ", ".join(f"{fvals[fid].period} {fmt(v)}" for fid, v in vals)
            results.append(PolicyResult(actual=actual, status="CONDITIONAL",
                                        note=("Evaluates PASS" if ok else "Evaluates FAIL") + ". " + r["note"], **base))
        elif kind == "post_acquisition":
            m = mvals.get(r["metric"])
            trig = f"trigger {fmt(m.result)} if acquired at the cap" if m and m.result is not None else ""
            results.append(PolicyResult(actual=trig, status="CONDITIONAL", note=r["note"], **base))
        else:
            raise ValueError(f"unknown rule kind {kind}")

    open_checks = [p for p in results if p.status in ("MANUAL_REVIEW", "CONDITIONAL")]
    fails = [p for p in results if p.status == "FAIL"]
    if policy.get("representative") or open_checks:
        conclusion = (f"Automated conclusion blocked: {len(fails)} fail, "
                      f"{sum(p.status == 'CONDITIONAL' for p in results)} conditional, "
                      f"{sum(p.status == 'MANUAL_REVIEW' for p in results)} manual review"
                      + ("; policy version is representative, not AU's" if policy.get("representative") else "")
                      + ". The reviewer decides.")
    else:
        conclusion = "All checks determinate. The reviewer decides."
    return results, conclusion


# ---------------------------------------------------------------- exceptions
def build_exceptions(fields: list[Field], metrics: list[Metric], policy_results: list[PolicyResult],
                     consistency: list[ExceptionItem], lists: dict, metric_spec: dict) -> list[ExceptionItem]:
    items: list[ExceptionItem] = []
    test_ids = {f.field_id for f in fields if f.test_data}

    for f in fields:
        if f.status == "missing":
            items.append(ExceptionItem("", "missing field", "critical" if f.critical else "minor", f.name,
                                       f"Not in the ingested documents. Expected source: {f.note}. "
                                       "Left blank; no value was inferred.", [f.field_id]))
        if f.citation and f.citation.column_x_range and f.citation.bbox:
            cx = (f.citation.bbox[0] + f.citation.bbox[2]) / 2
            x0, x1 = f.citation.column_x_range
            if not x0 <= cx <= x1:
                items.append(ExceptionItem("", "cell placement", "critical", f.name,
                                           f"Value {f.value} was read from a cell outside the '{f.citation.column}' "
                                           f"column (x={cx:.1f}, column spans {x0}-{x1}).", [f.field_id],
                                           test_data=f.test_data))
        if f.value is not None and f.confidence < LOW_CONFIDENCE:
            items.append(ExceptionItem("", "low confidence", "major", f.name,
                                       f"Confidence {f.confidence:.2f} is below {LOW_CONFIDENCE:.2f}.", [f.field_id],
                                       test_data=f.test_data))

    by_field = {f.field_id: f for f in fields}
    for m in metrics:
        involved_test = bool(test_ids & set(m.inputs))
        if m.status == "mismatch":
            pf = by_field.get(m.printed_field)
            footnoted = bool(pf and pf.footnote_markers)
            hint = metric_spec_hint(metric_spec, m.metric_id)
            items.append(ExceptionItem(
                "", "unsupported calculation", "major" if footnoted else "critical", m.name,
                f"Recomputed {fmt_unrounded(m.result, 6)} ({m.formula}) does not reproduce the printed "
                f"{m.printed_value} ({pf.citation.short() if pf else ''})."
                + (f" The printed value carries footnote '{pf.footnote_markers}'. {hint}" if footnoted else ""),
                [m.metric_id] + m.inputs, test_data=involved_test))
        elif m.status in ("error", "not-meaningful", "missing-input"):
            items.append(ExceptionItem("", "calculation flag", "major", m.name, "; ".join(m.flags), [m.metric_id],
                                       test_data=involved_test))

    for p in policy_results:
        if p.status == "FAIL":
            items.append(ExceptionItem("", "policy breach", "critical", p.name,
                                       f"Actual {p.actual} vs threshold {p.threshold}. {p.note}", [p.rule_id]))
        elif p.status == "MANUAL_REVIEW":
            items.append(ExceptionItem("", "policy check needs review", "major", p.name, p.note, [p.rule_id]))

    items += consistency

    q = by_field.get("eps_diluted_q1fy27")
    if q and isinstance(q.value, Decimal) and q.value < 0:
        items.append(ExceptionItem("", "risk flag", "major", "Loss in the latest reported quarter",
                                   f"Diluted EPS for the three months ended 30 June 2026 is {q.value} "
                                   f"(not annualised, {q.citation.short()}). The three-year profitability check "
                                   "uses fiscal years, so this does not fail it, but the reviewer should weigh it.",
                                   [q.field_id]))

    rf = lists.get("risk_factors")
    if rf:
        nums = [int(x["number"]) for x in rf["items"]]
        gaps = [n for n in range(1, max(nums) + 1) if n not in nums]
        if gaps:
            items.append(ExceptionItem("", "incomplete extraction", "minor", "Risk factor headings",
                                       f"Extracted {len(nums)} headings; numbers {', '.join(map(str, gaps))} were not "
                                       "found in the expected layout and need a manual read.", ["risk_factors"]))

    order = {"critical": 0, "major": 1, "minor": 2}
    items.sort(key=lambda e: (order[e.severity], e.kind, e.subject))
    for n, e in enumerate(items, start=1):
        e.exc_id = f"E{n:02d}"
    return items


def metric_spec_hint(metric_spec: dict, metric_id: str) -> str:
    for m in metric_spec["metric"]:
        if m["id"] == metric_id:
            return m.get("mismatch_hint", "")
    return ""
