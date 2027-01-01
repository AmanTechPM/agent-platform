"""Blast radius: everything an agent can reach, directly and through the agents it may delegate to.

This answers the review question "if this agent misbehaves, or is told to, what could it touch?" from the
registry alone, before anything runs. With a user, the answer is narrowed to what that person could delegate.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from agentplatform.controlplane.directory import User


@dataclass(frozen=True)
class ReachedTool:
    ref: str  # server/tool
    side_effect: str
    data_classification: str
    approvals: int
    approver_roles: tuple[str, ...]
    exemption: str | None
    via: tuple[str, ...]  # path of agents from the root agent


@dataclass
class Reach:
    agent: str
    user: str | None
    agents: dict[str, tuple[str, ...]] = field(default_factory=dict)  # agent -> path
    tools: list[ReachedTool] = field(default_factory=list)
    models: set[str] = field(default_factory=set)
    max_classification: str = "public"

    @property
    def side_effects(self) -> list[ReachedTool]:
        return [t for t in self.tools if t.side_effect != "read"]

    @property
    def unapproved_side_effects(self) -> list[ReachedTool]:
        """Side-effect tools reachable without any human approval (each needs a written exemption)."""
        return [t for t in self.side_effects if t.approvals == 0]

    def summary(self) -> dict[str, Any]:
        return {
            "agent": self.agent,
            "user": self.user,
            "agents": {a: list(p) for a, p in self.agents.items()},
            "tools": len(self.tools),
            "side_effect_tools": sorted(t.ref for t in self.side_effects),
            "unapproved_side_effects": {t.ref: t.exemption for t in self.unapproved_side_effects},
            "models": sorted(self.models),
            "max_classification": self.max_classification,
        }

    def mermaid(self) -> str:
        def node(name: str) -> str:
            return name.replace(":", "_").replace("-", "_").replace("/", "__")

        lines = ["flowchart LR"]
        for agent, path in self.agents.items():
            lines.append(f'  {node(agent)}(["{agent}"])')
            if len(path) > 1:
                lines.append(f'  {node(path[-2])} -->|"delegates"| {node(agent)}')
        for t in self.tools:
            label = t.side_effect
            if t.approvals:
                label += f", {t.approvals} approval" + ("s" if t.approvals > 1 else "")
            elif t.side_effect != "read":
                label += ", exempt"
            lines.append(f'  {node(t.ref)}["{t.ref}"]')
            lines.append(f'  {node(t.via[-1])} -->|"{label}"| {node(t.ref)}')
        return "\n".join(lines)


def reach(registry: Any, agent_id: str, user: User | None = None) -> Reach:
    settings = registry.settings
    directory = registry.directory
    root = registry.serving(agent_id) or registry.latest(agent_id)
    if root is None:
        raise KeyError(agent_id)
    result = Reach(agent=agent_id, user=user.id if user else None)

    def allowed(scope: str) -> bool:
        return user is None or directory.may_delegate(user.id, scope)

    top = settings.rank(user.clearance) if user else max(settings.raw["classification"]["ranks"].values())
    frontier: list[tuple[Any, tuple[str, ...], int]] = [(root, (root.id,), top)]
    while frontier:
        record, path, ceiling = frontier.pop(0)
        if record.id in result.agents:
            continue
        result.agents[record.id] = path
        spec = record.spec
        ceiling = min(ceiling, settings.rank(spec.data_ceiling))  # the chain can only narrow
        result.models |= {m for m in spec.models if allowed(f"models:{m}")}
        for ref in spec.tools:
            server, _, name = ref.partition("/")
            tool = registry.tool(server, name)
            if tool is None or not allowed(f"tools:{ref}"):
                continue
            result.tools.append(
                ReachedTool(
                    ref,
                    tool.side_effect,
                    tool.data_classification,
                    tool.approvals,
                    tuple(tool.approver_roles),
                    tool.approval_exemption,
                    path,
                )
            )
            rank = min(settings.rank(tool.data_classification), ceiling)
            if rank > settings.rank(result.max_classification):
                result.max_classification = next(
                    c for c, r in settings.raw["classification"]["ranks"].items() if r == rank
                )
        if len(path) >= settings.max_chain_depth:
            continue
        for target_id in spec.delegates_to:
            target = registry.serving(target_id)
            if (
                target is None
                or target_id in path
                or record.id not in target.spec.accepts_from
                or not allowed(f"agents:{target.spec.short}/invoke")
            ):
                continue
            frontier.append((target, (*path, target_id), ceiling))
    result.tools.sort(key=lambda t: (t.via, t.ref))
    return result
