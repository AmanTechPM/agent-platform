"""Who is calling: users (via the identity provider) and agents (via workload identity).

* ``DevIdP`` stands in for the corporate identity provider: it signs short-lived user tokens for the token
  service. Production uses the firm's IdP; nothing else in the platform changes.
* ``WorkloadIdentity`` stands in for SPIFFE/SPIRE or cloud workload identity: each approved agent gets an
  Ed25519 key, the registry stores only the public half, and the agent proves who it is with short-lived signed
  assertions (RFC 7523 style) - to the token service as ``actor_token``, and to an enforcement point on every
  call, which is what makes the platform's tokens sender-constrained.

JWT time claims are checked here against the injected clock (PyJWT's own expiry checks use the wall clock), so
expiry is testable and consistent across the platform.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from agentplatform.controlplane.keys import KeyRing, key_from_jwk, public_jwk
from agentplatform.core.clock import Clock


class TokenError(Exception):
    """A token or assertion that cannot be accepted; ``code`` is a stable reason code."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


NO_TIME_CHECKS = {"verify_exp": False, "verify_iat": False, "verify_nbf": False}


def check_times(claims: dict[str, Any], clock: Clock, skew: int, max_age: int | None = None) -> None:
    now = clock.timestamp()
    if "exp" not in claims or now > int(claims["exp"]) + skew:
        raise TokenError("TOKEN_EXPIRED", f"exp={claims.get('exp')} now={now}")
    if int(claims.get("nbf", 0)) > now + skew:
        raise TokenError("TOKEN_NOT_YET_VALID")
    if max_age is not None and now - int(claims.get("iat", 0)) > max_age + skew:
        raise TokenError("ASSERTION_TOO_OLD", f"iat={claims.get('iat')} now={now}")


class DevIdP:
    """Development identity provider for the people in ``config/directory.yaml``."""

    def __init__(self, issuer: str, audience: str, clock: Clock) -> None:
        self.issuer = issuer
        self.audience = audience
        self.clock = clock
        self.keys = KeyRing("idp", clock)

    def issue(self, user_id: str, ttl: int = 3600, audience: str | None = None) -> str:
        now = self.clock.timestamp()
        claims = {
            "iss": self.issuer,
            "sub": user_id,
            "aud": audience or self.audience,
            "iat": now,
            "exp": now + ttl,
            "jti": uuid.uuid4().hex,
        }
        return jwt.encode(claims, self.keys.current.private, algorithm="EdDSA", headers={"kid": self.keys.current.kid})


@dataclass
class WorkloadIdentity:
    """Issues agents their keys and signs their assertions (the agent-runtime side of workload identity)."""

    clock: Clock
    _keys: dict[str, Ed25519PrivateKey] = field(default_factory=dict)

    def enroll(self, agent_id: str) -> dict[str, Any]:
        key = Ed25519PrivateKey.generate()
        self._keys[agent_id] = key
        return public_jwk(key.public_key(), f"{agent_id}#1")

    def enrolled(self, agent_id: str) -> bool:
        return agent_id in self._keys

    def assertion(self, agent_id: str, audience: str, ttl: int = 30) -> str:
        if agent_id not in self._keys:
            raise TokenError("CALLER_UNAUTHENTICATED", f"{agent_id} has no workload identity")
        now = self.clock.timestamp()
        claims = {
            "iss": agent_id,
            "sub": agent_id,
            "aud": audience,
            "iat": now,
            "exp": now + ttl,
            "jti": uuid.uuid4().hex,
        }
        return jwt.encode(claims, self._keys[agent_id], algorithm="EdDSA", headers={"kid": f"{agent_id}#1"})


@dataclass
class ReplayGuard:
    """Remembers assertion ids until they expire, so a captured assertion cannot be replayed."""

    clock: Clock
    _seen: dict[str, int] = field(default_factory=dict)

    def use(self, jti: str, exp: int) -> None:
        now = self.clock.timestamp()
        self._seen = {j: e for j, e in self._seen.items() if e >= now}
        if jti in self._seen:
            raise TokenError("ASSERTION_REPLAYED", jti)
        self._seen[jti] = exp


def verify_assertion(
    assertion: str,
    *,
    audience: str,
    public_jwk_for: Any,
    clock: Clock,
    skew: int,
    max_age: int,
    replay: ReplayGuard | None = None,
) -> str:
    """Verify an agent's signed assertion and return the agent id it proves."""
    try:
        unverified = jwt.decode(assertion, options={"verify_signature": False})
    except jwt.PyJWTError as exc:
        raise TokenError("CALLER_UNAUTHENTICATED", "malformed assertion") from exc
    agent_id = str(unverified.get("iss", ""))
    if unverified.get("sub") != agent_id:
        raise TokenError("CALLER_UNAUTHENTICATED", "iss and sub differ")
    jwk = public_jwk_for(agent_id)
    if jwk is None:
        raise TokenError("CALLER_UNAUTHENTICATED", f"{agent_id} has no registered workload key")
    try:
        claims = jwt.decode(
            assertion, key_from_jwk(jwk), algorithms=["EdDSA"], audience=audience, options=NO_TIME_CHECKS
        )
    except jwt.InvalidAudienceError as exc:
        raise TokenError("CALLER_UNAUTHENTICATED", "assertion for another audience") from exc
    except jwt.PyJWTError as exc:
        raise TokenError("CALLER_UNAUTHENTICATED", "bad assertion signature") from exc
    check_times(claims, clock, skew, max_age=max_age)
    if replay is not None:
        replay.use(str(claims.get("jti", "")), int(claims["exp"]))
    return agent_id
