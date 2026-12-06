"""Download the public source documents listed in data/public/SOURCES.md and verify their checksums.

  python scripts/fetch_sources.py

The repository does not redistribute the documents themselves: the price-band advertisement says it is
not for distribution outside India. This script fetches the publisher's copy and refuses any file whose
SHA-256 differs from the one pinned in the case manifest.
"""
from __future__ import annotations

import hashlib
import sys
import tomllib
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    "data/public/Tonbo_PriceBand_Advertisement.pdf":
        "https://live.jmfl.com/od/UploadedFiles/1ACACE31-A0DB-415D-B763-B1A5992D36D6.pdf",
}


def expected_hashes() -> dict[str, str]:
    with open(ROOT / "cases" / "tonbo" / "case.toml", "rb") as fh:
        case = tomllib.load(fh)
    base = ROOT / "cases" / "tonbo"
    return {str((base / d["path"]).resolve().relative_to(ROOT)).replace("\\", "/"): d["sha256"]
            for d in case["documents"]}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    want = expected_hashes()
    status = 0
    for rel, url in SOURCES.items():
        path = ROOT / rel
        if path.exists() and sha256(path.read_bytes()) == want[rel]:
            print(f"ok      {rel} (already present, checksum matches)")
            continue
        req = urllib.request.Request(url, headers={"User-Agent": "ic-copilot/0.1 (source fetch)"})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = resp.read()
        except Exception as exc:  # network errors are reported, not hidden
            print(f"FAILED  {rel}: {exc}")
            status = 1
            continue
        if sha256(data) != want[rel]:
            print(f"FAILED  {rel}: checksum {sha256(data)} does not match the pinned {want[rel]}")
            status = 1
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        print(f"fetched {rel} ({len(data):,} bytes, checksum matches)")
    return status


if __name__ == "__main__":
    sys.exit(main())
