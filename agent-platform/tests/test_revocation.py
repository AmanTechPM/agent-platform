from __future__ import annotations

from agentplatform.controlplane.revocation import RevocationCache
from agentplatform.core.config import Settings
from agentplatform.evals.revocation_model import simulate
from tests.conftest import COPILOT, INVESTIGATOR, INVESTIGATOR_SCOPES


def test_suspension_revokes_every_token_with_the_agent_in_its_chain(world, chain):
    copilot, inv = chain
    direct = world.first_hop("user:ana.ops", INVESTIGATOR, INVESTIGATOR_SCOPES)  # not via the copilot
    event = world.cp.registry.suspend(COPILOT, by="user:cora.control", reason="test")
    assert set(event.jtis) == {copilot.principal.jti, inv.principal.jti}
    assert direct.principal.jti not in event.jtis
    d = world.tool_gw.call(
        direct.access_token, world.assertion(INVESTIGATOR, "tool"), "trade-store", "get_trade", "confidential"
    )
    assert d.allow  # the investigator itself is not suspended


def test_revoking_a_token_cascades_to_descendants(world, chain):
    copilot, inv = chain
    event = world.cp.revocations.revoke_token(copilot.principal.jti, "session ended")
    assert set(event.jtis) == {copilot.principal.jti, inv.principal.jti}


def test_cache_recovers_from_a_gap_and_forgets_expired_ids(world, chain):
    copilot, inv = chain
    svc = world.cp.revocations
    cache = RevocationCache(svc, push=False)
    svc.revoke_token(inv.principal.jti, "one")
    second = svc.revoke_token(copilot.principal.jti, "two")
    cache.apply(second)  # seq 2 arrives first: the gap triggers a pull of seq 1
    assert cache.is_revoked(inv.principal.jti) and cache.last_seq == 2
    cache.apply(second)  # duplicates are ignored
    world.clock.base.advance(3600)  # every token has expired: nothing is worth remembering
    svc._prune()
    cache.pull()
    assert not cache.revoked


def test_reinstatement_clears_suspension_in_caches(world):
    world.cp.registry.suspend(COPILOT, by="user:cora.control", reason="test")
    assert world.tool_gw.cache.is_suspended(COPILOT)
    world.cp.revocations.reinstate_actor(COPILOT, "test")
    assert not world.tool_gw.cache.is_suspended(COPILOT)


def test_propagation_model_is_bounded_by_the_pull_interval():
    r = simulate(Settings.load())
    assert r["push_pull"]["fleet_s"]["max"] <= r["bound_s"] + 1e-9
    assert r["push_pull"]["per_point_s"]["p50"] < r["pull_only"]["per_point_s"]["p50"] / 10
    assert 0 < r["fleet_waited_for_a_pull"] < 1
