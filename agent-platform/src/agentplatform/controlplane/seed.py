"""Registry as code: the records in ``registry/`` are reviewed in pull requests, then applied through the same
lifecycle as any API call, so a seed cannot do what a person could not.

Each agent file declares its spec, the state it should reach (``desired_state``) and the history that gets it
there (who submitted it with which evidence, who approved it and when). Loading replays that history with the
clock set to the recorded times, so evidence freshness is judged as it was at the time, and reports every gate
that stopped a record short of its desired state - nothing is forced.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from agentplatform.controlplane.evidence import approvals_complete
from agentplatform.controlplane.models import AgentSpec, Evidence, ServerRecord
from agentplatform.controlplane.platform import ControlPlane
from agentplatform.controlplane.registry import LifecycleError
from agentplatform.core.clock import Clock, parse_time
from agentplatform.core.config import REGISTRY_DIR

PLATFORM_ADMIN = "user:pat.platform"


@dataclass(frozen=True)
class SeedFinding:
    agent: str
    version: str
    stage: str
    code: str
    detail: str


@dataclass
class SeedResult:
    findings: list[SeedFinding]
    states: dict[str, str]  # agent@version -> state reached

    def blocked(self) -> list[SeedFinding]:
        return [f for f in self.findings if f.stage != "warning"]


def _read(path: Path) -> Any:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh) if path.suffix == ".json" else yaml.safe_load(fh)


def load_evidence(path: Path) -> Evidence:
    return Evidence.model_validate(_read(path))


def apply_seed(cp: ControlPlane, root: Path = REGISTRY_DIR) -> SeedResult:
    findings: list[SeedFinding] = []
    try:
        for path in sorted((root / "servers").glob("*.yaml")):
            cp.registry.register_server(ServerRecord.model_validate(_read(path)), by=PLATFORM_ADMIN)
        for path in sorted((root / "agents").glob("*.yaml")):
            doc = _read(path)
            spec = AgentSpec.model_validate(doc["spec"])
            findings.extend(_apply_agent(cp, spec, doc, path.parent))
    finally:
        cp.clock.unpin()
    states = {f"{r.id}@{r.version}": r.state for r in cp.registry.records()}
    return SeedResult(findings, states)


def _apply_agent(cp: ControlPlane, spec: AgentSpec, doc: dict[str, Any], base: Path) -> list[SeedFinding]:
    out: list[SeedFinding] = []
    life = doc.get("lifecycle", {})
    desired = doc.get("desired_state", "active")
    owner = life.get("submitted_by")
    reg = cp.registry
    try:
        reg.create(spec, by=owner)
    except LifecycleError as exc:
        return [SeedFinding(spec.id, spec.version, "create", exc.code, exc.detail)]
    if desired == "draft" or not life.get("submitted_at"):
        return out
    cp.clock.pin(parse_time(str(life["submitted_at"])))
    evidence = load_evidence((base / life["evidence"]).resolve()) if life.get("evidence") else None
    gate = reg.submit(spec.id, spec.version, evidence, by=owner)
    out += [SeedFinding(spec.id, spec.version, "warning", c.code, c.detail) for c in gate.warnings]
    if not gate.passed:
        return out + [SeedFinding(spec.id, spec.version, "submit", c.code, c.detail) for c in gate.failures]
    for approval in life.get("approvals", []):
        cp.clock.pin(parse_time(str(approval["at"])))
        try:
            reg.approve(spec.id, spec.version, by=approval["by"])
        except LifecycleError as exc:
            out.append(SeedFinding(spec.id, spec.version, "approve", exc.code, exc.detail))
    record = reg.get(spec.id, spec.version)
    if record is not None and desired == "active" and record.state != "active":
        _, missing = approvals_complete(record, cp.settings)
        out.append(SeedFinding(spec.id, spec.version, "approve", "APPROVALS_INCOMPLETE", missing))
    return out


def load_platform(clock: Clock | None = None, root: Path = REGISTRY_DIR) -> tuple[ControlPlane, SeedResult]:
    cp = ControlPlane.create(clock=clock)
    return cp, apply_seed(cp, root)
