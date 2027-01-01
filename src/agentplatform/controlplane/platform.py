"""Wiring: one object that holds the control plane and creates enforcement points that report to it."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from agentplatform.controlplane.directory import Directory
from agentplatform.controlplane.enforcement import AgentGateway, EnforcementPoint, ModelGateway, ToolGateway
from agentplatform.controlplane.identity import DevIdP, WorkloadIdentity
from agentplatform.controlplane.keys import KeyRing
from agentplatform.controlplane.models import AgentRecord
from agentplatform.controlplane.policy import BuiltinPolicyEngine
from agentplatform.controlplane.registry import Registry
from agentplatform.controlplane.revocation import RevocationCache, RevocationService
from agentplatform.controlplane.sts import TokenService
from agentplatform.core.audit import AuditLog
from agentplatform.core.clock import Clock, TravelClock
from agentplatform.core.config import Settings


@dataclass
class ControlPlane:
    settings: Settings
    clock: TravelClock
    directory: Directory
    audit: AuditLog
    revocations: RevocationService
    registry: Registry
    idp: DevIdP
    workloads: WorkloadIdentity
    tokens: TokenService
    policy_path: str | Path = "policy.yaml"
    gateways: list[EnforcementPoint] = field(default_factory=list)

    @classmethod
    def create(
        cls,
        clock: Clock | None = None,
        settings: Settings | None = None,
        directory: Directory | None = None,
        policy_path: str | Path = "policy.yaml",
    ) -> ControlPlane:
        clock = TravelClock(clock or Clock())
        settings = settings or Settings.load()
        directory = directory or Directory.load()
        audit = AuditLog(clock)
        revocations = RevocationService(clock)
        registry = Registry(settings, directory, clock, revocations, audit, KeyRing("cards", clock))
        idp = DevIdP(settings.idp_issuer, settings.issuer, clock)
        workloads = WorkloadIdentity(clock)
        tokens = TokenService(settings, registry, directory, idp, KeyRing("sts", clock), revocations, audit, clock)
        cp = cls(settings, clock, directory, audit, revocations, registry, idp, workloads, tokens, policy_path)
        registry.on_activate.append(cp._enroll)
        return cp

    def _enroll(self, record: AgentRecord) -> None:
        """Give a newly active agent its workload identity (in production: issued by SPIFFE/SPIRE or the cloud)."""
        if not self.workloads.enrolled(record.id) or record.public_jwk is None:
            jwk = self.workloads.enroll(record.id)
            for version in self.registry.versions(record.id):
                version.public_jwk = jwk

    def gateway(self, kind: str, name: str | None = None, push: bool = True) -> EnforcementPoint:
        cls = {"model": ModelGateway, "tool": ToolGateway, "agent": AgentGateway}[kind]
        cache = RevocationCache(self.revocations, push=push)
        pdp = BuiltinPolicyEngine(self.settings, self.registry, cache, self.policy_path)
        gw = cls(
            name or f"{kind}-gateway-{len(self.gateways) + 1}",
            kind,
            self.settings,
            self.tokens,
            self.registry,
            pdp,
            cache,
            self.audit,
            self.clock,
        )
        self.gateways.append(gw)
        return gw

    def jwks(self) -> dict[str, list[dict[str, object]]]:
        """Keys a verifier needs: token-service keys and card-signing keys."""
        return {"keys": self.tokens.keys.jwks()["keys"] + self.registry.card_keys.jwks()["keys"]}
