"""A session is a delegated token in flight, and the one object an agent's code holds while it works.

Everything the hand-written runtimes in ``examples/world.py`` do by hand - mint a fresh assertion with the right
audience for each gateway, pass the access token, default the data classification to the agent's ceiling, catch
``ExchangeError`` on a delegation hop, read reason codes off a ``Decision`` - the session does once, so an agent's
code is just ``session.call_tool("ssi", "update_trade_ssi", approvals=...)``.

The session never widens authority. Its scopes are fixed when it is minted (at the first hop, or when a parent
delegates), so an agent that tries a tool outside its granted scope is denied by the gateway, not quietly
allowed. ``delegate`` is the only way to get another session, and it goes through the agent gateway first.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from agentplatform.controlplane.sts import ExchangeError, IssuedToken
from agentplatform.sdk.outcome import Outcome
from agentplatform.sdk.trace import Trace

if TYPE_CHECKING:
    from agentplatform.controlplane.enforcement import AgentGateway, ModelGateway, ToolGateway
    from agentplatform.controlplane.platform import ControlPlane


@dataclass
class Delegation:
    """The result of ``session.delegate``: whether it was authorised, and the child session if it was."""

    outcome: Outcome
    session: Session | None = None

    @property
    def allowed(self) -> bool:
        return self.outcome.allowed

    def __bool__(self) -> bool:
        return self.allowed


class Session:
    def __init__(
        self,
        cp: ControlPlane,
        agent_id: str,
        token: IssuedToken,
        *,
        model_gw: ModelGateway,
        tool_gw: ToolGateway,
        agent_gw: AgentGateway,
        default_classification: str,
        trace: Trace | None = None,
    ) -> None:
        self._cp = cp
        self.agent_id = agent_id
        self.token = token
        self._model_gw = model_gw
        self._tool_gw = tool_gw
        self._agent_gw = agent_gw
        self.default_classification = default_classification
        self.trace = trace if trace is not None else Trace()

    # -- what the developer sees about the token they are holding --------------------------------------------

    @property
    def user(self) -> str:
        return self.token.principal.user

    @property
    def chain(self) -> tuple[str, ...]:
        return self.token.principal.chain

    @property
    def granted(self) -> list[str]:
        return list(self.token.granted)

    @property
    def dropped(self) -> dict[str, str]:
        """Scopes the agent asked for and did not get, each with the reason - so the developer can see why."""
        return dict(self.token.dropped)

    def _assertion(self, kind: str) -> str:
        """A fresh, single-use assertion for one gateway. The audience must match the gateway's own audience."""
        audience = self._cp.settings.audiences[f"{kind}_gateway"]
        return self._cp.workloads.assertion(self.agent_id, audience)

    # -- governed calls --------------------------------------------------------------------------------------

    def use_model(
        self, tier: str, *, classification: str | None = None, usage: dict[str, int] | None = None
    ) -> Outcome:
        decision = self._model_gw.invoke(
            self.token.access_token,
            self._assertion("model"),
            tier,
            classification or self.default_classification,
            usage,
        )
        return self.trace.record(Outcome.from_decision("model.invoke", tier, decision))

    def call_tool(
        self,
        server: str,
        tool: str,
        *,
        classification: str | None = None,
        approvals: list[dict[str, str]] | None = None,
        usage: dict[str, int] | None = None,
    ) -> Outcome:
        decision = self._tool_gw.call(
            self.token.access_token,
            self._assertion("tool"),
            server,
            tool,
            classification or self.default_classification,
            approvals,
            usage,
        )
        return self.trace.record(Outcome.from_decision("tool.call", f"{server}/{tool}", decision))

    def delegate(
        self, target: str, scopes: list[str] | tuple[str, ...], *, classification: str | None = None
    ) -> Delegation:
        """Authorise a delegation at the agent gateway, then (if allowed) hop to a child session for ``target``.

        ``scopes`` are what this agent requests on the child's behalf; the token service drops any the child may
        not hold. A child session is at least as constrained as this one (tier inheritance is enforced at the
        gateway), so delegation can only narrow authority, never widen it.
        """
        classification = classification or self.default_classification
        decision = self._agent_gw.delegate(self.token.access_token, self._assertion("agent"), target, classification)
        outcome = self.trace.record(Outcome.from_decision("agent.delegate", f"-> {target}", decision))
        if not decision.allow:
            return Delegation(outcome)
        try:
            child_token = self._cp.tokens.exchange(
                subject_token=self.token.access_token,
                actor_token=self._cp.workloads.assertion(target, self._cp.settings.issuer),
                scope=list(scopes),
            )
        except ExchangeError as exc:
            return Delegation(self.trace.record(Outcome.from_exchange_error("token.exchange", f"-> {target}", exc)))
        child = Session(
            self._cp,
            target,
            child_token,
            model_gw=self._model_gw,
            tool_gw=self._tool_gw,
            agent_gw=self._agent_gw,
            default_classification=classification,
            trace=self.trace,
        )
        return Delegation(outcome, child)
