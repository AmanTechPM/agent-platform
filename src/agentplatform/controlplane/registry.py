"""The registry: a governance plane that holds every record, and a discovery plane that shows only approved ones.

Lifecycle of one agent version::

    draft --submit (gates pass)--> submitted --approvals complete--> active --new version--> deprecated --> retired
                                                                      |
                                                                      +--suspend (kill switch)--> suspended --submit--> ...

A suspended agent comes back only through submission and approval again. Activating a new version deprecates
the previous one, which keeps serving until its sunset so callers can move.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from agentplatform.controlplane.cards import build_card, sign_card
from agentplatform.controlplane.directory import Directory
from agentplatform.controlplane.evidence import (
    approval_checks,
    approvals_complete,
    evidence_checks,
    recertification_due,
    registration_checks,
)
from agentplatform.controlplane.keys import KeyRing
from agentplatform.controlplane.models import (
    SERVING,
    AgentRecord,
    AgentSpec,
    Approval,
    Evidence,
    GateResult,
    ServerRecord,
    State,
    ToolSpec,
    Transition,
)
from agentplatform.controlplane.revocation import RevocationEvent, RevocationService
from agentplatform.core.audit import AuditLog
from agentplatform.core.clock import Clock
from agentplatform.core.config import Settings

DEPRECATION_WINDOW = timedelta(days=30)


class LifecycleError(Exception):
    def __init__(self, code: str, detail: str, gate: GateResult | None = None) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail
        self.gate = gate


class Registry:
    def __init__(
        self,
        settings: Settings,
        directory: Directory,
        clock: Clock,
        revocations: RevocationService,
        audit: AuditLog,
        card_keys: KeyRing,
    ) -> None:
        self.settings = settings
        self.directory = directory
        self.clock = clock
        self.revocations = revocations
        self.audit = audit
        self.card_keys = card_keys
        self.servers: dict[str, ServerRecord] = {}
        self.agents: dict[str, dict[str, AgentRecord]] = {}
        self.on_activate: list[Callable[[AgentRecord], None]] = []

    # servers -----------------------------------------------------------------------------------------------
    def register_server(self, server: ServerRecord, by: str) -> ServerRecord:
        problems = []
        known_roles = set(self.directory.role_grants)
        for tool in server.tools:
            if tool.side_effect != "read" and tool.approvals == 0 and not (tool.approval_exemption or "").strip():
                problems.append(
                    f"{tool.name}: a {tool.side_effect} tool needs approvals or a written approval_exemption"
                )
            unknown = set(tool.approver_roles) - known_roles
            if unknown:
                problems.append(f"{tool.name}: unknown approver roles {sorted(unknown)}")
        if problems:
            raise LifecycleError("SERVER_UNGOVERNED", "; ".join(problems))
        self.servers[server.short] = server
        self.audit.append("server.registered", server=server.id, by=by, tools=[t.name for t in server.tools])
        return server

    def server(self, name: str) -> ServerRecord | None:
        s = self.servers.get(name.removeprefix("mcp:"))
        return s if s and s.state == "active" else None

    def tool(self, server: str, tool: str) -> ToolSpec | None:
        s = self.server(server)
        return s.tool(tool) if s else None

    # queries -----------------------------------------------------------------------------------------------
    def versions(self, agent_id: str) -> list[AgentRecord]:
        return list(self.agents.get(agent_id, {}).values())

    def get(self, agent_id: str, version: str | None = None) -> AgentRecord | None:
        versions = self.agents.get(agent_id, {})
        if version is None:
            return next(reversed(versions.values()), None) if versions else None
        return versions.get(version)

    latest = get

    def serving(self, agent_id: str) -> AgentRecord | None:
        versions = self.versions(agent_id)
        for state in SERVING:
            for record in reversed(versions):
                if record.state == state:
                    return record
        return None

    def public_jwk(self, agent_id: str) -> dict[str, Any] | None:
        for record in reversed(self.versions(agent_id)):
            if record.public_jwk:
                return record.public_jwk
        return None

    def records(self) -> list[AgentRecord]:
        return [r for versions in self.agents.values() for r in versions.values()]

    # governance plane: lifecycle ---------------------------------------------------------------------------
    def _member(self, user: str, team: str) -> bool:
        u = self.directory.get(user)
        return bool(u and u.team == team)

    def _move(self, record: AgentRecord, to: State, by: str, reason: str = "") -> None:
        record.history.append(
            Transition(at=self.clock.now(), by=by, from_state=record.state, to_state=to, reason=reason)
        )
        self.audit.append(
            "agent.transition", agent=record.id, version=record.version, by=by, frm=record.state, to=to, reason=reason
        )
        record.state = to

    def create(self, spec: AgentSpec, by: str) -> AgentRecord:
        if not self._member(by, spec.owner_team):
            raise LifecycleError("NOT_OWNER", f"{by} is not in {spec.owner_team}")
        existing = self.get(spec.id, spec.version)
        if existing is not None and existing.state != "draft":
            raise LifecycleError(
                "VERSION_EXISTS", f"{spec.id}@{spec.version} is {existing.state}; publish a new version"
            )
        record = AgentRecord(spec=spec)
        self.agents.setdefault(spec.id, {})[spec.version] = record
        self.audit.append("agent.created", agent=spec.id, version=spec.version, by=by)
        return record

    def submit(self, agent_id: str, version: str, evidence: Evidence | None, by: str) -> GateResult:
        record = self.get(agent_id, version)
        if record is None:
            raise LifecycleError("UNKNOWN_AGENT", f"{agent_id}@{version}")
        if record.state not in ("draft", "suspended"):
            raise LifecycleError("NOT_SUBMITTABLE", f"{agent_id}@{version} is {record.state}")
        if not self._member(by, record.spec.owner_team):
            raise LifecycleError("NOT_OWNER", f"{by} is not in {record.spec.owner_team}")
        now = self.clock.now()
        checks = registration_checks(record.spec, by, self, self.settings) + evidence_checks(
            record.spec, evidence, now, self, self.settings
        )
        gate = GateResult(stage="submit", passed=all(c.passed for c in checks if c.blocking), checks=checks, at=now)
        record.gate = gate
        record.evidence = evidence
        self.audit.append(
            "agent.submit",
            agent=agent_id,
            version=version,
            by=by,
            passed=gate.passed,
            failures=[c.code for c in gate.failures],
        )
        if gate.passed:
            record.submitted_by, record.submitted_at = by, now
            record.approvals = []  # approvals are bound to the evidence they saw
            self._move(record, "submitted", by, "gates passed")
        return gate

    def approve(self, agent_id: str, version: str, by: str) -> AgentRecord:
        record = self.get(agent_id, version)
        if record is None:
            raise LifecycleError("UNKNOWN_AGENT", f"{agent_id}@{version}")
        now = self.clock.now()
        checks = approval_checks(record, by, now, self, self.settings)
        gate = GateResult(stage="approve", passed=all(c.passed for c in checks if c.blocking), checks=checks, at=now)
        if not gate.passed:
            self.audit.append(
                "agent.approval_refused",
                agent=agent_id,
                version=version,
                by=by,
                failures=[c.code for c in gate.failures],
            )
            raise LifecycleError(gate.failures[0].code, gate.failures[0].detail, gate)
        role = next(r for r in self.settings.approver_roles if self.directory.has_role(by, r))
        if record.evidence is None:  # unreachable: the submit gate requires evidence
            raise LifecycleError("E01_PRESENT", "no evidence")
        record.approvals.append(Approval(by=by, role=role, at=now, evidence_digest=record.evidence.digest()))
        self.audit.append("agent.approved", agent=agent_id, version=version, by=by, role=role)
        done, _ = approvals_complete(record, self.settings)
        if done:
            self._activate(record, by)
        return record

    def _activate(self, record: AgentRecord, by: str) -> None:
        for other in self.versions(record.id):
            if other is not record and other.state == "active":
                other.sunset = self.clock.now() + DEPRECATION_WINDOW
                self._move(other, "deprecated", by, f"superseded by {record.version}")
        was_suspended = record.id in self.revocations.suspended
        self._move(record, "active", by, "approvals complete")
        if was_suspended:
            self.revocations.reinstate_actor(record.id, f"{record.id}@{record.version} re-approved")
        for hook in self.on_activate:
            hook(record)

    def suspend(self, agent_id: str, by: str, reason: str) -> RevocationEvent:
        targets = [r for r in self.versions(agent_id) if r.state in SERVING]
        if not targets:
            raise LifecycleError("NOT_SERVING", f"{agent_id} has no active or deprecated version")
        owner_team = targets[0].spec.owner_team
        if not (
            self._member(by, owner_team) or any(self.directory.has_role(by, r) for r in self.settings.suspension_roles)
        ):
            raise LifecycleError("NOT_ALLOWED", f"{by} may not suspend {agent_id}")
        for record in targets:
            self._move(record, "suspended", by, reason)
        return self.revocations.suspend_actor(agent_id, reason)

    def recertify(self, agent_id: str, evidence: Evidence, by: str) -> GateResult:
        """Re-run the evidence gate on a serving agent with fresh evidence (B-16).

        Model-risk policy requires tier-1 agents to be revalidated periodically. Recertification does not make
        a new version: the spec is unchanged, so its evaluated digest and approvals stand. It refreshes the
        evidence and re-runs the evidence gate against it. On success the agent keeps serving with current
        evidence; on failure it is suspended at once - a failed revalidation is a safety signal, not a planned
        sunset, so the agent stops serving rather than deprecating on a 30-day window.
        """
        record = self.serving(agent_id)
        if record is None:
            raise LifecycleError("NOT_SERVING", f"{agent_id} has no active or deprecated version")
        if not any(self.directory.has_role(by, r) for r in self.settings.suspension_roles):
            raise LifecycleError("NOT_ALLOWED", f"{by} may not recertify {agent_id}")
        now = self.clock.now()
        checks = evidence_checks(record.spec, evidence, now, self, self.settings)
        gate = GateResult(stage="recertify", passed=all(c.passed for c in checks if c.blocking), checks=checks, at=now)
        if gate.passed:
            record.evidence = evidence
            record.history.append(
                Transition(at=now, by=by, from_state=record.state, to_state=record.state, reason="recertified")
            )
            self.audit.append(
                "agent.recertified", agent=agent_id, version=record.version, by=by, digest=evidence.digest()
            )
        else:
            self.audit.append(
                "agent.recert_failed",
                agent=agent_id,
                version=record.version,
                by=by,
                failures=[c.code for c in gate.failures],
            )
            self.suspend(agent_id, by, f"recertification failed: {', '.join(c.code for c in gate.failures)}")
        return gate

    def retire(self, agent_id: str, version: str, by: str) -> None:
        record = self.get(agent_id, version)
        if record is None or record.state not in ("deprecated", "suspended"):
            raise LifecycleError("NOT_RETIRABLE", "deprecate or suspend a version before retiring it")
        if not (self._member(by, record.spec.owner_team) or self.directory.has_role(by, "platform-operator")):
            raise LifecycleError("NOT_ALLOWED", f"{by} may not retire {agent_id}")
        self._move(record, "retired", by, "retired")
        if self.serving(agent_id) is None:
            self.revocations.suspend_actor(agent_id, f"{agent_id} retired")

    # discovery plane ---------------------------------------------------------------------------------------
    def card(self, agent_id: str) -> dict[str, Any] | None:
        record = self.serving(agent_id)
        if record is None:
            return None
        card = build_card(record, self.settings.platform_url, self.clock)
        return sign_card(card, self.card_keys, jku=f"{self.settings.platform_url}/.well-known/jwks.json")

    def discover(self, q: str | None = None, tag: str | None = None) -> list[dict[str, Any]]:
        words = [w for w in (q or "").lower().split() if w]
        found = []
        for agent_id in sorted(self.agents):
            record = self.serving(agent_id)
            if record is None:
                continue
            spec = record.spec
            text = " ".join(
                [
                    spec.name,
                    spec.description,
                    *(s.name + " " + s.description + " " + " ".join(s.tags) for s in spec.skills),
                ]
            ).lower()
            tags = {t.lower() for s in spec.skills for t in s.tags}
            if all(w in text for w in words) and (tag is None or tag.lower() in tags):
                card = self.card(agent_id)
                if card is not None:
                    found.append(card)
        return found

    def stale_evidence(self, now: datetime) -> list[AgentRecord]:
        return [r for r in self.records() if recertification_due(r, now, self.settings)]
