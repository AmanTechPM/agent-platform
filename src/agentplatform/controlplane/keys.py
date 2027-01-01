"""Ed25519 signing keys published as a JWKS, with rotation by overlap.

The token service and the card signer each own a key ring. Rotation adds a new current key and keeps the
previous one published, so tokens and cards signed just before a rotation still verify; retiring a key removes
it from the JWKS, after which anything it signed is rejected.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from agentplatform.core.clock import Clock


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def public_jwk(key: Ed25519PublicKey, kid: str) -> dict[str, Any]:
    raw = key.public_bytes(Encoding.Raw, PublicFormat.Raw)
    return {"kty": "OKP", "crv": "Ed25519", "x": b64url(raw), "kid": kid, "alg": "EdDSA", "use": "sig"}


def key_from_jwk(jwk: dict[str, Any]) -> Ed25519PublicKey:
    if jwk.get("kty") != "OKP" or jwk.get("crv") != "Ed25519":
        raise ValueError("only Ed25519 OKP keys are accepted")
    return Ed25519PublicKey.from_public_bytes(b64url_decode(jwk["x"]))


@dataclass
class SigningKey:
    kid: str
    private: Ed25519PrivateKey
    created_at: datetime

    @property
    def public(self) -> Ed25519PublicKey:
        return self.private.public_key()

    def jwk(self) -> dict[str, Any]:
        return public_jwk(self.public, self.kid)


class KeyRing:
    def __init__(self, prefix: str, clock: Clock) -> None:
        self.prefix = prefix
        self.clock = clock
        self._keys: list[SigningKey] = []
        self._counter = 0
        self.rotate()

    @property
    def current(self) -> SigningKey:
        return self._keys[-1]

    def rotate(self) -> SigningKey:
        self._counter += 1
        key = SigningKey(f"{self.prefix}-{self._counter}", Ed25519PrivateKey.generate(), self.clock.now())
        self._keys.append(key)
        return key

    def retire(self, kid: str) -> None:
        if kid == self.current.kid:
            raise ValueError("rotate before retiring the current key")
        self._keys = [k for k in self._keys if k.kid != kid]

    def public_key(self, kid: str) -> Ed25519PublicKey | None:
        return next((k.public for k in self._keys if k.kid == kid), None)

    def jwks(self) -> dict[str, list[dict[str, Any]]]:
        return {"keys": [k.jwk() for k in self._keys]}
