"""Deterministic calculations, cross-checks, policy checks and the exception register."""
from __future__ import annotations

import re
import tomllib
from decimal import Decimal
from pathlib import Path

from .models import ExceptionItem, Field, Metric, PolicyResult
from .numbers import CalcError, DivisionByZero, evaluate, fmt, fmt_unrounded, parse_number, placeholders, round_half_up

LOW_CONFIDENCE = 0.90
TRUSTED_STATUSES = ("extracted", "corrected")


def load_toml(path: Path) -> dict:
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def _numeric(fields: list[Field], inputs: dict[str, dict]) -> dict[str, Decimal]:
    values = {f.field_id: f.value for f in fields if isinstance(f.value, Decimal)}
    for key, spec in inputs.items():
        values[key] = parse_number(str(spec["value"]))[0]
    return values


def _cite(f: Field | None) -> str:
    return f.citation.short() if f is not None and f.citation else "uncited"


def _doubtful(f: Field) -> str | None:
    if f.status not in TRUSTED_STATUSES:
        return f"{f.field_id} is {f.status}"
    if f.confidence < LOW_CONFIDENCE:
        return f"{f.field_id} has confidence {f.confidence:.2f}"
    return None


_GUARD = re.compile(r"^\s*([a-z0-9_]+)\s*(>=|<=|>|<|==)\s*(-?\d+(?:\.\d+)?)\s*$")
_INT_GUARD = re.compile(r"^\s*([a-z0-9_]+)\s+is\s+integer\s*$")


def _guard_failures(guards: list[str], values: dict[str, Decimal]) -> list[str]:
    failed = []
    for g in guards:
        mi = _INT_GUARD.match(g)
        if mi:
            v = values.get(mi.group(1))
            if v is None or not v.is_finite() or v != v.to_integral_value():
                failed.append(f"guard failed: {g} (value {v})")
            continue
        m = _GUARD.match(g)
        if not m:
            raise ValueError(f"bad guard {g!r}")
        name, op, num = m.group(1), m.group(2), Decimal(m.group(3))
        v = values.get(name)
        ok = v is not None and v.is_finite() and {">": v > num, ">=": v >= num, "<": v < num, "<=": v <= num, "==": v == num}[op]
        if not ok:
            failed.append(f"guard failed: {g} (value {v})")
    return failed


# ---------------------------------------------------------------- calculations
def conflicted_fields(spec: dict, fields: list[Field]) -> set[str]:
    """Field IDs that disagree with another printing of the same fact."""
    return {r for e in consistency_checks(spec, fields) for r in e.refs}


def compute_metrics(spec: dict, fields: list[Field], inputs: dict[str, dict]) -> list[Metric]:
    values = _numeric(fields, inputs)
    conflicted = conflicted_fields(spec, fields)
    by_id = {f.field_id: f for f in fields}
    metric_by_id: dict[str, Metric] = {}
    metrics: list[Metric] = []
    for m in spec["metric"]:
        expr = m["expr"]
        names = placeholders(expr)
        formula = expr.replace("{", "").replace("}", "")
        uses_test = any((by_id[n].test_data if n in by_id else False) or inputs.get(n, {}).get("synthetic", False)
                        or (metric_by_id[n].uses_test_data if n in metric_by_id else False) for n in names)
        base = dict(metric_id=m["id"], name=m["name"], expr=expr, formula=formula, inputs=names,
                    unit=m.get("unit", ""), period=m.get("period", ""), note=m.get("note", ""),
                    uses_test_data=uses_test)
        missing = [n for n in names if n not in values]
        if missing:
            metrics.append(Metric(result=None, display="n/a", status="missing-input",
                                  flags=[f"missing: {', '.join(missing)}"], **base))
            metric_by_id[m["id"]] = metrics[-1]
            continue
        guard_flags = _guard_failures(m.get("guards", []), values)
        if guard_flags:
            metrics.append(Metric(result=None, display="n/a", status="error", flags=guard_flags, **base))
            metric_by_id[m["id"]] = metrics[-1]
            continue
        flags: list[str] = []
        periods = {by_id[n].period for n in names if n in by_id and by_id[n].period}
        if m.get("same_period") and len(periods) > 1:
            flags.append("non-comparable periods: " + ", ".join(sorted(periods)))
        try:
            result, eval_flags = evaluate(expr, values)
        except DivisionByZero:
            metrics.append(Metric(result=None, display="n/a", status="error", flags=["division by zero"], **base))
            metric_by_id[m["id"]] = metrics[-1]
            continue
        except CalcError as exc:
            metrics.append(Metric(result=None, display="n/a", status="error", flags=[str(exc)], **base))
            metric_by_id[m["id"]] = metrics[-1]
            continue
        flags += eval_flags
        doubtful = [d for n in names if n in by_id and (d := _doubtful(by_id[n]))]
        doubtful += [f"{n} conflicts with another printing" for n in names if n in conflicted]
        doubtful += [f"{n} is {metric_by_id[n].status}" for n in names
                     if n in metric_by_id and metric_by_id[n].status not in ("ok", "mismatch")]
        flags += [f"depends on unverified input: {d}" for d in doubtful]
        metric = Metric(result=result, display=fmt(result, m.get("places", 2)), status="ok", flags=flags, **base)
        if "negative-denominator" in flags or any(f.startswith("non-comparable") for f in flags):
            metric.status = "not-meaningful"
        elif doubtful:
            metric.status = "provisional"
        printed = m.get("printed_field")
        if printed:
            metric.printed_field = printed
            pf = by_id.get(printed)
            if pf is None or not isinstance(pf.value, Decimal):
                metric.flags.append(f"printed value {printed} not available")
            elif _doubtful(pf) or pf.citation is None:
                # An uncited or doubtful printed value cannot confirm or refute the calculation.
                metric.printed_value = pf.value
                metric.flags.append(f"printed value is unverified: {_doubtful(pf) or printed + ' is uncited'}")
                if metric.status in ("ok", "mismatch"):
                    metric.status = "provisional"
            else:
                metric.printed_value = pf.value
                q = Decimal(1).scaleb(-m.get("compare_places", 2))
                metric.matches_printed = round_half_up(result, q) == pf.value
                if not metric.matches_printed and metric.status == "ok":
                    metric.status = "mismatch"
        metrics.append(metric)
        metric_by_id[m["id"]] = metric
        values[m["id"]] = result  # later metrics may use earlier results
    return metrics


def consistency_checks(spec: dict, fields: list[Field]) -> list[ExceptionItem]:
    """Compare the same fact printed in two places. Never pick one silently."""
    by_id = {f.field_id: f for f in fields}
    out: list[ExceptionItem] = []
    for c in spec.get("consistency", []):
        a, b = by_id.get(c["a"]), by_id.get(c["b"])
        if not a or not b or a.value is None or b.value is None:
            continue
        if a.value != b.value:
            out.append(ExceptionItem(
                exc_id="", kind="conflicting value", severity="critical", subject=c["name"],
                detail=f"{a.field_id} = {a.value} ({_cite(a)}) but {b.field_id} = {b.value} "
                       f"({_cite(b)}). The reviewer must select the value.",
                refs=[a.field_id, b.field_id], test_data=a.test_data or b.test_data))
    return out


# ---------------------------------------------------------------- policy
def policy_inputs(policy: dict) -> dict[str, dict]:
    """Numbers a policy rule makes available to calculations (for example the stop-loss percentage)."""
    out = {}
    for r in policy["rule"]:
        if r.get("exposes"):
            out[r["exposes"]] = {"value": r["threshold"], "label": f"{r['name']} threshold, from policy rule {r['id']}",
                                 "synthetic": False, "source": "policy"}
    return out


def _compare(actual: Decimal, op: str, threshold: Decimal) -> bool:
    return {"<": actual < threshold, "<=": actual <= threshold, ">": actual > threshold,
            ">=": actual >= threshold}[op]


def evaluate_policy(policy: dict, fields: list[Field], metrics: list[Metric],
                    inputs: dict[str, dict]) -> tuple[list[PolicyResult], str]:
    fvals = {f.field_id: f for f in fields}
    mvals = {m.metric_id: m for m in metrics}
    results: list[PolicyResult] = []
    known_version = bool(policy.get("version"))
    for r in policy["rule"]:
        base = dict(rule_id=r["id"], name=r["name"], clause=r["clause"], operator=r.get("operator", ""),
                    operator_source=r.get("operator_source", ""), threshold=r.get("threshold_text", ""))
        kind = r["kind"]
        synthetic = [k for k in r.get("uses_inputs", []) if inputs.get(k, {}).get("synthetic")]
        syn_note = (" Inputs " + ", ".join(synthetic) + " are synthetic test values.") if synthetic else ""
        base["uses_test_data"] = bool(synthetic)

        if not known_version:
            results.append(PolicyResult(actual="", status="MANUAL_REVIEW", note="policy version unknown", **base))
        elif kind == "missing_input":
            src = fvals.get(r["field"])
            missing = src is None or src.value is None
            results.append(PolicyResult(actual="not available", status="MANUAL_REVIEW",
                                        note=r["note"] if missing else "input present; rule not automated", **base))
        elif kind == "limit_unknown":
            results.append(PolicyResult(actual="not available", status="MANUAL_REVIEW", note=r["note"], **base))
        elif kind == "compare":
            m = mvals.get(r["metric"])
            base["uses_test_data"] = base["uses_test_data"] or bool(m and m.uses_test_data)
            if m is None or m.result is None or m.status != "ok":
                why = "calculation unavailable" if m is None or m.result is None else (
                    f"calculation is {m.status}: {'; '.join(m.flags) or m.status}")
                results.append(PolicyResult(actual="not available" if m is None or m.result is None else m.display,
                                            status="MANUAL_REVIEW", note=why + syn_note, **base))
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
            vals = [fvals.get(fid) for fid in r["fields"]]
            if any(v is None or v.value is None for v in vals):
                results.append(PolicyResult(actual="not available", status="MANUAL_REVIEW",
                                            note="one or more years missing", **base))
                continue
            doubt = [d for v in vals if (d := _doubtful(v))]
            actual = ", ".join(f"{v.period} {fmt(v.value)}" for v in vals)
            base["uses_test_data"] = base["uses_test_data"] or any(v.test_data for v in vals)
            if doubt:
                results.append(PolicyResult(actual=actual, status="MANUAL_REVIEW",
                                            note="unverified input: " + "; ".join(doubt), **base))
                continue
            ok = all(v.value > 0 for v in vals)
            results.append(PolicyResult(actual=actual, status="CONDITIONAL",
                                        note=("Evaluates PASS" if ok else "Evaluates FAIL") + ". " + r["note"], **base))
        elif kind == "post_acquisition":
            m = mvals.get(r["metric"])
            base["uses_test_data"] = base["uses_test_data"] or bool(m and m.uses_test_data)
            if m is None or m.result is None or m.status != "ok":
                why = "calculation unavailable" if m is None or m.result is None else f"calculation is {m.status}"
                results.append(PolicyResult(actual="not available", status="MANUAL_REVIEW", note=why, **base))
                continue
            trig = f"trigger {fmt(m.result)} if acquired at the cap"
            results.append(PolicyResult(actual=trig, status="CONDITIONAL", note=r["note"], **base))
        else:
            raise ValueError(f"unknown rule kind {kind}")

    n = {s: sum(p.status == s for p in results) for s in ("PASS", "FAIL", "CONDITIONAL", "MANUAL_REVIEW")}
    if policy.get("representative") or n["CONDITIONAL"] or n["MANUAL_REVIEW"]:
        conclusion = (f"Automated conclusion blocked: {n['FAIL']} fail, {n['CONDITIONAL']} conditional, "
                      f"{n['MANUAL_REVIEW']} manual review"
                      + ("; policy version is representative, not AU's" if policy.get("representative") else "")
                      + ". The reviewer decides.")
    else:
        conclusion = "All checks determinate. The reviewer decides."
    return results, conclusion


# ---------------------------------------------------------------- exceptions
def build_exceptions(fields: list[Field], metrics: list[Metric], policy_results: list[PolicyResult],
                     consistency: list[ExceptionItem], lists: dict, metric_spec: dict) -> list[ExceptionItem]:
    items: list[ExceptionItem] = []
    by_field = {f.field_id: f for f in fields}

    for f in fields:
        if f.status == "missing":
            items.append(ExceptionItem("", "missing field", "critical" if f.critical else "minor", f.name,
                                       f"Not in the ingested documents. Expected source: {f.note}. "
                                       "Left blank; no value was inferred.", [f.field_id]))
        elif f.status == "not-located":
            items.append(ExceptionItem("", "extraction failure", "critical" if f.critical else "major", f.name,
                                       f"{f.note}. Left blank for the reviewer ({f.citation.short()}).", [f.field_id]))
        elif f.status == "override-uncited":
            items.append(ExceptionItem("", "uncited override", "critical", f.name,
                                       f"Reviewer value {f.value} could not be found in the cited source "
                                       f"({f.original_citation.short() if f.original_citation else 'no citation'}). "
                                       "Calculations and policy checks that use it are held for review.",
                                       [f.field_id], test_data=f.test_data))
        if f.citation and f.citation.column_x_range and f.citation.bbox:
            cx = (f.citation.bbox[0] + f.citation.bbox[2]) / 2
            x0, x1 = f.citation.column_x_range
            if not x0 <= cx <= x1:
                items.append(ExceptionItem("", "cell placement", "critical", f.name,
                                           f"Value {f.value} was read from a cell outside the '{f.citation.column}' "
                                           f"column (x={cx:.1f}, column spans {x0}-{x1}).", [f.field_id],
                                           test_data=f.test_data))
        if f.value is not None and f.status == "extracted" and f.confidence < LOW_CONFIDENCE:
            items.append(ExceptionItem("", "low confidence", "major", f.name,
                                       f"Confidence {f.confidence:.2f} is below {LOW_CONFIDENCE:.2f}.", [f.field_id],
                                       test_data=f.test_data))

    for m in metrics:
        if m.status == "mismatch" or (m.matches_printed is False):
            pf = by_field.get(m.printed_field)
            footnoted = bool(pf and pf.footnote_markers)
            hint = metric_spec_hint(metric_spec, m.metric_id)
            items.append(ExceptionItem(
                "", "unsupported calculation", "major" if footnoted else "critical", m.name,
                f"Recomputed {fmt_unrounded(m.result, 6)} ({m.formula}) does not reproduce the printed "
                f"{m.printed_value} ({_cite(pf)})."
                + (f" The printed value carries footnote '{pf.footnote_markers}'. {hint}" if footnoted else ""),
                [m.metric_id] + m.inputs, test_data=m.uses_test_data))
        elif m.status in ("error", "not-meaningful", "missing-input", "provisional"):
            items.append(ExceptionItem("", "calculation flag", "major", m.name, "; ".join(m.flags) or m.status,
                                       [m.metric_id], test_data=m.uses_test_data))

    for p in policy_results:
        if p.status == "FAIL":
            items.append(ExceptionItem("", "policy breach", "critical", p.name,
                                       f"Actual {p.actual} vs threshold {p.threshold}. {p.note}", [p.rule_id],
                                       test_data=p.uses_test_data))
        elif p.status == "MANUAL_REVIEW":
            items.append(ExceptionItem("", "policy check needs review", "major", p.name, p.note, [p.rule_id],
                                       test_data=p.uses_test_data))

    items += consistency

    cite = _cite
    conflicted = {r for e in consistency for r in e.refs}

    def trusted(f: Field | None) -> bool:  # risk prose is generated from cited, verified values only
        return bool(f and isinstance(f.value, Decimal) and f.citation and not _doubtful(f)
                    and f.field_id not in conflicted)

    q = by_field.get("eps_diluted_q1fy27")
    if trusted(q) and q.value < 0:
        items.append(ExceptionItem("", "risk flag", "major", "Loss in the latest reported quarter",
                                   f"Diluted EPS for the three months ended 30 June 2026 is {q.value} "
                                   f"(not annualised, {cite(q)}). The three-year profitability check uses fiscal "
                                   "years, so this does not fail it, but the reviewer should weigh it.",
                                   [q.field_id], test_data=q.test_data))
    cfo, pbt = by_field.get("cfo_fy2026"), by_field.get("pbt_fy2026")
    if trusted(cfo) and cfo.value < 0:
        profit = ""
        if trusted(pbt):
            profit = (f" while profit before tax is {'positive' if pbt.value > 0 else 'not positive'} "
                      f"({pbt.value}, {cite(pbt)})")
        items.append(ExceptionItem("", "risk flag", "major", "Negative operating cash flow",
                                   f"Net cash flow from operating activities is {cfo.value} in FY2026 "
                                   f"({cite(cfo)}){profit}; the advertisement lists negative operating cash flow as "
                                   "risk factor 11.", [cfo.field_id] + ([pbt.field_id] if trusted(pbt) else []),
                                   test_data=cfo.test_data or bool(trusted(pbt) and pbt.test_data)))

    rf = lists.get("risk_factors")
    if rf:
        nums = sorted({int(x["number"]) for x in rf["items"]})
        top = rf.get("expected_count") or (max(nums) if nums else 0)
        gaps = [n for n in range(1, top + 1) if n not in nums]
        if gaps:
            items.append(ExceptionItem("", "incomplete extraction", "minor", "Risk factor headings",
                                       f"Extracted {len(nums)} of {top} headings; numbers "
                                       f"{', '.join(map(str, gaps))} were not found in the expected layout and need "
                                       "a manual read.", ["risk_factors"]))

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
