# ADR-0004: Publish approved agents as signed A2A v1.0 cards with a governance extension

**Status:** accepted

## Context
Agents discover each other from cards. A card that can be edited in transit or spoofed is an attack path. Two
examples: an endpoint swapped to an attacker's, or descriptions carrying injected instructions into the caller's
context.

## Decision
- **Shape.** Cards follow A2A v1.0: `supportedInterfaces`, `capabilities`, `skills`, served per agent at
  `/.well-known/agent-card.json`.
- **Governance extension.** The platform's record (owner, tier, data ceiling, approvals, evidence counts,
  `issuedAt`/`validUntil`) travels as an A2A extension in `capabilities.extensions`, so standard clients ignore
  it and platform clients read it.
- **Signature.** The platform signs each card as A2A specifies: a detached JWS (RFC 7515) over the RFC 8785
  (JCS) canonical card without its `signatures` field, with Ed25519. Cards contain no floats, because JCS
  number serialisation is where implementations disagree; rates travel as integer counts.
- **Discovery.** Only approved, serving agents get a card. Verifiers use the platform's JWKS obtained out of
  band, never the card's `jku`.
- **Key rotation by overlap.** A new key signs, the old one stays published until it is retired, then anything
  it signed is rejected.

## Consequences
- A signature proves integrity and origin, not liveness. A card signed yesterday may describe an agent
  suspended today, so enforcement points check live status and never take authority from a card.
- Cards expire after 24 hours, which bounds how long a cached card can mislead a caller about anything else.
