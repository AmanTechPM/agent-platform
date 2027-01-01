"""Score the backlog, check it, render the roadmap.

Checks (any failure fails ``agentctl product roadmap --check`` and CI):

* every item is well formed, ids are unique, dependencies exist;
* a committed (``now``) item depends only on ``now`` or ``done`` items, a ``next`` item never on ``later`` ones;
* this quarter's effort (what is ``now`` plus what has already shipped, ``done``) fits capacity after the buffer;
* each bucket gets at least its agreed share of this quarter's effort, so strategic work cannot crowd out
  technical debt, operations and defects (or the reverse) without that being a visible, agreed change;
* mandatory items are never left in ``later``.

Work shipped this quarter stays in the backlog as ``done`` and still counts against the quarter's capacity and
allocation (it consumed the team-weeks), so moving an item to ``done`` never silently frees room or skews the mix.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from agentplatform.core.config import REPO_ROOT

BACKLOG = REPO_ROOT / "docs" / "product" / "backlog.yaml"
ROADMAP = REPO_ROOT / "docs" / "product" / "roadmap.md"
STATUSES = ("now", "next", "later", "done")
BUCKETS = ("strategic", "developer_demand", "tech_debt", "operational", "defects")


@dataclass
class Item:
    id: str
    title: str
    bucket: str
    status: str
    reach: float
    impact: str
    confidence: float
    effort: float
    outcome: str
    depends_on: list[str] = field(default_factory=list)
    mandatory: str | None = None
    assumption: str | None = None
    shipped: str | None = None
    delivered: str | None = None
    score: float = 0.0


@dataclass
class Plan:
    quarter: str
    capacity: float
    buffer: float
    allocation_min: dict[str, float]
    items: list[Item]
    findings: list[str]

    @property
    def committed(self) -> list[Item]:
        """In-progress commitment for the quarter (what is shown under "Now")."""
        return [i for i in self.items if i.status == "now"]

    @property
    def shipped(self) -> list[Item]:
        """Already delivered this quarter."""
        return [i for i in self.items if i.status == "done"]

    @property
    def this_quarter(self) -> list[Item]:
        """Everything the quarter's capacity and allocation are measured against: in progress plus shipped."""
        return self.committed + self.shipped

    @property
    def plannable(self) -> float:
        return self.capacity * (1 - self.buffer)

    def bucket_effort(self) -> dict[str, float]:
        out = dict.fromkeys(BUCKETS, 0.0)
        for i in self.this_quarter:
            out[i.bucket] += i.effort
        return out


def load(path: Path = BACKLOG) -> Plan:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    impact = raw["scoring"]["impact"]
    findings: list[str] = []
    items: list[Item] = []
    for d in raw["items"]:
        item = Item(**{k: v for k, v in d.items() if k in Item.__dataclass_fields__})
        if item.bucket not in BUCKETS:
            findings.append(f"{item.id}: unknown bucket {item.bucket}")
        if item.status not in STATUSES:
            findings.append(f"{item.id}: unknown status {item.status}")
        if item.impact not in impact:
            findings.append(f"{item.id}: unknown impact {item.impact}")
        if not 0 < item.confidence <= 1 or item.effort <= 0 or item.reach < 0:
            findings.append(f"{item.id}: confidence in (0, 1], effort > 0 and reach >= 0 are required")
        else:
            item.score = round(item.reach * impact.get(item.impact, 0) * item.confidence / item.effort, 2)
        items.append(item)
    plan = Plan(
        raw["planning"]["quarter"],
        float(raw["planning"]["capacity_team_weeks"]),
        float(raw["planning"]["buffer"]),
        {k: float(v) for k, v in raw["planning"]["allocation_min"].items()},
        items,
        findings,
    )
    plan.findings += check(plan)
    return plan


def check(plan: Plan) -> list[str]:
    findings = []
    ids = [i.id for i in plan.items]
    by_id = {i.id: i for i in plan.items}
    if len(ids) != len(set(ids)):
        findings.append("duplicate item ids")
    allowed = {"now": {"now", "done"}, "next": {"now", "next", "done"}, "later": set(STATUSES), "done": {"done"}}
    for item in plan.items:
        for dep in item.depends_on:
            if dep not in by_id:
                findings.append(f"{item.id}: depends on unknown {dep}")
            elif by_id[dep].status not in allowed.get(item.status, set()):
                findings.append(f"{item.id} ({item.status}) depends on {dep} ({by_id[dep].status})")
        if item.mandatory and item.status == "later":
            findings.append(f"{item.id}: mandatory items cannot wait until later ({item.mandatory})")
    total = sum(i.effort for i in plan.this_quarter)
    if total > plan.plannable:
        findings.append(
            f"committed {total:g} team-weeks exceeds {plan.plannable:g} plannable ({plan.capacity:g} less {plan.buffer:.0%} buffer)"
        )
    efforts = plan.bucket_effort()
    for bucket, minimum in plan.allocation_min.items():
        share = efforts.get(bucket, 0) / total if total else 0
        if share + 1e-9 < minimum:
            findings.append(f"{bucket} gets {share:.0%} of committed effort, below the agreed {minimum:.0%}")
    return findings


def render(plan: Plan) -> str:
    total = sum(i.effort for i in plan.this_quarter)
    shipped_weeks = sum(i.effort for i in plan.shipped)
    efforts = plan.bucket_effort()
    out = [
        f"# Roadmap - {plan.quarter}",
        "",
        "Generated from [`backlog.yaml`](backlog.yaml) by `agentctl product roadmap`; do not edit by hand. Scores are",
        "RICE (reach x impact x confidence / effort in team-weeks) on the product owner's current estimates, which the",
        "discovery interviews are meant to correct. Mandatory items are committed whatever their score.",
        "",
        "## Capacity and allocation",
        "",
        f"This quarter commits **{total:g}** of **{plan.plannable:g}** plannable team-weeks "
        f"({plan.capacity:g} less a {plan.buffer:.0%} buffer)"
        + (f", of which **{shipped_weeks:g}** have already shipped." if shipped_weeks else "."),
        "",
        "| Bucket | Team-weeks this quarter | Share | Agreed minimum | |",
        "|---|---|---|---|---|",
    ]
    for bucket in BUCKETS:
        share = efforts[bucket] / total if total else 0
        minimum = plan.allocation_min.get(bucket, 0)
        out.append(
            f"| {bucket.replace('_', ' ')} | {efforts[bucket]:g} | {share:.0%} | {minimum:.0%} | {'ok' if share + 1e-9 >= minimum else '**below**'} |"
        )
    shipped = sorted(plan.shipped, key=lambda i: i.id)
    if shipped:
        out += [
            "",
            "## Shipped this quarter",
            "",
            "| Id | Item | Bucket | Effort | Delivered |",
            "|---|---|---|---|---|",
        ]
        for i in shipped:
            out.append(
                f"| {i.id} | {i.title} | {i.bucket.replace('_', ' ')} | {i.effort:g} | "
                f"{' '.join((i.delivered or i.outcome).split())} |"
            )
    for status, heading in (
        ("now", "Now - committed this quarter"),
        ("next", "Next - shaped, not committed"),
        ("later", "Later - direction"),
    ):
        items = sorted((i for i in plan.items if i.status == status), key=lambda i: (i.mandatory is None, -i.score))
        if not items:
            continue
        out += [
            "",
            f"## {heading}",
            "",
            "| Id | Item | Bucket | Score | Effort | Outcome | Depends on |",
            "|---|---|---|---|---|---|---|",
        ]
        for i in items:
            title = i.title + (f" *(mandatory: {i.mandatory})*" if i.mandatory else "")
            out.append(
                f"| {i.id} | {title} | {i.bucket.replace('_', ' ')} | {i.score:g} | {i.effort:g} | {i.outcome} | {', '.join(i.depends_on) or '-'} |"
            )
    assumptions = [i for i in plan.items if i.assumption and i.status in ("now", "next")]
    if assumptions:
        out += ["", "## Assumptions to test in discovery", ""]
        out += [f"- **{i.id}** - {i.assumption}" for i in assumptions]
    out += ["", "## Checks", ""]
    out += (
        [f"- {f}" for f in plan.findings]
        if plan.findings
        else ["- All checks pass: capacity, allocation, dependencies, mandatory items."]
    )
    return "\n".join(out) + "\n"


def write(plan: Plan, path: Path = ROADMAP) -> None:
    path.write_text(render(plan), encoding="utf-8")


def stale(plan: Plan, path: Path = ROADMAP) -> bool:
    return not path.exists() or path.read_text(encoding="utf-8") != render(plan)


def summary(plan: Plan) -> dict[str, Any]:
    return {
        "quarter": plan.quarter,
        "this_quarter": sum(i.effort for i in plan.this_quarter),
        "in_progress": sum(i.effort for i in plan.committed),
        "shipped": sum(i.effort for i in plan.shipped),
        "plannable": plan.plannable,
        "findings": plan.findings,
        "now": [i.id for i in plan.committed],
        "done": [i.id for i in plan.shipped],
    }
