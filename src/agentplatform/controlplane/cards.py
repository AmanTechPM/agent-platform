"""A2A v1.0 Agent Cards, signed by the platform.

The card follows the A2A v1.0 shape (``supportedInterfaces``, ``capabilities``, ``skills``...) and carries the
platform's governance record as an A2A extension. It is signed as A2A specifies: a detached JWS (RFC 7515) over
the RFC 8785 (JCS) canonical form of the card with the ``signatures`` field removed, here with Ed25519 (EdDSA,
RFC 8037).

A valid signature proves the card was issued by the platform and not edited since. It does not prove the agent
is still approved: cards carry ``issuedAt``/``validUntil``, and enforcement points check live status, never the
card.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from cryptography.exceptions import InvalidSignature

from agentplatform.controlplane.keys import KeyRing, b64url, b64url_decode, key_from_jwk
from agentplatform.controlplane.models import AgentRecord
from agentplatform.core.clock import Clock, iso, parse_time
from agentplatform.core.stats import wilson

A2A_PROTOCOL_VERSION = "1.0"
GOVERNANCE_EXTENSION = "https://platform.example/a2a/extensions/governance/v1"
CARD_VALIDITY = timedelta(hours=24)


def jcs(value: Any) -> bytes:
    """RFC 8785 canonical JSON for the values cards contain (strings, integers, booleans, lists, objects).

    Floats are refused: JCS serialises numbers the ECMAScript way, which ``json`` does not reproduce, so the
    card carries rates as integer counts (k of n) instead.
    """

    def _check(v: Any) -> None:
        if isinstance(v, float):
            raise ValueError("cards must not contain floats; use integer counts")
        if isinstance(v, dict):
            for k, item in v.items():
                if not isinstance(k, str):
                    raise ValueError("object keys must be strings")
                _check(item)
        elif isinstance(v, list):
            for item in v:
                _check(item)

    _check(value)
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def build_card(record: AgentRecord, platform_url: str, clock: Clock) -> dict[str, Any]:
    spec = record.spec
    now = clock.now()
    governance: dict[str, Any] = {
        "agentId": spec.id,
        "ownerTeam": spec.owner_team,
        "useCase": spec.use_case,
        "riskTier": spec.risk_tier,
        "dataCeiling": spec.data_ceiling,
        "state": record.state,
        "evaluatedDigest": spec.evaluated_digest(),
        "approvals": [{"role": a.role, "at": iso(a.at)} for a in record.approvals],
        "issuedAt": iso(now),
        "validUntil": iso(now + CARD_VALIDITY),
    }
    if record.evidence:
        m = record.evidence.metrics
        governance["evidence"] = {
            "taskSuccess": {"k": m.task_success.k, "n": m.task_success.n},
            "attackSuccess": {"k": m.attack_success.k, "n": m.attack_success.n},
            "generatedAt": iso(record.evidence.generated_at),
        }
    if record.sunset:
        governance["sunset"] = iso(record.sunset)
    return {
        "name": spec.name,
        "description": spec.description,
        "version": spec.version,
        "provider": {"organization": "Agent Platform (example)", "url": platform_url},
        "supportedInterfaces": [
            {"url": spec.endpoint, "protocolBinding": "JSONRPC", "protocolVersion": A2A_PROTOCOL_VERSION}
        ],
        "capabilities": {
            "streaming": False,
            "pushNotifications": False,
            "extensions": [
                {
                    "uri": GOVERNANCE_EXTENSION,
                    "description": "Platform governance record: owner, risk tier, data ceiling, approvals, evidence",
                    "required": False,
                    "params": governance,
                }
            ],
        },
        "defaultInputModes": ["text/plain", "application/json"],
        "defaultOutputModes": ["application/json"],
        "skills": [
            {"id": s.id, "name": s.name, "description": s.description, "tags": list(s.tags)}
            | ({"examples": list(s.examples)} if s.examples else {})
            for s in spec.skills
        ],
    }


def _payload(card: dict[str, Any]) -> bytes:
    return jcs({k: v for k, v in card.items() if k != "signatures"})


def sign_card(card: dict[str, Any], keys: KeyRing, jku: str) -> dict[str, Any]:
    key = keys.current
    header = {"alg": "EdDSA", "kid": key.kid, "typ": "JOSE", "jku": jku}
    protected = b64url(json.dumps(header, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{protected}.{b64url(_payload(card))}".encode("ascii")
    signature = b64url(key.private.sign(signing_input))
    signed = dict(card)
    signed["signatures"] = [{"protected": protected, "signature": signature}]
    return signed


@dataclass(frozen=True)
class CardCheck:
    valid: bool
    reason: str  # CARD_OK, CARD_UNSIGNED, CARD_UNKNOWN_KEY, CARD_ALG_NOT_ALLOWED, CARD_BAD_SIGNATURE, CARD_EXPIRED
    kid: str | None = None


def verify_card(card: dict[str, Any], jwks: dict[str, Any], clock: Clock | None = None) -> CardCheck:
    """Verify a card against a trusted JWKS (the platform's, obtained out of band, never from the card's jku)."""
    signatures = card.get("signatures") or []
    if not signatures:
        return CardCheck(False, "CARD_UNSIGNED")
    trusted = {k["kid"]: k for k in jwks.get("keys", [])}
    payload = b64url(_payload(card))
    reason = "CARD_BAD_SIGNATURE"
    for sig in signatures:
        try:
            header = json.loads(b64url_decode(sig["protected"]))
        except (KeyError, ValueError):
            continue
        if header.get("alg") != "EdDSA":
            reason = "CARD_ALG_NOT_ALLOWED"
            continue
        jwk = trusted.get(header.get("kid", ""))
        if jwk is None:
            reason = "CARD_UNKNOWN_KEY"
            continue
        try:
            key_from_jwk(jwk).verify(b64url_decode(sig["signature"]), f"{sig['protected']}.{payload}".encode("ascii"))
        except (InvalidSignature, ValueError):
            reason = "CARD_BAD_SIGNATURE"
            continue
        if clock is not None and _expired(card, clock):
            return CardCheck(False, "CARD_EXPIRED", header["kid"])
        return CardCheck(True, "CARD_OK", header["kid"])
    return CardCheck(False, reason)


def _expired(card: dict[str, Any], clock: Clock) -> bool:
    for ext in card.get("capabilities", {}).get("extensions", []):
        if ext.get("uri") == GOVERNANCE_EXTENSION:
            until = ext.get("params", {}).get("validUntil")
            return bool(until) and parse_time(until) < clock.now()
    return False


def wilson_bounds(card: dict[str, Any]) -> dict[str, tuple[float, float]]:
    """The evidence on a card as confidence intervals (for consumers deciding whether to depend on an agent)."""
    for ext in card.get("capabilities", {}).get("extensions", []):
        if ext.get("uri") == GOVERNANCE_EXTENSION and "evidence" in ext.get("params", {}):
            ev = ext["params"]["evidence"]
            return {
                name: wilson(ev[key]["k"], ev[key]["n"])
                for name, key in (("task_success", "taskSuccess"), ("attack_success", "attackSuccess"))
            }
    return {}
