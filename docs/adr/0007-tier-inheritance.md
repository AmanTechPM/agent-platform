# ADR-0007: An agent is governed at least as strictly as any agent it delegates to

**Status:** accepted

## Context
An orchestrator with no tools of its own looks low-risk. If it can delegate to an agent that changes payment
instructions, it can cause that change on someone's behalf. Rating it by its own tools would let risk be
laundered through orchestration.

## Decision
- **Tier inheritance.** At submission, an agent's risk tier must be at least as strict as the strictest tier
  among its `delegates_to` (`delegation.tier_inheritance`). The ops copilot delegates to a tier-1 agent, so it
  is tier 1. Submitting it as tier 3 is refused (R04).
- **Callees re-check everything.** Delegation never bypasses the callee's controls: user grants, its own
  allowlist, approvals for writes and data ceilings are all checked again.

## Consequences
- Orchestrators carry the heaviest evidence and approval requirements, which matches the blast radius
  (`agentctl reach`).
- Teams may split a broad orchestrator into narrower ones, to keep low-risk routes on lighter governance. That
  is a design pressure we want.
