"""The policy decision point (PDP): one decision contract for model calls, tool calls and agent delegation.

``config/policy.yaml`` selects which built-in checks apply to which action and whether each rule enforces or
only monitors. Every decision returns the reasons it denied, what monitor-mode rules would have denied, and any
obligations the enforcement point must carry out (hold for approval, attach a signed caller context, show a
deprecation notice).

The engine is an interface (``PolicyEngine``) so a Cedar or OPA engine can replace the built-in checks behind
the same request/decision shape (ADR-0003).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol

from agentplatform.controlplane.revocation import RevocationCache
from agentplatform.controlplane.sts import Principal
from agentplatform.core.config import Settings, load_yaml

Action = Literal["model.invoke", "tool.call", "agent.delegate"]
ACTIONS: tuple[str, ...] = ("model.invoke", "tool.call", "agent.delegate")


@dataclass
class DecisionRequest:
    action: Action
    principal: Principal
    caller: str  # proven by the caller's signed assertion at the enforcement point
    resource: dict[str, str]  # model: {tier}; tool: {server, tool}; agent: {target}
    data_classification: str = "internal"
    approvals: list[dict[str, str]] = field(default_factory=list)  # [{by: user id}]
    usage: dict[str, int] = field(default_factory=dict)  # {tool_calls_in_task: n}


@dataclass
class Decision:
    allow: bool
    reasons: list[str]
    monitored: list[str] = field(default_factory=list)
    obligations: dict[str, Any] = field(default_factory=dict)
    rules: list[str] = field(default_factory=list)
    policy_version: str = ""
    decision_id: str = field(default_factory=lambda: uuid.uuid4().hex)

    @classmethod
    def deny(cls, reason: str, policy_version: str = "") -> Decision:
        return cls(False, [reason], policy_version=policy_version)


class PolicyEngine(Protocol):
    version: str

    def decide(self, request: DecisionRequest) -> Decision: ...


@dataclass(frozen=True)
class Rule:
    id: str
    name: str
    actions: tuple[str, ...]
    check: str
    mode: Literal["enforce", "monitor"]
    description: str = ""


# A check returns the reason codes it denies with, plus obligations.
CheckResult = tuple[list[str], dict[str, Any]]


class BuiltinPolicyEngine:
    def __init__(
        self,
        settings: Settings,
        registry: Any,
        revocations: RevocationCache,
        policy_path: str | Path = "policy.yaml",
    ) -> None:
        raw = load_yaml(policy_path)
        if raw.get("default") != "deny":
            raise ValueError("the policy must default to deny")
        self.version = str(raw["version"])
        self.rules = [
            Rule(
                r["id"], r["name"], tuple(r["actions"]), r["check"], r.get("mode", "enforce"), r.get("description", "")
            )
            for r in raw["rules"]
        ]
        for rule in self.rules:
            if rule.check not in CHECKS:
                raise ValueError(f"{rule.id}: unknown check {rule.check}")
            if rule.mode not in ("enforce", "monitor"):
                raise ValueError(f"{rule.id}: mode is enforce or monitor")
            if unknown := set(rule.actions) - set(ACTIONS):
                raise ValueError(f"{rule.id}: unknown actions {sorted(unknown)}")
        self.settings = settings
        self.registry = registry
        self.revocations = revocations

    def decide(self, request: DecisionRequest) -> Decision:
        if request.action not in ACTIONS:
            return Decision.deny("ACTION_UNKNOWN", self.version)
        reasons: list[str] = []
        monitored: list[str] = []
        obligations: dict[str, Any] = {}
        applied: list[str] = []
        for rule in self.rules:
            if request.action not in rule.actions:
                continue
            applied.append(rule.id)
            denied, obl = CHECKS[rule.check](self, request)
            if rule.mode == "enforce":
                reasons.extend(denied)
                obligations.update(obl)
            else:
                monitored.extend(denied)
        return Decision(not reasons, reasons, monitored, obligations, applied, self.version)

    # helpers -----------------------------------------------------------------------------------------------
    def _rank(self, classification: str) -> int:
        return self.settings.rank(classification)


def _required_scope(req: DecisionRequest) -> str:
    r = req.resource
    if req.action == "tool.call":
        return f"tools:{r['server']}/{r['tool']}"
    if req.action == "model.invoke":
        return f"models:{r['tier']}"
    return f"agents:{r['target'].removeprefix('agent:')}/invoke"


def caller_is_current_actor(engine: BuiltinPolicyEngine, req: DecisionRequest) -> CheckResult:
    return ([] if req.caller == req.principal.actor else ["ACTOR_MISMATCH"]), {}


def caller_active(engine: BuiltinPolicyEngine, req: DecisionRequest) -> CheckResult:
    if engine.revocations.is_suspended(req.caller) or engine.registry.serving(req.caller) is None:
        return ["ACTOR_NOT_ACTIVE"], {}
    return [], {}


def scope_covers(engine: BuiltinPolicyEngine, req: DecisionRequest) -> CheckResult:
    return ([] if _required_scope(req) in req.principal.scope else ["SCOPE_MISSING"]), {}


def resource_registered(engine: BuiltinPolicyEngine, req: DecisionRequest) -> CheckResult:
    r = req.resource
    if req.action == "tool.call":
        if engine.registry.tool(r["server"], r["tool"]) is None:
            return ["TOOL_NOT_REGISTERED"], {}
        caller = engine.registry.serving(req.caller)
        if caller is None or f"{r['server']}/{r['tool']}" not in caller.spec.tools:
            return ["TOOL_NOT_ALLOWED"], {}
    elif req.action == "model.invoke":
        caller = engine.registry.serving(req.caller)
        if r.get("tier") not in ("internal", "external") or caller is None or r["tier"] not in caller.spec.models:
            return ["MODEL_TIER_NOT_ALLOWED"], {}
    else:
        target = r["target"]
        if engine.revocations.is_suspended(target) or engine.registry.serving(target) is None:
            return ["TARGET_NOT_ACTIVE"], {}
    return [], {}


def within_ceiling(engine: BuiltinPolicyEngine, req: DecisionRequest) -> CheckResult:
    ceiling = engine._rank(req.principal.ceiling)
    reasons: list[str] = []
    obligations: dict[str, Any] = {}
    if engine._rank(req.data_classification) > ceiling:
        reasons.append("DATA_ABOVE_CEILING")
    if req.action == "tool.call":
        tool = engine.registry.tool(req.resource["server"], req.resource["tool"])
        if tool is not None:
            if tool.filters_by_caller:
                obligations["caller_context"] = {"sub": req.principal.user, "ceiling": req.principal.ceiling}
            elif engine._rank(tool.data_classification) > ceiling:
                reasons.append("TOOL_ABOVE_CEILING")
    elif req.action == "agent.delegate":
        target = engine.registry.serving(req.resource["target"])
        if target is not None and engine._rank(req.data_classification) > engine._rank(target.spec.data_ceiling):
            reasons.append("TARGET_CEILING")
    return reasons, obligations


def model_tier_eligible(engine: BuiltinPolicyEngine, req: DecisionRequest) -> CheckResult:
    eligible = engine.settings.eligible_model_tiers(req.data_classification)
    if req.resource.get("tier") in eligible:
        return [], {}
    return ["MODEL_TIER_NOT_ELIGIBLE"], {"eligible_tiers": eligible}


def delegation_consent(engine: BuiltinPolicyEngine, req: DecisionRequest) -> CheckResult:
    caller = engine.registry.serving(req.caller)
    target = engine.registry.serving(req.resource["target"])
    if caller is None or target is None:
        return [], {}  # reported by caller_active / resource_registered
    if target.id in caller.spec.delegates_to and caller.id in target.spec.accepts_from:
        return [], {}
    return ["DELEGATION_NOT_ALLOWED"], {}


def approvals(engine: BuiltinPolicyEngine, req: DecisionRequest) -> CheckResult:
    tool = engine.registry.tool(req.resource["server"], req.resource["tool"])
    if tool is None or tool.side_effect == "read" or tool.approvals == 0:
        return [], {}
    directory = engine.registry.directory
    approvers = {
        a["by"]
        for a in req.approvals
        if a.get("by") != req.principal.user
        and not str(a.get("by", "")).startswith("agent:")
        and any(directory.has_role(a["by"], role) for role in tool.approver_roles)
    }
    needed = {"require_approvals": tool.approvals, "approver_roles": list(tool.approver_roles)}
    if len(approvers) >= tool.approvals:
        return [], {"approved_by": sorted(approvers)}
    return ["APPROVAL_REQUIRED"], needed


def budgets(engine: BuiltinPolicyEngine, req: DecisionRequest) -> CheckResult:
    caller = engine.registry.serving(req.caller)
    if caller is None:
        return [], {}
    used = int(req.usage.get("tool_calls_in_task", 0))
    return (["BUDGET_EXCEEDED"] if used >= caller.spec.budgets.max_tool_calls_per_task else []), {}


def deprecation_notice(engine: BuiltinPolicyEngine, req: DecisionRequest) -> CheckResult:
    notices = {}
    for who in (req.caller, req.resource.get("target")):
        record = engine.registry.serving(who) if who else None
        if record is not None and record.state == "deprecated":
            notices[record.id] = f"{record.version} is deprecated" + (
                f"; sunset {record.sunset:%Y-%m-%d}" if record.sunset else ""
            )
    return [], ({"deprecation": notices} if notices else {})


CHECKS: dict[str, Callable[[BuiltinPolicyEngine, DecisionRequest], CheckResult]] = {
    "caller_is_current_actor": caller_is_current_actor,
    "caller_active": caller_active,
    "scope_covers": scope_covers,
    "resource_registered": resource_registered,
    "within_ceiling": within_ceiling,
    "model_tier_eligible": model_tier_eligible,
    "delegation_consent": delegation_consent,
    "approvals": approvals,
    "budgets": budgets,
    "deprecation_notice": deprecation_notice,
}
