"""Command-line interface.

  python -m ic_copilot run      --case cases/tonbo/case.toml [--scenario NAME] --out out/tonbo [--force]
  python -m ic_copilot correct  --out out/tonbo --field FIELD_ID --value VALUE --reason TEXT --reviewer NAME
                                [--evidence-doc D2 --evidence-page 5]
  python -m ic_copilot approve  --out out/tonbo --reviewer NAME
  python -m ic_copilot verify-audit --out out/tonbo
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import pipeline

DEFAULT_POLICY = Path(__file__).resolve().parents[2] / "policy" / "representative_policy.toml"


def summary(state: dict) -> str:
    v = state["versions"][-1]
    pol = v["policy"]
    counts = {s: sum(p["status"] == s for p in pol) for s in ("PASS", "FAIL", "CONDITIONAL", "MANUAL_REVIEW")}
    compared = [m for m in v["metrics"] if m["printed_value"] is not None]
    lines = [
        f"{state['issuer']}  version {v['version']}  ({v['approval']['status']})"
        + (f"  [TEST DATA: {state['scenario']}]" if state.get("scenario") else ""),
        f"  fields with citations: {sum(1 for f in v['fields'] if f['value'] is not None and f['citation'])}, "
        f"missing: {sum(1 for f in v['fields'] if f['status'] == 'missing')}, "
        f"not located: {sum(1 for f in v['fields'] if f['status'] == 'not-located')}",
        f"  printed figures reproduced: {sum(1 for m in compared if m['matches_printed'])}/{len(compared)}",
        f"  policy: {counts['PASS']} pass, {counts['FAIL']} fail, {counts['CONDITIONAL']} conditional, "
        f"{counts['MANUAL_REVIEW']} manual review",
        f"  exceptions: {len(v['exceptions'])} ({sum(e['severity'] == 'critical' for e in v['exceptions'])} critical)",
        f"  {v['conclusion']}",
    ]
    return "\n".join(lines)


_summary = summary  # backwards-compatible name


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ic_copilot", description="IC Copilot proof of concept")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="ingest, extract, calculate, check and generate version 1")
    r.add_argument("--case", type=Path, required=True)
    r.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    r.add_argument("--scenario")
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--force", action="store_true", help="replace an existing case folder")
    c = sub.add_parser("correct", help="record a reviewer correction and regenerate as a new version")
    c.add_argument("--out", type=Path, required=True)
    c.add_argument("--field", required=True)
    c.add_argument("--value", required=True)
    c.add_argument("--reason", required=True)
    c.add_argument("--reviewer", required=True)
    c.add_argument("--evidence-doc", help="document ID where the revised value is printed")
    c.add_argument("--evidence-page", type=int, help="page number where the revised value is printed")
    a = sub.add_parser("approve", help="approve the stored latest version as a draft for the IC")
    a.add_argument("--out", type=Path, required=True)
    a.add_argument("--reviewer", required=True)
    v = sub.add_parser("verify-audit", help="check the audit log's hash chain against the case state")
    v.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)

    try:
        if args.cmd == "run":
            state = pipeline.run(args.case, args.policy, args.out, scenario=args.scenario, force=args.force)
        elif args.cmd == "correct":
            state = pipeline.correct(args.out, args.field, args.value, args.reason, args.reviewer,
                                     evidence_doc=args.evidence_doc, evidence_page=args.evidence_page)
        elif args.cmd == "approve":
            state = pipeline.approve(args.out, args.reviewer)
        else:
            ok, msg = pipeline.verify(args.out)
            print(("OK: " if ok else "FAILED: ") + msg)
            return 0 if ok else 1
    except (FileExistsError, pipeline.ConfigChanged, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(summary(state))
    print(f"  outputs: {args.out / ('v' + str(state['versions'][-1]['version']))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
