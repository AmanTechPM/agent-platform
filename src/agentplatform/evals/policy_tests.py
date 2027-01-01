"""Runs ``config/policy-tests.yaml`` against a freshly built platform."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agentplatform.controlplane.sts import ExchangeError, IssuedToken
from agentplatform.core.config import CONFIG_DIR, load_yaml
from agentplatform.examples.world import World, build_world

PATH = CONFIG_DIR / "policy-tests.yaml"


@dataclass
class CaseResult:
    name: str
    passed: bool
    expected: str
    got: str
    reasons: list[str] = field(default_factory=list)
    monitored: list[str] = field(default_factory=list)


def default_scopes(world: World, agent_id: str) -> list[str]:
    record = world.cp.registry.serving(agent_id) or world.cp.registry.latest(agent_id)
    if record is None:
        return []
    spec = record.spec
    return (
        [f"tools:{t}" for t in spec.tools]
        + [f"models:{m}" for m in spec.models]
        + [f"agents:{a.removeprefix('agent:')}/invoke" for a in spec.delegates_to]
    )


def _tokens(world: World, case: dict[str, Any]) -> IssuedToken:
    token: IssuedToken | None = None
    for agent in case["chain"]:
        scopes = case.get("scopes", {}).get(agent) or default_scopes(world, agent)
        token = world.first_hop(case["user"], agent, scopes) if token is None else world.hop(token, agent, scopes)
    if token is None:
        raise ValueError(f"{case['name']}: empty chain")
    return token


def run_case(world: World, case: dict[str, Any]) -> CaseResult:
    name = case["name"]
    for agent_id in case.get("suspend", []):  # optional setup: take an agent out of service first
        world.cp.registry.suspend(agent_id, by="user:cora.control", reason="policy-test setup")
    try:
        token = _tokens(world, case)
    except ExchangeError as exc:
        want = case.get("expect_exchange_error")
        return CaseResult(
            name, want == exc.code, f"exchange error {want}" if want else "a token", f"exchange error {exc.code}"
        )
    if "expect_exchange_error" in case:
        return CaseResult(name, False, f"exchange error {case['expect_exchange_error']}", "a token")
    call = case["call"]
    caller = call.get("caller", case["chain"][-1])
    kind = call["gateway"]
    gw = {"tool": world.tool_gw, "model": world.model_gw, "agent": world.agent_gw}[kind]
    action = {"tool": "tool.call", "model": "model.invoke", "agent": "agent.delegate"}[kind]
    d = gw.authorize(
        token=token.access_token,
        assertion=world.assertion(caller, kind),
        action=action,
        resource={k: str(v) for k, v in call["resource"].items()},
        data_classification=call.get("data", "internal"),
        approvals=[{"by": a} for a in call.get("approvals", [])],
        usage=call.get("usage"),
    )
    got = "allow" if d.allow else "deny"
    ok = got == case["expect"] and set(case.get("reasons", [])) <= set(d.reasons)
    ok = ok and set(case.get("monitored", [])) <= set(d.monitored)
    return CaseResult(
        name,
        ok,
        case["expect"] + (f" {case.get('reasons')}" if case.get("reasons") else ""),
        got,
        d.reasons,
        d.monitored,
    )


def run(path: Path = PATH) -> list[CaseResult]:
    cases = load_yaml(path)["cases"]
    results = []
    for case in cases:
        world = build_world()  # a fresh platform per case: no state leaks between cases
        results.append(run_case(world, case))
    return results
