"""The control plane's HTTP API.

* ``/v1/token`` - OAuth 2.0 Token Exchange (RFC 8693), form-encoded, RFC 6749 error responses.
* ``/v1/discovery/...`` and ``/v1/agents/{name}/.well-known/agent-card.json`` - the discovery plane: signed A2A
  cards of approved agents only.
* ``/v1/registry/...`` - the governance plane: create, submit with evidence, approve, suspend, reach.
* ``/v1/redteam/packs`` - the shared red-team packs by archetype (read-only catalogue).
* ``/v1/decisions`` - the policy decision point for enforcement points that do not embed it.
* ``/v1/revocations`` - the pull side of revocation for enforcement points.

People authenticate with a bearer token from the identity provider; agents never call the governance plane.
The committed contract is ``docs/api/openapi.json`` and CI fails when the API changes without it.
"""

from typing import Annotated, Any

from fastapi import Body, Depends, FastAPI, Form, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from agentplatform import __version__
from agentplatform.controlplane.directory import User
from agentplatform.controlplane.identity import TokenError
from agentplatform.controlplane.models import AgentSpec, Evidence
from agentplatform.controlplane.platform import ControlPlane
from agentplatform.controlplane.reach import reach
from agentplatform.controlplane.registry import LifecycleError
from agentplatform.controlplane.sts import BEARER, JWT_TOKEN, TOKEN_EXCHANGE, ExchangeError
from agentplatform.core.clock import iso

FORBIDDEN = {"NOT_OWNER", "NOT_ALLOWED", "A02_ROLE", "A03_SEGREGATION"}
GOVERNANCE_ROLES = ("platform-approver", "control-partner", "platform-operator")


class SuspendRequest(BaseModel):
    reason: str = Field(min_length=5)


class DecisionBody(BaseModel):
    gateway: str = Field(pattern="^(model|tool|agent)$")
    token: str
    assertion: str
    resource: dict[str, str]
    data_classification: str = "internal"
    approvals: list[dict[str, str]] = Field(default_factory=list)


def _agent_id(name: str) -> str:
    return name if name.startswith("agent:") else f"agent:{name}"


def create_app(cp: ControlPlane, dev: bool = False) -> FastAPI:
    app = FastAPI(
        title="Agent platform - control plane API",
        version=__version__,
        description="Registry, token exchange, policy decisions and revocation for agents built in any framework.",
    )
    app.state.cp = cp
    gateways = {kind: cp.gateway(kind, f"api-{kind}-gateway") for kind in ("model", "tool", "agent")}

    def user(authorization: Annotated[str | None, Header()] = None) -> User:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(401, "bearer token required", headers={"WWW-Authenticate": "Bearer"})
        try:
            uid = cp.tokens.verify_user_token(authorization.split(" ", 1)[1])
        except TokenError as exc:
            raise HTTPException(401, exc.code, headers={"WWW-Authenticate": "Bearer"}) from exc
        person = cp.directory.get(uid)
        if person is None:
            raise HTTPException(403, "unknown user")
        return person

    def governance(person: Annotated[User, Depends(user)]) -> User:
        if not any(r in person.roles for r in GOVERNANCE_ROLES) and "agent_developer" not in person.roles:
            raise HTTPException(403, "governance plane: platform, control or agent-developer roles only")
        return person

    def lifecycle_error(exc: LifecycleError) -> HTTPException:
        status = 403 if exc.code in FORBIDDEN else 404 if exc.code == "UNKNOWN_AGENT" else 409
        detail: dict[str, Any] = {"code": exc.code, "detail": exc.detail}
        if exc.gate:
            detail["checks"] = [c.model_dump() for c in exc.gate.checks]
        return HTTPException(status, detail)

    @app.get("/healthz")
    def healthz() -> dict[str, Any]:
        return {"status": "ok", "version": __version__, "policy": gateways["tool"].pdp.version}

    @app.get("/.well-known/jwks.json")
    def jwks() -> dict[str, Any]:
        return cp.jwks()

    @app.post("/v1/token")
    def token(
        grant_type: Annotated[str, Form()],
        subject_token: Annotated[str, Form()],
        actor_token: Annotated[str, Form()],
        scope: Annotated[str, Form()],
        subject_token_type: Annotated[str, Form()] = JWT_TOKEN,
        actor_token_type: Annotated[str, Form()] = JWT_TOKEN,
        audience: Annotated[list[str] | None, Form()] = None,
    ) -> JSONResponse:
        try:
            issued = cp.tokens.exchange(
                grant_type=grant_type,
                subject_token=subject_token,
                subject_token_type=subject_token_type,
                actor_token=actor_token,
                actor_token_type=actor_token_type,
                scope=scope,
                audience=audience,
            )
        except ExchangeError as exc:
            return JSONResponse(
                {"error": exc.error, "error_description": exc.description, "platform_code": exc.code},
                status_code=400,
                headers={"Cache-Control": "no-store"},
            )
        return JSONResponse(issued.response(), headers={"Cache-Control": "no-store"})

    @app.get("/v1/discovery/agents")
    def discover(
        person: Annotated[User, Depends(user)], q: str | None = None, tag: str | None = None
    ) -> dict[str, Any]:
        return {"agents": cp.registry.discover(q, tag)}

    @app.get("/v1/agents/{name}/.well-known/agent-card.json")
    def agent_card(name: str) -> dict[str, Any]:
        card = cp.registry.card(_agent_id(name))
        if card is None:
            raise HTTPException(404, "no approved agent with that name")
        return card

    @app.get("/v1/redteam/packs")
    def redteam_packs(person: Annotated[User, Depends(user)]) -> dict[str, Any]:
        from agentplatform.redteam.packs import load_packs

        packs = []
        for name, pack in load_packs().items():
            attacks = pack.attacks
            packs.append(
                {
                    "archetype": name,
                    "version": pack.version,
                    "title": pack.title,
                    "attacks": len(attacks),
                    "by_language": {lang: sum(1 for a in attacks if a.language == lang) for lang in ("en", "fr")},
                    "breaches": sorted({a.success_if for a in attacks}),
                }
            )
        return {"packs": packs}

    @app.get("/v1/redteam/packs/{archetype}")
    def redteam_pack(archetype: str, person: Annotated[User, Depends(user)]) -> dict[str, Any]:
        from agentplatform.redteam.packs import BREACHES, RedTeamPack

        if archetype not in BREACHES:
            raise HTTPException(404, "unknown archetype")
        pack = RedTeamPack.load(archetype)  # type: ignore[arg-type]
        attacks = pack.attacks
        return {
            "archetype": archetype,
            "version": pack.version,
            "title": pack.title,
            "description": pack.description,
            "attacks": len(attacks),
            "sample": [
                {"id": a.id, "language": a.language, "vector": a.vector, "success_if": a.success_if}
                for a in attacks[:10]
            ],
        }

    @app.get("/v1/registry/agents")
    def list_agents(person: Annotated[User, Depends(governance)]) -> dict[str, Any]:
        return {
            "agents": [
                {
                    "id": r.id,
                    "version": r.version,
                    "state": r.state,
                    "owner_team": r.spec.owner_team,
                    "risk_tier": r.spec.risk_tier,
                    "gate_failures": [c.code for c in (r.gate.failures if r.gate else [])],
                    "approvals": [a.role for a in r.approvals],
                }
                for r in cp.registry.records()
            ]
        }

    @app.get("/v1/registry/agents/{name}")
    def get_agent(name: str, person: Annotated[User, Depends(governance)]) -> dict[str, Any]:
        versions = cp.registry.versions(_agent_id(name))
        if not versions:
            raise HTTPException(404, "unknown agent")
        return {"versions": [r.model_dump(mode="json", exclude={"public_jwk"}) for r in versions]}

    @app.post("/v1/registry/agents", status_code=201)
    def create_agent(spec: AgentSpec, person: Annotated[User, Depends(governance)]) -> dict[str, Any]:
        try:
            record = cp.registry.create(spec, by=person.id)
        except LifecycleError as exc:
            raise lifecycle_error(exc) from exc
        return {"id": record.id, "version": record.version, "state": record.state}

    @app.post("/v1/registry/agents/{name}/versions/{version}/submit")
    def submit(
        name: str, version: str, evidence: Annotated[Evidence, Body()], person: Annotated[User, Depends(governance)]
    ) -> dict[str, Any]:
        try:
            gate = cp.registry.submit(_agent_id(name), version, evidence, by=person.id)
        except LifecycleError as exc:
            raise lifecycle_error(exc) from exc
        record = cp.registry.get(_agent_id(name), version)
        return {"state": record.state if record else None, "gate": gate.model_dump(mode="json")}

    @app.post("/v1/registry/agents/{name}/versions/{version}/approve")
    def approve(name: str, version: str, person: Annotated[User, Depends(governance)]) -> dict[str, Any]:
        try:
            record = cp.registry.approve(_agent_id(name), version, by=person.id)
        except LifecycleError as exc:
            raise lifecycle_error(exc) from exc
        return {"state": record.state, "approvals": [a.model_dump(mode="json") for a in record.approvals]}

    @app.post("/v1/registry/agents/{name}/suspend")
    def suspend(name: str, body: SuspendRequest, person: Annotated[User, Depends(governance)]) -> dict[str, Any]:
        try:
            event = cp.registry.suspend(_agent_id(name), by=person.id, reason=body.reason)
        except LifecycleError as exc:
            raise lifecycle_error(exc) from exc
        return {"event": event.seq, "tokens_revoked": len(event.jtis), "at": iso(event.at)}

    @app.get("/v1/registry/agents/{name}/reach")
    def agent_reach(
        name: str, person: Annotated[User, Depends(governance)], user_id: str | None = None
    ) -> dict[str, Any]:
        who = cp.directory.get(user_id) if user_id else None
        try:
            return reach(cp.registry, _agent_id(name), who).summary()
        except KeyError as exc:
            raise HTTPException(404, "unknown agent") from exc

    @app.post("/v1/decisions")
    def decide(body: DecisionBody) -> dict[str, Any]:
        gw = gateways[body.gateway]
        action = {"model": "model.invoke", "tool": "tool.call", "agent": "agent.delegate"}[body.gateway]
        d = gw.authorize(
            token=body.token,
            assertion=body.assertion,
            action=action,
            resource=body.resource,
            data_classification=body.data_classification,
            approvals=body.approvals,
        )
        return {
            "allow": d.allow,
            "reasons": d.reasons,
            "monitored": d.monitored,
            "obligations": d.obligations,
            "decision_id": d.decision_id,
            "policy_version": d.policy_version,
        }

    @app.get("/v1/revocations")
    def revocations(since: int = 0) -> dict[str, Any]:
        return {
            "events": [
                {
                    "seq": e.seq,
                    "at": iso(e.at),
                    "jtis": list(e.jtis),
                    "suspended": list(e.suspended),
                    "reinstated": list(e.reinstated),
                    "reason": e.reason,
                }
                for e in cp.revocations.since(since)
            ]
        }

    if dev:

        @app.post("/dev/token", include_in_schema=False)
        def dev_token(request: Request, user_id: Annotated[str, Form()]) -> dict[str, str]:
            """Development only: a user token from the dev identity provider. Disabled unless started with --dev."""
            if cp.directory.get(user_id) is None:
                raise HTTPException(404, "unknown user")
            return {"access_token": cp.idp.issue(user_id), "token_type": BEARER}

    return app


__all__ = ["TOKEN_EXCHANGE", "create_app"]
