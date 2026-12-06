"""Document ingestion: register each source with ID, metadata, checksum and ingestion time."""
from __future__ import annotations

import hashlib
import tomllib
from datetime import datetime, timezone
from pathlib import Path

import pymupdf

from .models import SourceDocument

# AU's source hierarchy (PS2 brief, Task 3). Lower rank wins when sources disagree.
HIERARCHY = {
    "rhp": (1, "Red herring prospectus"),
    "exchange_issuer_lm_filing": (2, "Official exchange, issuer or lead-manager filing"),
    "anchor_filing": (3, "Anchor allocation filing"),
    "investment_policy": (4, "Investment Policy"),
    "approved_snapshot": (5, "Approved public-data snapshot"),
    "previous_note": (6, "Previous note (format and logic reference only)"),
}


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def load_case(case_path: Path) -> dict:
    with open(case_path, "rb") as fh:
        case = tomllib.load(fh)
    case["_dir"] = case_path.parent.resolve()
    return case


def resolve(case: dict, rel: str) -> Path:
    return (case["_dir"] / rel).resolve()


def read_sources(case: dict) -> dict[str, bytes]:
    """Read every source document once. Checksums, extraction, evidence checks and previews all use
    these bytes, so a file replaced on disk mid-run cannot break the link to the recorded digest."""
    out = {}
    for d in case["documents"]:
        path = resolve(case, d["path"])
        if not path.exists():
            raise FileNotFoundError(f"{d['doc_id']}: {path} not found (run scripts/fetch_sources.py)")
        out[d["doc_id"]] = path.read_bytes()
    return out


def ingest(case: dict, now: str | None = None, data: dict[str, bytes] | None = None) -> list[SourceDocument]:
    """Register every document in the case manifest. Fails if a checksum does not match."""
    stamp = now or datetime.now(timezone.utc).isoformat(timespec="seconds")
    data = data if data is not None else read_sources(case)
    docs: list[SourceDocument] = []
    for d in case["documents"]:
        path = resolve(case, d["path"])
        blob = data[d["doc_id"]]
        digest = hashlib.sha256(blob).hexdigest()
        expected = d.get("sha256")
        if expected and expected != digest:
            raise ValueError(f"{d['doc_id']}: checksum mismatch ({digest} != {expected})")
        with pymupdf.open(stream=blob, filetype="pdf") as pdf:
            pages = pdf.page_count
        rank, label = HIERARCHY[d["hierarchy"]]
        docs.append(
            SourceDocument(
                doc_id=d["doc_id"],
                file_name=path.name,
                doc_type=d["doc_type"],
                version_date=d["version_date"],
                source_owner=d["source_owner"],
                confidentiality=d["confidentiality"],
                sha256=digest,
                ingested_at=stamp,
                pages=pages,
                hierarchy_rank=rank,
                hierarchy_label=label,
                note=d.get("note", ""),
            )
        )
    return docs
