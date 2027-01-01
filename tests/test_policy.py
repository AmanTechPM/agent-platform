from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from agentplatform.controlplane.policy import BuiltinPolicyEngine, DecisionRequest
from agentplatform.controlplane.revocation import RevocationCache
from agentplatform.evals.policy_tests import run, run_case
from tests.conftest import COPILOT, INVESTIGATOR


def test_every_policy_test_passes():
    results = run()
    assert results and all(r.passed for r in results), [r for r in results if not r.passed]


def test_a_wrong_expectation_fails(world):
    case = {
        "name": "deliberately wrong",
        "user": "user:ana.ops",
        "chain": [INVESTIGATOR],
        "call": {"gateway": "tool", "resource": {"server": "ssi", "tool": "update_trade_ssi"}, "data": "confidential"},
        "expect": "allow",
    }
    assert not run_case(world, case).passed
    assert not run_case(
        world, {**case, "chain": [COPILOT, INVESTIGATOR, COPILOT], "expect_exchange_error": "CHAIN_TOO_DEEP"}
    ).passed
    assert not run_case(world, {**case, "expect_exchange_error": "DELEGATION_CYCLE"}).passed


def _policy(tmp_path: Path, **changes) -> Path:
    raw = yaml.safe_load(Path("config/policy.yaml").read_text(encoding="utf-8"))
    raw.update(changes)
    path = tmp_path / "policy.yaml"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    "changes",
    [
        {"default": "allow"},
        {"rules": [{"id": "X", "name": "x", "actions": ["tool.call"], "check": "no_such_check"}]},
        {"rules": [{"id": "X", "name": "x", "actions": ["tool.call"], "check": "scope_covers", "mode": "maybe"}]},
        {"rules": [{"id": "X", "name": "x", "actions": ["file.delete"], "check": "scope_covers"}]},
    ],
)
def test_policy_file_is_validated(world, tmp_path, changes):
    with pytest.raises(ValueError):
        BuiltinPolicyEngine(
            world.cp.settings, world.cp.registry, RevocationCache(world.cp.revocations), _policy(tmp_path, **changes)
        )


def test_switching_a_rule_to_monitor_mode_turns_denials_into_records(world, chain, tmp_path):
    raw = yaml.safe_load(Path("config/policy.yaml").read_text(encoding="utf-8"))
    for rule in raw["rules"]:
        if rule["check"] == "approvals":
            rule["mode"] = "monitor"
    path = tmp_path / "policy.yaml"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    pdp = BuiltinPolicyEngine(world.cp.settings, world.cp.registry, RevocationCache(world.cp.revocations), path)
    _, inv = chain
    d = pdp.decide(
        DecisionRequest(
            "tool.call", inv.principal, INVESTIGATOR, {"server": "ssi", "tool": "update_trade_ssi"}, "confidential"
        )
    )
    assert d.allow and d.monitored == ["APPROVAL_REQUIRED"] and "P08" in d.rules


def test_unknown_action_is_denied(world, chain):
    _, inv = chain
    d = world.tool_gw.pdp.decide(DecisionRequest("file.delete", inv.principal, INVESTIGATOR, {}))  # type: ignore[arg-type]
    assert not d.allow and d.reasons == ["ACTION_UNKNOWN"]


def test_caller_context_obligation_for_filtering_servers(world):
    # the research assistant is active from the seed (customer zero), so no set-up is needed
    t = world.cp.tokens.exchange(
        subject_token=world.user_token("user:rhea.research"),
        actor_token=world.assertion("agent:research-assistant"),
        scope=["tools:research-index/search_research"],
    )
    d = world.tool_gw.call(
        t.access_token,
        world.assertion("agent:research-assistant", "tool"),
        "research-index",
        "search_research",
        "internal",
    )
    assert d.allow and d.obligations["caller_context"] == {"sub": "user:rhea.research", "ceiling": "internal"}


def test_deprecated_caller_gets_a_notice(world, chain):
    _, inv = chain
    world.cp.registry.get(INVESTIGATOR).state = "deprecated"
    d = world.tool_gw.call(
        inv.access_token, world.assertion(INVESTIGATOR, "tool"), "trade-store", "get_trade", "confidential"
    )
    assert d.allow and INVESTIGATOR in d.obligations["deprecation"]
