"""Case runs, reviewer corrections, approvals and versioning.

A case directory holds:
  state.json        - every version: fields, metrics, policy results, exceptions, approval status
  audit_log.jsonl   - hash-chained audit events (the state records the expected head)
  v<N>/             - the four outputs generated from version N
Source documents are never modified. A correction creates a new version that keeps the original
value and citation next to the revised one. Approval binds to the stored version; it does not
recalculate anything.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import tomllib
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pymupdf

from . import engine, outputs
from .audit import AuditLog
from .extract import (apply_scenario, extract_fields, extract_lists, load_field_specs, locate, to_value, union)
from .ingest import ingest, resolve, sha256_of
from .numbers import parse_number
from .models import (Citation, Field, exception_from_plain, field_from_plain, metric_from_plain, policy_from_plain,
                     to_plain)


class ConfigChanged(Exception):
    pass


def now_iso() -> str:
    fixed = os.environ.get("IC_COPILOT_NOW")  # fixed clock for reproducible runs
    return fixed or datetime.now(timezone.utc).isoformat(timespec="seconds")


class Case:
    def __init__(self, case_path: Path, policy_path: Path):
        self.case_path = case_path.resolve()
        self.policy_path = policy_path.resolve()
        base = self.case_path.parent
        self.config_files = {"case": self.case_path, "fields": base / "fields.toml", "metrics": base / "metrics.toml",
                             "policy": self.policy_path}
        scen = base / "scenarios.toml"
        if scen.exists():
            self.config_files["scenarios"] = scen
        # Each file is read once: the bytes that are hashed are the bytes that are parsed.
        self._hashes: dict[str, str] = {}
        parsed = {}
        for key, path in self.config_files.items():
            data = path.read_bytes()
            self._hashes[key] = hashlib.sha256(data).hexdigest()
            parsed[key] = tomllib.loads(data.decode("utf-8"))
        self.case = parsed["case"]
        self.case["_dir"] = base
        self.field_spec = parsed["fields"]
        self.metric_spec = parsed["metrics"]
        self.scenarios = parsed.get("scenarios", {})
        self.policy = parsed["policy"]
        self.doc_paths = {d["doc_id"]: resolve(self.case, d["path"]) for d in self.case["documents"]}
        # Documents are pinned by the manifest's checksum; ingestion refuses a file that does not match it.
        self._hashes.update({f"doc:{d['doc_id']}": d.get("sha256") or sha256_of(self.doc_paths[d["doc_id"]])
                             for d in self.case["documents"]})

    def config_hashes(self) -> dict[str, str]:
        return dict(self._hashes)

    def current_hashes(self) -> dict[str, str]:
        """Hashes of the files as they are on disk now."""
        hashes = {k: sha256_of(p) for k, p in self.config_files.items()}
        hashes.update({f"doc:{k}": sha256_of(p) for k, p in self.doc_paths.items()})
        return hashes

    def inputs_for(self, scenario: str | None) -> dict:
        inputs = copy.deepcopy(self.case.get("inputs", {}))
        if scenario:
            for k, v in self.scenarios[scenario].get("inputs", {}).items():
                inputs[k]["value"] = v
        inputs.update(engine.policy_inputs(self.policy))
        for k, spec in inputs.items():  # reject NaN, infinities and malformed numbers up front
            try:
                parse_number(str(spec["value"]))
            except ValueError as exc:
                raise ValueError(f"input {k}: {exc}") from exc
        return inputs


def analyse(case: Case, fields: list[Field], inputs: dict, lists: dict) -> dict:
    metrics = engine.compute_metrics(case.metric_spec, fields, inputs)
    policy_results, conclusion = engine.evaluate_policy(case.policy, fields, metrics, inputs)
    consistency = engine.consistency_checks(case.metric_spec, fields)
    exceptions = engine.build_exceptions(fields, metrics, policy_results, consistency, lists, case.metric_spec)
    return dict(metrics=metrics, policy=policy_results, conclusion=conclusion, exceptions=exceptions)


def _result_from_entry(entry: dict) -> dict:
    return dict(metrics=[metric_from_plain(m) for m in entry["metrics"]],
                policy=[policy_from_plain(p) for p in entry["policy"]],
                conclusion=entry["conclusion"],
                exceptions=[exception_from_plain(e) for e in entry["exceptions"]])


def _lists_from_plain(lists: dict) -> dict:
    return {k: {**v, "items": [{**it, "citation": Citation.from_plain(it["citation"])} for it in v["items"]]}
            for k, v in lists.items()}


def entry_hash(entry: dict) -> str:
    body = {k: v for k, v in entry.items() if k != "approval"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- state
def _rel(path: Path, base: Path) -> str:
    try:
        return os.path.relpath(path, base).replace("\\", "/")
    except ValueError:  # different drive on Windows
        return str(path)


def _save_state(out_dir: Path, state: dict) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = out_dir / "state.json.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=1, ensure_ascii=False)
    os.replace(tmp, out_dir / "state.json")


def load_state(out_dir: Path) -> dict:
    with open(out_dir / "state.json", encoding="utf-8") as fh:
        return json.load(fh)


def _case_from_state(out_dir: Path, state: dict) -> Case:
    case = Case((out_dir / state["case_path"]).resolve(), (out_dir / state["policy_path"]).resolve())
    current = case.current_hashes()
    changed = sorted(k for k in set(current) | set(state["config_hashes"])
                     if current.get(k) != state["config_hashes"].get(k))
    if changed:
        raise ConfigChanged("configuration or source changed since this case was run (" + ", ".join(changed)
                            + "); start a new run instead of editing this one")
    return case


def _log(out_dir: Path, state: dict, **event) -> None:
    log = AuditLog(out_dir / "audit_log.jsonl")
    log.append(**event)
    state["audit_head"] = log.head()


ARTIFACTS = ("IPO_Working.xlsx", "IC_Note_draft.docx", "exception_report.md", "audit_trail.md", "exceptions.json",
             "review.html")


def _artifact_hashes(vdir: Path) -> dict[str, str]:
    return {name: sha256_of(vdir / name) for name in ARTIFACTS}


def _require_intact(out_dir: Path) -> None:
    ok, msg = verify(out_dir)
    if not ok:
        raise ValueError(f"audit check failed, refusing to change this case: {msg}")


def _record_version(case: Case, state: dict, out_dir: Path, fields: list[Field], inputs: dict, lists: dict,
                    created_by: str, change_note: str, pre_events: list[dict] | None = None) -> dict:
    """Generate outputs first (staged). Only if that succeeds are the audit events, state and folder committed."""
    result = analyse(case, fields, inputs, lists)
    version = len(state["versions"]) + 1
    entry = {
        "version": version, "created_at": now_iso(), "created_by": created_by, "change_note": change_note,
        "approval": {"status": "awaiting approval", "by": None, "at": None, "content_sha256": None},
        "fields": to_plain(fields), "inputs": inputs, "lists": to_plain(lists),
        "metrics": to_plain(result["metrics"]), "policy": to_plain(result["policy"]),
        "conclusion": result["conclusion"], "exceptions": to_plain(result["exceptions"]),
    }
    vdir = out_dir / f"v{version}"
    staging = out_dir / f".v{version}.staging"
    if staging.exists():
        shutil.rmtree(staging)
    prior = [copy.deepcopy(v) for v in state["versions"]]
    for prev in state["versions"]:
        if prev["approval"]["status"].startswith("approved"):
            prev["approval"]["status"] = "superseded"
    state["versions"].append(entry)
    try:
        outputs.write_all(case, state, entry, staging, result, fields, lists, pending_event=True)
    except Exception:
        state["versions"] = prior
        shutil.rmtree(staging, ignore_errors=True)
        raise
    for ev in pre_events or []:
        _log(out_dir, state, **ev)
    _log(out_dir, state, ts=now_iso(), actor="system", action="generate outputs", version=version,
         content_sha256=entry_hash(entry), test_data=_uses_test_data(state, entry),
         detail=f"{len(entry['exceptions'])} exceptions; {entry['conclusion']}"
                + ("; any prior approval reset" if version > 1 else ""))
    outputs.write_audit_trail_file(state, out_dir, staging / "audit_trail.md")
    outputs.write_all(case, state, entry, staging, result, fields, lists)  # every file now shows the event
    state.setdefault("artifacts", {})[str(version)] = _artifact_hashes(staging)
    _save_state(out_dir, state)
    os.replace(staging, vdir)
    return entry


def _uses_test_data(state: dict, entry: dict) -> bool:
    return bool(state.get("scenario")) or any(v.get("synthetic") for v in entry["inputs"].values()) or any(
        f.get("test_data") for f in entry["fields"])


# ---------------------------------------------------------------- commands
def run(case_path: Path, policy_path: Path, out_dir: Path, scenario: str | None = None,
        actor: str = "system", force: bool = False) -> dict:
    out_dir = Path(out_dir)
    if out_dir.exists() and any(out_dir.iterdir()):
        if not force:
            raise FileExistsError(f"{out_dir} already holds files; use a new folder or --force to replace a prior run")
        if not (out_dir / "state.json").exists():
            raise FileExistsError(f"{out_dir} is not an IC Copilot case folder (no state.json); refusing to delete it")
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / ".gitignore").write_text("# generated run: never commit\n*\n", encoding="utf-8")
    case = Case(case_path, policy_path)
    stamp = now_iso()
    docs = ingest(case.case, now=stamp)
    fields = extract_fields(case.field_spec, case.doc_paths)
    if scenario:
        fields = apply_scenario(fields, case.scenarios[scenario], case.doc_paths)
    lists = extract_lists(case.field_spec, case.doc_paths)
    inputs = case.inputs_for(scenario)
    state = {
        "case_id": case.case["case_id"], "issuer": case.case["issuer"],
        "issue_type": case.case.get("issue_type", "Mainboard"), "appraisal_cutoff": case.case.get("appraisal_cutoff", ""),
        "scenario": scenario,
        "scenario_description": case.scenarios.get(scenario, {}).get("description", "") if scenario else "",
        "policy_version": case.policy.get("version"), "policy_representative": bool(case.policy.get("representative")),
        "case_path": _rel(case.case_path, out_dir.resolve()), "policy_path": _rel(case.policy_path, out_dir.resolve()),
        "config_hashes": case.config_hashes(), "documents": to_plain(docs), "versions": [], "audit_head": None,
    }
    for d in docs:
        _log(out_dir, state, ts=stamp, actor=actor, action="ingest", version=1, doc_id=d.doc_id, file=d.file_name,
             sha256=d.sha256, confidentiality=d.confidentiality)
    _log(out_dir, state, ts=stamp, actor=actor, action="extract", version=1,
         detail=f"{sum(f.value is not None for f in fields)} fields extracted, "
                f"{sum(f.status == 'missing' for f in fields)} missing, "
                f"{sum(f.status == 'not-located' for f in fields)} not located")
    if scenario:
        _log(out_dir, state, ts=stamp, actor=actor, action="apply test scenario", version=1, detail=scenario)
    _record_version(case, state, out_dir, fields, inputs, lists, actor,
                    "initial extraction" + (f" (scenario: {scenario})" if scenario else ""))
    return state


def _find_on_page(pdf_path: Path, page_no: int, value, kind: str):
    """Words on a page whose typed value equals `value` (sign and parentheses respected)."""
    with pymupdf.open(pdf_path) as pdf:
        if not 1 <= page_no <= pdf.page_count:
            raise ValueError(f"evidence page {page_no} is outside 1-{pdf.page_count}")
        hits = []
        for w in pdf[page_no - 1].get_text("words"):
            try:
                if to_value(w[4], kind)[0] == value:
                    hits.append((w[0], w[1], w[2], w[3], w[4]))
            except ValueError:
                continue
        return hits


def correct(out_dir: Path, field_id: str, new_value: str, reason: str, reviewer: str,
            evidence_doc: str | None = None, evidence_page: int | None = None) -> dict:
    """Record a reviewer correction as a new version.

    The revised value is accepted as 'corrected' only if it is found in the source: in the field's own
    table cell, or as printed on an evidence page the reviewer names. Otherwise it is recorded as an
    uncited override, and every calculation and policy check that uses it is held for review.
    """
    if not reason or not reason.strip():
        raise ValueError("a correction needs a reason")
    out_dir = Path(out_dir)
    _require_intact(out_dir)
    state = load_state(out_dir)
    case = _case_from_state(out_dir, state)
    latest = state["versions"][-1]
    fields = [field_from_plain(f) for f in latest["fields"]]
    target = next((f for f in fields if f.field_id == field_id), None)
    if target is None:
        raise KeyError(f"unknown field {field_id}")
    value, _ = to_value(new_value, target.kind)
    before, before_cite = target.value, target.citation
    if target.original_value is None and target.original_citation is None:
        target.original_value, target.original_citation = before, before_cite

    spec = next(s for s in case.field_spec["field"] if s["id"] == field_id)
    evidence = None
    loc = spec.get("locator")
    if loc:
        with pymupdf.open(case.doc_paths[loc["doc_id"]]) as pdf:
            try:
                text, words = locate(pdf[loc["page"] - 1], loc)
                if to_value(text, target.kind)[0] == value:
                    evidence = Citation(doc_id=loc["doc_id"], page=loc["page"], bbox=union(words),
                                        table=loc.get("table", ""), row=loc.get("row_label", ""),
                                        column=loc.get("column", ""), raw_text=text,
                                        column_x_range=tuple(loc["column_x"]) if "column_x" in loc else None)
            except Exception:
                evidence = None
    if evidence is None and evidence_doc and evidence_page:
        if loc and loc.get("type") == "table_cell":
            raise ValueError(f"{field_id} is a table cell: the revised value must appear in its own cell "
                             f"({loc.get('row_label')} > {loc.get('column')}), not elsewhere on a page")
        if evidence_doc not in case.doc_paths:
            raise ValueError(f"unknown evidence document {evidence_doc}")
        hits = _find_on_page(case.doc_paths[evidence_doc], evidence_page, value, target.kind)
        if len(hits) == 1:
            evidence = Citation(doc_id=evidence_doc, page=evidence_page, bbox=union(hits), raw_text=hits[0][4])
        elif len(hits) > 1:
            raise ValueError(f"{new_value} appears {len(hits)} times on {evidence_doc} p. {evidence_page}; "
                             "the evidence is ambiguous")

    target.value = value
    target.test_data = False
    if evidence is not None:
        target.citation, target.status, target.confidence = evidence, "corrected", 1.0
        target.note = f"corrected by {reviewer}: {reason}"
    else:
        target.citation = None  # the old citation supports the old value only; it stays in original_citation
        target.status, target.confidence = "override-uncited", 0.5
        target.note = f"override by {reviewer}, not found in the cited source: {reason}"

    version = len(state["versions"]) + 1
    event = dict(ts=now_iso(), actor=reviewer, action="correct value", version=version, field=field_id,
                 before=str(before), after=str(value), reason=reason, status=target.status,
                 source_doc=target.citation.doc_id if target.citation else None,
                 source_page=target.citation.page if target.citation else None,
                 original_source=before_cite.short() if before_cite else None)
    _record_version(case, state, out_dir, fields, latest["inputs"], _lists_from_plain(latest["lists"]), reviewer,
                    f"{field_id}: {before} -> {value} ({target.status}; {reason})", pre_events=[event])
    return state


def approve(out_dir: Path, reviewer: str, version: int | None = None) -> dict:
    """Approve the stored latest version as a draft for the IC. Nothing is recalculated."""
    out_dir = Path(out_dir)
    _require_intact(out_dir)
    state = load_state(out_dir)
    case = _case_from_state(out_dir, state)
    entry = state["versions"][(version or len(state["versions"])) - 1]
    if entry is not state["versions"][-1]:
        raise ValueError("only the latest version can be approved")
    vdir = out_dir / f"v{entry['version']}"
    recorded = state.get("artifacts", {}).get(str(entry["version"]), {})
    changed = sorted(n for n in ARTIFACTS if not (vdir / n).exists() or sha256_of(vdir / n) != recorded.get(n))
    if changed:
        raise ValueError("generated files changed since they were produced (" + ", ".join(changed)
                         + "); regenerate before approving")
    digest = entry_hash(entry)
    reviewed = dict(recorded)
    entry["approval"] = {"status": "approved (draft for IC)", "by": reviewer, "at": now_iso(), "content_sha256": digest,
                         "reviewed_files_sha256": reviewed}
    fields = [field_from_plain(f) for f in entry["fields"]]
    lists = _lists_from_plain(entry["lists"])
    result = _result_from_entry(entry)
    staging = out_dir / f".v{entry['version']}.approval"
    if staging.exists():
        shutil.rmtree(staging)
    try:
        outputs.write_all(case, state, entry, staging, result, fields, lists)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    _log(out_dir, state, ts=now_iso(), actor=reviewer, action="approve draft", version=entry["version"],
         content_sha256=digest, reviewed_files=reviewed,
         detail="Draft outputs approved for the Investment Committee. No investment decision is recorded.")
    outputs.write_all(case, state, entry, staging, result, fields, lists)  # now including the approval event
    state["artifacts"][str(entry["version"])] = _artifact_hashes(staging)
    _save_state(out_dir, state)
    shutil.rmtree(vdir)
    os.replace(staging, vdir)
    return state


def verify(out_dir: Path) -> tuple[bool, str]:
    """Check the audit chain against the head recorded in the case state. Both must be present."""
    out_dir = Path(out_dir)
    if not (out_dir / "state.json").exists():
        return False, "case state not found, so the log's expected head is unknown"
    try:
        head = load_state(out_dir).get("audit_head")
    except (OSError, ValueError) as exc:
        return False, f"case state unreadable: {exc}"
    if not isinstance(head, dict) or "count" not in head or "hash" not in head:
        return False, "case state has no recorded audit head"
    return AuditLog(out_dir / "audit_log.jsonl").verify(head)
