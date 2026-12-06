"""Append-only, hash-chained audit log (JSON Lines).

Each event stores the SHA-256 of the previous event, so editing or deleting any line breaks the chain.
The case state records the expected head (event count and last hash), so truncating the tail is
detected too.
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

    def head(self) -> dict[str, Any]:
        ev = self.events()
        return {"count": len(ev), "hash": ev[-1]["hash"] if ev else GENESIS}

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

    def verify(self, expected_head: dict[str, Any] | None = None) -> tuple[bool, str]:
        if not self.path.exists():
            return False, "audit log not found"
        try:
            events = self.events()
        except json.JSONDecodeError as exc:
            return False, f"malformed line: {exc}"
        if not events:
            return False, "audit log is empty"
        prev = GENESIS
        for n, event in enumerate(events, start=1):
            if not isinstance(event, dict):
                return False, f"event {n}: not a JSON object"
            if event.get("seq") != n:
                return False, f"event {n}: sequence number is {event.get('seq')}"
            if event.get("prev_hash") != prev:
                return False, f"event {n}: previous-hash link is broken"
            if _digest(event) != event.get("hash"):
                return False, f"event {n}: contents do not match its hash"
            prev = event["hash"]
        if expected_head is not None:
            if expected_head.get("count") != len(events) or expected_head.get("hash") != prev:
                return False, (f"log has {len(events)} events ending {prev[:12]}, but the case state expects "
                               f"{expected_head.get('count')} ending {str(expected_head.get('hash'))[:12]}")
        return True, f"{len(events)} events, chain intact" + (", head matches case state" if expected_head else "")
