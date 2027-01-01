from __future__ import annotations

import jwt
import pytest

from agentplatform.controlplane.identity import ReplayGuard, TokenError, check_times
from agentplatform.controlplane.sts import ExchangeError, nest_act, unnest_act
from agentplatform.core.clock import FixedClock
from tests.conftest import COPILOT, COPILOT_SCOPES, INVESTIGATOR, INVESTIGATOR_SCOPES


def test_first_hop_carries_user_and_actor(world):
    t = world.first_hop("user:ana.ops", COPILOT, COPILOT_SCOPES)
    claims = jwt.decode(t.access_token, options={"verify_signature": False})
    assert claims["sub"] == "user:ana.ops" and claims["act"] == {"sub": COPILOT} and claims["client_id"] == COPILOT
    assert set(claims["scope"].split()) == set(COPILOT_SCOPES)
    assert claims["plt_ceiling"] == "confidential" and claims["exp"] - claims["iat"] == 300
    body = t.response()
    assert body["issued_token_type"].endswith(":access_token") and body["token_type"] == "Bearer"


def test_hop_nests_act_and_reports_dropped_scopes(world, chain):
    copilot, _ = chain
    t = world.hop(copilot, INVESTIGATOR, [*INVESTIGATOR_SCOPES, "tools:research-index/search_research"])
    claims = jwt.decode(t.access_token, options={"verify_signature": False})
    assert claims["act"] == {"sub": INVESTIGATOR, "act": {"sub": COPILOT}}
    assert claims["plt_parent"] == copilot.principal.jti
    assert t.dropped == {"tools:research-index/search_research": "not in the agent's approved tools"}
    assert t.principal.chain == (INVESTIGATOR, COPILOT) and t.principal.actor == INVESTIGATOR


def test_act_helpers_round_trip():
    chain = ("agent:c", "agent:b", "agent:a")
    assert unnest_act(nest_act(chain)) == chain
    with pytest.raises(ValueError):
        nest_act(())


@pytest.mark.parametrize(
    ("kwargs", "error", "code"),
    [
        ({"grant_type": "client_credentials"}, "unsupported_grant_type", "GRANT_TYPE"),
        ({"actor_token_type": "urn:x"}, "invalid_request", "TOKEN_TYPE"),
        ({"scope": []}, "invalid_scope", "SCOPE_EMPTY"),
        ({"audience": ["urn:elsewhere"]}, "invalid_target", "AUDIENCE_UNKNOWN"),
        ({"scope": ["tools:ssi/update_trade_ssi"]}, "invalid_scope", "SCOPE_NONE_GRANTED"),
        ({"scope": ["weird:thing"]}, "invalid_scope", "SCOPE_NONE_GRANTED"),
    ],
)
def test_exchange_errors(world, kwargs, error, code):
    base = {
        "subject_token": world.user_token("user:ana.ops"),
        "actor_token": world.assertion(COPILOT),
        "scope": COPILOT_SCOPES,
    }
    with pytest.raises(ExchangeError) as exc:
        world.cp.tokens.exchange(**(base | kwargs))
    assert (exc.value.error, exc.value.code) == (error, code)


def test_subject_token_problems(world):
    with pytest.raises(ExchangeError) as exc:
        world.cp.tokens.exchange(subject_token="not-a-jwt", actor_token=world.assertion(COPILOT), scope=COPILOT_SCOPES)
    assert exc.value.code == "SUBJECT_INVALID"
    foreign = jwt.encode({"iss": "https://elsewhere.example", "sub": "x"}, "k" * 32, algorithm="HS256")
    with pytest.raises(ExchangeError) as exc:
        world.cp.tokens.exchange(subject_token=foreign, actor_token=world.assertion(COPILOT), scope=COPILOT_SCOPES)
    assert exc.value.code == "SUBJECT_INVALID"
    world.cp.directory.users.pop("user:ana.ops")
    with pytest.raises(ExchangeError):
        world.cp.tokens.exchange(
            subject_token=world.user_token("user:ana.ops"), actor_token=world.assertion(COPILOT), scope=COPILOT_SCOPES
        )


def test_unapproved_actor_cannot_get_tokens(world):
    world.cp.registry.suspend(COPILOT, by="user:otto.operator", reason="kill switch test")
    with pytest.raises(ExchangeError) as exc:
        world.first_hop("user:ana.ops", COPILOT, COPILOT_SCOPES)
    assert exc.value.code == "ACTOR_NOT_ACTIVE"


def test_expired_user_token_is_refused(world):
    token = world.user_token("user:ana.ops", ttl=10)
    world.clock.base.advance(60)
    with pytest.raises(ExchangeError) as exc:
        world.cp.tokens.exchange(subject_token=token, actor_token=world.assertion(COPILOT), scope=COPILOT_SCOPES)
    assert exc.value.code == "TOKEN_EXPIRED"


def test_verify_rejects_garbage_and_unknown_keys(world, chain):
    with pytest.raises(TokenError) as exc:
        world.cp.tokens.verify("garbage")
    assert exc.value.code == "TOKEN_INVALID"
    _, inv = chain
    head = jwt.get_unverified_header(inv.access_token)
    world.cp.tokens.keys.rotate()
    world.cp.tokens.keys.retire(head["kid"])
    with pytest.raises(TokenError) as exc:
        world.cp.tokens.verify(inv.access_token)
    assert exc.value.code == "TOKEN_INVALID"


def test_time_checks_and_replay_guard():
    clock = FixedClock()
    now = clock.timestamp()
    check_times({"exp": now + 10, "iat": now}, clock, skew=0, max_age=60)
    with pytest.raises(TokenError, match="TOKEN_NOT_YET_VALID"):
        check_times({"exp": now + 10, "nbf": now + 100}, clock, skew=5)
    with pytest.raises(TokenError, match="TOKEN_EXPIRED"):
        check_times({}, clock, skew=5)
    guard = ReplayGuard(clock)
    guard.use("a", now + 10)
    with pytest.raises(TokenError, match="ASSERTION_REPLAYED"):
        guard.use("a", now + 10)
    clock.advance(20)
    guard.use("a", clock.timestamp() + 10)  # expired ids are forgotten


def test_workload_identity_requires_enrolment(world):
    with pytest.raises(TokenError) as exc:
        world.cp.workloads.assertion("agent:nobody", "aud")
    assert exc.value.code == "CALLER_UNAUTHENTICATED"
