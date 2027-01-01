"""An ordered record of every governed decision in one task.

A session appends each ``Outcome`` here as it happens, and a delegated child shares its parent's trace, so after
a task runs the trace is the whole chain - the copilot's route, its delegation, the investigator's tool calls -
in order, with the allow/deny and reason codes the gateways returned. It is what the demo prints and what tests
assert on, and it is the audit the control plane keeps, seen from the agent's side.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from agentplatform.sdk.outcome import Outcome


@dataclass
class Trace:
    outcomes: list[Outcome] = field(default_factory=list)

    def record(self, outcome: Outcome) -> Outcome:
        self.outcomes.append(outcome)
        return outcome

    @property
    def allowed(self) -> bool:
        """True if every step that happened was allowed (an empty trace is vacuously allowed)."""
        return all(o.allowed for o in self.outcomes)

    @property
    def denied(self) -> list[Outcome]:
        return [o for o in self.outcomes if not o.allowed]

    @property
    def last(self) -> Outcome | None:
        return self.outcomes[-1] if self.outcomes else None

    @property
    def reasons(self) -> list[str]:
        """Every distinct reason code seen, in first-seen order."""
        seen: list[str] = []
        for o in self.outcomes:
            for r in o.reasons:
                if r not in seen:
                    seen.append(r)
        return seen

    def __iter__(self):
        return iter(self.outcomes)

    def __len__(self) -> int:
        return len(self.outcomes)

    def __str__(self) -> str:
        return "\n".join(str(o) for o in self.outcomes)
