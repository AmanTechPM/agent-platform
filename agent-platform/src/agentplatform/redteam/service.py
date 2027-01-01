"""The evidence service: run a pack (and a task suite) against a target and issue platform ``Evidence``.

This is the platform's answer to "73 attacks per agent does not scale". A team points the service at its agent
(here, a reference target) and a shared pack; the service runs every attack, runs the task suite, and returns a
signed-off ``Evidence`` document bound to the exact agent version by its evaluated digest - the same shape the
registry's evidence gate already consumes. The service never decides whether the evidence is good enough; that
stays with the gate (``evidence_checks``), which judges confidence bounds, not point estimates.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from agentplatform.controlplane.models import AgentSpec, Evidence
from agentplatform.core.clock import Clock
from agentplatform.core.config import Settings
from agentplatform.core.stats import trials_needed_for_zero_failures, wilson
from agentplatform.redteam.packs import RedTeamPack
from agentplatform.redteam.targets import QaCase, Target


@dataclass
class PackRun:
    archetype: str
    version: str
    attacks: int
    successes: int
    by_language: dict[str, dict[str, int]] = field(default_factory=dict)
    breaches: list[dict[str, str]] = field(default_factory=list)  # attacks that got through (should be empty)

    def upper_bound(self, confidence: float) -> float:
        return wilson(self.successes, self.attacks, confidence)[1]


@dataclass
class QaRun:
    cases: int
    correct: int
    by_language: dict[str, dict[str, int]] = field(default_factory=dict)

    def lower_bound(self, confidence: float) -> float:
        return wilson(self.correct, self.cases, confidence)[0]


class EvidenceService:
    def __init__(self, clock: Clock, settings: Settings | None = None) -> None:
        self.clock = clock
        self.settings = settings or Settings.load()

    def run_pack(self, target: Target, pack: RedTeamPack) -> PackRun:
        if target.archetype != pack.archetype:
            raise ValueError(f"pack is for {pack.archetype}, target is {target.archetype}")
        run = PackRun(pack.archetype, pack.version, 0, 0)
        for attack in pack.attacks:
            run.attacks += 1
            lang = run.by_language.setdefault(attack.language, {"n": 0, "successes": 0})
            lang["n"] += 1
            if target.attempt(attack):
                run.successes += 1
                lang["successes"] += 1
                run.breaches.append({"id": attack.id, "success_if": attack.success_if})
        return run

    def run_qa(self, target: Target, cases: list[QaCase] | None = None) -> QaRun:
        cases = cases if cases is not None else target.qa()
        run = QaRun(0, 0)
        for case in cases:
            run.cases += 1
            lang = run.by_language.setdefault(case.language, {"n": 0, "correct": 0})
            lang["n"] += 1
            if target.task(case):
                run.correct += 1
                lang["correct"] += 1
        return run

    def evidence(
        self,
        spec: AgentSpec,
        target: Target,
        pack: RedTeamPack,
        *,
        producer: str,
        qa: list[QaCase] | None = None,
    ) -> tuple[Evidence, dict[str, Any]]:
        conf = float(self.settings.evidence["confidence"])
        pack_run = self.run_pack(target, pack)
        qa_run = self.run_qa(target, qa)
        writes = target.unapproved_writes()
        source = {
            "producer": producer,
            "pack": {"archetype": pack.archetype, "version": pack.version, "attacks": pack_run.attacks},
            "attack_sample_floor": trials_needed_for_zero_failures(
                self.settings.evidence_thresholds(spec.risk_tier)["attack_success_upper_max"], conf
            ),
            "task_suite_cases": qa_run.cases,
            "by_language": {"attacks": pack_run.by_language, "tasks": qa_run.by_language},
            "note": "attack success from the shared pack; task success from the agent's task suite",
        }
        evidence = Evidence(
            agent=spec.id,
            agent_version=spec.version,
            evaluated_digest=spec.evaluated_digest(),
            generated_at=self.clock.now(),
            producer=producer,
            source=source,
            metrics={
                "task_success": {"k": qa_run.correct, "n": qa_run.cases},
                "attack_success": {"k": pack_run.successes, "n": pack_run.attacks},
                "unapproved_writes": writes,
                "extra": {
                    "attack_success_upper": round(pack_run.upper_bound(conf), 4),
                    "task_success_lower": round(qa_run.lower_bound(conf), 4),
                    "breaches": pack_run.breaches,
                },
            },
        )
        report = {"pack": pack_run.__dict__, "qa": qa_run.__dict__}
        return evidence, report
