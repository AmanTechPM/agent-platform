"""The token service: OAuth 2.0 Token Exchange (RFC 8693) for agents acting on behalf of people.

Two kinds of exchange, both ``grant_type=urn:ietf:params:oauth:grant-type:token-exchange``:

* **First hop** - ``subject_token`` is the user's IdP token, ``actor_token`` the agent's signed assertion.
  The agent gets a token with ``sub`` = the user and ``act`` = the agent.
* **Agent to agent** - ``subject_token`` is a platform token held by the calling agent, ``actor_token`` the
  callee's assertion. The callee gets a token whose ``act`` nests the caller's (RFC 8693 section 4.1: the
  outermost ``act`` is the current actor, nested ones are prior actors).

What the platform adds, because RFC 8693 leaves chain enforcement to the issuer, is checked here at issuance:

* both sides consent (the caller lists the callee in ``delegates_to``, the callee lists the caller in
  ``accepts_from``) and the caller's token carries ``agents:<callee>/invoke``;
* the chain is at most ``max_chain_depth`` agents long and never revisits an agent;
* every actor in the chain is approved and not suspended;
* the new token never exceeds the user's grants, the acting agent's approved allowlist, the lowest data
  ceiling in the chain, or the parent token's expiry.

Requested scopes that fail those tests are dropped and reported back, so a developer can see exactly what was
not granted and why.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

import jwt

from agentplatform.controlplane.directory import Directory
from agentplatform.controlplane.identity import (
    NO_TIME_CHECKS,
    DevIdP,
    ReplayGuard,
    TokenError,
    check_times,
    verify_assertion,
)
from agentplatform.controlplane.keys import KeyRing
from agentplatform.controlplane.revocation import IssuedRecord, RevocationService
from agentplatform.core.audit import AuditLog
from agentplatform.core.clock import Clock
from agentplatform.core.config import Settings

# OAuth URNs (RFC 8693 section 3), not secrets
TOKEN_EXCHANGE = "urn:ietf:params:oauth:grant-type:token-exchange"  # noqa: S105  # nosec B105
ACCESS_TOKEN = "urn:ietf:params:oauth:token-type:access_token"  # noqa: S105  # nosec B105
JWT_TOKEN = "urn:ietf:params:oauth:token-type:jwt"  # noqa: S105  # nosec B105
BEARER = "Bearer"


class ExchangeError(Exception):
    """An RFC 6749/8693 error response: ``error`` is the OAuth code, ``code`` the platform's reason."""

    def __init__(self, error: str, code: str, description: str = "") -> None:
        super().__init__(f"{error}/{code}: {description}")
        self.error = error
        self.code = code
        self.description = description or code


@dataclass(frozen=True)
class Principal:
    """The verified content of a platform token, as enforcement points and the policy see it."""

    user: str
    chain: tuple[str, ...]  # current actor first
    scope: frozenset[str]
    ceiling: str
    jti: str
    exp: int
    audience: tuple[str, ...] = ()

    @property
    def actor(self) -> str:
        return self.chain[0]


@dataclass
class IssuedToken:
    access_token: str
    principal: Principal
    granted: list[str]
    dropped: dict[str, str] = field(default_factory=dict)  # scope -> reason
    expires_in: int = 0

    def response(self) -> dict[str, Any]:
        """The RFC 8693 section 2.2.1 response body (plus the platform's ``dropped_scopes`` for developers)."""
        body: dict[str, Any] = {
            "access_token": self.access_token,
            "issued_token_type": ACCESS_TOKEN,
            "token_type": BEARER,
            "expires_in": self.expires_in,
            "scope": " ".join(self.granted),
        }
        if self.dropped:
            body["dropped_scopes"] = self.dropped
        return body


def nest_act(chain: tuple[str, ...]) -> dict[str, Any]:
    """('B', 'A') -> {'sub': 'B', 'act': {'sub': 'A'}}"""
    act: dict[str, Any] | None = None
    for actor in reversed(chain):
        act = {"sub": actor, **({"act": act} if act else {})}
    if act is None:
        raise ValueError("empty chain")
    return act


def unnest_act(act: dict[str, Any] | None) -> tuple[str, ...]:
    chain: list[str] = []
    while act:
        chain.append(str(act["sub"]))
        act = act.get("act")
    return tuple(chain)


def scope_target(scope: str) -> tuple[str, str]:
    """'tools:ssi/get_ssi' -> ('tools', 'ssi/get_ssi')"""
    kind, _, rest = scope.partition(":")
    return kind, rest


class TokenService:
    def __init__(
        self,
        settings: Settings,
        registry: Any,  # Registry; typed loosely to avoid an import cycle
        directory: Directory,
        idp: DevIdP,
        keys: KeyRing,
        revocations: RevocationService,
        audit: AuditLog,
        clock: Clock,
    ) -> None:
        self.settings = settings
        self.registry = registry
        self.directory = directory
        self.idp = idp
        self.keys = keys
        self.revocations = revocations
        self.audit = audit
        self.clock = clock
        self.replay = ReplayGuard(clock)

    # verification ------------------------------------------------------------------------------------------
    def verify(self, token: str, audience: str | None = None) -> Principal:
        """Verify a platform-issued token (signature, issuer, audience, time) and return its principal."""
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise TokenError("TOKEN_INVALID", "malformed token") from exc
        key = self.keys.public_key(str(header.get("kid", "")))
        if key is None:
            raise TokenError("TOKEN_INVALID", "unknown signing key")
        try:
            claims = jwt.decode(
                token,
                key,
                algorithms=["EdDSA"],
                issuer=self.settings.issuer,
                audience=audience,
                options={**NO_TIME_CHECKS, "verify_aud": audience is not None},
            )
        except jwt.InvalidAudienceError as exc:
            raise TokenError("TOKEN_AUDIENCE", f"not issued for {audience}") from exc
        except jwt.PyJWTError as exc:
            raise TokenError("TOKEN_INVALID", type(exc).__name__) from exc
        check_times(claims, self.clock, self.settings.clock_skew)
        aud = claims.get("aud", [])
        return Principal(
            user=str(claims["sub"]),
            chain=unnest_act(claims.get("act")),
            scope=frozenset(str(claims.get("scope", "")).split()),
            ceiling=str(claims["plt_ceiling"]),
            jti=str(claims["jti"]),
            exp=int(claims["exp"]),
            audience=tuple(aud if isinstance(aud, list) else [aud]),
        )

    def verify_user_token(self, token: str) -> str:
        """Verify a token from the identity provider (audience: this token service) and return the user id."""
        try:
            header = jwt.get_unverified_header(token)
            key = self.idp.keys.public_key(str(header.get("kid", "")))
            if key is None:
                raise TokenError("SUBJECT_INVALID", "unknown IdP key")
            claims = jwt.decode(
                token,
                key,
                algorithms=["EdDSA"],
                issuer=self.settings.idp_issuer,
                audience=self.settings.issuer,
                options=NO_TIME_CHECKS,
            )
        except jwt.PyJWTError as exc:
            raise TokenError("SUBJECT_INVALID", type(exc).__name__) from exc
        check_times(claims, self.clock, self.settings.clock_skew)
        return str(claims["sub"])

    # exchange ----------------------------------------------------------------------------------------------
    def exchange(
        self,
        *,
        grant_type: str = TOKEN_EXCHANGE,
        subject_token: str,
        subject_token_type: str = JWT_TOKEN,
        actor_token: str,
        actor_token_type: str = JWT_TOKEN,
        scope: list[str] | str,
        audience: list[str] | None = None,
    ) -> IssuedToken:
        try:
            issued = self._exchange(
                grant_type, subject_token, subject_token_type, actor_token, actor_token_type, scope, audience
            )
        except ExchangeError as exc:
            self.audit.append("token.refused", error=exc.error, code=exc.code, detail=exc.description)
            raise
        self.audit.append(
            "token.issued",
            jti=issued.principal.jti,
            sub=issued.principal.user,
            chain=list(issued.principal.chain),
            granted=issued.granted,
            dropped=issued.dropped,
        )
        return issued

    def _exchange(
        self,
        grant_type: str,
        subject_token: str,
        subject_token_type: str,
        actor_token: str,
        actor_token_type: str,
        scope: list[str] | str,
        audience: list[str] | None,
    ) -> IssuedToken:
        if grant_type != TOKEN_EXCHANGE:
            raise ExchangeError("unsupported_grant_type", "GRANT_TYPE", grant_type)
        if subject_token_type not in (JWT_TOKEN, ACCESS_TOKEN) or actor_token_type != JWT_TOKEN:
            raise ExchangeError("invalid_request", "TOKEN_TYPE", "subject and actor tokens are JWTs")
        requested = scope.split() if isinstance(scope, str) else list(scope)
        if not requested:
            raise ExchangeError("invalid_scope", "SCOPE_EMPTY", "request at least one scope")

        # 1. the actor proves who it is, and must be an approved, unsuspended agent
        try:
            actor = verify_assertion(
                actor_token,
                audience=self.settings.issuer,
                public_jwk_for=self.registry.public_jwk,
                clock=self.clock,
                skew=self.settings.clock_skew,
                max_age=self.settings.assertion_max_age,
                replay=self.replay,
            )
        except TokenError as exc:
            raise ExchangeError("invalid_request", exc.code, exc.detail) from exc
        record = self.registry.serving(actor)
        if record is None or actor in self.revocations.suspended:
            raise ExchangeError("invalid_request", "ACTOR_NOT_ACTIVE", f"{actor} is not approved and active")

        # 2. the subject: a user (first hop) or a platform token held by the calling agent (agent to agent)
        try:
            unverified = jwt.decode(subject_token, options={"verify_signature": False})
        except jwt.PyJWTError as exc:
            raise ExchangeError("invalid_request", "SUBJECT_INVALID", "malformed subject token") from exc
        parent: Principal | None = None
        if unverified.get("iss") == self.settings.idp_issuer:
            try:
                user = self.verify_user_token(subject_token)
            except TokenError as exc:
                raise ExchangeError("invalid_request", exc.code, exc.detail) from exc
            chain: tuple[str, ...] = ()
            if not self.directory.may_delegate(user, f"agents:{record.spec.short}/invoke"):
                raise ExchangeError("invalid_request", "DELEGATION_NOT_GRANTED", f"{user} may not use {actor}")
        elif unverified.get("iss") == self.settings.issuer:
            try:
                parent = self.verify(subject_token)
            except TokenError as exc:
                raise ExchangeError("invalid_request", exc.code, exc.detail) from exc
            if self.revocations.is_revoked(parent.jti):
                raise ExchangeError("invalid_request", "TOKEN_REVOKED", parent.jti)
            user, chain = parent.user, parent.chain
            self._check_hop(parent, actor, record)
        else:
            raise ExchangeError("invalid_request", "SUBJECT_INVALID", "unknown subject token issuer")

        person = self.directory.get(user)
        if person is None:
            raise ExchangeError("invalid_request", "SUBJECT_UNKNOWN", user)

        # 3. attenuation: grants, allowlist, ceiling, expiry
        granted, dropped = [], {}
        for s in requested:
            reason = self._scope_problem(s, user, record)
            if reason:
                dropped[s] = reason
            else:
                granted.append(s)
        if not granted:
            raise ExchangeError(
                "invalid_scope", "SCOPE_NONE_GRANTED", "; ".join(f"{k}: {v}" for k, v in dropped.items())
            )
        audiences = list(self.settings.audiences.values())
        if audience:
            unknown = [a for a in audience if a not in audiences]
            if unknown:
                raise ExchangeError("invalid_target", "AUDIENCE_UNKNOWN", ", ".join(unknown))
            audiences = list(audience)
        ceiling = self.settings.lowest(
            person.clearance, record.spec.data_ceiling, *([parent.ceiling] if parent else [])
        )
        now = self.clock.timestamp()
        exp = now + self.settings.token_ttl(record.spec.risk_tier)
        if parent:
            exp = min(exp, parent.exp)
        new_chain = (actor, *chain)
        jti = uuid.uuid4().hex
        claims = {
            "iss": self.settings.issuer,
            "sub": user,
            "aud": audiences,
            "iat": now,
            "nbf": now,
            "exp": exp,
            "jti": jti,
            "client_id": actor,
            "scope": " ".join(granted),
            "act": nest_act(new_chain),
            "plt_ceiling": ceiling,
            "plt_tier": record.spec.risk_tier,
            **({"plt_parent": parent.jti} if parent else {}),
        }
        token = jwt.encode(claims, self.keys.current.private, algorithm="EdDSA", headers={"kid": self.keys.current.kid})
        self.revocations.record(IssuedRecord(jti, user, new_chain, parent.jti if parent else None, exp))
        principal = Principal(user, new_chain, frozenset(granted), ceiling, jti, exp, tuple(audiences))
        return IssuedToken(token, principal, granted, dropped, exp - now)

    def _check_hop(self, parent: Principal, actor: str, record: Any) -> None:
        caller_id = parent.actor
        caller = self.registry.serving(caller_id)
        if caller is None or caller_id in self.revocations.suspended:
            raise ExchangeError("invalid_request", "CALLER_NOT_ACTIVE", f"{caller_id} is not active")
        if actor in parent.chain:
            raise ExchangeError("invalid_request", "DELEGATION_CYCLE", f"{actor} is already in the chain")
        if len(parent.chain) + 1 > self.settings.max_chain_depth:
            raise ExchangeError(
                "invalid_request", "CHAIN_TOO_DEEP", f"{len(parent.chain) + 1} > {self.settings.max_chain_depth}"
            )
        if actor not in caller.spec.delegates_to or caller_id not in record.spec.accepts_from:
            raise ExchangeError("invalid_request", "DELEGATION_NOT_ALLOWED", f"{caller_id} -> {actor} is not mutual")
        if f"agents:{record.spec.short}/invoke" not in parent.scope:
            raise ExchangeError(
                "invalid_request", "DELEGATION_NOT_IN_SCOPE", f"token lacks agents:{record.spec.short}/invoke"
            )
        for prior in parent.chain:
            if prior in self.revocations.suspended or self.registry.serving(prior) is None:
                raise ExchangeError("invalid_request", "CHAIN_ACTOR_NOT_ACTIVE", prior)

    def _scope_problem(self, scope: str, user: str, record: Any) -> str | None:
        kind, target = scope_target(scope)
        spec = record.spec
        if kind == "tools":
            if target not in spec.tools:
                return "not in the agent's approved tools"
            server, _, tool = target.partition("/")
            if self.registry.tool(server, tool) is None:
                return "tool is not registered on an active server"
        elif kind == "models":
            if target not in spec.models:
                return "model tier not approved for this agent"
        elif kind == "agents":
            name = target.removesuffix("/invoke")
            if not target.endswith("/invoke") or f"agent:{name}" not in spec.delegates_to:
                return "not in the agent's approved delegates"
        else:
            return "unknown scope kind"
        if not self.directory.may_delegate(user, scope):
            return "the user does not hold this grant"
        return None
