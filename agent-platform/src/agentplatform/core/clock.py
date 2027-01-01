"""An injectable clock, so expiry, freshness and approval timing are testable and the seed replays deterministically."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta


class Clock:
    """Wall-clock time in UTC."""

    def now(self) -> datetime:
        return datetime.now(UTC)

    def timestamp(self) -> int:
        return int(self.now().timestamp())


class FixedClock(Clock):
    """A clock that only moves when told to (tests, evals and seed replay)."""

    def __init__(self, at: datetime | str = "2026-11-18T10:00:00Z") -> None:
        self._now = parse_time(at) if isinstance(at, str) else at

    def now(self) -> datetime:
        return self._now

    def set(self, at: datetime | str) -> None:
        self._now = parse_time(at) if isinstance(at, str) else at

    def advance(self, seconds: float) -> None:
        self._now = self._now + timedelta(seconds=seconds)


class TravelClock(Clock):
    """Follows a base clock, but can be pinned to a past time while the registry seed replays its history."""

    def __init__(self, base: Clock) -> None:
        self.base = base
        self._pinned: datetime | None = None

    def now(self) -> datetime:
        return self._pinned or self.base.now()

    def pin(self, at: datetime) -> None:
        self._pinned = at

    def unpin(self) -> None:
        self._pinned = None


def parse_time(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
