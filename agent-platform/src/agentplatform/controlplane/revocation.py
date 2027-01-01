"""Revocation: the kill switch has to reach every enforcement point, fast and even when a message is lost.

The token service keeps an index of every token it issued and the chain of agents behind it. Suspending an agent
revokes every live token whose chain contains that agent - which includes everything delegated further down,
because a chain only grows as it is delegated - and publishes one event. Enforcement points hold a local cache
fed two ways: pushed events (fast) and a periodic pull of anything they missed (bounded). Revoked ids are kept
only until the tokens expire, so the list stays small.

Enforcement points check the token's own id and its *current* actor, never prior actors: RFC 8693 says nested
``act`` claims are informational for access control, so the chain is enforced where tokens are issued.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from agentplatform.core.clock import Clock


@dataclass(frozen=True)
class IssuedRecord:
    jti: str
    sub: str
    chain: tuple[str, ...]  # current actor first
    parent: str | None
    exp: int


@dataclass(frozen=True)
class RevocationEvent:
    seq: int
    at: datetime
    jtis: tuple[str, ...]
    suspended: tuple[str, ...] = ()
    reinstated: tuple[str, ...] = ()
    reason: str = ""


@dataclass
class RevocationService:
    """Authoritative revocation state, owned by the control plane."""

    clock: Clock
    issued: dict[str, IssuedRecord] = field(default_factory=dict)
    revoked: dict[str, int] = field(default_factory=dict)  # jti -> exp
    suspended: set[str] = field(default_factory=set)
    events: list[RevocationEvent] = field(default_factory=list)
    _subscribers: list[Callable[[RevocationEvent], None]] = field(default_factory=list)

    # token index ---------------------------------------------------------------------------------------------
    def record(self, rec: IssuedRecord) -> None:
        self._prune()
        self.issued[rec.jti] = rec

    def _prune(self) -> None:
        now = self.clock.timestamp()
        self.issued = {j: r for j, r in self.issued.items() if r.exp >= now}
        self.revoked = {j: e for j, e in self.revoked.items() if e >= now}

    def is_revoked(self, jti: str) -> bool:
        return jti in self.revoked

    def descendants(self, jti: str) -> set[str]:
        found, frontier = set(), {jti}
        while frontier:
            frontier = {r.jti for r in self.issued.values() if r.parent in frontier} - found
            found |= frontier
        return found

    # actions -------------------------------------------------------------------------------------------------
    def subscribe(self, callback: Callable[[RevocationEvent], None]) -> None:
        self._subscribers.append(callback)

    def _publish(self, jtis: set[str], reason: str, suspended=(), reinstated=()) -> RevocationEvent:
        for j in jtis:
            self.revoked[j] = self.issued[j].exp if j in self.issued else self.clock.timestamp() + 3600
        event = RevocationEvent(
            len(self.events) + 1, self.clock.now(), tuple(sorted(jtis)), tuple(suspended), tuple(reinstated), reason
        )
        self.events.append(event)
        for callback in list(self._subscribers):
            callback(event)
        return event

    def revoke_token(self, jti: str, reason: str) -> RevocationEvent:
        """Revoke one token and everything delegated from it."""
        self._prune()
        return self._publish({jti} | self.descendants(jti), reason)

    def suspend_actor(self, agent_id: str, reason: str) -> RevocationEvent:
        """Kill switch: the agent can no longer act, and every live token with it anywhere in the chain dies."""
        self._prune()
        self.suspended.add(agent_id)
        hit = {r.jti for r in self.issued.values() if agent_id in r.chain}
        return self._publish(hit, reason, suspended=(agent_id,))

    def reinstate_actor(self, agent_id: str, reason: str) -> RevocationEvent:
        self.suspended.discard(agent_id)
        return self._publish(set(), reason, reinstated=(agent_id,))

    def since(self, seq: int) -> list[RevocationEvent]:
        return [e for e in self.events if e.seq > seq]


@dataclass
class RevocationCache:
    """An enforcement point's local view: pushed events plus a pull of anything missed."""

    service: RevocationService
    push: bool = True
    last_seq: int = 0
    revoked: set[str] = field(default_factory=set)
    suspended: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        self.pull()
        if self.push:
            self.service.subscribe(self.apply)

    def apply(self, event: RevocationEvent) -> None:
        if event.seq <= self.last_seq:
            return
        if event.seq > self.last_seq + 1:  # a gap: fetch what was missed before applying this one
            self.pull()
            if event.seq <= self.last_seq:
                return
        self.revoked.update(event.jtis)
        self.suspended.update(event.suspended)
        self.suspended.difference_update(event.reinstated)
        self.last_seq = event.seq

    def pull(self) -> None:
        for event in self.service.since(self.last_seq):
            self.revoked.update(event.jtis)
            self.suspended.update(event.suspended)
            self.suspended.difference_update(event.reinstated)
            self.last_seq = event.seq
        self.revoked &= set(self.service.revoked)  # forget ids whose tokens have expired anyway

    def is_revoked(self, jti: str) -> bool:
        return jti in self.revoked

    def is_suspended(self, agent_id: str) -> bool:
        return agent_id in self.suspended
