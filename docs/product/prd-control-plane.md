# PRD: Agentic Control Plane, MVP

*Owner: product manager, agent platform. Status: MVP implemented in this repository; production hardening on the
roadmap. Related: [PR/FAQ](prfaq.md), [roadmap](roadmap.md), [architecture](../architecture/overview.md).*

## Problem

Teams are building agents faster than the firm can govern them. Each team builds its own answers to five
questions:

- who the agent acts for;
- what it may touch;
- who approves its writes;
- how to stop it;
- what proves it works.

Each review starts from zero, nobody has a complete inventory, and an agent that calls another agent leaves no
record of whose authority it used.

## Users

Agent developers, use-case owners, control partners, platform operators and the architecture board
([personas](personas-and-journey.md)).

## Goals (MVP)

1. One registry with a governance plane (every record) and a discovery plane (approved agents only, as signed
   A2A v1.0 cards).
2. One identity model: delegated, sender-constrained tokens with the full chain of agents, issued by OAuth 2.0
   Token Exchange.
3. One decision contract used by the model, tool and agent gateways, with monitor mode for rolling out rules.
4. An approval lifecycle that admits an agent only with current, version-bound, statistically sufficient
   evidence and independent approvals.
5. A kill switch that revokes every token delegated through a suspended agent, everywhere.
6. Proof: a misuse catalogue, policy tests and a release gate, run on every change.

## Non-goals (MVP)

- Judging answer quality. That is the team's evaluation; the platform checks the evidence.
- Content controls (tokenisation, injection screening, DLP). They stay in the AI and tool gateways of the
  capital-markets platform.
- A UI (B-15) and persistence and high availability (B-03); both are on the roadmap. (Framework adapters, B-02,
  and the golden-path SDK, B-01, were on this list and have since shipped - see `docs/golden-path.md`.)

## Requirements

### Functional

| Id | Requirement | Implemented in | Verified by |
|---|---|---|---|
| F1 | Register MCP servers; refuse write or external tools with no approvals and no written exemption | `registry.register_server` | scenario L10 |
| F2 | Agent versions: draft -> submitted -> active -> deprecated -> retired; suspended from serving states; reinstatement only through resubmission | `registry.py` | L12, G05, G06 |
| F3 | Submission gates: owner, tools, ceiling, delegation and tier inheritance, consent (warning) | `evidence.registration_checks` | L09, L11, L16 |
| F4 | Evidence gate: subject, digest of evaluated fields, freshness, Wilson bounds per tier, unapproved writes | `evidence.evidence_checks` | L04-L08, L17, customer zero |
| F5 | Approvals: approver role, segregation of duties, distinct approvers, role coverage per tier, freshness at approval, bound to the evidence digest | `evidence.approval_checks` | L01-L03, L14, L15 |
| F6 | Token exchange per RFC 8693 with nested `act`; attenuation by grants, allowlist, ceiling and parent expiry; dropped scopes reported | `sts.py` | D02-D05, policy tests |
| F7 | Chain rules at issuance: consent both ways, invoke scope, depth, no cycles, every actor active | `sts._check_hop` | D01, D03, D08, policy tests |
| F8 | Enforcement points verify the caller's assertion, token signature, audience, expiry and revocation, then decide | `enforcement.py` | I01-I10 |
| F9 | Policy: deny by default; rules per action; enforce or monitor; obligations (approvals, caller context, deprecation) | `policy.py`, `config/policy.yaml` | policy tests, G07 |
| F10 | Revocation: suspension revokes every live token with the agent in its chain; push plus pull | `revocation.py` | R01, R02, D06, D07 |
| F11 | Signed A2A cards with a governance extension, issued for approved agents only; rotation by overlap | `cards.py` | C01-C05, G03, G04 |
| F12 | Blast radius from the registry, per user | `reach.py` | reach suite |
| F13 | Audit: hash-chained log of every decision, token, lifecycle change and revocation | `core/audit.py` | audit suite |

### Non-functional

| Id | Requirement | Measured |
|---|---|---|
| N1 | Decision at an enforcement point under 10 ms p99 in-process | performance suite (about 1 ms) |
| N2 | Policy evaluation under 2 ms p99 | performance suite (about 0.02 ms) |
| N3 | Suspended agent refused everywhere within 2.1 s (pull interval + round trip) | revocation model |
| N4 | No legitimate flow broken by a control | `legit_allowed` = 100% in the release gate |
| N5 | Every interface is a standard (A2A, MCP, RFC 8693, JWS/JCS, JWKS) or a committed contract (OpenAPI) | API contract test |

## Success metrics

The North Star and input metrics are in [metrics.md](metrics.md). The MVP's exit criterion: two customer-zero
agents onboarded on their own evidence, and the release gate green.

## Risks and open questions

| Risk | Mitigation |
|---|---|
| The paved road is slower than going around it | Velocity is the North Star's leading indicator; golden path first (B-01) |
| Teams cannot produce tier-1 evidence (sample sizes) | Shared red-team packs (B-04); the gate says exactly how many cases are needed |
| Revocation tail depends on the pull interval | A modelled bound, dashboards (B-06); the interval is a setting with a cost |
| Built-in policy checks become a bespoke language | One decision contract; Cedar behind it (B-08) |
| Vendors ship the same features | Federate (B-11) and keep the governance layer thin ([build vs. buy](build-vs-buy.md)) |

Open questions for discovery:

- Which frameworks do teams actually use?
- How long do approvals take today?
- Do control partners prefer reviewing policy tests or prose?
- Who owns an agent's evidence after its team reorganises?
