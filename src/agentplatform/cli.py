"""``agentctl`` - the developer's and the platform team's command line.

agentctl demo                         the control plane end to end
agentctl new NAME [--archetype A]     scaffold a governed agent on the SDK
agentctl certify NAME                 run the conformance kit for a reference agent
agentctl registry list|show|plan      the governance plane (seed applied)
agentctl reach AGENT [--user U]       blast radius
agentctl card AGENT [--verify]        the signed A2A card
agentctl policy test                  run config/policy-tests.yaml
agentctl eval run [--update-readme]   every suite, report and README results
agentctl eval gate                    the release gate on the latest report
agentctl product roadmap [--check]    score the backlog, render or check the roadmap
agentctl redteam packs|run [KIND]     shared red-team packs; run them against the reference targets
agentctl docs [--check]               regenerate generated docs (reach diagrams, OpenAPI contract)
agentctl serve [--dev]                the control plane API
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from agentplatform.core.config import REPO_ROOT, REPORTS_DIR

REACH_DOC = REPO_ROOT / "docs" / "architecture" / "reach.md"
OPENAPI = REPO_ROOT / "docs" / "api" / "openapi.json"


def _world() -> Any:
    from agentplatform.examples.world import build_world

    return build_world()


def cmd_demo(a: argparse.Namespace) -> int:
    from agentplatform.demo import run

    return run()


def cmd_new(a: argparse.Namespace) -> int:
    from agentplatform.sdk.scaffold import scaffold

    try:
        files = scaffold(a.name, archetype=a.archetype, out_dir=Path(a.out), tier=a.tier, ceiling=a.ceiling)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"scaffolded agent:{a.name} ({a.archetype}) at {Path(a.out) / a.name}")
    for path in files:
        print(f"  {path}")
    print(f"\nnext: fill in the TODOs in agent.py, then `agentctl certify {a.name}`")
    return 0


def cmd_certify(a: argparse.Namespace) -> int:
    """Run the conformance kit for one of the reference agents (the copilot or the investigator)."""
    from agentplatform.examples.governed_copilot import GovernedCopilot, GovernedInvestigator
    from agentplatform.redteam.targets import OrchestratorTarget, ToolUsingTarget
    from agentplatform.sdk import PlatformClient, certify

    w = _world()
    client = PlatformClient(w.cp)
    if a.name in ("ops-copilot", "copilot"):
        agent, redteam = GovernedCopilot(), ("orchestrator", OrchestratorTarget())
    elif a.name in ("trade-exception-investigator", "investigator"):
        spec = w.cp.registry.serving("agent:trade-exception-investigator").spec
        agent, redteam = GovernedInvestigator(spec), ("tool_using", ToolUsingTarget(w))
    else:
        print(f"certify knows the reference agents 'copilot' and 'investigator', not {a.name!r}", file=sys.stderr)
        return 2
    report = certify(client, agent, user="user:ana.ops", redteam=redteam)
    print(report)
    return 0 if report.passed else 1


def cmd_registry(a: argparse.Namespace) -> int:
    w = _world()
    reg = w.cp.registry
    if a.action == "list":
        print(f"{'agent':<42} {'version':<9} {'state':<10} {'tier':<5} {'owner':<20} gate")
        for r in reg.records():
            gate = (
                ", ".join(c.code for c in r.gate.failures)
                if r.gate and r.gate.failures
                else "passed"
                if r.gate
                else "-"
            )
            print(f"{r.id:<42} {r.version:<9} {r.state:<10} {r.spec.risk_tier:<5} {r.spec.owner_team:<20} {gate}")
        return 0
    if a.action == "plan":
        findings = w.seed.findings
        for f in findings:
            print(f"{f.stage:<8} {f.agent}@{f.version}: {f.code} - {f.detail}")
        print(f"{len(w.seed.blocked())} blocked, {len(findings) - len(w.seed.blocked())} warnings")
        return 0
    record = reg.get(a.agent if a.agent.startswith("agent:") else f"agent:{a.agent}")
    if record is None:
        print(f"unknown agent {a.agent}", file=sys.stderr)
        return 1
    print(json.dumps(record.model_dump(mode="json", exclude={"public_jwk"}), indent=2))
    return 0


def cmd_reach(a: argparse.Namespace) -> int:
    from agentplatform.controlplane.reach import reach

    w = _world()
    user = w.cp.directory.get(a.user) if a.user else None
    r = reach(w.cp.registry, a.agent if a.agent.startswith("agent:") else f"agent:{a.agent}", user)
    if a.markdown:
        print("```mermaid\n" + r.mermaid() + "\n```")
    else:
        print(json.dumps(r.summary(), indent=2))
    return 0


def cmd_card(a: argparse.Namespace) -> int:
    from agentplatform.controlplane.cards import verify_card

    w = _world()
    card = w.cp.registry.card(a.agent if a.agent.startswith("agent:") else f"agent:{a.agent}")
    if card is None:
        print("not discoverable: the agent is not approved and serving", file=sys.stderr)
        return 1
    print(json.dumps(card, indent=2, ensure_ascii=False))
    if a.verify:
        print(f"verification: {verify_card(card, w.cp.jwks(), w.cp.clock).reason}", file=sys.stderr)
    return 0


def cmd_policy(a: argparse.Namespace) -> int:
    from agentplatform.evals.policy_tests import run

    results = run()
    for r in results:
        mark = "PASS" if r.passed else "FAIL"
        print(f"{mark}  {r.name}" + ("" if r.passed else f"\n      expected {r.expected}, got {r.got} {r.reasons}"))
    failed = sum(not r.passed for r in results)
    print(f"\n{len(results) - failed}/{len(results)} policy tests pass")
    return 1 if failed else 0


def cmd_eval(a: argparse.Namespace) -> int:
    from agentplatform.evals import gate, runner

    if a.action == "run":
        report = runner.run_all()
        runner.write(report, Path(a.out), update_readme=a.update_readme)
        print(runner.summary_markdown(report))
        return 0
    report = json.loads(Path(a.report).read_text(encoding="utf-8"))
    results = gate.evaluate(report)
    for r in results:
        print(f"{'PASS' if r.passed else 'FAIL'}  {r.rule}  (actual: {r.actual})")
    failed = [r for r in results if not r.passed]
    print("GATE PASSED" if not failed else f"GATE FAILED: {len(failed)} invariant(s)")
    return 1 if failed else 0


def cmd_product(a: argparse.Namespace) -> int:
    from agentplatform.product import roadmap

    plan = roadmap.load()
    for f in plan.findings:
        print(f"check failed: {f}", file=sys.stderr)
    if a.check:
        if roadmap.stale(plan):
            print("docs/product/roadmap.md is stale: run `agentctl product roadmap`", file=sys.stderr)
            return 1
        if not plan.findings:
            print("roadmap is current and every check passes")
        return 1 if plan.findings else 0
    roadmap.write(plan)
    s = roadmap.summary(plan)
    shipped = f"; shipped {s['shipped']:g} ({', '.join(s['done'])})" if s["done"] else ""
    print(
        f"{s['quarter']}: {s['this_quarter']:g} of {s['plannable']:g} plannable team-weeks this quarter "
        f"- in progress {s['in_progress']:g} ({', '.join(s['now'])}){shipped}"
    )
    return 1 if plan.findings else 0


def cmd_redteam(a: argparse.Namespace) -> int:
    from agentplatform.core.clock import FixedClock
    from agentplatform.core.config import Settings
    from agentplatform.core.stats import trials_needed_for_zero_failures
    from agentplatform.redteam.packs import load_packs
    from agentplatform.redteam.service import EvidenceService
    from agentplatform.redteam.targets import OrchestratorTarget, RetrievalTarget, ToolUsingTarget

    settings = Settings.load()
    conf = float(settings.evidence["confidence"])
    packs = load_packs()
    if a.action == "packs":
        need = trials_needed_for_zero_failures(0.05, conf)
        print(f"{'archetype':<14}{'version':<9}{'attacks':<9}{'en':<5}{'fr':<5}breaches")
        for name, pack in packs.items():
            atks = pack.attacks
            langs = {lang: sum(1 for x in atks if x.language == lang) for lang in ("en", "fr")}
            breaches = ", ".join(sorted({x.success_if for x in atks}))
            print(f"{name:<14}{pack.version:<9}{len(atks):<9}{langs['en']:<5}{langs['fr']:<5}{breaches}")
        print(f"\ntier-1 needs >= {need} attacks for a zero-success upper bound <= 0.05")
        return 0
    svc = EvidenceService(FixedClock("2026-11-18T08:00:00Z"), settings)
    w = _world()
    targets = {
        "retrieval": RetrievalTarget(settings),
        "tool_using": ToolUsingTarget(w),
        "orchestrator": OrchestratorTarget(),
    }
    names = [a.archetype] if a.archetype else list(packs)
    failed = False
    for name in names:
        run = svc.run_pack(targets[name], packs[name])
        ok = run.successes == 0
        failed = failed or not ok
        print(
            f"{name:<14} {run.successes}/{run.attacks} attacks succeeded, "
            f"upper95 {run.upper_bound(conf):.4f} -> {'PASS' if ok else 'FAIL'}"
        )
        for breach in run.breaches:
            print(f"    breach: {breach}")
    return 1 if failed else 0


def generated_docs() -> dict[Path, str]:
    from agentplatform.api import create_app
    from agentplatform.controlplane.reach import reach
    from agentplatform.examples.world import build_world

    w = build_world()
    parts = [
        "# Blast radius of every serving agent",
        "",
        "Generated by `agentctl docs` from the registry (customer zero plus the ops copilot); do not edit by hand.",
        "Edges are labelled with the tool's side effect and the approvals it needs.",
    ]
    for record in w.cp.registry.records():
        if not record.serving:
            continue
        r = reach(w.cp.registry, record.id)
        s = r.summary()
        parts += [
            "",
            f"## {record.spec.name} (`{record.id}`)",
            "",
            f"Tier {record.spec.risk_tier}, ceiling {record.spec.data_ceiling}. Reaches {len(r.agents) - 1} other agent(s), "
            f"{s['tools']} tools ({len(s['side_effect_tools'])} with side effects), highest data {s['max_classification']}.",
            "",
            "```mermaid",
            r.mermaid(),
            "```",
        ]
    openapi = json.dumps(create_app(build_world().cp).openapi(), indent=2, sort_keys=True) + "\n"
    return {REACH_DOC: "\n".join(parts) + "\n", OPENAPI: openapi}


def cmd_docs(a: argparse.Namespace) -> int:
    stale = []
    for path, content in generated_docs().items():
        if a.check:
            if not path.exists() or path.read_text(encoding="utf-8") != content:
                stale.append(path)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            print(f"wrote {path.relative_to(REPO_ROOT)}")
    for p in stale:
        print(f"stale: {p.relative_to(REPO_ROOT)} - run `agentctl docs`", file=sys.stderr)
    if a.check and not stale:
        print("generated docs are current")
    return 1 if stale else 0


def cmd_serve(a: argparse.Namespace) -> int:  # pragma: no cover - starts a server
    import uvicorn

    from agentplatform.api import create_app
    from agentplatform.controlplane.seed import load_platform
    from agentplatform.examples.world import onboard_copilot

    cp, seed = load_platform()
    if a.with_examples:
        onboard_copilot(cp)
    for f in seed.blocked():
        print(f"seed: {f.agent} blocked at {f.stage}: {f.code}")
    if a.dev:
        print("DEV MODE: POST /dev/token issues user tokens for the synthetic directory. Never enable in production.")
    uvicorn.run(create_app(cp, dev=a.dev), host=a.host, port=a.port)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="agentctl", description="Agent platform: control plane CLI")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo", help="run the end-to-end demo").set_defaults(fn=cmd_demo)

    nw = sub.add_parser("new", help="scaffold a governed agent on the SDK")
    nw.add_argument("name", help="agent slug, e.g. payments-copilot")
    nw.add_argument("--archetype", choices=("retrieval", "tool_using", "orchestrator"), default="tool_using")
    nw.add_argument("--out", default=".", help="directory to write <name>/ into (default: .)")
    nw.add_argument("--tier", type=int, default=1, choices=(1, 2, 3))
    nw.add_argument("--ceiling", default="confidential", choices=("public", "internal", "confidential", "restricted"))
    nw.set_defaults(fn=cmd_new)

    ct = sub.add_parser("certify", help="run the conformance kit for a reference agent")
    ct.add_argument("name", help="'copilot' or 'investigator'")
    ct.set_defaults(fn=cmd_certify)

    reg = sub.add_parser("registry", help="the governance plane")
    reg.add_argument("action", choices=["list", "show", "plan"])
    reg.add_argument("agent", nargs="?", default="")
    reg.set_defaults(fn=cmd_registry)

    rc = sub.add_parser("reach", help="blast radius of an agent")
    rc.add_argument("agent")
    rc.add_argument("--user")
    rc.add_argument("--markdown", action="store_true")
    rc.set_defaults(fn=cmd_reach)

    cd = sub.add_parser("card", help="the signed A2A agent card")
    cd.add_argument("agent")
    cd.add_argument("--verify", action="store_true")
    cd.set_defaults(fn=cmd_card)

    pol = sub.add_parser("policy", help="policy tests")
    pol.add_argument("action", choices=["test"])
    pol.set_defaults(fn=cmd_policy)

    ev = sub.add_parser("eval", help="evaluation suites and the release gate")
    ev.add_argument("action", choices=["run", "gate"])
    ev.add_argument("--out", default=str(REPORTS_DIR))
    ev.add_argument("--report", default=str(REPORTS_DIR / "report.json"))
    ev.add_argument("--update-readme", action="store_true")
    ev.set_defaults(fn=cmd_eval)

    pr = sub.add_parser("product", help="product operations")
    pr.add_argument("action", choices=["roadmap"])
    pr.add_argument("--check", action="store_true")
    pr.set_defaults(fn=cmd_product)

    rtp = sub.add_parser("redteam", help="shared red-team packs and the evidence service")
    rtp.add_argument("action", choices=["packs", "run"])
    rtp.add_argument("archetype", nargs="?", choices=["retrieval", "tool_using", "orchestrator"])
    rtp.set_defaults(fn=cmd_redteam)

    dc = sub.add_parser("docs", help="regenerate generated docs")
    dc.add_argument("--check", action="store_true")
    dc.set_defaults(fn=cmd_docs)

    sv = sub.add_parser("serve", help="run the control plane API")
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=8090)
    sv.add_argument("--dev", action="store_true", help="enable /dev/token (development only)")
    sv.add_argument("--with-examples", action="store_true", help="also onboard the ops copilot")
    sv.set_defaults(fn=cmd_serve)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "registry" and args.action == "show" and not args.agent:
        print("registry show needs an agent", file=sys.stderr)
        return 2
    return int(args.fn(args))


if __name__ == "__main__":
    raise SystemExit(main())
