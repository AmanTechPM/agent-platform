"""90-day recertification driver (B-16).

Model-risk policy requires tier-1 agents to be revalidated periodically. This driver finds every serving agent
whose evidence is older than the recertification window, re-runs the shared pack (and task suite) through the
evidence service to produce fresh evidence, and submits it to ``registry.recertify``. An agent that still meets
the bar keeps serving with current evidence; one that regressed is suspended. An agent the platform has no
re-evaluator for is reported as awaiting its team's own re-evaluation, never silently left stale.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from agentplatform.controlplane.platform import ControlPlane
from agentplatform.redteam.packs import RedTeamPack
from agentplatform.redteam.service import EvidenceService
from agentplatform.redteam.targets import RetrievalTarget, Target

PRODUCER = "platform recertification (shared pack re-run via the evidence service)"

# agent id -> a re-evaluator the platform can run itself. It returns the archetype and a target to run the pack
# against. Agents without an entry are reported as awaiting the owning team's re-evaluation.
ReEvaluator = Callable[[ControlPlane], tuple[str, Target]]
REEVALUATORS: dict[str, ReEvaluator] = {
    "agent:research-assistant": lambda cp: ("retrieval", RetrievalTarget(cp.settings)),
}


@dataclass
class RecertOutcome:
    agent: str
    version: str
    outcome: str  # recertified | suspended | awaiting_team_reevaluation
    detail: str
    codes: list[str] = field(default_factory=list)


def run_recertification(
    cp: ControlPlane,
    by: str = "user:cora.control",
    reevaluators: dict[str, ReEvaluator] | None = None,
) -> list[RecertOutcome]:
    reevaluators = REEVALUATORS if reevaluators is None else reevaluators
    service = EvidenceService(cp.clock, cp.settings)
    outcomes: list[RecertOutcome] = []
    for record in cp.registry.stale_evidence(cp.clock.now()):
        agent_id = record.id
        reevaluate = reevaluators.get(agent_id)
        if reevaluate is None:
            outcomes.append(
                RecertOutcome(
                    agent_id,
                    record.version,
                    "awaiting_team_reevaluation",
                    "no platform re-evaluator registered; the owning team re-runs its own evaluation",
                )
            )
            continue
        archetype, target = reevaluate(cp)
        evidence, _ = service.evidence(record.spec, target, RedTeamPack.load(archetype), producer=PRODUCER)  # type: ignore[arg-type]
        gate = cp.registry.recertify(agent_id, evidence, by=by)
        if gate.passed:
            outcomes.append(RecertOutcome(agent_id, record.version, "recertified", "evidence refreshed; still serving"))
        else:
            outcomes.append(
                RecertOutcome(
                    agent_id,
                    record.version,
                    "suspended",
                    "recertification failed; agent suspended",
                    [c.code for c in gate.failures],
                )
            )
    return outcomes
