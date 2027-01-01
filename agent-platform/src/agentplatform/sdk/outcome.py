"""What a developer reads back from a governed call.

The control plane speaks in gateway ``Decision``s and ``ExchangeError``s. A developer building an agent should
not have to know either: they want to know whether the step was allowed, and if not, whether it is their problem
(out of scope, over the ceiling) or a waiting room (an approval is needed, and by whom). ``Outcome`` is that one
object. It is built from a ``Decision`` or from a refused token exchange, so every path a call can take comes
back in the same shape.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from agentplatform.controlplane.policy import Decision
    from agentplatform.controlplane.sts import ExchangeError


@dataclass(frozen=True)
class Outcome:
    """The result of one governed step (a model call, a tool call, a delegation, or starting a session)."""

    action: str  # "model.invoke" | "tool.call" | "agent.delegate" | "token.exchange"
    resource: str  # human-readable: "ssi/update_trade_ssi", "-> agent:...", "internal"
    allowed: bool
    reasons: tuple[str, ...] = ()
    monitored: tuple[str, ...] = ()
    obligations: dict[str, Any] = field(default_factory=dict)
    detail: str = ""

    # -- the three questions a developer actually asks -------------------------------------------------------

    @property
    def approval_required(self) -> bool:
        """Denied only because a human approval is missing - the fix is to collect it, not to change the agent."""
        return "APPROVAL_REQUIRED" in self.reasons

    @property
    def required_approvals(self) -> int:
        return int(self.obligations.get("require_approvals", 0))

    @property
    def approver_roles(self) -> tuple[str, ...]:
        return tuple(self.obligations.get("approver_roles", ()))

    @property
    def approved_by(self) -> tuple[str, ...]:
        return tuple(self.obligations.get("approved_by", ()))

    def __bool__(self) -> bool:
        return self.allowed

    def __str__(self) -> str:
        head = "allow" if self.allowed else "deny"
        why = f" [{', '.join(self.reasons)}]" if self.reasons else ""
        mon = f" (monitored: {', '.join(self.monitored)})" if self.monitored else ""
        return f"{head} {self.action} {self.resource}{why}{mon}".rstrip()

    # -- constructors ----------------------------------------------------------------------------------------

    @classmethod
    def from_decision(cls, action: str, resource: str, decision: Decision, detail: str = "") -> Outcome:
        return cls(
            action=action,
            resource=resource,
            allowed=decision.allow,
            reasons=tuple(decision.reasons),
            monitored=tuple(decision.monitored),
            obligations=dict(decision.obligations),
            detail=detail,
        )

    @classmethod
    def from_exchange_error(cls, action: str, resource: str, error: ExchangeError) -> Outcome:
        return cls(
            action=action,
            resource=resource,
            allowed=False,
            reasons=(error.code,),
            detail=error.description,
        )
