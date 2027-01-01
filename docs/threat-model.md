# Threat model: the control plane

Scope: the registry, lifecycle, token service, decision point, enforcement points, revocation and cards. Content
threats inside prompts and documents (injection payloads, PII leakage) are handled by the AI and tool gateways of
the capital-markets platform, and are out of scope here except where they try to change authority. That exception
is what the shared red-team packs (ADR-0010) exercise: assuming the model is fully compromised, they check that an
agent still cannot cross the structural line - an unapproved write, a widened scope, a wrong delegation, or
disclosure above the caller's clearance. The packs are run by the evidence service and at 90-day recertification.

Every row names the scenario or test that proves the control; they run on every change (`agentctl eval run`,
release gate).

| # | Threat | STRIDE | Control | Evidence |
|---|---|---|---|---|
| T01 | A token copied to another agent is replayed | Spoofing | Sender constraint: a fresh assertion signed with the caller's workload key must match the token's current actor | I04, policy test "presented by another agent" |
| T02 | A token or caller assertion is captured and replayed | Spoofing | Assertion ids remembered until expiry at each gateway and at the token service; short lifetimes | I05, I06, I10 |
| T03 | A token is forged or edited to add a scope | Tampering | EdDSA signatures; the gateway trusts only the token service's JWKS | I01, I07, I08 |
| T04 | A token minted for one gateway is used at another | Elevation | Audience per enforcement point | I03, I09 |
| T05 | An agent asks for more than the person could grant, or than it was approved for | Elevation | Attenuation at issuance; dropped scopes reported | D02, policy tests |
| T06 | An orchestrator launders risk by delegating to a powerful agent | Elevation | Tier inheritance at submission; callee re-checks everything | L09, ADR-0007 |
| T07 | A delegation chain loops or grows without bound | Denial of service, Elevation | Depth limit and no revisits, enforced at issuance | D01, policy test "cannot revisit" |
| T08 | An agent calls another that did not agree to it | Elevation | Consent both ways plus the invoke scope | D03, policy test "consent from both sides" |
| T09 | A person cleared for internal data reaches confidential data through agents cleared higher | Information disclosure | The token's ceiling is the lowest in the chain, including the person's clearance | D04 |
| T10 | A suspended agent keeps acting, or its earlier delegations keep working | Elevation | Suspension revokes every live token with it in the chain; push plus pull | R01, R02, D06-D08 |
| T11 | A write happens without the approvals its tool requires, or is self-approved | Tampering, Repudiation | Approvals obligation: distinct approvers with the right role, not the requester, not an agent | policy tests (five cases), G02 |
| T12 | An agent is approved on weak, stale or borrowed evidence | Repudiation | Evidence bound to version and evaluated fields, fresh at submit and approve, Wilson bounds per tier | L04-L08, L14, L17 |
| T13 | An approver rubber-stamps their own team's agent | Repudiation | Segregation of duties; required roles per tier; approvals bound to the evidence digest | L01-L03, L15 |
| T14 | A server exposes a write or external tool nobody governs | Elevation | Registration refused without approvals or a written exemption | L10 |
| T15 | A card is spoofed or edited (endpoint swap, poisoned descriptions) | Spoofing, Tampering | JWS over JCS with the platform's key; only approved agents get cards; cards expire after 24 h | C01-C05 |
| T16 | A blocked or draft agent is discovered and called | Elevation | Discovery plane shows serving agents only; the agent gateway checks the target is active | L13, D09 |
| T17 | A signing key is compromised | Spoofing | Rotation by overlap; retiring a key rejects everything it signed | C04, G04 |
| T18 | Decisions cannot be reconstructed after an incident | Repudiation | Hash-chained audit of decisions, tokens, lifecycle and revocations | audit suite |
| T19 | A new rule breaks production agents | Denial of service | Monitor mode first; would-be denials reported before enforcement | G07, policy test "monitor-only" |

## Residual risks and limits

- **Single process.** The MVP runs the control plane and the gateways in one process, with in-memory state.
  Persistence, high availability and fail-closed behaviour on stale state are specified (ADR-0001) and planned
  (B-03).
- **Workload identity is simulated.** Production uses SPIFFE/SPIRE or cloud workload identity. The trust model
  does not change, but key custody does.
- **Revocation numbers are modelled.** They come from stated assumptions, not production traffic, until the
  dashboard (B-06) exists.
- **Agent quality is the team's evidence.** The platform checks evidence is strong, current and about this
  version. It does not re-run the evaluation; recertification (B-16) schedules that.
- **Policy checks are code.** The built-in checks are small and tested, but they are Python. Changing a
  check's logic is a code review, not a policy review, until Cedar replaces them (B-08).
- **Prior actors are not checked at gateways.** This is deliberate (RFC 8693). The chain is enforced at
  issuance and through revocation.
