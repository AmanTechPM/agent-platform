"""Enforcement points: the model gateway, the MCP tool gateway and the agent (A2A) gateway.

Every call carries two things: the delegated platform token, and a fresh assertion signed with the calling
agent's own workload key. The enforcement point

1. verifies the assertion, which proves which agent is calling (``CALLER_UNAUTHENTICATED`` otherwise);
2. verifies the token - signature, issuer, audience, expiry - and checks its id against the local revocation
   cache (``TOKEN_*``);
3. asks the policy decision point, and records the decision in the audit log.

Each enforcement point embeds the decision point and its own revocation cache, so a decision needs no network
call; the control plane distributes policy, registry data and revocations to them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from agentplatform.controlplane.identity import ReplayGuard, TokenError, verify_assertion
from agentplatform.controlplane.policy import BuiltinPolicyEngine, Decision, DecisionRequest
from agentplatform.controlplane.revocation import RevocationCache
from agentplatform.controlplane.sts import TokenService
from agentplatform.core.audit import AuditLog
from agentplatform.core.clock import Clock
from agentplatform.core.config import Settings

KINDS = {"model": "model_gateway", "tool": "tool_gateway", "agent": "agent_gateway"}


@dataclass
class EnforcementPoint:
    name: str
    kind: str  # model | tool | agent
    settings: Settings
    tokens: TokenService
    registry: Any
    pdp: BuiltinPolicyEngine
    cache: RevocationCache
    audit: AuditLog
    clock: Clock
    replay: ReplayGuard = field(init=False)

    def __post_init__(self) -> None:
        self.replay = ReplayGuard(self.clock)

    @property
    def audience(self) -> str:
        return self.settings.audiences[KINDS[self.kind]]

    def authorize(
        self,
        *,
        token: str,
        assertion: str,
        action: str,
        resource: dict[str, str],
        data_classification: str = "internal",
        approvals: list[dict[str, str]] | None = None,
        usage: dict[str, int] | None = None,
    ) -> Decision:
        try:
            caller = verify_assertion(
                assertion,
                audience=self.audience,
                public_jwk_for=self.registry.public_jwk,
                clock=self.clock,
                skew=self.settings.clock_skew,
                max_age=self.settings.assertion_max_age,
                replay=self.replay,
            )
            principal = self.tokens.verify(token, audience=self.audience)
            if self.cache.is_revoked(principal.jti):
                raise TokenError("TOKEN_REVOKED", principal.jti)
        except TokenError as exc:
            decision = Decision.deny(exc.code, self.pdp.version)
            self._record(action, resource, None, decision, detail=exc.detail)
            return decision
        request = DecisionRequest(
            action=action,  # type: ignore[arg-type]
            principal=principal,
            caller=caller,
            resource=resource,
            data_classification=data_classification,
            approvals=approvals or [],
            usage=usage or {},
        )
        decision = self.pdp.decide(request)
        self._record(action, resource, principal, decision, caller=caller)
        return decision

    def _record(self, action: str, resource: dict[str, str], principal: Any, decision: Decision, **extra: Any) -> None:
        self.audit.append(
            "decision",
            pep=self.name,
            action=action,
            resource=resource,
            sub=principal.user if principal else None,
            chain=list(principal.chain) if principal else None,
            allow=decision.allow,
            reasons=decision.reasons,
            monitored=decision.monitored,
            obligations=decision.obligations,
            decision_id=decision.decision_id,
            policy=decision.policy_version,
            **extra,
        )


class ModelGateway(EnforcementPoint):
    def invoke(
        self, token: str, assertion: str, tier: str, data_classification: str, usage: dict[str, int] | None = None
    ) -> Decision:
        return self.authorize(
            token=token,
            assertion=assertion,
            action="model.invoke",
            resource={"tier": tier},
            data_classification=data_classification,
            usage=usage,
        )


class ToolGateway(EnforcementPoint):
    def call(
        self,
        token: str,
        assertion: str,
        server: str,
        tool: str,
        data_classification: str = "internal",
        approvals: list[dict[str, str]] | None = None,
        usage: dict[str, int] | None = None,
    ) -> Decision:
        return self.authorize(
            token=token,
            assertion=assertion,
            action="tool.call",
            resource={"server": server, "tool": tool},
            data_classification=data_classification,
            approvals=approvals,
            usage=usage,
        )


class AgentGateway(EnforcementPoint):
    def delegate(self, token: str, assertion: str, target: str, data_classification: str = "internal") -> Decision:
        return self.authorize(
            token=token,
            assertion=assertion,
            action="agent.delegate",
            resource={"target": target},
            data_classification=data_classification,
        )
