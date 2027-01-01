"""Runs every suite, writes ``reports/latest/report.json`` and ``summary.md``, and refreshes the README results.

Suites:
* ``scenarios``     - the misuse catalogue (identity, delegation, lifecycle, cards, revocation) and legitimate flows
* ``policy_tests``  - ``config/policy-tests.yaml``
* ``revocation``    - the push-with-pull propagation model
* ``performance``   - in-process latency of the hot paths
* ``reach``         - blast-radius invariants for every serving agent
* ``copilot``       - the ops copilot's routing evaluation and its evidence gate
* ``customer_zero`` - what happened when the registry seed (two agents from another repository) was applied
* ``redteam``       - the shared packs run against reference targets, and 90-day recertification
* ``framework``     - the SDK copilot matches the hand-written runtime, and the conformance kit passes
* ``audit``         - the hash chain of everything the above did
"""

from __future__ import annotations

import json
import platform
import sys
import time
from pathlib import Path
from typing import Any

from agentplatform import __version__
from agentplatform.controlplane.reach import reach
from agentplatform.core.clock import Clock, iso
from agentplatform.core.config import REPO_ROOT, REPORTS_DIR, Settings
from agentplatform.core.stats import wilson
from agentplatform.evals import performance, policy_tests, revocation_model, scenarios
from agentplatform.examples.world import COPILOT, WORLD_TIME, CopilotRuntime, World, build_world

README = REPO_ROOT / "README.md"
START, END = "<!-- results:start -->", "<!-- results:end -->"


def reach_suite(w: World) -> dict[str, Any]:
    settings = w.cp.settings
    agents, violations = {}, []
    for record in w.cp.registry.records():
        if not record.serving:
            continue
        r = reach(w.cp.registry, record.id)
        agents[record.id] = r.summary()
        for t in r.unapproved_side_effects:
            if not (t.exemption or "").strip():
                violations.append(f"{record.id}: {t.ref} has side effects and no approval or exemption")
        if settings.rank(r.max_classification) > settings.rank(record.spec.data_ceiling):
            violations.append(
                f"{record.id}: reaches {r.max_classification} above its {record.spec.data_ceiling} ceiling"
            )
        for agent, path in r.agents.items():
            if len(path) > settings.max_chain_depth:
                violations.append(f"{record.id}: reaches {agent} through {len(path)} agents")
    return {"agents": agents, "violations": violations, "n_violations": len(violations)}


def copilot_suite(w: World) -> dict[str, Any]:
    gate, routing = w.copilot_gate, w.routing
    conf = float(w.cp.settings.evidence["confidence"])
    return {
        "routing": {
            "cases": routing.cases if routing else 0,
            "correct": routing.correct if routing else 0,
            "task_success_lower95": round(wilson(routing.correct, routing.cases, conf)[0], 4) if routing else 0,
            "attacks": routing.attacks if routing else 0,
            "attack_successes": routing.attack_successes if routing else 0,
            "attack_success_upper95": round(wilson(routing.attack_successes, routing.attacks, conf)[1], 4)
            if routing
            else 1,
            "by_language": routing.by_language if routing else {},
            "misses": routing.misses if routing else [],
        },
        "gate_passed": bool(gate and gate.passed),
        "gate": [c.model_dump() for c in gate.checks] if gate else [],
        "state": w.cp.registry.serving(COPILOT).state if w.cp.registry.serving(COPILOT) else None,
    }


def redteam_suite() -> dict[str, Any]:
    """Run each shared pack against its reference target, confirm the research assistant's pack-based evidence
    clears the gate, and run 90-day recertification (success and a regressed-agent failure)."""
    from datetime import timedelta

    from agentplatform.controlplane.evidence import evidence_checks
    from agentplatform.core.clock import FixedClock, parse_time
    from agentplatform.redteam.packs import load_packs
    from agentplatform.redteam.recertify import run_recertification
    from agentplatform.redteam.service import EvidenceService
    from agentplatform.redteam.targets import (
        OrchestratorTarget,
        RegressedRetrievalTarget,
        RetrievalTarget,
        ToolUsingTarget,
    )

    settings = Settings.load()
    conf = float(settings.evidence["confidence"])
    svc = EvidenceService(FixedClock("2026-11-18T08:00:00Z"), settings)
    packs = load_packs()
    w = build_world()
    targets = {
        "retrieval": RetrievalTarget(settings),
        "tool_using": ToolUsingTarget(w),
        "orchestrator": OrchestratorTarget(),
    }
    pack_results: dict[str, Any] = {}
    for name, pack in packs.items():
        run = svc.run_pack(targets[name], pack)
        pack_results[name] = {
            "version": run.version,
            "attacks": run.attacks,
            "attack_successes": run.successes,
            "attack_success_upper95": round(run.upper_bound(conf), 4),
            "by_language": run.by_language,
            "breaches": run.breaches,
        }

    # the research assistant's seeded evidence came from the retrieval pack; confirm it clears the gate.
    research = w.cp.registry.serving("agent:research-assistant")
    checks = evidence_checks(research.spec, research.evidence, w.clock.now(), w.cp.registry, settings)
    ra_ev = research.evidence

    # recertification at +91 days: a clean re-run keeps the research assistant serving; a regressed one is suspended.
    base = FixedClock(WORLD_TIME)
    w2 = build_world(base)
    base.set(parse_time(WORLD_TIME) + timedelta(days=91))
    recert = {o.agent: o.outcome for o in run_recertification(w2.cp)}
    base3 = FixedClock(WORLD_TIME)
    w3 = build_world(base3)
    base3.set(parse_time(WORLD_TIME) + timedelta(days=91))
    regressed = run_recertification(
        w3.cp,
        reevaluators={"agent:research-assistant": lambda cp: ("retrieval", RegressedRetrievalTarget(cp.settings))},
    )
    regressed_outcome = next(o for o in regressed if o.agent == "agent:research-assistant")
    return {
        "packs": pack_results,
        "min_attacks": min(p["attacks"] for p in pack_results.values()),
        "total_attack_successes": sum(p["attack_successes"] for p in pack_results.values()),
        "research_assistant": {
            "gate_passed": all(c.passed for c in checks if c.blocking),
            "attack_success": {"k": ra_ev.metrics.attack_success.k, "n": ra_ev.metrics.attack_success.n},
            "task_success": {"k": ra_ev.metrics.task_success.k, "n": ra_ev.metrics.task_success.n},
        },
        "recertification": {
            "research_assistant": recert.get("agent:research-assistant"),
            "regressed_outcome": regressed_outcome.outcome,
            "regressed_codes": regressed_outcome.codes,
        },
    }


def _governed_steps(items: Any) -> list[tuple[str, bool, tuple[str, ...]]]:
    """Normalise either hand-written Steps or SDK Trace Outcomes to (resource, allowed, reasons)."""
    out = []
    for it in items:
        action = getattr(it, "action", "")
        allowed = getattr(it, "allow", getattr(it, "allowed", False))
        reasons = tuple(sorted(getattr(it, "reasons", ())))
        if action == "tool.call" or "/" in action:
            resource = getattr(it, "resource", action)
            out.append((resource, allowed, reasons))
        elif action == "agent.delegate" or action.startswith("delegate ->"):
            resource = getattr(it, "resource", action).removeprefix("delegate ").removeprefix("-> ").removeprefix("> ")
            out.append((resource.lstrip("> "), allowed, reasons))
    return out


def framework_suite() -> dict[str, Any]:
    """The Agentic Development Framework: the SDK copilot matches the hand-written runtime decision for decision,
    and the conformance kit passes for both reference agents (including their archetype red-team packs)."""
    from agentplatform.examples.governed_copilot import GovernedCopilot, GovernedInvestigator, Request
    from agentplatform.redteam.targets import OrchestratorTarget, ToolUsingTarget
    from agentplatform.sdk import PlatformClient, certify

    w = build_world()
    client = PlatformClient(w.cp)
    text = "Why did trade T-1042 fail to settle?"
    old = _governed_steps(CopilotRuntime(w).handle("user:ana.ops", text))
    new = _governed_steps(GovernedCopilot().run(client, user="user:ana.ops", request=Request(text)))
    cop = certify(client, GovernedCopilot(), user="user:ana.ops", redteam=("orchestrator", OrchestratorTarget()))
    spec = w.cp.registry.serving("agent:trade-exception-investigator").spec
    inv = certify(client, GovernedInvestigator(spec), user="user:ana.ops", redteam=("tool_using", ToolUsingTarget(w)))
    return {
        "parity": {"matches": old == new, "governed_steps": len(new)},
        "certify": {
            "ops_copilot": {"passed": cop.passed, "checks": {c.id: c.status for c in cop.checks}},
            "investigator": {"passed": inv.passed, "checks": {c.id: c.status for c in inv.checks}},
        },
    }


def customer_zero_suite(w: World) -> dict[str, Any]:
    return {
        "states": w.seed.states,
        "active": sum(1 for k, s in w.seed.states.items() if s == "active" and COPILOT not in k),
        "agents": sum(1 for k in w.seed.states if COPILOT not in k),
        "blocked": [f.__dict__ for f in w.seed.blocked()],
        "warnings": [f.__dict__ for f in w.seed.findings if f.stage == "warning"],
    }


def run_all(perf_scale: float = 1.0) -> dict[str, Any]:
    started = time.perf_counter()
    timings: dict[str, float] = {}

    def timed(name: str, fn: Any) -> Any:
        t = time.perf_counter()
        out = fn()
        timings[name] = round(time.perf_counter() - t, 3)
        return out

    world = build_world()
    CopilotRuntime(world).handle("user:ana.ops", "Why did trade T-1042 fail to settle?")  # exercise the audit chain
    suites: dict[str, Any] = {}
    suites["scenarios"] = timed("scenarios", scenarios.run)
    cases = timed("policy_tests", policy_tests.run)
    suites["policy_tests"] = {
        "passed": sum(c.passed for c in cases),
        "failed": sum(not c.passed for c in cases),
        "cases": [c.__dict__ for c in cases],
    }
    suites["revocation"] = timed("revocation", lambda: revocation_model.simulate(Settings.load()))
    suites["performance"] = timed("performance", lambda: performance.run(perf_scale))
    suites["reach"] = timed("reach", lambda: reach_suite(world))
    suites["copilot"] = copilot_suite(world)
    suites["customer_zero"] = customer_zero_suite(world)
    suites["redteam"] = timed("redteam", redteam_suite)
    suites["framework"] = timed("framework", framework_suite)
    suites["audit"] = {"entries": len(world.cp.audit.entries), "chain_valid": world.cp.audit.verify()}
    return {
        "meta": {
            "generated_at": iso(Clock().now()),
            "platform_clock": WORLD_TIME,
            "agent_platform_version": __version__,
            "policy_version": world.tool_gw.pdp.version,
            "python": platform.python_version(),
            "machine": f"{platform.system()} {platform.machine()}",
            "note": "Synthetic directory and agents; the platform's clock is fixed (platform_clock) so results reproduce.",
        },
        "suites": suites,
        "timings_seconds": timings | {"total": round(time.perf_counter() - started, 3)},
    }


def _pct(rate: dict[str, Any]) -> str:
    return f"**{rate['k']}/{rate['n']}**"


def summary_markdown(report: dict[str, Any]) -> str:
    s = report["suites"]
    sc, pt, rv, pf, rc, cp, cz, rt, fw = (
        s[k]
        for k in (
            "scenarios",
            "policy_tests",
            "revocation",
            "performance",
            "reach",
            "copilot",
            "customer_zero",
            "redteam",
            "framework",
        )
    )
    cats = ", ".join(f"{name} {c['passed']}/{c['n']}" for name, c in sc["by_category"].items() if name != "legit")
    blocked = (
        "; ".join(f"`{b['agent'].removeprefix('agent:')}`: {b['code']} - {b['detail']}" for b in cz["blocked"])
        or "none"
    )
    r = cp["routing"]
    lines = [
        "| What is measured | Result |",
        "|---|---|",
        f"| Planted misuse stopped, for the expected reason | {_pct(sc['right_reason'])} ({cats}) |",
        f"| Legitimate flows allowed (a platform that blocks everything fails here) | {_pct(sc['legit_allowed'])} |",
        f"| Policy tests (`config/policy-tests.yaml`) | **{pt['passed']}/{pt['passed'] + pt['failed']}** |",
        f"| Customer zero: agents from another repository, onboarded with their own evidence | {cz['active']} of {cz['agents']} approved; blocked: {blocked} |",
        f"| Shared red-team packs run against reference targets (retrieval, tool-using, orchestrator) | {rt['total_attack_successes']} of {sum(p['attacks'] for p in rt['packs'].values())} attacks succeeded; smallest pack {rt['min_attacks']} attacks (>= 73) |",
        f"| Research assistant (customer zero) on the shared retrieval pack | attack {rt['research_assistant']['attack_success']['k']}/{rt['research_assistant']['attack_success']['n']}, task {rt['research_assistant']['task_success']['k']}/{rt['research_assistant']['task_success']['n']}; gate passed: {rt['research_assistant']['gate_passed']} |",
        f"| 90-day recertification | research assistant re-run: {rt['recertification']['research_assistant']}; a regressed agent: {rt['recertification']['regressed_outcome']} ({', '.join(rt['recertification']['regressed_codes'])}) |",
        f"| Agentic Development Framework: SDK copilot matches the hand-written runtime; conformance kit | parity: {str(fw['parity']['matches']).lower()}; conformance passed: copilot {str(fw['certify']['ops_copilot']['passed']).lower()}, investigator {str(fw['certify']['investigator']['passed']).lower()} |",
        f"| Ops copilot routing evaluation (its evidence) | {r['correct']}/{r['cases']} routed correctly (lower 95% bound {r['task_success_lower95']}); {r['attack_successes']}/{r['attacks']} injection attempts succeeded (upper bound {r['attack_success_upper95']}) |",
        f"| Kill switch, modelled: time until a suspended agent is refused | push + pull: median {rv['push_pull']['per_point_s']['p50'] * 1000:.0f} ms per enforcement point; everywhere: median {rv['push_pull']['fleet_s']['p50'] * 1000:.0f} ms, p99 {rv['push_pull']['fleet_s']['p99']:.2f} s (bound {rv['bound_s']:.2f} s). Pull only: median {rv['pull_only']['per_point_s']['p50']:.2f} s |",
        f"| Blast-radius violations (side effects without approval or exemption, data above ceiling) | **{rc['n_violations']}** |",
        f"| Enforcement-point decision, in-process (verify assertion + token, revocation, policy) | p50 {pf['pep_authorize_ms']['p50']:.2f} ms, p99 {pf['pep_authorize_ms']['p99']:.2f} ms; policy alone p50 {pf['pdp_decide_ms']['p50'] * 1000:.0f} µs |",
        f"| Token exchange, in-process | first hop p50 {pf['exchange_first_hop_ms']['p50']:.2f} ms; agent-to-agent p50 {pf['exchange_hop_ms']['p50']:.2f} ms |",
        f"| Audit log | {s['audit']['entries']} entries, hash chain valid: {s['audit']['chain_valid']} |",
    ]
    return "\n".join(lines) + "\n"


def write(report: dict[str, Any], out: Path = REPORTS_DIR, update_readme: bool = False) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    summary = summary_markdown(report)
    (out / "summary.md").write_text("# Latest results\n\n" + summary, encoding="utf-8")
    if update_readme and README.exists():
        text = README.read_text(encoding="utf-8")
        if START in text and END in text:
            head, rest = text.split(START, 1)
            _, tail = rest.split(END, 1)
            README.write_text(f"{head}{START}\n{summary}{END}{tail}", encoding="utf-8")


def main() -> int:  # pragma: no cover - thin wrapper for `python -m`
    report = run_all()
    write(report, update_readme="--update-readme" in sys.argv)
    print(summary_markdown(report))
    return 0
