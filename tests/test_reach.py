from __future__ import annotations

import pytest

from agentplatform.controlplane.reach import reach
from tests.conftest import COPILOT, INVESTIGATOR


def test_copilot_reaches_the_investigator_and_its_side_effects(world):
    r = reach(world.cp.registry, COPILOT)
    assert r.agents[INVESTIGATOR] == (COPILOT, INVESTIGATOR)
    assert r.agents["agent:research-assistant"] == (
        COPILOT,
        "agent:research-assistant",
    )  # approved delegate, now active
    assert {t.ref for t in r.side_effects} == {
        "comms/escalate",
        "comms/send_counterparty_message",
        "ssi/update_trade_ssi",
        "trade-store/amend_internal_booking",
    }
    assert [t.ref for t in r.unapproved_side_effects] == ["comms/escalate"]
    assert r.max_classification == "confidential" and r.models == {
        "internal",
        "external",
    }  # external via the research assistant
    mermaid = r.mermaid()
    assert mermaid.startswith("flowchart LR") and "delegates" in mermaid and "exempt" in mermaid


def test_reach_for_a_user_is_narrowed_to_their_grants(world):
    rhea = world.cp.directory.get("user:rhea.research")
    r = reach(world.cp.registry, COPILOT, rhea)
    # rhea holds research grants but not the investigator's, so she reaches the research assistant, not the investigator
    assert list(r.agents) == [COPILOT, "agent:research-assistant"]
    assert [t.ref for t in r.tools] == [
        "research-index/compute_from_table",
        "research-index/get_chunk",
        "research-index/search_research",
    ]
    assert r.models == {"internal", "external"}
    assert r.summary()["user"] == "user:rhea.research"


def test_reach_respects_the_chain_depth(world):
    world.cp.settings.raw["delegation"]["max_chain_depth"] = 1
    try:
        assert list(reach(world.cp.registry, COPILOT).agents) == [COPILOT]
    finally:
        world.cp.settings.raw["delegation"]["max_chain_depth"] = 3


def test_unknown_agent():
    from agentplatform.examples.world import build_world

    with pytest.raises(KeyError):
        reach(build_world(copilot=False).cp.registry, "agent:nobody")
