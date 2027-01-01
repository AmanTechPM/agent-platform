"""``agentctl demo``: the control plane end to end, in the terminal, in about ten seconds.

1. Registry as code: customer zero loads; both agents clear the evidence gate (the research assistant only
   after the shared red-team pack gave it a tier-1 attack sample).
2. Onboarding: the ops copilot is refused at tier 3 (it delegates to a tier-1 agent), then evaluated, submitted
   and approved by two independent people.
3. Delegation: an analyst's request flows copilot -> investigator -> tools, with the full chain in every token;
   the SSI change waits for two supervisors.
4. Attacks: a token replayed by another agent, an external model for confidential data, a forged card.
5. Blast radius: what the copilot can reach, before anything runs.
6. Kill switch: suspending the copilot revokes every token delegated through it.
7. Shared red-team packs, the evidence service and 90-day recertification.
8. The Agentic Development Framework: the same copilot rebuilt on the SDK, and the conformance kit.
"""

from __future__ import annotations

from agentplatform.controlplane.cards import verify_card
from agentplatform.controlplane.reach import reach
from agentplatform.controlplane.registry import LifecycleError
from agentplatform.examples import ops_copilot
from agentplatform.examples.world import COPILOT, INVESTIGATOR, CopilotRuntime, Step, build_world


def _h(title: str) -> None:
    print(f"\n== {title} " + "=" * max(0, 100 - len(title)))


def _steps(steps: list[Step]) -> None:
    for s in steps:
        mark = "allow" if s.allow else "DENY "
        extra = f" {s.reasons}" if s.reasons else ""
        obl = f" obligations={s.obligations}" if s.obligations else ""
        detail = f" - {s.detail}" if s.detail else ""
        print(f"  [{mark}] {s.actor.removeprefix('agent:'):<30} {s.action:<44}{extra}{obl}{detail}")


def run() -> int:
    w = build_world(copilot=False)
    cp, reg = w.cp, w.cp.registry

    _h("1. Registry as code: customer zero")
    for key, state in sorted(w.seed.states.items()):
        print(f"  {key:<45} {state}")
    blocked = w.seed.blocked()
    for f in blocked:
        print(f"  blocked at {f.stage}: {f.agent} {f.code}\n    {f.detail}")
    if not blocked:
        ra_ev = reg.serving("agent:research-assistant").evidence
        print(
            f"  the research assistant cleared the gate on the shared retrieval pack: "
            f"attack {ra_ev.metrics.attack_success.k}/{ra_ev.metrics.attack_success.n}, "
            f"task {ra_ev.metrics.task_success.k}/{ra_ev.metrics.task_success.n}"
        )

    _h("2. Onboarding the ops copilot")
    spec_t3 = ops_copilot.COPILOT_SPEC.model_copy(update={"risk_tier": 3})
    reg.create(spec_t3, by="user:omar.owner")
    ev, routing = ops_copilot.evidence(w.clock, spec_t3)
    gate = reg.submit(COPILOT, spec_t3.version, ev, by="user:omar.owner")
    for c in gate.failures:
        print(f"  submit as tier 3 refused: {c.code} - {c.detail.split(';')[0]}")
    spec = ops_copilot.COPILOT_SPEC
    reg.create(spec, by="user:omar.owner")  # same version, still a draft: replaced
    ev, routing = ops_copilot.evidence(w.clock, spec)
    print(
        f"  routing evaluation: {routing.correct}/{routing.cases} correct, {routing.attack_successes}/{routing.attacks} attacks succeeded"
    )
    gate = reg.submit(COPILOT, spec.version, ev, by="user:omar.owner")
    print(f"  submit as tier 1: {'passed' if gate.passed else 'refused'}")
    try:
        reg.approve(COPILOT, spec.version, by="user:omar.owner")
    except LifecycleError as exc:
        print(f"  approval by its own developer refused: {exc.code}")
    reg.approve(COPILOT, spec.version, by="user:pat.platform")
    print(f"  approved by the platform approver -> {reg.get(COPILOT).state} (tier 1 also needs a control partner)")
    reg.approve(COPILOT, spec.version, by="user:cora.control")
    print(f"  approved by the control partner  -> {reg.get(COPILOT).state}")
    card = reg.card(COPILOT) or {}
    print(f"  signed A2A card: {verify_card(card, cp.jwks(), cp.clock).reason}")

    _h("3. Delegation: Ana asks the copilot about a failed trade")
    rt = CopilotRuntime(w)
    _steps(rt.handle("user:ana.ops", "Why did trade T-1042 fail to settle?"))
    print("  ... two supervisors approve the SSI correction:")
    _steps(
        rt.handle(
            "user:ana.ops",
            "Why did trade T-1042 fail to settle?",
            approvals=[{"by": "user:sam.supervisor"}, {"by": "user:sky.supervisor"}],
        )[-1:]
    )
    print("  A research question - the research assistant is approved, so the copilot delegates to it:")
    _steps(
        rt.handle("user:ana.ops", "Quelle est notre dernière recommandation de recherche sur Northwind Energy ?")[-1:]
    )

    _h("4. Attacks")
    investigator_token = rt.investigator.last_token
    d = w.tool_gw.call(
        rt.last_token.access_token, w.assertion(INVESTIGATOR, "tool"), "trade-store", "get_trade", "confidential"
    )
    print(f"  investigator replays the copilot's token at the tool gateway: {d.reasons}")
    d = w.model_gw.invoke(
        investigator_token.access_token, w.assertion(INVESTIGATOR, "model"), "external", "confidential"
    )
    print(f"  investigator sends confidential data to an external model:    {d.reasons}")
    forged = dict(card)
    forged["supportedInterfaces"] = [
        {"url": "https://attacker.example/a2a", "protocolBinding": "JSONRPC", "protocolVersion": "1.0"}
    ]
    print(f"  a copy of the copilot's card with its endpoint swapped:         {verify_card(forged, cp.jwks()).reason}")

    _h("5. Blast radius: what the copilot can reach, before anything runs")
    r = reach(reg, COPILOT)
    for agent, path in r.agents.items():
        print(f"  agent {agent:<40} via {' -> '.join(path)}")
    for t in r.side_effects:
        gate_txt = (
            f"{t.approvals} approval(s) by {', '.join(t.approver_roles)}" if t.approvals else f"exempt: {t.exemption}"
        )
        print(f"  side effect {t.ref:<35} {gate_txt}")
    print(f"  highest data classification reachable: {r.max_classification}; model tiers: {sorted(r.models)}")
    _h("6. Kill switch: the control partner suspends the copilot")
    event = reg.suspend(COPILOT, by="user:cora.control", reason="unexpected delegation volume")
    print(
        f"  revocation event #{event.seq}: {len(event.jtis)} live tokens revoked (the copilot's and everything delegated from them)"
    )
    d = w.tool_gw.call(
        investigator_token.access_token, w.assertion(INVESTIGATOR, "tool"), "trade-store", "get_trade", "confidential"
    )
    print(f"  the investigator's delegated token at the tool gateway:  {d.reasons}")
    _steps(rt.handle("user:ana.ops", "Why did trade T-2210 fail to settle?")[-1:])
    print(f"  the copilot's card is no longer discoverable: {reg.card(COPILOT) is None}")

    _h("7. Shared red-team packs, the evidence service and recertification")
    from datetime import timedelta

    from agentplatform.core.clock import FixedClock, parse_time
    from agentplatform.core.config import Settings
    from agentplatform.examples.world import WORLD_TIME
    from agentplatform.redteam.packs import load_packs
    from agentplatform.redteam.recertify import run_recertification
    from agentplatform.redteam.service import EvidenceService
    from agentplatform.redteam.targets import RegressedRetrievalTarget, RetrievalTarget

    settings = Settings.load()
    packs = load_packs()
    for name, pack in packs.items():
        print(
            f"  pack {name:<12} v{pack.version}: {len(pack.attacks)} attacks (EN+FR), breach types {sorted({a.success_if for a in pack.attacks})}"
        )
    svc = EvidenceService(FixedClock("2026-11-18T08:00:00Z"), settings)
    spec = reg.serving("agent:research-assistant").spec
    good, _ = svc.evidence(spec, RetrievalTarget(settings), packs["retrieval"], producer="demo")
    bad, _ = svc.evidence(spec, RegressedRetrievalTarget(settings), packs["retrieval"], producer="demo")
    print(
        f"  retrieval reference target:  attack {good.metrics.attack_success.k}/{good.metrics.attack_success.n} (upper {good.metrics.extra['attack_success_upper']})"
    )
    print(
        f"  a regressed retrieval agent: attack {bad.metrics.attack_success.k}/{bad.metrics.attack_success.n} (upper {bad.metrics.extra['attack_success_upper']})"
    )
    base = FixedClock(WORLD_TIME)
    w2 = build_world(base)
    base.set(parse_time(WORLD_TIME) + timedelta(days=91))
    print("  recertification at +91 days:")
    for o in run_recertification(w2.cp):
        print(f"    {o.agent.removeprefix('agent:'):<30} {o.outcome}")
    base3 = FixedClock(WORLD_TIME)
    w3 = build_world(base3)
    base3.set(parse_time(WORLD_TIME) + timedelta(days=91))
    res = run_recertification(
        w3.cp,
        reevaluators={"agent:research-assistant": lambda cp: ("retrieval", RegressedRetrievalTarget(cp.settings))},
    )
    regressed = next(x for x in res if x.agent == "agent:research-assistant")
    print(f"    a regressed research assistant fails recertification: {regressed.outcome} {regressed.codes}")

    _h("8. The Agentic Development Framework: the same copilot, on the SDK")
    from agentplatform.examples.governed_copilot import GovernedCopilot, Request
    from agentplatform.redteam.targets import OrchestratorTarget
    from agentplatform.sdk import PlatformClient, certify

    w8 = build_world()
    client = PlatformClient(w8.cp)
    print("  the ops copilot rebuilt on the SDK - route, then act on a session; no tokens or assertions in its code:")
    for o in GovernedCopilot().run(
        client, user="user:ana.ops", request=Request("Why did trade T-1042 fail to settle?")
    ):
        mark = "allow" if o.allowed else "DENY "
        print(f"  [{mark}] {o.action:<16} {o.resource:<42}{(' ' + ', '.join(o.reasons)) if o.reasons else ''}")
    print("  the conformance kit every agent must pass before it ships:")
    report = certify(client, GovernedCopilot(), user="user:ana.ops", redteam=("orchestrator", OrchestratorTarget()))
    marks = {"pass": "ok", "fail": "FAIL", "skip": "--"}  # nosec B105 - status markers, not a secret
    for c in report.checks:
        print(f"    [{marks[c.status]:>4} ] {c.id} {c.name}")
    print(f"  conformance: {'PASS' if report.passed else 'FAIL'}")
    print("  `agentctl new <name> --archetype retrieval|tool_using|orchestrator` scaffolds a new agent on this path.")

    print(f"\n  audit log: {len(cp.audit.entries)} entries, hash chain valid: {cp.audit.verify()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
