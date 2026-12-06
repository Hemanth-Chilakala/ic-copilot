"""Append-only, hash-chained audit log (JSON Lines).

Each event stores the SHA-256 of the previous event, so editing or deleting any line breaks the chain.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

GENESIS = "0" * 64


def _digest(event: dict[str, Any]) -> str:
    body = {k: v for k, v in event.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


class AuditLog:
    def __init__(self, path: Path):
        self.path = path

    def events(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        with open(self.path, encoding="utf-8") as fh:
            return [json.loads(line) for line in fh if line.strip()]

    def append(self, *, ts: str, actor: str, action: str, version: int, **detail: Any) -> dict[str, Any]:
        events = self.events()
        event = {
            "seq": len(events) + 1,
            "ts": ts,
            "actor": actor,
            "action": action,
            "version": version,
            **detail,
            "prev_hash": events[-1]["hash"] if events else GENESIS,
        }
        event["hash"] = _digest(event)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        return event

    def verify(self) -> tuple[bool, str]:
        prev = GENESIS
        for n, event in enumerate(self.events(), start=1):
            if event.get("seq") != n:
                return False, f"event {n}: sequence number is {event.get('seq')}"
            if event.get("prev_hash") != prev:
                return False, f"event {n}: previous-hash link is broken"
            if _digest(event) != event.get("hash"):
                return False, f"event {n}: contents do not match its hash"
            prev = event["hash"]
        return True, f"{len(self.events())} events, chain intact"
