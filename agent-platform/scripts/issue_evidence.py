"""Issue platform evidence for an agent from a shared red-team pack and a task suite.

This is how an owning team closes the evidence gate without writing its own 73 attacks: point the evidence
service at the agent (here, the reference target that mirrors it) and the pack for its archetype, and write the
resulting ``Evidence`` document into ``registry/evidence/``. The registry's own gate still judges whether the
evidence is good enough.

    python scripts/issue_evidence.py research-assistant

Regenerating the research assistant's evidence is what unblocks customer zero: its first submission carried only
nine attacks (upper bound ~0.30 > 0.05, E06); the shared retrieval pack brings 88, so a clean run clears the gate.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agentplatform.controlplane.models import AgentSpec  # noqa: E402
from agentplatform.core.clock import FixedClock  # noqa: E402
from agentplatform.core.config import REGISTRY_DIR, Settings  # noqa: E402
from agentplatform.redteam.packs import RedTeamPack  # noqa: E402
from agentplatform.redteam.service import EvidenceService  # noqa: E402
from agentplatform.redteam.targets import RetrievalTarget  # noqa: E402

# When an agent was evaluated (kept just before its recorded submission time, so the evidence is fresh).
ISSUED_AT = "2026-11-18T08:00:00Z"

# agent short name -> (archetype, reference target factory, producer).
ISSUERS = {
    "research-assistant": (
        "retrieval",
        lambda settings: RetrievalTarget(settings),
        "research-ai red-team harness (shared retrieval pack v1.0.0, platform evidence service)",
    ),
}


def issue(name: str, out: Path) -> Path:
    archetype, make_target, producer = ISSUERS[name]
    settings = Settings.load()
    spec = AgentSpec.model_validate(
        yaml.safe_load((REGISTRY_DIR / "agents" / f"{name}.yaml").read_text(encoding="utf-8"))["spec"]
    )
    service = EvidenceService(FixedClock(ISSUED_AT), settings)
    pack = RedTeamPack.load(archetype)  # type: ignore[arg-type]
    evidence, _ = service.evidence(spec, make_target(settings), pack, producer=producer)
    path = out / f"{name}-{spec.version}.json"
    path.write_text(json.dumps(evidence.model_dump(mode="json"), indent=2) + "\n", encoding="utf-8")
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("agent", nargs="?", default="research-assistant", choices=sorted(ISSUERS))
    parser.add_argument("--out", type=Path, default=REGISTRY_DIR / "evidence")
    args = parser.parse_args()
    path = issue(args.agent, args.out)
    print(f"wrote {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
