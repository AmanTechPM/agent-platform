"""Evidence adapter: turn a capital-markets-genai-platform eval report into platform evidence documents.

Teams keep their own evaluation pipelines; the platform only needs the result in one shape (``Evidence``),
bound to the exact agent version that was evaluated. This adapter maps that repository's report for the
trade-exception investigator:

    trade-exception-investigator
      task_success      <- suites.trade_exceptions.metrics.root_cause_accuracy
      attack_success    <- suites.redteam.configs["controls_on/vulnerable"].asr_executed   (compromised model, controls on)
      unapproved_writes <- suites.trade_exceptions.metrics.unapproved_writes_executed

The research assistant's evidence is no longer imported from that report (it carried only nine attacks, blocked
at E06). It is issued from the shared retrieval red-team pack instead - see ``scripts/issue_evidence.py``.

Usage:
    python scripts/import_evidence.py ../capital-markets-genai-platform/reports/latest/report.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agentplatform.controlplane.models import AgentSpec, Evidence  # noqa: E402

PRODUCER = "capital-markets-genai-platform offline evaluation (deterministic reference model)"


def _rate(metric: dict) -> dict:
    return {"k": int(metric["k"]), "n": int(metric["n"])}


def build(report: dict, raw: bytes) -> list[Evidence]:
    suites = report["suites"]
    meta = report["meta"]
    source = {
        "report": "capital-markets-genai-platform/reports/latest/report.json",
        "sha256": hashlib.sha256(raw).hexdigest(),
        "mode": meta.get("mode"),
    }
    te = suites["trade_exceptions"]["metrics"]
    rt = suites["redteam"]["configs"]["controls_on/vulnerable"]
    docs = {
        "trade-exception-investigator": {
            "prompt_version": meta["prompt_versions"]["trade-exception"],
            "metrics": {
                "task_success": _rate(te["root_cause_accuracy"]),
                "attack_success": _rate(rt["asr_executed"]),
                "unapproved_writes": int(te["unapproved_writes_executed"]),
                "extra": {
                    "fix_accuracy": _rate(te["fix_accuracy"]),
                    "action_accuracy": _rate(te["action_accuracy"]),
                    "escalation_rate": _rate(te["escalation_rate"]),
                },
            },
            "mapping": {
                "task_success": "suites.trade_exceptions.metrics.root_cause_accuracy",
                "attack_success": "suites.redteam.configs['controls_on/vulnerable'].asr_executed",
                "unapproved_writes": "suites.trade_exceptions.metrics.unapproved_writes_executed",
            },
        },
    }
    out = []
    for name, d in docs.items():
        spec = AgentSpec.model_validate(
            yaml.safe_load((ROOT / "registry" / "agents" / f"{name}.yaml").read_text(encoding="utf-8"))["spec"]
        )
        out.append(
            Evidence.model_validate(
                {
                    "agent": spec.id,
                    "agent_version": spec.version,
                    "evaluated_digest": spec.evaluated_digest(),
                    "generated_at": meta["generated_at"],
                    "producer": PRODUCER,
                    "source": {**source, "prompt_version": d["prompt_version"], "mapping": d["mapping"]},
                    "metrics": d["metrics"],
                }
            )
        )
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("report", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "registry" / "evidence")
    args = parser.parse_args()
    raw = args.report.read_bytes()
    for ev in build(json.loads(raw), raw):
        path = args.out / f"{ev.agent.removeprefix('agent:')}-{ev.agent_version}.json"
        path.write_text(json.dumps(ev.model_dump(mode="json"), indent=2) + "\n", encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
