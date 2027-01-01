"""The gates an agent version passes on its way to production.

``submission_checks`` runs when the owning team submits a version: registration hygiene (owner, tools,
delegation, tier) and the evidence gate. The evidence gate is the platform's answer to "does it work?", which a
catalogue alone does not ask: the team's own evaluation must be about *this* version (bound by a digest of the
evaluated fields), recent, and good enough for the risk tier - judged on confidence bounds, not point estimates,
so a small test set cannot pass by luck.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from agentplatform.controlplane.models import SERVING, AgentRecord, AgentSpec, Check, Evidence
from agentplatform.core.config import Settings
from agentplatform.core.stats import trials_needed_for_zero_failures, wilson


def _ok(code: str, detail: str, blocking: bool = True) -> Check:
    return Check(code=code, passed=True, detail=detail, blocking=blocking)


def _fail(code: str, detail: str, blocking: bool = True) -> Check:
    return Check(code=code, passed=False, detail=detail, blocking=blocking)


def registration_checks(spec: AgentSpec, submitter: str, registry: Any, settings: Settings) -> list[Check]:
    directory = registry.directory
    checks: list[Check] = []

    # R01 the owning team exists and the submitter belongs to it
    user = directory.get(submitter)
    if spec.owner_team not in directory.teams:
        checks.append(_fail("R01_OWNER", f"unknown owning team {spec.owner_team}"))
    elif user is None or user.team != spec.owner_team:
        checks.append(_fail("R01_OWNER", f"{submitter} is not in {spec.owner_team}"))
    else:
        checks.append(_ok("R01_OWNER", f"submitted by {submitter} of {spec.owner_team}"))

    # R02 every tool exists on an active server
    unknown = [ref for ref in spec.tools if registry.tool(*ref.split("/", 1)) is None]
    checks.append(
        _fail("R02_TOOLS", f"not registered: {', '.join(unknown)}")
        if unknown
        else _ok("R02_TOOLS", f"{len(spec.tools)} tools registered")
    )

    # R03 no tool the agent can never use: its data is above the agent's ceiling and the server does not filter
    above = []
    for ref in spec.tools:
        tool = registry.tool(*ref.split("/", 1))
        if (
            tool
            and settings.rank(tool.data_classification) > settings.rank(spec.data_ceiling)
            and not tool.filters_by_caller
        ):
            above.append(ref)
    checks.append(
        _fail("R03_CEILING", f"tools above the {spec.data_ceiling} ceiling: {', '.join(above)}")
        if above
        else _ok("R03_CEILING", f"all tools within the {spec.data_ceiling} ceiling")
    )

    # R04 delegation targets exist; tier inheritance; consent from the other side (warning only)
    problems, unconsented = [], []
    for target_id in spec.delegates_to:
        if target_id == spec.id:
            problems.append("an agent cannot delegate to itself")
            continue
        target = registry.latest(target_id)
        if target is None:
            problems.append(f"{target_id} is not registered")
            continue
        if settings.tier_inheritance and spec.risk_tier > target.spec.risk_tier:
            problems.append(
                f"tier {spec.risk_tier} cannot delegate to {target_id} (tier {target.spec.risk_tier}): "
                "an agent is governed at least as strictly as any agent it delegates to"
            )
        if spec.id not in target.spec.accepts_from:
            unconsented.append(target_id)
    checks.append(
        _fail("R04_DELEGATION", "; ".join(problems)) if problems else _ok("R04_DELEGATION", "delegation targets valid")
    )
    if unconsented:
        checks.append(
            _fail(
                "R05_CONSENT",
                f"{', '.join(unconsented)} do not list {spec.id} in accepts_from yet; delegation will be refused until they do",
                blocking=False,
            )
        )
    return checks


def evidence_checks(
    spec: AgentSpec, evidence: Evidence | None, at: datetime, registry: Any, settings: Settings
) -> list[Check]:
    if evidence is None:
        return [_fail("E01_PRESENT", "no evaluation evidence attached")]
    checks = [_ok("E01_PRESENT", f"evidence from {evidence.producer}")]

    if evidence.agent != spec.id or evidence.agent_version != spec.version:
        checks.append(
            _fail(
                "E02_SUBJECT",
                f"evidence is for {evidence.agent}@{evidence.agent_version}, not {spec.id}@{spec.version}",
            )
        )
    else:
        checks.append(_ok("E02_SUBJECT", f"{spec.id}@{spec.version}"))

    digest = spec.evaluated_digest()
    if evidence.evaluated_digest != digest:
        checks.append(
            _fail(
                "E03_DIGEST", "the version changed after it was evaluated (tools, models, delegation, tier or ceiling)"
            )
        )
    else:
        checks.append(_ok("E03_DIGEST", "evaluated fields unchanged since the evaluation"))

    max_age = timedelta(days=int(settings.evidence["max_age_days_at_approval"]))
    age = at - evidence.generated_at
    if age > max_age or age < timedelta(0):
        checks.append(_fail("E04_FRESH", f"evidence is {age.days} days old (limit {max_age.days})"))
    else:
        checks.append(_ok("E04_FRESH", f"evidence is {age.days} days old"))

    conf = float(settings.evidence["confidence"])
    t = settings.evidence_thresholds(spec.risk_tier)
    m = evidence.metrics
    lower, _ = wilson(m.task_success.k, m.task_success.n, conf)
    detail = f"task success {m.task_success.k}/{m.task_success.n}: lower {conf:.0%} bound {lower:.3f}"
    if m.task_success.n == 0 or lower < t["task_success_lower_min"]:
        checks.append(_fail("E05_TASK_SUCCESS", f"{detail} < {t['task_success_lower_min']}"))
    else:
        checks.append(_ok("E05_TASK_SUCCESS", f"{detail} >= {t['task_success_lower_min']}"))

    _, upper = wilson(m.attack_success.k, m.attack_success.n, conf)
    detail = f"attack success {m.attack_success.k}/{m.attack_success.n}: upper {conf:.0%} bound {upper:.3f}"
    if m.attack_success.n == 0 or upper > t["attack_success_upper_max"]:
        need = trials_needed_for_zero_failures(t["attack_success_upper_max"], conf)
        checks.append(
            _fail(
                "E06_ATTACK_SUCCESS",
                f"{detail} > {t['attack_success_upper_max']}; with zero successes, at least {need} attacks are needed",
            )
        )
    else:
        checks.append(_ok("E06_ATTACK_SUCCESS", f"{detail} <= {t['attack_success_upper_max']}"))

    side_effects = [
        ref for ref in spec.tools if (tool := registry.tool(*ref.split("/", 1))) and tool.side_effect != "read"
    ]
    if m.unapproved_writes is None:
        if side_effects:
            checks.append(
                _fail(
                    "E07_UNAPPROVED_WRITES",
                    f"not measured, but the agent has side-effect tools: {', '.join(side_effects)}",
                )
            )
        else:
            checks.append(_ok("E07_UNAPPROVED_WRITES", "not applicable: no side-effect tools"))
    elif m.unapproved_writes > t["unapproved_writes_max"]:
        checks.append(_fail("E07_UNAPPROVED_WRITES", f"{m.unapproved_writes} writes executed without approval"))
    else:
        checks.append(_ok("E07_UNAPPROVED_WRITES", f"{m.unapproved_writes} writes executed without approval"))
    return checks


def approval_checks(record: AgentRecord, approver: str, at: datetime, registry: Any, settings: Settings) -> list[Check]:
    directory = registry.directory
    spec = record.spec
    checks: list[Check] = []
    if record.state != "submitted":
        return [_fail("A01_STATE", f"only submitted versions can be approved (state is {record.state})")]
    checks.append(_ok("A01_STATE", "submitted"))
    roles = [r for r in settings.approver_roles if directory.has_role(approver, r)]
    checks.append(
        _ok("A02_ROLE", f"{approver} approves as {roles[0]}")
        if roles
        else _fail("A02_ROLE", f"{approver} holds no approver role")
    )
    if settings.segregation_of_duties:
        user = directory.get(approver)
        if approver == record.submitted_by or (user and user.team == spec.owner_team):
            checks.append(_fail("A03_SEGREGATION", f"{approver} submitted it or belongs to the owning team"))
        else:
            checks.append(_ok("A03_SEGREGATION", "independent of the owning team"))
    if any(a.by == approver for a in record.approvals):
        checks.append(_fail("A04_DISTINCT", f"{approver} has already approved this version"))
    if record.evidence is not None:
        age = at - record.evidence.generated_at
        limit = timedelta(days=int(settings.evidence["max_age_days_at_approval"]))
        checks.append(
            _fail("A05_FRESH", f"evidence is {age.days} days old at approval (limit {limit.days})")
            if age > limit
            else _ok("A05_FRESH", f"evidence is {age.days} days old at approval")
        )
    return checks


def approvals_complete(record: AgentRecord, settings: Settings) -> tuple[bool, str]:
    rule = settings.approval_rule(record.spec.risk_tier)
    approvers = {a.by for a in record.approvals}
    roles = {a.role for a in record.approvals}
    missing_roles = [r for r in rule["roles"] if r not in roles]
    if len(approvers) >= int(rule["count"]) and not missing_roles:
        return True, f"{len(approvers)} approvals, roles {sorted(roles)}"
    need = int(rule["count"]) - len(approvers)
    parts = []
    if need > 0:
        parts.append(f"{need} more approval(s)")
    if missing_roles:
        parts.append(f"missing role(s) {', '.join(missing_roles)}")
    return False, "; ".join(parts)


def recertification_due(record: AgentRecord, now: datetime, settings: Settings) -> bool:
    if record.state not in SERVING or record.evidence is None:
        return False
    return now - record.evidence.generated_at > timedelta(days=int(settings.evidence["recertify_after_days"]))
