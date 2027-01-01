"""Registry records: MCP servers and their tools, agents, evaluation evidence and lifecycle state."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Classification = Literal["public", "internal", "confidential", "restricted"]
SideEffect = Literal["read", "write", "external"]
ModelTier = Literal["internal", "external"]
State = Literal["draft", "submitted", "active", "suspended", "deprecated", "retired"]

# States in which an agent can act and be discovered.
SERVING = ("active", "deprecated")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ToolSpec(_Strict):
    name: str
    side_effect: SideEffect
    data_classification: Classification = "internal"
    approvals: int = Field(0, ge=0, le=4)
    approver_roles: list[str] = Field(default_factory=list)
    approval_exemption: str | None = None  # why a write/external tool may run without approval
    filters_by_caller: bool = False  # the server filters results by the caller context the gateway signs

    @model_validator(mode="after")
    def _approvers(self) -> ToolSpec:
        if self.approvals and not self.approver_roles:
            raise ValueError(f"tool {self.name}: approvals need approver_roles")
        return self


class ServerRecord(_Strict):
    kind: Literal["MCPServer"] = "MCPServer"
    id: str  # mcp:<name>
    name: str
    owner_team: str
    endpoint: str
    protocol_version: str = "2026-07-28"
    data_classification: Classification
    tools: list[ToolSpec]
    state: Literal["active", "retired"] = "active"

    @field_validator("id")
    @classmethod
    def _prefix(cls, v: str) -> str:
        if not v.startswith("mcp:"):
            raise ValueError("server ids start with 'mcp:'")
        return v

    @property
    def short(self) -> str:
        return self.id.removeprefix("mcp:")

    def tool(self, name: str) -> ToolSpec | None:
        return next((t for t in self.tools if t.name == name), None)


class Skill(_Strict):
    id: str
    name: str
    description: str
    tags: list[str] = Field(default_factory=list)
    examples: list[str] = Field(default_factory=list)


class Budgets(_Strict):
    max_tool_calls_per_task: int = 50
    tokens_per_day: int = 1_000_000


class AgentSpec(_Strict):
    """What an owning team declares about one version of an agent."""

    kind: Literal["Agent"] = "Agent"
    id: str  # agent:<name>
    name: str
    version: str
    description: str
    owner_team: str
    use_case: str | None = None
    risk_tier: int = Field(ge=1, le=3)  # 1 = most stringent
    framework: str
    endpoint: str
    data_ceiling: Classification
    models: list[ModelTier] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)  # "<server>/<tool>"
    delegates_to: list[str] = Field(default_factory=list)
    accepts_from: list[str] = Field(default_factory=list)
    budgets: Budgets = Field(default_factory=Budgets)
    skills: list[Skill] = Field(min_length=1)

    # The fields an evaluation is about: changing any of them makes earlier evidence stale.
    EVALUATED: ClassVar[tuple[str, ...]] = (
        "id",
        "version",
        "risk_tier",
        "data_ceiling",
        "models",
        "tools",
        "delegates_to",
        "accepts_from",
    )

    @field_validator("id", "delegates_to", "accepts_from")
    @classmethod
    def _agent_ids(cls, v: str | list[str]) -> str | list[str]:
        for item in [v] if isinstance(v, str) else v:
            if not item.startswith("agent:"):
                raise ValueError(f"{item!r}: agent ids start with 'agent:'")
        return v

    @field_validator("tools")
    @classmethod
    def _tool_refs(cls, v: list[str]) -> list[str]:
        for ref in v:
            if ref.count("/") != 1:
                raise ValueError(f"{ref!r}: tools are '<server>/<tool>'")
        return v

    @property
    def short(self) -> str:
        return self.id.removeprefix("agent:")

    def evaluated_digest(self) -> str:
        body: dict[str, Any] = {}
        for name in self.EVALUATED:
            value = getattr(self, name)
            body[name] = sorted(value) if isinstance(value, list) else value
        canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
        return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class Rate(_Strict):
    k: int = Field(ge=0)
    n: int = Field(ge=0)

    @model_validator(mode="after")
    def _bounds(self) -> Rate:
        if self.k > self.n:
            raise ValueError("k cannot exceed n")
        return self

    @property
    def value(self) -> float:
        return self.k / self.n if self.n else 0.0


class EvidenceMetrics(_Strict):
    task_success: Rate
    attack_success: Rate
    unapproved_writes: int | None = None  # None: not measured, only acceptable for agents without side effects
    extra: dict[str, Any] = Field(default_factory=dict)


class Evidence(_Strict):
    """Evaluation evidence a team submits with a version of its agent."""

    agent: str
    agent_version: str
    evaluated_digest: str
    generated_at: datetime
    producer: str
    source: dict[str, Any] = Field(default_factory=dict)
    metrics: EvidenceMetrics

    def digest(self) -> str:
        canonical = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class Check(_Strict):
    code: str
    passed: bool
    detail: str
    blocking: bool = True


class GateResult(_Strict):
    stage: Literal["submit", "approve", "recertify"]
    passed: bool
    checks: list[Check]
    at: datetime

    @property
    def failures(self) -> list[Check]:
        return [c for c in self.checks if c.blocking and not c.passed]

    @property
    def warnings(self) -> list[Check]:
        return [c for c in self.checks if not c.blocking and not c.passed]


class Approval(_Strict):
    by: str
    role: str
    at: datetime
    evidence_digest: str


class Transition(_Strict):
    at: datetime
    by: str
    from_state: State
    to_state: State
    reason: str = ""


class AgentRecord(BaseModel):
    """One version of an agent as the governance plane holds it."""

    spec: AgentSpec
    state: State = "draft"
    submitted_by: str | None = None
    submitted_at: datetime | None = None
    evidence: Evidence | None = None
    gate: GateResult | None = None
    approvals: list[Approval] = Field(default_factory=list)
    public_jwk: dict[str, Any] | None = None
    sunset: datetime | None = None
    history: list[Transition] = Field(default_factory=list)

    @property
    def id(self) -> str:
        return self.spec.id

    @property
    def version(self) -> str:
        return self.spec.version

    @property
    def serving(self) -> bool:
        return self.state in SERVING
