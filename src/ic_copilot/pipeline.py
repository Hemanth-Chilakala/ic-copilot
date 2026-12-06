"""Case runs, reviewer corrections, approvals and versioning.

A case directory holds:
  state.json        - every version: fields, metrics, policy results, exceptions, approval status
  audit_log.jsonl   - hash-chained audit events (the state records the expected head)
  v<N>/             - the four outputs generated from version N, and an approval receipt once approved
Source documents are never modified. A correction creates a new version that keeps the original
value and citation next to the revised one. Approval binds to the stored version and the exact bytes
of its files; it does not recalculate or rewrite anything.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import tempfile
import tomllib
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import engine, outputs
from .audit import AuditLog
from .extract import apply_scenario, extract_fields, extract_lists, locate, open_pdf, to_value, union
from .ingest import ingest, read_sources, resolve, sha256_of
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
        # Each source is read once. The digest recorded is the digest of the bytes that are extracted,
        # searched and previewed; ingestion refuses bytes that do not match the manifest's checksum.
        self.doc_bytes = read_sources(self.case)
        self._hashes.update({f"doc:{k}": hashlib.sha256(v).hexdigest() for k, v in self.doc_bytes.items()})

    def config_hashes(self) -> dict[str, str]:
        """Hashes of the configuration and source bytes this case object parsed."""
        return dict(self._hashes)

    def inputs_for(self, scenario: str | None) -> dict:
        inputs = copy.deepcopy(self.case.get("inputs", {}))
        if scenario:
            for k, v in self.scenarios[scenario].get("inputs", {}).items():
                inputs[k]["value"] = v
        inputs.update(engine.policy_inputs(self.policy))
        for k, spec in inputs.items():  # parse once: reject NaN, infinities, footnotes and malformed numbers
            try:
                value, markers = parse_number(str(spec["value"]))
            except ValueError as exc:
                raise ValueError(f"input {k}: {exc}") from exc
            if markers:
                raise ValueError(f"input {k}: footnote marker {markers!r} in a numeric input")
            spec["value"] = str(value)  # normalised, so '5,72,820' and '572820' are stored the same way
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
    current = case.config_hashes()
    changed = sorted(k for k in set(current) | set(state["config_hashes"])
                     if current.get(k) != state["config_hashes"].get(k))
    if changed:
        raise ConfigChanged("configuration or source changed since this case was run (" + ", ".join(changed)
                            + "); start a new run instead of editing this one")
    return case


def _log(out_dir: Path, state: dict, **event) -> dict:
    log = AuditLog(out_dir / "audit_log.jsonl")
    ev = log.append(**event)
    state["audit_head"] = log.head()
    return ev


ARTIFACTS = ("IPO_Working.xlsx", "IC_Note_draft.docx", "exception_report.md", "audit_trail.md", "exceptions.json",
             "review.html")
RECEIPT = "approval_receipt.json"
_VERSION_DIR = re.compile(r"^\.?v\d+(\.staging)?$")
_CASE_FILES = {"state.json", "state.json.tmp", "audit_log.jsonl", ".gitignore"}


def _artifact_hashes(vdir: Path) -> dict[str, str]:
    return {name: sha256_of(vdir / name) for name in ARTIFACTS}


def _require_intact(out_dir: Path) -> None:
    ok, msg = verify(out_dir)
    if not ok:
        raise ValueError(f"audit check failed, refusing to change this case: {msg}")


@contextmanager
def _case_lock(out_dir: Path):
    """One command at a time per case folder."""
    lock = out_dir / ".lock"
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise RuntimeError(f"another IC Copilot command is changing {out_dir} "
                           f"(if one crashed, delete {lock.name} and retry)") from None
    os.close(fd)
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


@contextmanager
def _transaction(out_dir: Path, state: dict):
    """Audit events and the case state change together or not at all.

    On any failure the log is cut back to its previous length and state.json is restored, so the head
    recorded in the state still matches the log."""
    log_path, state_path = out_dir / "audit_log.jsonl", out_dir / "state.json"
    log_size = log_path.stat().st_size if log_path.exists() else None
    saved = state_path.read_bytes() if state_path.exists() else None
    snapshot = copy.deepcopy(state)
    try:
        yield
    except BaseException:
        if log_size is None:
            log_path.unlink(missing_ok=True)
        else:
            with open(log_path, "r+b") as fh:
                fh.truncate(log_size)
        if saved is None:
            state_path.unlink(missing_ok=True)
        else:
            tmp = out_dir / "state.json.tmp"
            tmp.write_bytes(saved)
            os.replace(tmp, state_path)
        state.clear()
        state.update(snapshot)
        raise


def _published_files(out_dir: Path, version: int) -> dict | None:
    """The file manifest that the audit chain recorded when version N was published."""
    hits = [e for e in AuditLog(out_dir / "audit_log.jsonl").events()
            if e.get("action") == "publish outputs" and e.get("version") == version]
    return hits[-1].get("files") if hits else None


def _record_version(case: Case, state: dict, out_dir: Path, fields: list[Field], inputs: dict, lists: dict,
                    created_by: str, change_note: str, pre_events: list[dict] | None = None) -> dict:
    """Generate the outputs in a staging folder, then commit the audit events, the state and the version
    folder together. A failure at any step rolls all three back."""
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
    if vdir.exists():
        raise FileExistsError(f"{vdir} already exists; refusing to overwrite a version folder")
    if staging.exists():
        shutil.rmtree(staging)
    try:
        with _transaction(out_dir, state):
            for prev in state["versions"]:
                if prev["approval"]["status"].startswith("approved"):
                    prev["approval"]["status"] = "superseded"
            state["versions"].append(entry)
            outputs.write_all(case, state, entry, staging, result, fields, lists, pending_event=True)
            for ev in pre_events or []:
                _log(out_dir, state, **ev)
            _log(out_dir, state, ts=now_iso(), actor="system", action="generate outputs", version=version,
                 content_sha256=entry_hash(entry), test_data=_uses_test_data(state, entry),
                 detail=f"{len(entry['exceptions'])} exceptions; {entry['conclusion']}"
                        + ("; any prior approval reset" if version > 1 else ""))
            outputs.write_audit_trail_file(state, out_dir, staging / "audit_trail.md")
            outputs.write_all(case, state, entry, staging, result, fields, lists)  # every file shows the event
            files = _artifact_hashes(staging)
            state.setdefault("artifacts", {})[str(version)] = files
            _log(out_dir, state, ts=now_iso(), actor="system", action="publish outputs", version=version,
                 files=files)
            _save_state(out_dir, state)
            os.replace(staging, vdir)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return entry


def _uses_test_data(state: dict, entry: dict) -> bool:
    return bool(state.get("scenario")) or any(v.get("synthetic") for v in entry["inputs"].values()) or any(
        f.get("test_data") for f in entry["fields"])


# ---------------------------------------------------------------- commands
def _generated_entries(out_dir: Path) -> list[Path]:
    """Paths a prior run created in out_dir. Refuses a folder that is not an intact case, or that holds
    anything IC Copilot did not write."""
    ok, msg = verify(out_dir)
    if not ok:
        raise FileExistsError(f"{out_dir} is not an intact IC Copilot case ({msg}); refusing to replace it")
    state = load_state(out_dir)
    if not state.get("case_id") or not isinstance(state.get("versions"), list):
        raise FileExistsError(f"{out_dir}/state.json is not an IC Copilot case state; refusing to replace it")
    if (out_dir / ".lock").exists():
        raise FileExistsError(f"{out_dir} is in use by another command (.lock present)")
    known_files = set(ARTIFACTS) | {RECEIPT, RECEIPT + ".tmp"}
    entries, foreign = [], []
    for p in out_dir.iterdir():
        if p.is_symlink():
            foreign.append(p.name)
        elif p.name in _CASE_FILES and p.is_file():
            entries.append(p)
        elif _VERSION_DIR.match(p.name) and p.is_dir():
            foreign += [f"{p.name}/{q.name}" for q in p.iterdir() if q.name not in known_files or not q.is_file()]
            entries.append(p)
        else:
            foreign.append(p.name)
    if foreign:
        raise FileExistsError(f"{out_dir} holds files IC Copilot did not create ({', '.join(sorted(foreign)[:6])}); "
                              "refusing to replace it")
    return entries


def run(case_path: Path, policy_path: Path, out_dir: Path, scenario: str | None = None,
        actor: str = "system", force: bool = False) -> dict:
    """Run a case into out_dir. With force, a prior run there is replaced, but only after the new run
    has been built completely in a sibling folder, and only the paths the prior run created are removed."""
    out_dir = Path(out_dir).resolve()
    old: list[Path] = []
    if out_dir.exists() and any(out_dir.iterdir()):
        if not force:
            raise FileExistsError(f"{out_dir} already holds files; use a new folder or --force to replace a prior run")
        old = _generated_entries(out_dir)
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=f".{out_dir.name}.", suffix=".new", dir=out_dir.parent))
    try:
        state = _run_into(work, out_dir, case_path, policy_path, scenario, actor)
        out_dir.mkdir(exist_ok=True)
        for p in old:
            shutil.rmtree(p) if p.is_dir() else p.unlink()
        for p in work.iterdir():
            os.replace(p, out_dir / p.name)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return state


def _run_into(work: Path, final: Path, case_path: Path, policy_path: Path, scenario: str | None,
              actor: str) -> dict:
    (work / ".gitignore").write_text("# generated run: never commit\n*\n", encoding="utf-8")
    case = Case(case_path, policy_path)
    stamp = now_iso()
    docs = ingest(case.case, now=stamp, data=case.doc_bytes)
    fields = extract_fields(case.field_spec, case.doc_bytes)
    if scenario:
        fields = apply_scenario(fields, case.scenarios[scenario], case.doc_bytes)
    lists = extract_lists(case.field_spec, case.doc_bytes)
    inputs = case.inputs_for(scenario)
    state = {
        "case_id": case.case["case_id"], "issuer": case.case["issuer"],
        "issue_type": case.case.get("issue_type", "Mainboard"), "appraisal_cutoff": case.case.get("appraisal_cutoff", ""),
        "scenario": scenario,
        "scenario_description": case.scenarios.get(scenario, {}).get("description", "") if scenario else "",
        "policy_version": case.policy.get("version"), "policy_representative": bool(case.policy.get("representative")),
        "case_path": _rel(case.case_path, final), "policy_path": _rel(case.policy_path, final),
        "config_hashes": case.config_hashes(), "documents": to_plain(docs), "versions": [], "audit_head": None,
    }
    for d in docs:
        _log(work, state, ts=stamp, actor=actor, action="ingest", version=1, doc_id=d.doc_id, file=d.file_name,
             sha256=d.sha256, confidentiality=d.confidentiality)
    _log(work, state, ts=stamp, actor=actor, action="extract", version=1,
         detail=f"{sum(f.value is not None for f in fields)} fields extracted, "
                f"{sum(f.status == 'missing' for f in fields)} missing, "
                f"{sum(f.status == 'not-located' for f in fields)} not located")
    if scenario:
        _log(work, state, ts=stamp, actor=actor, action="apply test scenario", version=1, detail=scenario)
    _record_version(case, state, work, fields, inputs, lists, actor,
                    "initial extraction" + (f" (scenario: {scenario})" if scenario else ""))
    return state


def correct(out_dir: Path, field_id: str, new_value: str, reason: str, reviewer: str) -> dict:
    """Record a reviewer correction as a new version.

    The revised value is accepted as 'corrected' only if it is printed at the field's own source
    location: its table cell, or its labelled text line. The same number printed anywhere else is not
    evidence for this field. Otherwise the value is recorded as an uncited override, and every
    calculation and policy check that uses it is held for review.
    """
    if not reason or not reason.strip():
        raise ValueError("a correction needs a reason")
    out_dir = Path(out_dir)
    with _case_lock(out_dir):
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
        before_status, before_test = target.status, target.test_data
        if target.original_value is None and target.original_citation is None:
            target.original_value, target.original_citation = before, before_cite

        spec = next(s for s in case.field_spec["field"] if s["id"] == field_id)
        evidence = None
        loc = spec.get("locator")
        if loc:
            with open_pdf(case.doc_bytes[loc["doc_id"]]) as pdf:
                try:
                    text, words = locate(pdf[loc["page"] - 1], loc)
                    if to_value(text, target.kind)[0] == value:
                        evidence = Citation(doc_id=loc["doc_id"], page=loc["page"], bbox=union(words),
                                            table=loc.get("table", ""), row=loc.get("row_label", ""),
                                            column=loc.get("column", ""), raw_text=text,
                                            column_x_range=tuple(loc["column_x"]) if "column_x" in loc else None)
                except Exception:
                    evidence = None

        target.value = value
        target.test_data = False
        if evidence is not None:
            target.citation, target.status, target.confidence = evidence, "corrected", 1.0
            target.note = f"corrected by {reviewer}: {reason}"
        else:
            target.citation = None  # the old citation supports the old value only; it stays in original_citation
            target.status, target.confidence = "override-uncited", 0.5
            target.note = f"override by {reviewer}, not found at the field's source location: {reason}"

        version = len(state["versions"]) + 1
        event = dict(ts=now_iso(), actor=reviewer, action="correct value", version=version, field=field_id,
                     before=str(before), before_status=before_status, before_test_data=before_test,
                     after=str(value), status=target.status, after_test_data=target.test_data, reason=reason,
                     source_doc=target.citation.doc_id if target.citation else None,
                     source_page=target.citation.page if target.citation else None,
                     original_source=before_cite.short() if before_cite else None)
        _record_version(case, state, out_dir, fields, latest["inputs"], _lists_from_plain(latest["lists"]),
                        reviewer, f"{field_id}: {before} -> {value} ({target.status}; {reason})", pre_events=[event])
    return state


def approve(out_dir: Path, reviewer: str, version: int | None = None) -> dict:
    """Approve the stored latest version as a draft for the IC.

    Nothing is recalculated or rewritten. The reviewed files keep their exact bytes; the approval is an
    audit event that names their hashes, plus a receipt written beside them."""
    out_dir = Path(out_dir)
    with _case_lock(out_dir):
        _require_intact(out_dir)
        state = load_state(out_dir)
        _case_from_state(out_dir, state)
        entry = state["versions"][(version or len(state["versions"])) - 1]
        if entry is not state["versions"][-1]:
            raise ValueError("only the latest version can be approved")
        if entry["approval"]["status"].startswith("approved"):
            raise ValueError(f"version {entry['version']} is already approved")
        n = entry["version"]
        vdir = out_dir / f"v{n}"
        published = _published_files(out_dir, n)
        if published is None:
            raise ValueError(f"the audit log has no 'publish outputs' event for version {n}")
        if published != state.get("artifacts", {}).get(str(n)):
            raise ValueError("the file manifest in the case state differs from the one in the audit log")
        changed = sorted(a for a in ARTIFACTS if not (vdir / a).exists() or sha256_of(vdir / a) != published.get(a))
        if changed:
            raise ValueError("generated files changed since they were produced (" + ", ".join(changed)
                             + "); regenerate before approving")
        digest = entry_hash(entry)
        tmp = vdir / (RECEIPT + ".tmp")
        try:
            with _transaction(out_dir, state):
                at = now_iso()
                ev = _log(out_dir, state, ts=at, actor=reviewer, action="approve draft", version=n,
                          content_sha256=digest, reviewed_files=published,
                          detail="Draft outputs approved for the Investment Committee. No investment decision is "
                                 "recorded.")
                entry = state["versions"][-1]
                entry["approval"] = {"status": "approved (draft for IC)", "by": reviewer, "at": at,
                                     "content_sha256": digest, "reviewed_files_sha256": published,
                                     "receipt": f"v{n}/{RECEIPT}"}
                receipt = {"case_id": state["case_id"], "issuer": state["issuer"], "version": n,
                           "status": "approved (draft for IC)", "by": reviewer, "at": at,
                           "content_sha256": digest, "reviewed_files_sha256": published,
                           "audit_event": {"seq": ev["seq"], "hash": ev["hash"]},
                           "note": "The files in this folder are the exact bytes the reviewer approved; their "
                                   "banners show the status at generation. A later version supersedes this "
                                   "approval (see state.json and the audit log). No investment decision is recorded."}
                tmp.write_text(json.dumps(receipt, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
                _save_state(out_dir, state)
                os.replace(tmp, vdir / RECEIPT)
        finally:
            tmp.unlink(missing_ok=True)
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
