"""Append-only, hash-chained audit log of decisions, token issuance, lifecycle changes and revocations."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from agentplatform.core.clock import Clock, iso

GENESIS = "0" * 64


@dataclass(frozen=True)
class AuditEntry:
    seq: int
    at: str
    kind: str
    payload: dict[str, Any]
    prev_hash: str
    hash: str


def _digest(seq: int, at: str, kind: str, payload: dict[str, Any], prev_hash: str) -> str:
    body = json.dumps(
        {"seq": seq, "at": at, "kind": kind, "payload": payload, "prev": prev_hash}, sort_keys=True, default=str
    )
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


@dataclass
class AuditLog:
    clock: Clock
    entries: list[AuditEntry] = field(default_factory=list)

    def append(self, kind: str, **payload: Any) -> AuditEntry:
        prev = self.entries[-1].hash if self.entries else GENESIS
        seq = len(self.entries) + 1
        at = iso(self.clock.now())
        entry = AuditEntry(seq, at, kind, payload, prev, _digest(seq, at, kind, payload, prev))
        self.entries.append(entry)
        return entry

    def verify(self) -> bool:
        prev = GENESIS
        for i, e in enumerate(self.entries, start=1):
            if e.seq != i or e.prev_hash != prev or e.hash != _digest(e.seq, e.at, e.kind, e.payload, e.prev_hash):
                return False
            prev = e.hash
        return True

    def of_kind(self, kind: str) -> list[AuditEntry]:
        return [e for e in self.entries if e.kind == kind]
