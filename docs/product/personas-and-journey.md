# Personas and the developer journey

The personas are hypotheses. The [discovery interviews](discovery/interview-guide.md) are there to confirm or
change them, and nothing here is presented as research findings.

## Personas

| Persona | Job to be done | Pains today (hypothesis) | What the platform gives them |
|---|---|---|---|
| **Agent developer** (application team) | Ship an agent that does a real job, on the framework the team knows | Rebuilds authentication, approvals and audit for every agent; reviews restart from zero; cannot find what already exists | `agentctl new`, framework adapters, one token flow, denials that say why, discovery of existing agents |
| **Use-case owner** (business product owner) | Get value from an agent without owning its risk alone | Cannot tell when it will be approved or what it may do | A blast-radius view in plain terms; approval status with the exact failing check |
| **Control partner** (risk, compliance, model risk) | Know every agent, what it can reach, and that its evidence is real | Learns about agents late; evidence arrives as slides; cannot stop one quickly | Evidence-gated approval with confidence bounds, segregation of duties, a kill switch, a hash-chained audit trail, readable policy tests |
| **Platform operator** (SRE) | Keep the control plane up and every enforcement point consistent | Revocation that only sometimes reaches everyone; no service level for it | Push-with-pull revocation with a modelled bound, embedded decision points, metrics per enforcement point |
| **Architecture board / security architect** | Approve patterns once, not every instance | Each agent invents its own trust model | One identity model (RFC 8693 chains), one decision contract, signed A2A cards, architecture decision records |

## The developer journey

Target times are the product's commitments, to be measured against a baseline from discovery. "Platform today"
is what this repository implements.

| Stage | What the developer does | Friction to remove | Platform today | Target |
|---|---|---|---|---|
| 1. Discover | Searches for an agent that already does the job | Duplicates built because nothing was findable | Discovery plane: search by text and tag, signed cards, approved agents only | Found in under 5 minutes; duplicate warning at registration (B-10) |
| 2. Scaffold | Starts a new agent | Days of boilerplate for identity, gateways, tracing | Manual: write an `AgentSpec` | `agentctl new` in under 30 minutes (B-01) |
| 3. Build | Writes the agent's logic in their framework | Wrapping every call by hand | The token flow and enforcement points, used directly | Adapters, about 20 lines of glue (B-02) |
| 4. Evaluate | Produces evidence | Unclear bar; small test sets pass by luck | Evidence gate with tier thresholds on Wilson bounds; an adapter for one existing eval format | Shared red-team packs (B-04) |
| 5. Submit | Submits version + evidence | Opaque reviews, back-and-forth | Every check returned with its reason (R01-R05, E01-E07) | Self-service portal (B-15) |
| 6. Approve | Waits for approvers | Unclear who, in what order | Two independent roles for tier 1, segregation of duties, approvals bound to the evidence | Median approval cycle under 3 working days |
| 7. Operate | Runs it; gets paged | Denials without explanations; no shared kill switch | Reason codes in every denial, audit trail, suspension with chain revocation | Remediation hints (B-09); revocation dashboards (B-06) |
| 8. Evolve | Ships a new version | Breaking callers | New version, new evidence; the old one deprecated with a 30-day sunset | Recertification every 90 days (B-16) |
| 9. Retire | Turns it off | Zombie agents with live credentials | Retirement revokes tokens; retired agents are never discoverable | - |

## The moments that matter

- **First denial.** The first time a developer is refused, the message decides whether they trust the platform
  or route around it. Every denial has a reason code and, next, a remediation hint (B-09).
- **First rejection at the gate.** The research assistant, customer zero, was blocked with "at least 73
  attacks are needed", then cleared the gate on a shared red-team pack (0/88). A rejection that says exactly
  what to do - and a platform that then hands you the means to do it - is a product feature, not a failure.
- **First incident.** A kill switch that works quickly is what earns the control partner's trust, and with it
  the room to approve more agents faster.
