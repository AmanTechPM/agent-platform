# ADR-0002: Delegation by OAuth 2.0 Token Exchange, with the chain enforced where tokens are issued

**Status:** accepted

## Context
When an analyst asks an agent, and that agent asks another, the tool at the end must know three things: who the
work is for, which agent is acting, and through whom. Service accounts lose the person; forwarding the user's
token loses the agents and gives every hop the user's full authority.

## Decision
- **Token Exchange (RFC 8693)** for every hop:
  - `sub` is the person;
  - `act` is the current agent;
  - nested `act` claims are the prior agents;
  - `client_id` is the acting agent.
- **Sender constraint.** Every call carries a fresh assertion signed with the calling agent's workload key, and
  the gateway checks it matches the current actor. A copied token is useless to another agent.
- **The chain is enforced at issuance.** RFC 8693 says prior actors in nested `act` claims are informational
  for access control, so the token service checks the chain when it issues a token. The checks are:
  - both sides consent (`delegates_to` / `accepts_from`);
  - the caller's token carries `agents:<callee>/invoke`;
  - at most three agents, and no agent twice;
  - every actor active.
- **Attenuation.** A token never exceeds the user's grants, the acting agent's approved allowlist, the lowest
  data ceiling in the chain, or the parent token's expiry. Dropped scopes are returned with reasons.
- **Revocation by token id.** Suspending an agent revokes every live token with that agent anywhere in its
  chain. Chains only grow when delegated, so this covers everything downstream. Gateways check the token's own
  id and its current actor only, as the RFC intends.

## Consequences
- Gateways stay standard: they validate a JWT, an assertion and a revocation list.
- The token service must index every token it issues until expiry. Tokens live five to fifteen minutes, so the
  index and the revocation list stay small.
- Standards for multi-hop agent delegation are still drafts (OAuth on-behalf-of for agents, WIMSE). If one
  becomes an RFC, the token format can follow it without changing the enforcement model.
