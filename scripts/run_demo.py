"""Run the three demo cases end to end.

  python scripts/run_demo.py [--out out] [--force]

1. baseline          - the Tonbo case as extracted from the public price-band advertisement
2. swapped_eps       - a labelled extraction error, caught, corrected by a reviewer (version 2), approved
3. holding_at_limit  - bank holding of exactly 1% of post-offer equity, which fails "below 1%"
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("IC_COPILOT_NOW", "2026-12-06T10:00:00+05:30")

from ic_copilot import pipeline  # noqa: E402
from ic_copilot.cli import summary as _summary  # noqa: E402

CASE = ROOT / "cases" / "tonbo" / "case.toml"
POLICY = ROOT / "policy" / "representative_policy.toml"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "out")
    ap.add_argument("--force", action="store_true", help="replace case folders left by an earlier demo run")
    args = ap.parse_args()
    out, force = args.out, args.force

    print("== 1. baseline ==")
    print(_summary(pipeline.run(CASE, POLICY, out / "tonbo", force=force)))

    print("\n== 2. swapped EPS (test data) ==")
    print(_summary(pipeline.run(CASE, POLICY, out / "tonbo_swapped", scenario="swapped_eps", force=force)))
    os.environ["IC_COPILOT_NOW"] = "2026-12-06T10:05:00+05:30"
    print(_summary(pipeline.correct(out / "tonbo_swapped", "eps_diluted_fy2024", "13.63",
                                    "62.61 sits in the Basic EPS column", "DCM reviewer (demo)")))
    os.environ["IC_COPILOT_NOW"] = "2026-12-06T10:07:00+05:30"
    print(_summary(pipeline.approve(out / "tonbo_swapped", "DCM reviewer (demo)")))
    ok, msg = pipeline.verify(out / "tonbo_swapped")
    print(f"  audit chain: {'OK' if ok else 'BROKEN'} ({msg})")

    os.environ["IC_COPILOT_NOW"] = "2026-12-06T10:00:00+05:30"
    print("\n== 3. holding at the 1% limit (test data) ==")
    print(_summary(pipeline.run(CASE, POLICY, out / "tonbo_limit", scenario="holding_at_limit", force=force)))
    print(f"\nOutputs written under {out}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
