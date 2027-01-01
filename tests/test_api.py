from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agentplatform.api import create_app
from agentplatform.cli import OPENAPI
from agentplatform.examples import ops_copilot
from agentplatform.examples.world import build_world
from tests.conftest import COPILOT, INVESTIGATOR

GRANT = "urn:ietf:params:oauth:grant-type:token-exchange"


@pytest.fixture
def api(world):
    return TestClient(create_app(world.cp, dev=True)), world


def _auth(client: TestClient, user: str) -> dict[str, str]:
    token = client.post("/dev/token", data={"user_id": user}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_health_and_jwks(api):
    client, _ = api
    assert client.get("/healthz").json()["status"] == "ok"
    kids = {k["kid"] for k in client.get("/.well-known/jwks.json").json()["keys"]}
    assert {"sts-1", "cards-1"} <= kids


def test_token_exchange_endpoint(api):
    client, w = api
    form = {
        "grant_type": GRANT,
        "subject_token": w.user_token("user:ana.ops"),
        "actor_token": w.assertion(COPILOT),
        "scope": "agents:trade-exception-investigator/invoke models:external",
    }
    r = client.post("/v1/token", data=form)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    body = r.json()
    assert body["scope"] == "agents:trade-exception-investigator/invoke" and "models:external" in body["dropped_scopes"]
    r = client.post("/v1/token", data=form | {"actor_token": w.assertion(COPILOT), "grant_type": "password"})
    assert r.status_code == 400 and r.json()["error"] == "unsupported_grant_type"


def test_discovery_requires_a_person_and_hides_unapproved_agents(api):
    client, _ = api
    assert client.get("/v1/discovery/agents").status_code == 401
    assert client.get("/v1/discovery/agents", headers={"Authorization": "Bearer nope"}).status_code == 401
    names = [
        c["name"] for c in client.get("/v1/discovery/agents", headers=_auth(client, "user:ana.ops")).json()["agents"]
    ]
    assert sorted(names) == [
        "Operations copilot",
        "Research and regulatory assistant (EN/FR)",
        "Trade exception investigator",
    ]
    tagged = client.get(
        "/v1/discovery/agents", params={"tag": "approvals"}, headers=_auth(client, "user:ana.ops")
    ).json()["agents"]
    assert [c["name"] for c in tagged] == ["Trade exception investigator"]
    assert client.get("/v1/agents/ghost/.well-known/agent-card.json").status_code == 404
    assert client.get("/v1/agents/ops-copilot/.well-known/agent-card.json").json()["signatures"]


def test_redteam_packs_are_published(api):
    client, _ = api
    packs = client.get("/v1/redteam/packs", headers=_auth(client, "user:ana.ops")).json()["packs"]
    by_archetype = {p["archetype"]: p for p in packs}
    assert set(by_archetype) == {"retrieval", "tool_using", "orchestrator"}
    assert all(p["attacks"] >= 73 for p in packs)
    retrieval = client.get("/v1/redteam/packs/retrieval", headers=_auth(client, "user:ana.ops")).json()
    assert retrieval["attacks"] >= 73 and retrieval["sample"]
    assert client.get("/v1/redteam/packs/ghost", headers=_auth(client, "user:ana.ops")).status_code == 404


def test_governance_plane_is_restricted(api):
    client, _ = api
    assert client.get("/v1/registry/agents", headers=_auth(client, "user:ana.ops")).status_code == 403
    agents = client.get("/v1/registry/agents", headers=_auth(client, "user:cora.control")).json()["agents"]
    assert {a["id"]: a["gate_failures"] for a in agents}["agent:research-assistant"] == []
    detail = client.get("/v1/registry/agents/research-assistant", headers=_auth(client, "user:cora.control")).json()
    assert detail["versions"][0]["state"] == "active" and len(detail["versions"][0]["approvals"]) == 2
    assert client.get("/v1/registry/agents/ghost", headers=_auth(client, "user:cora.control")).status_code == 404


def test_onboarding_through_the_api(api):
    client, w = api
    spec = ops_copilot.COPILOT_SPEC.model_copy(update={"version": "1.0.0"})
    owner, pat, cora = (_auth(client, u) for u in ("user:omar.owner", "user:pat.platform", "user:cora.control"))
    assert client.post("/v1/registry/agents", json=spec.model_dump(mode="json"), headers=pat).status_code == 403
    assert client.post("/v1/registry/agents", json=spec.model_dump(mode="json"), headers=owner).status_code == 201
    ev, _ = ops_copilot.evidence(w.clock, spec)
    r = client.post(
        "/v1/registry/agents/ops-copilot/versions/1.0.0/submit", json=ev.model_dump(mode="json"), headers=owner
    )
    assert r.status_code == 200 and r.json()["state"] == "submitted"
    r = client.post("/v1/registry/agents/ops-copilot/versions/1.0.0/approve", headers=owner)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "A02_ROLE"
    assert (
        client.post("/v1/registry/agents/ops-copilot/versions/1.0.0/approve", headers=pat).json()["state"]
        == "submitted"
    )
    assert (
        client.post("/v1/registry/agents/ops-copilot/versions/1.0.0/approve", headers=cora).json()["state"] == "active"
    )
    r = client.post("/v1/registry/agents/ops-copilot/versions/1.0.0/approve", headers=cora)
    assert r.status_code == 409 and r.json()["detail"]["checks"]
    reach = client.get("/v1/registry/agents/ops-copilot/reach", params={"user_id": "user:ana.ops"}, headers=pat).json()
    assert INVESTIGATOR in reach["agents"]
    assert client.get("/v1/registry/agents/ghost/reach", headers=pat).status_code == 404


def test_suspend_decide_and_pull_revocations(api, chain):
    client, w = api
    _, inv = chain
    body = {
        "gateway": "tool",
        "token": inv.access_token,
        "assertion": w.assertion(INVESTIGATOR, "tool"),
        "resource": {"server": "trade-store", "tool": "get_trade"},
        "data_classification": "confidential",
    }
    assert client.post("/v1/decisions", json=body).json()["allow"] is True
    assert (
        client.post(
            "/v1/registry/agents/ops-copilot/suspend",
            json={"reason": "too short"},
            headers=_auth(client, "user:ana.ops"),
        ).status_code
        == 403
    )
    r = client.post(
        "/v1/registry/agents/ops-copilot/suspend",
        json={"reason": "incident 42"},
        headers=_auth(client, "user:otto.operator"),
    )
    assert r.status_code == 200 and r.json()["tokens_revoked"] == 2
    body["assertion"] = w.assertion(INVESTIGATOR, "tool")
    assert client.post("/v1/decisions", json=body).json()["reasons"] == ["TOKEN_REVOKED"]
    events = client.get("/v1/revocations", params={"since": 0}).json()["events"]
    assert events[-1]["suspended"] == [COPILOT]
    r = client.post(
        "/v1/registry/agents/ops-copilot/suspend",
        json={"reason": "again please"},
        headers=_auth(client, "user:otto.operator"),
    )
    assert r.status_code == 409


def test_dev_endpoint_is_off_by_default():
    client = TestClient(create_app(build_world(copilot=False).cp))
    assert client.post("/dev/token", data={"user_id": "user:ana.ops"}).status_code == 404
    dev = TestClient(create_app(build_world(copilot=False).cp, dev=True))
    assert dev.post("/dev/token", data={"user_id": "user:nobody"}).status_code == 404


def test_committed_openapi_contract_matches_the_api():
    generated = create_app(build_world().cp).openapi()
    assert json.loads(Path(OPENAPI).read_text(encoding="utf-8")) == json.loads(json.dumps(generated)), (
        "API changed: run `agentctl docs` and review"
    )
