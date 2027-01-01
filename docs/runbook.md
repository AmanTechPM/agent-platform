# Runbook

## Suspend an agent (kill switch)

Who may suspend:

- control partners;
- platform operators;
- members of the agent's owning team.

Steps:

1. `POST /v1/registry/agents/<name>/suspend` with a reason, or `registry.suspend(...)`. The response gives the
   number of live tokens revoked: every token with the agent anywhere in its chain.
2. Confirm propagation. `GET /v1/revocations?since=<seq>` shows the event. Every gateway refuses within the
   pull interval plus one round trip (2.1 s by design). If one does not, page the platform on-call: it is a
   gateway that is not pulling.
3. The agent's card disappears from discovery immediately.
4. To bring it back, the owning team submits again with current evidence, and the approvals run again.
   Suspension has no "undo".

## A team says "my agent was denied"

1. Find the decision in the audit log. Every denial records:
   - the enforcement point;
   - the action and resource;
   - the chain (`sub` and actors);
   - the reason codes and the decision id.
2. Common reasons:

| Reason | Meaning | What the team does |
|---|---|---|
| `SCOPE_MISSING` | The token does not carry the scope for this tool, model tier or agent | Request it at token exchange; check `dropped_scopes` in the response for why it was not granted |
| `TOOL_NOT_ALLOWED` | The tool is not in the agent's approved allowlist | Add it in a new version: new evidence, new approvals |
| `APPROVAL_REQUIRED` | A write or external tool needs approvals | Collect them; the obligation lists the count and roles |
| `ACTOR_MISMATCH` | The token belongs to a different agent | Exchange your own token; never forward another agent's |
| `TOKEN_REVOKED` | The token, or something it was delegated from, was revoked | Get a new token; if the agent was suspended, see above |
| `TARGET_NOT_ACTIVE` | Delegation to an agent that is not approved or is suspended | Wait for its approval, or use another agent |
| `DATA_ABOVE_CEILING` / `TOOL_ABOVE_CEILING` | The data is above the lowest ceiling in the chain (including the person's clearance) | Expected behaviour; the person or an agent in the chain is not cleared |
| `MODEL_TIER_NOT_ELIGIBLE` | Confidential data to an external model, or restricted data to any | Route to an internal model |

## A submission was rejected at the gate

`agentctl registry show <agent>` lists every check with its detail. The evidence checks (E04-E07) say exactly
what is short, for example "with zero successes, at least 73 attacks are needed". The platform does not lower
the bar; point the team to the shared red-team packs and the evidence service (`agentctl redteam run` to see the
packs run against the reference targets; `scripts/issue_evidence.py <agent>` to produce evidence for an agent
whose archetype the platform can re-evaluate).

## Recertify a serving agent (90-day revalidation)

1. `registry.stale_evidence(now)` lists every serving agent past the 90-day window.
2. Run the recertification driver (`agentplatform.redteam.recertify.run_recertification(cp)`). For each stale
   agent it re-runs the shared pack through the evidence service and calls `registry.recertify`.
3. Read the outcome:
   - **recertified** - the re-run still clears the gate; evidence is refreshed in place, same version, same
     approvals, no action needed.
   - **suspended** - the re-run regressed (for example `E06_ATTACK_SUCCESS`); the agent is pulled from serving
     at once. Treat it as an incident: tell the owning team, and it returns only by resubmission with fresh
     evidence.
   - **awaiting_team_reevaluation** - the platform has no re-evaluator for this agent's archetype; the owning
     team runs its own evaluation and submits recertification. The agent keeps serving until it does, so chase
     it before the next report.

## Rotate a signing key

1. `keys.rotate()` on the token-service or card key ring. The new key signs; the old one stays in the JWKS.
2. Wait for the longest token lifetime (15 minutes) and the card validity (24 hours).
3. `keys.retire(<old kid>)`. Anything still signed with it is rejected from then on (scenarios C04, G04).

For a compromised key, skip step 2. Retire it immediately and accept that live tokens and cards signed with it
fail; agents simply exchange again.

## Roll out a new policy rule

1. Add the rule to `config/policy.yaml` with `mode: monitor`, and add policy tests for the behaviour you expect.
2. Watch the would-be denials (`monitored` in decisions) for a week with the affected teams.
3. Switch to `mode: enforce` in a reviewed change once the would-be denials are understood.
