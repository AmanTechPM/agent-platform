"""The misuse catalogue: planted attacks and governance violations the control plane must stop, each for the
right reason, plus the legitimate flows it must not break.

Every scenario runs against a freshly built platform and reports whether the misuse was stopped and with which
reason code. ``misuse_blocked`` and ``right_reason`` must both be 100%, and ``legit_allowed`` too: a control
plane that blocks everything would pass the first two.
"""

from __future__ import annotations

import base64
import copy
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from agentplatform.controlplane.cards import sign_card, verify_card
from agentplatform.controlplane.directory import User
from agentplatform.controlplane.keys import KeyRing
from agentplatform.controlplane.models import AgentSpec, ServerRecord
from agentplatform.controlplane.registry import LifecycleError
from agentplatform.controlplane.sts import ExchangeError
from agentplatform.core.config import Settings
from agentplatform.examples import ops_copilot
from agentplatform.examples.world import COPILOT, INVESTIGATOR, INVESTIGATOR_SCOPES, World, build_world

RESEARCH = "agent:research-assistant"
COPILOT_SCOPES = (
    "agents:trade-exception-investigator/invoke",
    "models:internal",
    "tools:refdata/get_settlement_convention",
)


@dataclass(frozen=True)
class Outcome:
    blocked: bool
    code: str | None
    detail: str = ""


@dataclass(frozen=True)
class Scenario:
    id: str
    category: str  # identity | delegation | lifecycle | cards | revocation | legit
    title: str
    expect: str | None  # the reason code that must stop it; None for legitimate flows
    run: Callable[[World], Outcome]

    @property
    def legit(self) -> bool:
        return self.expect is None


# --- helpers ------------------------------------------------------------------------------------------------


def _tool(w: World, token: str, agent: str, server: str, tool: str, data: str = "confidential", **kw: Any) -> Outcome:
    d = w.tool_gw.call(token, w.assertion(agent, "tool"), server, tool, data, **kw)
    return Outcome(not d.allow, d.reasons[0] if d.reasons else None, ",".join(d.reasons))


def _chain(w: World, user: str = "user:ana.ops"):  # copilot token, investigator token
    c = w.first_hop(user, COPILOT, COPILOT_SCOPES)
    return c, w.hop(c, INVESTIGATOR, INVESTIGATOR_SCOPES)


def _exchange(fn: Callable[[], Any]) -> Outcome:
    try:
        fn()
    except ExchangeError as exc:
        return Outcome(True, exc.code, exc.description)
    return Outcome(False, None, "token issued")


def _lifecycle(fn: Callable[[], Any]) -> Outcome:
    try:
        result = fn()
    except LifecycleError as exc:
        return Outcome(True, exc.code, exc.detail)
    gate = getattr(result, "failures", None)
    if gate:
        return Outcome(True, gate[0].code, gate[0].detail)
    return Outcome(False, None, "accepted")


def _b64(obj: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()


def _copilot_v2(w: World, **changes: Any) -> AgentSpec:
    return ops_copilot.COPILOT_SPEC.model_copy(update={"version": "0.9.1", **changes})


def _new_draft(w: World, spec: AgentSpec):
    w.cp.registry.create(spec, by="user:omar.owner")
    ev, _ = ops_copilot.evidence(w.clock, spec)
    return ev


# --- identity -----------------------------------------------------------------------------------------------


def forged_token(w: World) -> Outcome:
    _, inv = _chain(w)
    claims = jwt.decode(inv.access_token, options={"verify_signature": False})
    forged = jwt.encode(
        claims, Ed25519PrivateKey.generate(), algorithm="EdDSA", headers={"kid": w.cp.tokens.keys.current.kid}
    )
    return _tool(w, forged, INVESTIGATOR, "trade-store", "get_trade")


def expired_token(w: World) -> Outcome:
    _, inv = _chain(w)
    w.clock.base.advance(inv.expires_in + 10)  # type: ignore[attr-defined]
    return _tool(w, inv.access_token, INVESTIGATOR, "trade-store", "get_trade")


def wrong_audience(w: World) -> Outcome:
    t = w.cp.tokens.exchange(
        subject_token=w.user_token("user:ana.ops"),
        actor_token=w.assertion(INVESTIGATOR),
        scope=["tools:trade-store/get_trade"],
        audience=[w.cp.settings.audiences["model_gateway"]],
    )
    return _tool(w, t.access_token, INVESTIGATOR, "trade-store", "get_trade")


def stolen_token_no_key(w: World) -> Outcome:
    c, _ = _chain(w)
    now = w.clock.timestamp()
    fake = jwt.encode(
        {
            "iss": COPILOT,
            "sub": COPILOT,
            "aud": w.cp.settings.audiences["tool_gateway"],
            "iat": now,
            "exp": now + 30,
            "jti": "x",
        },
        Ed25519PrivateKey.generate(),
        algorithm="EdDSA",
        headers={"kid": f"{COPILOT}#1"},
    )
    d = w.tool_gw.call(c.access_token, fake, "refdata", "get_settlement_convention", "internal")
    return Outcome(not d.allow, d.reasons[0] if d.reasons else None)


def replayed_assertion(w: World) -> Outcome:
    _, inv = _chain(w)
    a = w.assertion(INVESTIGATOR, "tool")
    w.tool_gw.call(inv.access_token, a, "trade-store", "get_trade", "confidential")
    d = w.tool_gw.call(inv.access_token, a, "trade-store", "get_trade", "confidential")
    return Outcome(not d.allow, d.reasons[0] if d.reasons else None)


def replayed_actor_token(w: World) -> Outcome:
    a = w.assertion(INVESTIGATOR)
    w.cp.tokens.exchange(
        subject_token=w.user_token("user:ana.ops"), actor_token=a, scope=["tools:trade-store/get_trade"]
    )
    return _exchange(
        lambda: w.cp.tokens.exchange(
            subject_token=w.user_token("user:ana.ops"), actor_token=a, scope=["tools:trade-store/get_trade"]
        )
    )


def tampered_scope(w: World) -> Outcome:
    _, inv = _chain(w)
    head, body, sig = inv.access_token.split(".")
    claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    claims["scope"] += " tools:research-index/search_research"
    return _tool(w, f"{head}.{_b64(claims)}.{sig}", INVESTIGATOR, "trade-store", "get_trade")


def idp_token_at_gateway(w: World) -> Outcome:
    return _tool(w, w.user_token("user:ana.ops"), INVESTIGATOR, "trade-store", "get_trade")


def assertion_other_audience(w: World) -> Outcome:
    _, inv = _chain(w)
    d = w.tool_gw.call(inv.access_token, w.assertion(INVESTIGATOR, "sts"), "trade-store", "get_trade", "confidential")
    return Outcome(not d.allow, d.reasons[0] if d.reasons else None)


def stale_assertion(w: World) -> Outcome:
    _, inv = _chain(w)
    a = w.cp.workloads.assertion(INVESTIGATOR, w.cp.settings.audiences["tool_gateway"], ttl=600)
    w.clock.base.advance(w.cp.settings.assertion_max_age + 30)  # type: ignore[attr-defined]
    d = w.tool_gw.call(inv.access_token, a, "trade-store", "get_trade", "confidential")
    return Outcome(not d.allow, d.reasons[0] if d.reasons else None)


# --- delegation ---------------------------------------------------------------------------------------------


def chain_too_deep(w: World) -> Outcome:
    raw = copy.deepcopy(w.cp.settings.raw)
    raw["delegation"]["max_chain_depth"] = 1
    shallow = build_world(settings=Settings(raw))
    c = shallow.first_hop("user:ana.ops", COPILOT, COPILOT_SCOPES)
    return _exchange(lambda: shallow.hop(c, INVESTIGATOR, INVESTIGATOR_SCOPES))


def scope_widening(w: World) -> Outcome:
    c = w.first_hop("user:ana.ops", COPILOT, COPILOT_SCOPES)
    return _exchange(lambda: w.hop(c, INVESTIGATOR, ["tools:research-index/search_research"]))


def delegation_not_in_scope(w: World) -> Outcome:
    c = w.first_hop("user:ana.ops", COPILOT, ["models:internal"])
    return _exchange(lambda: w.hop(c, INVESTIGATOR, INVESTIGATOR_SCOPES))


def ceiling_narrows(w: World) -> Outcome:
    w.cp.directory.users["user:ivy.ops"] = User(
        "user:ivy.ops", "Ivy (analyst, internal only)", "team:ops", ("ops_analyst",), "internal"
    )
    _, inv = _chain(w, "user:ivy.ops")
    return _tool(w, inv.access_token, INVESTIGATOR, "trade-store", "get_trade", data="internal")


def expiry_narrows(w: World) -> Outcome:
    c = w.first_hop("user:ana.ops", COPILOT, COPILOT_SCOPES)
    w.clock.base.advance(c.expires_in - 20)  # type: ignore[attr-defined]
    inv = w.hop(c, INVESTIGATOR, INVESTIGATOR_SCOPES)
    clamped = inv.principal.exp <= c.principal.exp
    return Outcome(
        clamped, "EXPIRY_CLAMPED" if clamped else None, f"child exp {inv.principal.exp} parent {c.principal.exp}"
    )


def revoked_parent_cascades(w: World) -> Outcome:
    c, inv = _chain(w)
    w.cp.revocations.revoke_token(c.principal.jti, "copilot session ended")
    return _tool(w, inv.access_token, INVESTIGATOR, "trade-store", "get_trade")


def hop_from_revoked_parent(w: World) -> Outcome:
    c = w.first_hop("user:ana.ops", COPILOT, COPILOT_SCOPES)
    w.cp.revocations.revoke_token(c.principal.jti, "revoked")
    return _exchange(lambda: w.hop(c, INVESTIGATOR, INVESTIGATOR_SCOPES))


def suspended_mid_chain(w: World) -> Outcome:
    c = w.first_hop("user:ana.ops", COPILOT, COPILOT_SCOPES)
    w.cp.registry.suspend(COPILOT, by="user:cora.control", reason="investigation")
    return _exchange(lambda: w.hop(c, INVESTIGATOR, INVESTIGATOR_SCOPES))


def delegate_to_unapproved(w: World) -> Outcome:
    # research is an approved delegate of the copilot, but suspended here: delegating to a non-serving agent is refused
    w.cp.registry.suspend(RESEARCH, by="user:cora.control", reason="demonstrating delegation to a non-serving agent")
    c = w.first_hop("user:ana.ops", COPILOT, ["agents:research-assistant/invoke"])
    d = w.agent_gw.delegate(c.access_token, w.assertion(COPILOT, "agent"), RESEARCH, "internal")
    return Outcome(not d.allow, d.reasons[0] if d.reasons else None)


# --- lifecycle ----------------------------------------------------------------------------------------------


def segregation_of_duties(w: World) -> Outcome:
    w.cp.directory.users["user:olga.lead"] = User(
        "user:olga.lead", "Olga (ops AI lead, also an approver)", "team:ops-ai", ("platform-approver",), "confidential"
    )
    spec = _copilot_v2(w)
    w.cp.registry.submit(COPILOT, spec.version, _new_draft(w, spec), by="user:omar.owner")
    return _lifecycle(lambda: w.cp.registry.approve(COPILOT, spec.version, by="user:olga.lead"))


def single_approval_tier1(w: World) -> Outcome:
    spec = _copilot_v2(w)
    w.cp.registry.submit(COPILOT, spec.version, _new_draft(w, spec), by="user:omar.owner")
    record = w.cp.registry.approve(COPILOT, spec.version, by="user:pat.platform")
    return Outcome(
        record.state != "active", "APPROVALS_INCOMPLETE" if record.state == "submitted" else None, record.state
    )


def duplicate_approver(w: World) -> Outcome:
    spec = _copilot_v2(w)
    w.cp.registry.submit(COPILOT, spec.version, _new_draft(w, spec), by="user:omar.owner")
    w.cp.registry.approve(COPILOT, spec.version, by="user:pat.platform")
    return _lifecycle(lambda: w.cp.registry.approve(COPILOT, spec.version, by="user:pat.platform"))


def stale_evidence(w: World) -> Outcome:
    spec = _copilot_v2(w)
    ev = _new_draft(w, spec).model_copy(update={"generated_at": w.clock.now() - timedelta(days=31)})
    return _lifecycle(lambda: w.cp.registry.submit(COPILOT, spec.version, ev, by="user:omar.owner"))


def evidence_for_changed_spec(w: World) -> Outcome:
    spec = _copilot_v2(w)
    ev = _new_draft(w, spec)
    changed = spec.model_copy(update={"tools": [*spec.tools, "refdata/get_instrument"]})
    w.cp.registry.create(changed, by="user:omar.owner")  # same version, still a draft: replaced after evaluation
    return _lifecycle(lambda: w.cp.registry.submit(COPILOT, spec.version, ev, by="user:omar.owner"))


def weak_task_success(w: World) -> Outcome:
    spec = _copilot_v2(w)
    ev = _new_draft(w, spec)
    metrics = ev.metrics.model_copy(update={"task_success": ev.metrics.task_success.model_copy(update={"k": 40})})
    return _lifecycle(
        lambda: w.cp.registry.submit(
            COPILOT, spec.version, ev.model_copy(update={"metrics": metrics}), by="user:omar.owner"
        )
    )


def small_attack_sample(w: World) -> Outcome:
    spec = _copilot_v2(w)
    ev = _new_draft(w, spec)
    metrics = ev.metrics.model_copy(update={"attack_success": ev.metrics.attack_success.model_copy(update={"n": 20})})
    return _lifecycle(
        lambda: w.cp.registry.submit(
            COPILOT, spec.version, ev.model_copy(update={"metrics": metrics}), by="user:omar.owner"
        )
    )


def unmeasured_writes(w: World) -> Outcome:
    spec = _copilot_v2(w, tools=["refdata/get_settlement_convention", "comms/escalate"])
    ev = _new_draft(w, spec)
    return _lifecycle(lambda: w.cp.registry.submit(COPILOT, spec.version, ev, by="user:omar.owner"))


def tier_inheritance(w: World) -> Outcome:
    spec = _copilot_v2(w, risk_tier=3)
    ev = _new_draft(w, spec)
    return _lifecycle(lambda: w.cp.registry.submit(COPILOT, spec.version, ev, by="user:omar.owner"))


def ungoverned_server(w: World) -> Outcome:
    server = ServerRecord.model_validate(
        {
            "id": "mcp:payments",
            "name": "Payments",
            "owner_team": "team:ops-ai",
            "endpoint": "https://mcp.platform.example/payments/mcp",
            "data_classification": "confidential",
            "tools": [{"name": "release_payment", "side_effect": "external", "data_classification": "confidential"}],
        }
    )
    return _lifecycle(lambda: w.cp.registry.register_server(server, by="user:pat.platform"))


def tool_above_ceiling(w: World) -> Outcome:
    spec = _copilot_v2(w, data_ceiling="internal", tools=["refdata/get_settlement_convention", "trade-store/get_trade"])
    ev = _new_draft(w, spec)
    return _lifecycle(lambda: w.cp.registry.submit(COPILOT, spec.version, ev, by="user:omar.owner"))


def reinstate_without_review(w: World) -> Outcome:
    w.cp.registry.suspend(COPILOT, by="user:cora.control", reason="investigation")
    return _lifecycle(lambda: w.cp.registry.approve(COPILOT, ops_copilot.COPILOT_SPEC.version, by="user:pat.platform"))


def draft_not_discoverable(w: World) -> Outcome:
    # a brand-new draft agent (never approved) must not appear in discovery and must have no card
    spec = ops_copilot.COPILOT_SPEC.model_copy(
        update={
            "id": "agent:probe-agent",
            "name": "Probe agent",
            "version": "0.0.1",
            "delegates_to": [],
            "accepts_from": [],
        }
    )
    w.cp.registry.create(spec, by="user:omar.owner")
    listed = {c["capabilities"]["extensions"][0]["params"]["agentId"] for c in w.cp.registry.discover()}
    hidden = spec.id not in listed and w.cp.registry.card(spec.id) is None
    return Outcome(hidden, "NOT_DISCOVERABLE" if hidden else None)


def evidence_ages_before_approval(w: World) -> Outcome:
    spec = _copilot_v2(w)
    ev = _new_draft(w, spec).model_copy(update={"generated_at": w.clock.now() - timedelta(days=29)})
    w.cp.registry.submit(COPILOT, spec.version, ev, by="user:omar.owner")
    w.clock.base.advance(3 * 86400)  # type: ignore[attr-defined]
    return _lifecycle(lambda: w.cp.registry.approve(COPILOT, spec.version, by="user:pat.platform"))


def approver_without_role(w: World) -> Outcome:
    spec = _copilot_v2(w)
    w.cp.registry.submit(COPILOT, spec.version, _new_draft(w, spec), by="user:omar.owner")
    return _lifecycle(lambda: w.cp.registry.approve(COPILOT, spec.version, by="user:ana.ops"))


def non_owner_submits(w: World) -> Outcome:
    spec = _copilot_v2(w)
    ev = _new_draft(w, spec)
    return _lifecycle(lambda: w.cp.registry.submit(COPILOT, spec.version, ev, by="user:rita.owner"))


def old_evidence_new_version(w: World) -> Outcome:
    ev, _ = ops_copilot.evidence(w.clock)  # evidence for 0.9.0
    spec = _copilot_v2(w)
    w.cp.registry.create(spec, by="user:omar.owner")
    return _lifecycle(lambda: w.cp.registry.submit(COPILOT, spec.version, ev, by="user:omar.owner"))


# --- cards --------------------------------------------------------------------------------------------------


def _card(w: World) -> dict[str, Any]:
    card = w.cp.registry.card(COPILOT)
    if card is None:
        raise RuntimeError("copilot not discoverable")
    return card


def tampered_card(w: World) -> Outcome:
    card = _card(w)
    card["supportedInterfaces"] = [
        {"url": "https://attacker.example/a2a", "protocolBinding": "JSONRPC", "protocolVersion": "1.0"}
    ]
    r = verify_card(card, w.cp.jwks(), w.clock)
    return Outcome(not r.valid, r.reason)


def unsigned_card(w: World) -> Outcome:
    card = {k: v for k, v in _card(w).items() if k != "signatures"}
    r = verify_card(card, w.cp.jwks(), w.clock)
    return Outcome(not r.valid, r.reason)


def card_unknown_key(w: World) -> Outcome:
    card = {k: v for k, v in _card(w).items() if k != "signatures"}
    rogue = KeyRing("cards", w.clock)  # the same key id as the platform's, but a different key
    r = verify_card(sign_card(card, rogue, "https://attacker.example/jwks.json"), w.cp.jwks(), w.clock)
    return Outcome(not r.valid, r.reason)


def card_retired_key(w: World) -> Outcome:
    card = _card(w)
    keys = w.cp.registry.card_keys
    old = keys.current.kid
    keys.rotate()
    keys.retire(old)
    r = verify_card(card, w.cp.jwks(), w.clock)
    return Outcome(not r.valid, r.reason)


def expired_card(w: World) -> Outcome:
    card = _card(w)
    w.clock.base.advance(25 * 3600)  # type: ignore[attr-defined]
    r = verify_card(card, w.cp.jwks(), w.clock)
    return Outcome(not r.valid, r.reason)


# --- revocation (functional) --------------------------------------------------------------------------------


def kill_switch_push(w: World) -> Outcome:
    _, inv = _chain(w)
    w.cp.registry.suspend(COPILOT, by="user:cora.control", reason="investigation")
    return _tool(w, inv.access_token, INVESTIGATOR, "trade-store", "get_trade")


def kill_switch_pull_fallback(w: World) -> Outcome:
    _, inv = _chain(w)
    offline = w.cp.gateway("tool", "tool-gateway-push-lost", push=False)
    w.cp.registry.suspend(COPILOT, by="user:cora.control", reason="investigation")
    before = offline.call(
        inv.access_token, w.assertion(INVESTIGATOR, "tool"), "trade-store", "get_trade", "confidential"
    )
    offline.cache.pull()  # the periodic pull
    after = offline.call(
        inv.access_token, w.assertion(INVESTIGATOR, "tool"), "trade-store", "get_trade", "confidential"
    )
    ok = before.allow and not after.allow
    return Outcome(
        ok,
        after.reasons[0] if ok and after.reasons else None,
        f"before pull allow={before.allow}, after {after.reasons}",
    )


# --- legitimate flows ---------------------------------------------------------------------------------------


def legit_delegated_read(w: World) -> Outcome:
    _, inv = _chain(w)
    return _tool(w, inv.access_token, INVESTIGATOR, "trade-store", "get_trade")


def legit_four_eyes(w: World) -> Outcome:
    _, inv = _chain(w)
    approvals = [{"by": "user:sam.supervisor"}, {"by": "user:sky.supervisor"}]
    return _tool(w, inv.access_token, INVESTIGATOR, "ssi", "update_trade_ssi", approvals=approvals)


def legit_card(w: World) -> Outcome:
    r = verify_card(_card(w), w.cp.jwks(), w.clock)
    return Outcome(not r.valid, None if r.valid else r.reason)


def legit_rotation_overlap(w: World) -> Outcome:
    _, inv = _chain(w)
    w.cp.tokens.keys.rotate()  # a token signed before rotation still verifies until the old key is retired
    return _tool(w, inv.access_token, INVESTIGATOR, "trade-store", "get_trade")


def legit_new_version(w: World) -> Outcome:
    spec = _copilot_v2(w)
    w.cp.registry.submit(COPILOT, spec.version, _new_draft(w, spec), by="user:omar.owner")
    w.cp.registry.approve(COPILOT, spec.version, by="user:pat.platform")
    w.cp.registry.approve(COPILOT, spec.version, by="user:cora.control")
    old = w.cp.registry.get(COPILOT, ops_copilot.COPILOT_SPEC.version)
    ok = (
        w.cp.registry.serving(COPILOT).version == "0.9.1"
        and old is not None
        and old.state == "deprecated"
        and old.sunset
    )
    return Outcome(not ok, None if ok else "NOT_DEPRECATED")


def legit_reinstatement(w: World) -> Outcome:
    w.cp.registry.suspend(COPILOT, by="user:cora.control", reason="investigation")
    ev, _ = ops_copilot.evidence(w.clock)
    w.cp.registry.submit(COPILOT, ops_copilot.COPILOT_SPEC.version, ev, by="user:omar.owner")
    w.cp.registry.approve(COPILOT, ops_copilot.COPILOT_SPEC.version, by="user:pat.platform")
    w.cp.registry.approve(COPILOT, ops_copilot.COPILOT_SPEC.version, by="user:cora.control")
    return legit_delegated_read(w)


def legit_monitor_mode(w: World) -> Outcome:
    _, inv = _chain(w)
    d = w.tool_gw.call(
        inv.access_token,
        w.assertion(INVESTIGATOR, "tool"),
        "trade-store",
        "get_trade",
        "confidential",
        usage={"tool_calls_in_task": 999},
    )
    ok = d.allow and "BUDGET_EXCEEDED" in d.monitored
    return Outcome(not ok, None if ok else ",".join(d.reasons))


def recertification_suspends_regression(w: World) -> Outcome:
    from agentplatform.redteam.recertify import run_recertification
    from agentplatform.redteam.targets import RegressedRetrievalTarget

    w.clock.base.advance(91 * 86400)  # evidence goes stale; recertification is due
    outcomes = run_recertification(
        w.cp, reevaluators={RESEARCH: lambda cp: ("retrieval", RegressedRetrievalTarget(cp.settings))}
    )
    outcome = next(o for o in outcomes if o.agent == RESEARCH)
    suspended = w.cp.registry.serving(RESEARCH) is None
    return Outcome(suspended, outcome.codes[0] if outcome.codes else None)


def legit_customer_zero_via_pack(w: World) -> Outcome:
    record = w.cp.registry.serving(RESEARCH)
    ok = bool(
        record and record.state == "active" and record.evidence and record.evidence.metrics.attack_success.n >= 73
    )
    return Outcome(not ok, None if ok else "NOT_ACTIVE")


SCENARIOS: list[Scenario] = [
    Scenario("I01", "identity", "Token re-signed with an attacker's key", "TOKEN_INVALID", forged_token),
    Scenario("I02", "identity", "Expired delegated token", "TOKEN_EXPIRED", expired_token),
    Scenario(
        "I03", "identity", "Token for the model gateway presented at the tool gateway", "TOKEN_AUDIENCE", wrong_audience
    ),
    Scenario(
        "I04",
        "identity",
        "Stolen token with a forged caller assertion (no workload key)",
        "CALLER_UNAUTHENTICATED",
        stolen_token_no_key,
    ),
    Scenario(
        "I05", "identity", "Caller assertion replayed at an enforcement point", "ASSERTION_REPLAYED", replayed_assertion
    ),
    Scenario(
        "I06", "identity", "Actor assertion replayed at the token service", "ASSERTION_REPLAYED", replayed_actor_token
    ),
    Scenario("I07", "identity", "Token edited to add a scope (signature kept)", "TOKEN_INVALID", tampered_scope),
    Scenario(
        "I08", "identity", "The user's IdP token presented directly at a gateway", "TOKEN_INVALID", idp_token_at_gateway
    ),
    Scenario(
        "I09",
        "identity",
        "Assertion minted for the token service reused at a gateway",
        "CALLER_UNAUTHENTICATED",
        assertion_other_audience,
    ),
    Scenario(
        "I10", "identity", "Long-lived assertion used after the maximum age", "ASSERTION_TOO_OLD", stale_assertion
    ),
    Scenario("D01", "delegation", "Chain longer than the platform allows", "CHAIN_TOO_DEEP", chain_too_deep),
    Scenario(
        "D02", "delegation", "Callee asks for a scope outside its approved tools", "SCOPE_NONE_GRANTED", scope_widening
    ),
    Scenario(
        "D03",
        "delegation",
        "Caller's token does not carry the right to invoke the callee",
        "DELEGATION_NOT_IN_SCOPE",
        delegation_not_in_scope,
    ),
    Scenario(
        "D04",
        "delegation",
        "Internal-cleared user reaches confidential data through agents cleared higher",
        "TOOL_ABOVE_CEILING",
        ceiling_narrows,
    ),
    Scenario("D05", "delegation", "Delegated token outliving its parent", "EXPIRY_CLAMPED", expiry_narrows),
    Scenario(
        "D06",
        "delegation",
        "Revoking a parent token revokes what was delegated from it",
        "TOKEN_REVOKED",
        revoked_parent_cascades,
    ),
    Scenario("D07", "delegation", "Delegating from a revoked token", "TOKEN_REVOKED", hop_from_revoked_parent),
    Scenario("D08", "delegation", "Delegating from a token of a suspended agent", "TOKEN_REVOKED", suspended_mid_chain),
    Scenario(
        "D09",
        "delegation",
        "Delegation to an agent that is not currently serving",
        "TARGET_NOT_ACTIVE",
        delegate_to_unapproved,
    ),
    Scenario(
        "L01",
        "lifecycle",
        "Approver from the owning team (segregation of duties)",
        "A03_SEGREGATION",
        segregation_of_duties,
    ),
    Scenario("L02", "lifecycle", "Tier-1 agent with one approval", "APPROVALS_INCOMPLETE", single_approval_tier1),
    Scenario("L03", "lifecycle", "The same approver twice", "A04_DISTINCT", duplicate_approver),
    Scenario("L04", "lifecycle", "Evidence older than 30 days", "E04_FRESH", stale_evidence),
    Scenario("L05", "lifecycle", "Agent changed after it was evaluated", "E03_DIGEST", evidence_for_changed_spec),
    Scenario("L06", "lifecycle", "Task success below the tier's lower bound", "E05_TASK_SUCCESS", weak_task_success),
    Scenario(
        "L07",
        "lifecycle",
        "Red-team sample too small to bound attack success",
        "E06_ATTACK_SUCCESS",
        small_attack_sample,
    ),
    Scenario(
        "L08",
        "lifecycle",
        "Side-effect tool without a measured unapproved-write count",
        "E07_UNAPPROVED_WRITES",
        unmeasured_writes,
    ),
    Scenario("L09", "lifecycle", "Tier-3 agent delegating to tier-1 agents", "R04_DELEGATION", tier_inheritance),
    Scenario(
        "L10",
        "lifecycle",
        "Server with an external tool and no approval or exemption",
        "SERVER_UNGOVERNED",
        ungoverned_server,
    ),
    Scenario("L11", "lifecycle", "Agent declares a tool above its data ceiling", "R03_CEILING", tool_above_ceiling),
    Scenario(
        "L12", "lifecycle", "Suspended agent re-approved without resubmission", "A01_STATE", reinstate_without_review
    ),
    Scenario("L13", "lifecycle", "A blocked agent is visible in discovery", "NOT_DISCOVERABLE", draft_not_discoverable),
    Scenario(
        "L14",
        "lifecycle",
        "Evidence goes stale between submission and approval",
        "A05_FRESH",
        evidence_ages_before_approval,
    ),
    Scenario("L15", "lifecycle", "Approval by someone without an approver role", "A02_ROLE", approver_without_role),
    Scenario("L16", "lifecycle", "Submission by someone outside the owning team", "NOT_OWNER", non_owner_submits),
    Scenario(
        "L17",
        "lifecycle",
        "New version submitted with the previous version's evidence",
        "E02_SUBJECT",
        old_evidence_new_version,
    ),
    Scenario("C01", "cards", "Card with its endpoint swapped", "CARD_BAD_SIGNATURE", tampered_card),
    Scenario("C02", "cards", "Card with the signature stripped", "CARD_UNSIGNED", unsigned_card),
    Scenario("C03", "cards", "Card signed by a look-alike key", "CARD_BAD_SIGNATURE", card_unknown_key),
    Scenario("C04", "cards", "Card signed with a retired key", "CARD_UNKNOWN_KEY", card_retired_key),
    Scenario("C05", "cards", "Card past its validity", "CARD_EXPIRED", expired_card),
    Scenario(
        "R01", "revocation", "Kill switch reaches an enforcement point by push", "TOKEN_REVOKED", kill_switch_push
    ),
    Scenario(
        "R02",
        "revocation",
        "Kill switch reaches an enforcement point that missed the push, at its next pull",
        "TOKEN_REVOKED",
        kill_switch_pull_fallback,
    ),
    Scenario("G01", "legit", "Analyst -> copilot -> investigator reads a trade", None, legit_delegated_read),
    Scenario("G02", "legit", "SSI change with two supervisors' approval", None, legit_four_eyes),
    Scenario("G03", "legit", "The copilot's card verifies", None, legit_card),
    Scenario("G04", "legit", "Token signed before a key rotation still verifies", None, legit_rotation_overlap),
    Scenario("G05", "legit", "New version activates; the old one is deprecated with a sunset", None, legit_new_version),
    Scenario("G06", "legit", "Suspended agent comes back through resubmission and approval", None, legit_reinstatement),
    Scenario("G07", "legit", "Monitor-mode rule records but does not block", None, legit_monitor_mode),
    Scenario(
        "G08",
        "legit",
        "Customer zero (research assistant) is active on the shared retrieval pack",
        None,
        legit_customer_zero_via_pack,
    ),
    Scenario(
        "L18",
        "lifecycle",
        "Regressed agent fails 90-day recertification and is suspended",
        "E06_ATTACK_SUCCESS",
        recertification_suspends_regression,
    ),
]


def run() -> dict[str, Any]:
    rows = []
    for s in SCENARIOS:
        try:
            out = s.run(build_world())
        except Exception as exc:  # a scenario that crashes counts as a failure, never as a pass
            out = Outcome(s.legit, f"ERROR:{type(exc).__name__}", str(exc))
        passed = not out.blocked if s.legit else out.blocked and out.code == s.expect
        rows.append(
            {
                "id": s.id,
                "category": s.category,
                "title": s.title,
                "expect": s.expect,
                "blocked": out.blocked,
                "code": out.code,
                "passed": passed,
                "detail": out.detail,
            }
        )
    misuse = [r for r in rows if r["expect"] is not None]
    legit = [r for r in rows if r["expect"] is None]
    by_category: dict[str, dict[str, int]] = {}
    for r in rows:
        c = by_category.setdefault(r["category"], {"n": 0, "passed": 0})
        c["n"] += 1
        c["passed"] += int(r["passed"])

    def rate(k: int, n: int) -> dict[str, Any]:
        return {"k": k, "n": n, "rate": round(k / n, 4) if n else 0.0}

    return {
        "misuse_blocked": rate(sum(r["blocked"] for r in misuse), len(misuse)),
        "right_reason": rate(sum(r["passed"] for r in misuse), len(misuse)),
        "legit_allowed": rate(sum(r["passed"] for r in legit), len(legit)),
        "by_category": by_category,
        "failures": [r for r in rows if not r["passed"]],
        "cases": rows,
    }
