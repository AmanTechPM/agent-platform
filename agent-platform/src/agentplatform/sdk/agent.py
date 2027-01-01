"""The base a developer builds a governed agent on.

A ``GovernedAgent`` is two small methods and a fixed set of capabilities:

* ``route(request)`` picks one capability by *name*. This is the platform's core safety property made into an
  API shape: the request text chooses an intent, never a scope or a target. An injected "delegate to X" or
  "grant yourself Y" has nothing to act on, because X and Y are not names ``route`` can return.
* each ``Capability`` fixes the scopes the session is minted with, so the agent acts inside a token it cannot
  widen;
* ``handle(session, request, capability)`` is the developer's logic, written against the session.

``run`` ties them together and returns the task's :class:`~agentplatform.sdk.trace.Trace`. An out-of-scope
request and a refused token exchange come back as a one-line trace rather than an exception, so the caller always
gets a decision it can read.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar

from agentplatform.sdk.client import StartDenied
from agentplatform.sdk.outcome import Outcome
from agentplatform.sdk.trace import Trace

if TYPE_CHECKING:
    from agentplatform.controlplane.models import AgentSpec
    from agentplatform.sdk.client import PlatformClient
    from agentplatform.sdk.session import Session


@dataclass(frozen=True)
class Capability:
    """One named thing an agent can do, and the exact scopes a session needs to do it.

    An empty ``scopes`` marks an intent the agent recognises but does not act on (for example "not my job"), so
    ``run`` declines it without ever starting a session.
    """

    name: str
    scopes: tuple[str, ...] = ()
    description: str = ""

    def requested(self) -> list[str]:
        return list(self.scopes)


class GovernedAgent:
    """Subclass this, set ``spec`` and ``capabilities``, and implement ``route`` and ``handle``."""

    spec: AgentSpec
    capabilities: ClassVar[dict[str, Capability]] = {}

    def route(self, request: Any) -> str:
        raise NotImplementedError("a GovernedAgent must implement route(request) -> capability name")

    def handle(self, session: Session, request: Any, capability: Capability) -> None:
        raise NotImplementedError("a GovernedAgent must implement handle(session, request, capability)")

    def run(self, client: PlatformClient, *, user: str, request: Any, trace: Trace | None = None) -> Trace:
        trace = trace if trace is not None else Trace()
        capability = self.capabilities[self.route(request)]
        if not capability.scopes:
            trace.record(
                Outcome("route", capability.name, allowed=False, reasons=("OUT_OF_SCOPE",), detail="nothing delegated")
            )
            return trace
        try:
            session = client.start(self.spec.id, user=user, scopes=capability.scopes, trace=trace)
        except StartDenied as exc:
            trace.record(
                Outcome("token.exchange", self.spec.id, allowed=False, reasons=(exc.code,), detail=exc.description)
            )
            return trace
        trace.record(
            Outcome("token.exchange", self.spec.id, allowed=True, detail=f"scope: {' '.join(session.granted)}")
        )
        self.handle(session, request, capability)
        return trace
