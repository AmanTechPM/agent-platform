from __future__ import annotations

import pytest

from agentplatform.examples.world import World, build_world

COPILOT = "agent:ops-copilot"
INVESTIGATOR = "agent:trade-exception-investigator"
RESEARCH = "agent:research-assistant"
COPILOT_SCOPES = [
    "agents:trade-exception-investigator/invoke",
    "models:internal",
    "tools:refdata/get_settlement_convention",
]
INVESTIGATOR_SCOPES = ["tools:trade-store/get_trade", "tools:ssi/update_trade_ssi", "models:internal"]


@pytest.fixture
def world() -> World:
    return build_world()


@pytest.fixture
def chain(world: World):
    copilot = world.first_hop("user:ana.ops", COPILOT, COPILOT_SCOPES)
    investigator = world.hop(copilot, INVESTIGATOR, INVESTIGATOR_SCOPES)
    return copilot, investigator
