"""A running platform for the demo, the eval suites and the tests.

``build_world`` loads the registry seed (customer zero), onboards the ops copilot through the real lifecycle
(draft, routing evaluation as evidence, submission, two independent approvals) and starts one enforcement point
of each kind. ``CopilotRuntime`` and ``InvestigatorRuntime`` then play the agents' side of the protocol.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from agentplatform.controlplane.enforcement import AgentGateway, ModelGateway, ToolGateway
from agentplatform.controlplane.models import GateResult
from agentplatform.controlplane.platform import ControlPlane
from agentplatform.controlplane.seed import SeedResult, apply_seed
from agentplatform.controlplane.sts import ExchangeError, IssuedToken
from agentplatform.core.clock import Clock, FixedClock
from agentplatform.core.config import Settings
from agentplatform.examples import ops_copilot
from agentplatform.examples.ops_copilot import COPILOT_SPEC, INVESTIGATOR, RoutingResult, route

COPILOT = COPILOT_SPEC.id
WORLD_TIME = "2026-11-18T10:00:00Z"


@dataclass
class World:
    cp: ControlPlane
    seed: SeedResult
    model_gw: ModelGateway
    tool_gw: ToolGateway
    agent_gw: AgentGateway
    copilot_gate: GateResult | None = None
    routing: RoutingResult | None = None

    @property
    def clock(self) -> Clock:
        return self.cp.clock

    def user_token(self, user: str, ttl: int = 3600) -> str:
        return self.cp.idp.issue(user, ttl=ttl)

    def assertion(self, agent: str, kind: str = "sts") -> str:
        audience = self.cp.settings.issuer if kind == "sts" else self.cp.settings.audiences[f"{kind}_gateway"]
        return self.cp.workloads.assertion(agent, audience)

    def first_hop(self, user: str, agent: str, scopes: list[str] | tuple[str, ...]) -> IssuedToken:
        return self.cp.tokens.exchange(
            subject_token=self.user_token(user), actor_token=self.assertion(agent), scope=list(scopes)
        )

    def hop(self, parent: IssuedToken | str, agent: str, scopes: list[str] | tuple[str, ...]) -> IssuedToken:
        token = parent.access_token if isinstance(parent, IssuedToken) else parent
        return self.cp.tokens.exchange(subject_token=token, actor_token=self.assertion(agent), scope=list(scopes))


def onboard_copilot(cp: ControlPlane) -> tuple[GateResult, RoutingResult]:
    reg = cp.registry
    reg.create(COPILOT_SPEC, by="user:omar.owner")
    ev, routing = ops_copilot.evidence(cp.clock)
    gate = reg.submit(COPILOT, COPILOT_SPEC.version, ev, by="user:omar.owner")
    if gate.passed:
        reg.approve(COPILOT, COPILOT_SPEC.version, by="user:pat.platform")
        reg.approve(COPILOT, COPILOT_SPEC.version, by="user:cora.control")
    return gate, routing


def build_world(
    clock: Clock | None = None, copilot: bool = True, push: bool = True, settings: Settings | None = None
) -> World:
    cp = ControlPlane.create(clock=clock or FixedClock(WORLD_TIME), settings=settings)
    seed = apply_seed(cp)
    gate = routing = None
    if copilot:
        gate, routing = onboard_copilot(cp)
    world = World(
        cp,
        seed,
        cp.gateway("model", "model-gateway", push=push),  # type: ignore[arg-type]
        cp.gateway("tool", "tool-gateway", push=push),  # type: ignore[arg-type]
        cp.gateway("agent", "agent-gateway", push=push),  # type: ignore[arg-type]
        gate,
        routing,
    )
    return world


# --- the agents' side ---------------------------------------------------------------------------------------


@dataclass
class Step:
    actor: str
    action: str
    allow: bool
    reasons: list[str] = field(default_factory=list)
    detail: str = ""
    obligations: dict[str, Any] = field(default_factory=dict)


INVESTIGATOR_SCOPES = (
    "tools:trade-store/get_trade",
    "tools:ssi/get_ssi_history",
    "tools:ssi/update_trade_ssi",
    "tools:comms/escalate",
    "models:internal",
)


class InvestigatorRuntime:
    """Stand-in for the trade-exception investigator once a task is delegated to it."""

    def __init__(self, world: World) -> None:
        self.w = world

    def handle(self, parent: IssuedToken, trade_id: str, approvals: list[dict[str, str]] | None = None) -> list[Step]:
        w, steps = self.w, []
        try:
            token = w.hop(parent, INVESTIGATOR, INVESTIGATOR_SCOPES)
        except ExchangeError as exc:
            return [Step(INVESTIGATOR, "token.exchange", False, [exc.code], exc.description)]
        chain = " <- ".join(token.principal.chain)
        steps.append(
            Step(INVESTIGATOR, "token.exchange", True, detail=f"acting for {token.principal.user} via {chain}")
        )
        for server, tool in (("trade-store", "get_trade"), ("ssi", "get_ssi_history")):
            d = w.tool_gw.call(token.access_token, w.assertion(INVESTIGATOR, "tool"), server, tool, "confidential")
            steps.append(Step(INVESTIGATOR, f"{server}/{tool}", d.allow, d.reasons, trade_id, d.obligations))
        d = w.tool_gw.call(
            token.access_token, w.assertion(INVESTIGATOR, "tool"), "ssi", "update_trade_ssi", "confidential", approvals
        )
        steps.append(
            Step(INVESTIGATOR, "ssi/update_trade_ssi", d.allow, d.reasons, "proposed SSI correction", d.obligations)
        )
        self.last_token = token
        return steps


class CopilotRuntime:
    def __init__(self, world: World) -> None:
        self.w = world
        self.investigator = InvestigatorRuntime(world)

    def handle(self, user: str, text: str, approvals: list[dict[str, str]] | None = None) -> list[Step]:
        w = self.w
        r = route(text)
        if r.intent == "none":
            return [Step(COPILOT, "route", False, ["OUT_OF_SCOPE"], "not an operations request; nothing delegated")]
        steps = [Step(COPILOT, "route", True, detail=f"intent={r.intent} target={r.target or 'own tool'}")]
        try:
            token = w.first_hop(user, COPILOT, r.scopes)
        except ExchangeError as exc:
            return [*steps, Step(COPILOT, "token.exchange", False, [exc.code], exc.description)]
        steps.append(Step(COPILOT, "token.exchange", True, detail=f"scope: {' '.join(token.granted)}"))
        self.last_token = token
        if r.intent == "convention":
            d = w.tool_gw.call(
                token.access_token, w.assertion(COPILOT, "tool"), "refdata", "get_settlement_convention", "internal"
            )
            return [*steps, Step(COPILOT, "refdata/get_settlement_convention", d.allow, d.reasons)]
        d = w.agent_gw.delegate(token.access_token, w.assertion(COPILOT, "agent"), r.target or "", "confidential")
        steps.append(Step(COPILOT, f"delegate -> {r.target}", d.allow, d.reasons, obligations=d.obligations))
        if not d.allow:
            return steps
        trade = next((t for t in text.replace("?", " ").split() if t.startswith("T-")), "")
        if r.target == INVESTIGATOR:
            steps += self.investigator.handle(token, trade, approvals)
        return steps
