from __future__ import annotations

from datetime import timedelta

import pytest

from agentplatform.controlplane.models import AgentSpec, Evidence, ServerRecord, ToolSpec
from agentplatform.controlplane.registry import LifecycleError
from agentplatform.examples import ops_copilot
from tests.conftest import COPILOT, INVESTIGATOR, RESEARCH


def test_customer_zero_seed(world):
    # Both customer-zero agents are active: the research assistant was blocked at E06 on its first submission
    # (nine attacks) until the shared retrieval red-team pack (B-04) gave it a tier-1 sample; see test_redteam.
    assert world.seed.states[f"{INVESTIGATOR}@1.3.0"] == "active"
    assert world.seed.states[f"{RESEARCH}@1.0.0"] == "active"
    assert world.seed.blocked() == []
    record = world.cp.registry.get(INVESTIGATOR)
    assert [a.role for a in record.approvals] == ["platform-approver", "control-partner"]
    assert record.public_jwk and record.public_jwk["crv"] == "Ed25519"
    research = world.cp.registry.get(RESEARCH)
    assert [a.role for a in research.approvals] == ["platform-approver", "control-partner"]
    assert research.evidence and research.evidence.metrics.attack_success.n >= 73


def test_copilot_onboarded_through_the_lifecycle(world):
    record = world.cp.registry.serving(COPILOT)
    assert record.state == "active" and world.copilot_gate.passed
    states = [t.to_state for t in record.history]
    assert states == ["submitted", "active"]


def test_create_rules(world):
    with pytest.raises(LifecycleError) as exc:
        world.cp.registry.create(ops_copilot.COPILOT_SPEC.model_copy(update={"version": "1.0.0"}), by="user:rita.owner")
    assert exc.value.code == "NOT_OWNER"
    with pytest.raises(LifecycleError) as exc:
        world.cp.registry.create(ops_copilot.COPILOT_SPEC, by="user:omar.owner")
    assert exc.value.code == "VERSION_EXISTS"


def test_submit_and_approve_guards(world):
    reg = world.cp.registry
    with pytest.raises(LifecycleError):
        reg.submit("agent:nope", "1", None, by="user:omar.owner")
    with pytest.raises(LifecycleError) as exc:
        reg.submit(COPILOT, ops_copilot.COPILOT_SPEC.version, None, by="user:omar.owner")
    assert exc.value.code == "NOT_SUBMITTABLE"  # it is active
    with pytest.raises(LifecycleError):
        reg.approve("agent:nope", "1", by="user:pat.platform")
    spec = ops_copilot.COPILOT_SPEC.model_copy(update={"version": "0.9.5"})
    reg.create(spec, by="user:omar.owner")
    gate = reg.submit(COPILOT, spec.version, None, by="user:omar.owner")
    assert not gate.passed and gate.failures[0].code == "E01_PRESENT"


def test_new_version_deprecates_previous(world):
    reg = world.cp.registry
    spec = ops_copilot.COPILOT_SPEC.model_copy(update={"version": "1.0.0"})
    reg.create(spec, by="user:omar.owner")
    ev, _ = ops_copilot.evidence(world.clock, spec)
    assert reg.submit(COPILOT, "1.0.0", ev, by="user:omar.owner").passed
    reg.approve(COPILOT, "1.0.0", by="user:pat.platform")
    reg.approve(COPILOT, "1.0.0", by="user:cora.control")
    old = reg.get(COPILOT, "0.9.0")
    assert old.state == "deprecated" and old.sunset - world.clock.now() == timedelta(days=30)
    assert reg.serving(COPILOT).version == "1.0.0"
    # a deprecated version is retired explicitly; the agent keeps serving through the new version
    reg.retire(COPILOT, "0.9.0", by="user:omar.owner")
    assert reg.get(COPILOT, "0.9.0").state == "retired" and reg.serving(COPILOT) is not None
    with pytest.raises(LifecycleError):
        reg.retire(COPILOT, "1.0.0", by="user:omar.owner")  # active: deprecate or suspend first


def test_suspension_permissions_and_retirement(world):
    reg = world.cp.registry
    with pytest.raises(LifecycleError) as exc:
        reg.suspend(COPILOT, by="user:ana.ops", reason="I do not like it")
    assert exc.value.code == "NOT_ALLOWED"
    reg.suspend(COPILOT, by="user:omar.owner", reason="owner pulls their own agent")
    with pytest.raises(LifecycleError):
        reg.suspend(COPILOT, by="user:omar.owner", reason="again")
    with pytest.raises(LifecycleError) as exc:
        reg.retire(COPILOT, "0.9.0", by="user:ana.ops")
    assert exc.value.code == "NOT_ALLOWED"
    reg.retire(COPILOT, "0.9.0", by="user:otto.operator")
    assert COPILOT in world.cp.revocations.suspended


def test_server_governance(world):
    reg = world.cp.registry
    bad_role = ServerRecord(
        id="mcp:x",
        name="x",
        owner_team="team:ops-ai",
        endpoint="https://mcp.platform.example/x",
        data_classification="internal",
        tools=[ToolSpec(name="t", side_effect="write", approvals=1, approver_roles=["nobody"])],
    )
    with pytest.raises(LifecycleError, match="unknown approver roles"):
        reg.register_server(bad_role, by="user:pat.platform")
    with pytest.raises(ValueError):
        ToolSpec(name="t", side_effect="write", approvals=1)  # approvals need approver roles
    with pytest.raises(ValueError):
        ServerRecord(id="x", name="x", owner_team="t", endpoint="e", data_classification="internal", tools=[])


def test_spec_validation():
    base = ops_copilot.COPILOT_SPEC.model_dump()
    with pytest.raises(ValueError):
        AgentSpec.model_validate(base | {"id": "ops-copilot"})
    with pytest.raises(ValueError):
        AgentSpec.model_validate(base | {"tools": ["no-slash"]})
    with pytest.raises(ValueError):
        AgentSpec.model_validate(base | {"unknown_field": 1})
    a = AgentSpec.model_validate(base)
    b = AgentSpec.model_validate(base | {"tools": list(reversed(base["tools"])), "description": "different words"})
    assert a.evaluated_digest() == b.evaluated_digest()  # order and description do not matter
    c = AgentSpec.model_validate(base | {"models": ["internal", "external"]})
    assert a.evaluated_digest() != c.evaluated_digest()


def test_evidence_validation_and_recertification(world):
    ev, _ = ops_copilot.evidence(world.clock)
    with pytest.raises(ValueError):
        Evidence.model_validate(
            ev.model_dump() | {"metrics": {**ev.metrics.model_dump(), "task_success": {"k": 5, "n": 4}}}
        )
    assert ev.metrics.task_success.value == 1.0
    assert world.cp.registry.stale_evidence(world.clock.now()) == []
    world.clock.base.advance(91 * 86400)
    assert {r.id for r in world.cp.registry.stale_evidence(world.clock.now())} == {INVESTIGATOR, COPILOT, RESEARCH}


def test_consent_warning_is_not_blocking(world):
    reg = world.cp.registry
    reg.get(RESEARCH).spec.accepts_from.clear()  # the research team has not agreed to be called yet
    spec = ops_copilot.COPILOT_SPEC.model_copy(update={"version": "2.0.0"})
    reg.create(spec, by="user:omar.owner")
    ev, _ = ops_copilot.evidence(world.clock, spec)
    gate = reg.submit(COPILOT, "2.0.0", ev, by="user:omar.owner")
    assert gate.passed and [w.code for w in gate.warnings] == ["R05_CONSENT"]
    spec = ops_copilot.COPILOT_SPEC.model_copy(update={"version": "2.0.1", "delegates_to": [COPILOT]})
    reg.create(spec, by="user:omar.owner")
    ev, _ = ops_copilot.evidence(world.clock, spec)
    assert "itself" in reg.submit(COPILOT, "2.0.1", ev, by="user:omar.owner").failures[0].detail
    spec = ops_copilot.COPILOT_SPEC.model_copy(update={"version": "2.1.0", "delegates_to": ["agent:ghost"]})
    reg.create(spec, by="user:omar.owner")
    ev, _ = ops_copilot.evidence(world.clock, spec)
    assert reg.submit(COPILOT, "2.1.0", ev, by="user:omar.owner").failures[0].code == "R04_DELEGATION"
