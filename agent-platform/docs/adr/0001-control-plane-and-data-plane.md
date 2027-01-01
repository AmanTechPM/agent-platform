# ADR-0001: Separate the control plane from the data plane; embed the decision point in every gateway

**Status:** accepted

## Context
Every model call, tool call and agent-to-agent call needs an authorisation decision. A central decision service
is simple to reason about, but it adds a network hop to every call and becomes a single point of failure for
every agent in the firm.

## Decision
- The **control plane** holds the registry, lifecycle, token service, keys, revocation state and audit. It is
  the only place that decides *who may do what*.
- The **data plane** is the model, tool and agent gateways. Each embeds the policy decision point, a copy of
  the policy, the registry data it needs, and a revocation cache fed by push and pull.
- Decisions are local and take microseconds. What the control plane distributes is policy, registry data and
  revocations.
- Failure behaviour (specified here, not yet implemented: the MVP runs control plane and gateways in one
  process):
  - If an enforcement point loses contact with the control plane, it keeps deciding on its last known state
    until that state is older than the pull interval plus a grace period.
  - After that, it refuses writes and external side effects (fail closed) and allows reads only within the
    tokens' remaining lifetime.

## Consequences
- The decision contract must be identical at every gateway. That is why there is one contract (ADR-0003) and
  why the policy file, not the gateway code, decides what applies.
- Staleness is bounded by the revocation design (ADR-0006), not left open.
- A remote decision API (`/v1/decisions`) exists for gateways that cannot embed the library. Both paths use the
  same engine.
