"""Case runs, reviewer corrections, approvals and versioning.

A case directory holds:
  state.json        - every version: fields, metrics, policy results, exceptions, approval status
  audit_log.jsonl   - hash-chained audit events
  v<N>/             - the four outputs generated from version N
Source documents are never modified. A correction creates a new version that keeps the original
value next to the revised one.
"""
from __future__ import annotations

import copy
import json
import os
import tomllib
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from . import engine, outputs
from .audit import AuditLog
from .extract import apply_scenario, extract_fields, extract_lists, load_field_specs
from .ingest import ingest, load_case, resolve
from .models import Citation, Field, to_plain
from .numbers import parse_number


def now_iso() -> str:
    fixed = os.environ.get("IC_COPILOT_NOW")  # fixed clock for reproducible test runs
    return fixed or datetime.now(timezone.utc).isoformat(timespec="seconds")


class Case:
    def __init__(self, case_path: Path, policy_path: Path):
        self.case_path = case_path.resolve()
        self.policy_path = policy_path.resolve()
        self.case = load_case(self.case_path)
        base = self.case_path.parent
        self.field_spec = load_field_specs(base / "fields.toml")
        self.metric_spec = engine.load_toml(base / "metrics.toml")
        scen = base / "scenarios.toml"
        self.scenarios = engine.load_toml(scen) if scen.exists() else {}
        self.policy = engine.load_toml(self.policy_path)
        self.doc_paths = {d["doc_id"]: resolve(self.case, d["path"]) for d in self.case["documents"]}

    def inputs_for(self, scenario: str | None) -> dict:
        inputs = copy.deepcopy(self.case.get("inputs", {}))
        if scenario:
            for k, v in self.scenarios[scenario].get("inputs", {}).items():
                inputs[k]["value"] = v
        return inputs


def analyse(case: Case, fields: list[Field], inputs: dict, lists: dict) -> dict:
    metrics = engine.compute_metrics(case.metric_spec, fields, inputs)
    policy_results, conclusion = engine.evaluate_policy(case.policy, fields, metrics, inputs)
    consistency = engine.consistency_checks(case.metric_spec, fields)
    exceptions = engine.build_exceptions(fields, metrics, policy_results, consistency, lists, case.metric_spec)
    return dict(metrics=metrics, policy=policy_results, conclusion=conclusion, exceptions=exceptions)


def _field_from_plain(d: dict) -> Field:
    def dec(v):
        if v is None:
            return None
        try:
            return Decimal(v)
        except Exception:
            return v

    cit = d.get("citation")
    citation = None
    if cit:
        cit = dict(cit)
        cit["bbox"] = tuple(cit["bbox"]) if cit.get("bbox") else None
        cit["column_x_range"] = tuple(cit["column_x_range"]) if cit.get("column_x_range") else None
        citation = Citation(**cit)
    kw = dict(d)
    kw["citation"] = citation
    kw["value"] = dec(d["value"]) if d.get("value") is not None and _looks_numeric(d["value"]) else d.get("value")
    kw["original_value"] = dec(d["original_value"]) if d.get("original_value") is not None and _looks_numeric(
        d["original_value"]) else d.get("original_value")
    return Field(**kw)


def _looks_numeric(v) -> bool:
    try:
        Decimal(str(v))
        return True
    except Exception:
        return False


def _lists_from_plain(lists: dict) -> dict:
    out = {}
    for k, v in lists.items():
        items = []
        for it in v["items"]:
            c = dict(it["citation"])
            c["bbox"] = tuple(c["bbox"]) if c.get("bbox") else None
            c["column_x_range"] = tuple(c["column_x_range"]) if c.get("column_x_range") else None
            items.append({**it, "citation": Citation(**c)})
        out[k] = {"name": v["name"], "items": items}
    return out


def _save_state(out_dir: Path, state: dict) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / "state.json", "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=1, ensure_ascii=False)


def load_state(out_dir: Path) -> dict:
    with open(out_dir / "state.json", encoding="utf-8") as fh:
        return json.load(fh)


def _record_version(case: Case, state: dict, out_dir: Path, fields: list[Field], inputs: dict, lists: dict,
                    created_by: str, change_note: str) -> dict:
    result = analyse(case, fields, inputs, lists)
    version = len(state["versions"]) + 1
    entry = {
        "version": version,
        "created_at": now_iso(),
        "created_by": created_by,
        "change_note": change_note,
        "approval": {"status": "awaiting approval", "by": None, "at": None},
        "fields": to_plain(fields),
        "inputs": inputs,
        "lists": to_plain(lists),
        "metrics": to_plain(result["metrics"]),
        "policy": to_plain(result["policy"]),
        "conclusion": result["conclusion"],
        "exceptions": to_plain(result["exceptions"]),
    }
    for prev in state["versions"]:
        if prev["approval"]["status"].startswith("approved"):
            prev["approval"]["status"] = "superseded"
    state["versions"].append(entry)
    _save_state(out_dir, state)
    AuditLog(out_dir / "audit_log.jsonl").append(
        ts=now_iso(), actor="system", action="generate outputs", version=version,
        detail=f"{len(entry['exceptions'])} exceptions; {entry['conclusion']}"
               + ("; any prior approval reset" if version > 1 else ""))
    outputs.write_all(case, state, entry, out_dir / f"v{version}", result, fields, lists)
    return entry


def run(case_path: Path, policy_path: Path, out_dir: Path, scenario: str | None = None,
        actor: str = "system") -> dict:
    case = Case(case_path, policy_path)
    stamp = now_iso()
    docs = ingest(case.case, now=stamp)
    fields = extract_fields(case.field_spec, case.doc_paths)
    if scenario:
        fields = apply_scenario(fields, case.scenarios[scenario], case.doc_paths)
    lists = extract_lists(case.field_spec, case.doc_paths)
    inputs = case.inputs_for(scenario)

    if (out_dir / "audit_log.jsonl").exists():
        (out_dir / "audit_log.jsonl").unlink()  # a fresh run starts a fresh case history
    state = {
        "case_id": case.case["case_id"],
        "issuer": case.case["issuer"],
        "issue_type": case.case.get("issue_type", "Mainboard"),
        "appraisal_cutoff": case.case.get("appraisal_cutoff", ""),
        "scenario": scenario,
        "scenario_description": case.scenarios.get(scenario, {}).get("description", "") if scenario else "",
        "policy_version": case.policy.get("version"),
        "policy_representative": bool(case.policy.get("representative")),
        "case_path": str(case.case_path),
        "policy_path": str(case.policy_path),
        "documents": to_plain(docs),
        "versions": [],
    }
    log = AuditLog(out_dir / "audit_log.jsonl")
    for d in docs:
        log.append(ts=stamp, actor=actor, action="ingest", version=1, doc_id=d.doc_id, file=d.file_name,
                   sha256=d.sha256, confidentiality=d.confidentiality)
    log.append(ts=stamp, actor=actor, action="extract", version=1,
               detail=f"{sum(f.value is not None for f in fields)} fields extracted, "
                      f"{sum(f.status == 'missing' for f in fields)} missing")
    if scenario:
        log.append(ts=stamp, actor=actor, action="apply test scenario", version=1, scenario=scenario)
    _record_version(case, state, out_dir, fields, inputs, lists, actor,
                    "initial extraction" + (f" (scenario: {scenario})" if scenario else ""))
    return state


def correct(out_dir: Path, field_id: str, new_value: str, reason: str, reviewer: str) -> dict:
    state = load_state(out_dir)
    case = Case(Path(state["case_path"]), Path(state["policy_path"]))
    latest = state["versions"][-1]
    fields = [_field_from_plain(f) for f in latest["fields"]]
    target = next((f for f in fields if f.field_id == field_id), None)
    if target is None:
        raise KeyError(f"unknown field {field_id}")
    value, _ = parse_number(new_value)
    before = target.value
    if target.original_value is None:
        target.original_value = before
    target.value = value
    target.status = "corrected"
    target.confidence = 1.0
    target.note = f"corrected by {reviewer}: {reason}"
    # A reviewer correction points the citation back at the cell the value belongs in.
    if target.citation and target.citation.column_x_range:
        spec = next(s for s in case.field_spec["field"] if s["id"] == field_id)
        loc = spec["locator"]
        import pymupdf

        from .extract import _union, locate_table_cell

        with pymupdf.open(case.doc_paths[loc["doc_id"]]) as pdf:
            text, words = locate_table_cell(pdf[loc["page"] - 1], loc)
        if parse_number(text)[0] == value:
            target.citation.bbox = _union(words)
            target.citation.raw_text = text
    target.test_data = False
    lists = _lists_from_plain(latest["lists"])
    log = AuditLog(out_dir / "audit_log.jsonl")
    version = len(state["versions"]) + 1
    log.append(ts=now_iso(), actor=reviewer, action="correct value", version=version, field=field_id,
               before=str(before), after=str(value), reason=reason,
               source=target.citation.short() if target.citation else "")
    _record_version(case, state, out_dir, fields, latest["inputs"], lists, reviewer,
                    f"{field_id}: {before} -> {value} ({reason})")
    return state


def approve(out_dir: Path, reviewer: str, version: int | None = None) -> dict:
    state = load_state(out_dir)
    entry = state["versions"][(version or len(state["versions"])) - 1]
    if entry is not state["versions"][-1]:
        raise ValueError("only the latest version can be approved")
    entry["approval"] = {"status": "approved (draft for IC)", "by": reviewer, "at": now_iso()}
    _save_state(out_dir, state)
    AuditLog(out_dir / "audit_log.jsonl").append(
        ts=now_iso(), actor=reviewer, action="approve draft", version=entry["version"],
        detail="Draft outputs approved for the Investment Committee. No investment decision is recorded.")
    case = Case(Path(state["case_path"]), Path(state["policy_path"]))
    fields = [_field_from_plain(f) for f in entry["fields"]]
    lists = _lists_from_plain(entry["lists"])
    result = analyse(case, fields, entry["inputs"], lists)
    outputs.write_all(case, state, entry, out_dir / f"v{entry['version']}", result, fields, lists)
    return state
