"""The ops copilot and the trade-exception investigator, rebuilt on the SDK.

This is the "after" to ``world.py``'s hand-written runtimes. The routing logic is unchanged - it still comes
from ``ops_copilot.route`` - but everything the old ``CopilotRuntime`` and ``InvestigatorRuntime`` did by hand
(first hop, assertions per gateway, the delegation hop, catching ``ExchangeError``, reading reason codes off a
``Decision``, threading the chain) is gone. What is left is the agent's intent: route, then act on a session.

``test_sdk.py`` asserts these produce the same governed decisions, call for call, as the hand-written runtimes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import ClassVar

from agentplatform.examples.ops_copilot import COPILOT_SPEC, INVESTIGATOR, RESEARCH, ROUTES, route
from agentplatform.sdk import Capability, GovernedAgent, Session

INVESTIGATOR_SCOPES = (
    "tools:trade-store/get_trade",
    "tools:ssi/get_ssi_history",
    "tools:ssi/update_trade_ssi",
    "tools:comms/escalate",
    "models:internal",
)
RESEARCH_SCOPES = ("tools:research-index/search", "models:internal")

_TRADE = re.compile(r"\bT-\d{3,}\b")


def _trade(text: str) -> str:
    m = _TRADE.search(text)
    return m.group(0) if m else ""


@dataclass(frozen=True)
class Request:
    """What a settlement analyst asks, plus any approvals already collected for a write."""

    text: str
    approvals: list[dict[str, str]] | None = field(default=None)


class GovernedInvestigator(GovernedAgent):
    """Reads a trade and its SSI history, then proposes an SSI correction (which needs approval)."""

    capabilities: ClassVar[dict[str, Capability]] = {"investigate": Capability("investigate", INVESTIGATOR_SCOPES)}

    def __init__(self, spec=None) -> None:
        if spec is not None:
            self.spec = spec

    def route(self, request: Request) -> str:
        return "investigate"

    def handle(self, session: Session, request: Request, capability: Capability) -> None:
        self.investigate(session, _trade(request.text), request.approvals)

    def investigate(self, session: Session, trade_id: str, approvals: list[dict[str, str]] | None = None) -> None:
        session.call_tool("trade-store", "get_trade")
        session.call_tool("ssi", "get_ssi_history")
        session.call_tool("ssi", "update_trade_ssi", approvals=approvals)


class GovernedCopilot(GovernedAgent):
    """Front door: answers settlement-convention questions itself, delegates breaks and research."""

    spec = COPILOT_SPEC
    capabilities: ClassVar[dict[str, Capability]] = {
        name: Capability(name, tuple(r.scopes)) for name, r in ROUTES.items()
    }

    def __init__(self) -> None:
        self.investigator = GovernedInvestigator()

    def route(self, request: Request) -> str:
        return route(request.text).intent

    def handle(self, session: Session, request: Request, capability: Capability) -> None:
        if capability.name == "convention":
            session.call_tool("refdata", "get_settlement_convention")
            return
        target = INVESTIGATOR if capability.name == "investigator" else RESEARCH
        scopes = INVESTIGATOR_SCOPES if capability.name == "investigator" else RESEARCH_SCOPES
        delegation = session.delegate(target, scopes)
        if delegation.allowed and delegation.session is not None and capability.name == "investigator":
            self.investigator.investigate(delegation.session, _trade(request.text), request.approvals)
