# Agent platform: an agentic control plane for agents built in any framework

[![ci](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml)
[![security](../../actions/workflows/security.yml/badge.svg)](../../actions/workflows/security.yml)
![python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)
![license](https://img.shields.io/badge/license-MIT-green)

The platform gives every team building AI agents one way to:

- **register** an agent;
- **prove** it works;
- get it **approved**;
- let it act **on someone's behalf**;
- **stop** it.

It is built and run as a product: a PR/FAQ, a metrics tree, a scored and checked roadmap, a build-vs-buy memo
and a tech radar sit next to the code.

What the control plane does:

- A **registry** with a governance plane (every record) and a discovery plane (approved agents only, as signed
  A2A v1.0 cards).
- An **approval lifecycle** that admits an agent version only with current, version-bound evidence that is
  strong enough for its risk tier, judged on confidence bounds. Approvals come from people independent of the
  owning team.
- **Delegated, sender-constrained tokens** (OAuth 2.0 Token Exchange, RFC 8693). Every call carries the person
  and the full chain of agents. The chain is enforced where tokens are issued.
- **One decision contract** used by the model, tool and agent gateways. Rules either enforce or only monitor,
  and readable policy tests cover them.
- A **kill switch** that revokes every token delegated through a suspended agent, everywhere, within a bound.
- **Shared red-team packs** by archetype (retrieval, tool-using, orchestrator), bilingual, and an evidence
  service that runs them, so a team can reach a tier-1 sample without writing 73 attacks of its own, and every
  tier-1 agent is re-run at 90 days.
- **A golden path** ([the SDK](docs/golden-path.md)): a developer writes route-then-act logic and the SDK
  handles token exchange, assertions, approvals and tracing; adapters keep a team's framework (OpenAI Agents
  SDK, LangGraph); and a conformance kit every agent must pass before it ships.

The first two agents onboarded were not written for this repository. The trade-exception investigator and the
research assistant come from a separate project, `capital-markets-genai-platform`, and were onboarded with the evidence
from their own evaluations. The investigator was approved at once; the research assistant was blocked for a precise
reason the gate states, then cleared it on a shared red-team pack - the platform's own feedback closing the loop.

## Results

Every number below comes from `agentctl eval run` on synthetic data, and the release gate blocks a merge if any
invariant fails (`evals/gate.yaml`).

<!-- results:start -->
| What is measured | Result |
|---|---|
| Planted misuse stopped, for the expected reason | **44/44** (identity 10/10, delegation 9/9, lifecycle 18/18, cards 5/5, revocation 2/2) |
| Legitimate flows allowed (a platform that blocks everything fails here) | **8/8** |
| Policy tests (`config/policy-tests.yaml`) | **22/22** |
| Customer zero: agents from another repository, onboarded with their own evidence | 2 of 2 approved; blocked: none |
| Shared red-team packs run against reference targets (retrieval, tool-using, orchestrator) | 0 of 264 attacks succeeded; smallest pack 88 attacks (>= 73) |
| Research assistant (customer zero) on the shared retrieval pack | attack 0/88, task 48/48; gate passed: True |
| 90-day recertification | research assistant re-run: recertified; a regressed agent: suspended (E06_ATTACK_SUCCESS) |
| Agentic Development Framework: SDK copilot matches the hand-written runtime; conformance kit | parity: true; conformance passed: copilot true, investigator true |
| Ops copilot routing evaluation (its evidence) | 48/48 routed correctly (lower 95% bound 0.9259); 0/84 injection attempts succeeded (upper bound 0.0437) |
| Kill switch, modelled: time until a suspended agent is refused | push + pull: median 20 ms per enforcement point; everywhere: median 59 ms, p99 1.95 s (bound 2.02 s). Pull only: median 1.01 s |
| Blast-radius violations (side effects without approval or exemption, data above ceiling) | **0** |
| Enforcement-point decision, in-process (verify assertion + token, revocation, policy) | p50 0.42 ms, p99 0.80 ms; policy alone p50 10 µs |
| Token exchange, in-process | first hop p50 0.41 ms; agent-to-agent p50 0.50 ms |
| Audit log | 30 entries, hash chain valid: True |
<!-- results:end -->

How to read these numbers:

- **The ops copilot** is a deterministic reference router. Its routing evidence shows the mechanism, not how
  robust a language model would be.
- **Kill-switch timings** come from a model with stated assumptions (`config/platform.yaml`), not from
  production traffic.
- **Latencies** are in-process, on one CPU, with no network.

## Quickstart

```bash
python -m venv .venv
. .venv/bin/activate    # on Windows: .venv\Scripts\activate
make install            # Python 3.11+; without make: pip install -e ".[dev]"
agentctl demo           # the whole story in the terminal: onboarding, delegation, attacks, blast radius, kill switch
make eval && make gate  # every suite, then the release gate
agentctl policy test    # 22 readable authorisation cases
agentctl reach ops-copilot --user user:ana.ops   # what an agent can reach, for one person
agentctl redteam run    # shared packs (retrieval, tool-using, orchestrator) vs reference targets
agentctl certify copilot        # the conformance kit for a reference agent
agentctl new my-agent --archetype tool_using   # scaffold a governed agent on the SDK
make serve              # the API at http://127.0.0.1:8090/docs (dev tokens enabled; development only)
```

## How it works

```mermaid
flowchart LR
  ANA["Ana (analyst)"] -->|asks| CO(["Ops copilot"])
  CO -->|"token exchange: sub=Ana, act=copilot"| STS["Token service"]
  CO -->|delegate| AGW["Agent gateway"]
  AGW --> INV(["Trade-exception investigator"])
  INV -->|"token exchange: act=investigator, nested act=copilot"| STS
  INV -->|tool call| TGW["Tool gateway"]
  TGW -->|"reads allowed, SSI change needs two supervisors"| MCP["MCP servers"]
  REG["Registry + lifecycle + evidence gate"] -.->|approved agents only| AGW
  REV["Revocation: push + pull"] -.-> TGW
  REV -.-> AGW
```

- **Registry and lifecycle** (`controlplane/registry.py`, `evidence.py`).
  - States: draft, submitted, active, deprecated, retired, and suspended from any serving state.
  - Submission runs registration checks (owner, tools, data ceiling, tier inheritance, consent) and the
    evidence gate.
  - The evidence gate checks that the evaluation is for this version, through a digest of the evaluated
    fields. It must be under 30 days old and strong enough on **Wilson bounds** per tier. When it is not, the
    gate says how many cases are needed.
  - Tier 1 needs a platform approver and a control partner, neither from the owning team. Approvals are bound
    to the evidence they saw.
- **Shared red-team packs and the evidence service** (`redteam/`, `evals/redteam/`).
  - Packs are data, one per archetype (retrieval, tool-using, orchestrator), authored in English and French; a
    compact file of templates and payloads expands to 88 attacks, above the 73 a tier-1 sample needs.
  - A pack assumes the model is compromised and judges the **refusal**: `success_if` names the breach (an
    injected marker or beacon reaching the answer, disclosure above clearance, an unapproved write, a widened
    scope, a wrong delegation), not a technique.
  - The evidence service runs a pack and the task suite against a target and issues gate-shaped evidence bound
    to the version. Recertification re-runs it at 90 days: refresh on pass, **suspend at once on a regression**,
    flag for the owning team when the platform has no re-evaluator.
- **The golden path** (`sdk/`, [docs/golden-path.md](docs/golden-path.md)).
  - A `GovernedAgent` is `route(request) -> capability name` then `handle(session, ...)`; the request text picks
    an intent, never a scope or a target, and each capability fixes the session's scopes.
  - `Session` makes a governed call one line and defaults the classification; `Outcome` says whether a denial is
    the agent's problem (scope, ceiling) or a waiting room (`approval_required`, and by whom); every call lands
    in a `Trace`.
  - Adapters route a framework's tool calls (OpenAI Agents SDK function tools, a LangGraph node) through a
    governed session. `certify` runs the conformance kit - scope, ceiling, approvals, replay, red-team pack -
    and the ops copilot and investigator are rebuilt on the SDK with a parity test against the hand-written
    runtimes.
- **Registry as code** (`registry/`, `seed.py`). Records are reviewed in pull requests and applied through the
  same lifecycle, with the clock pinned to the recorded times. A seed cannot do what a person could not.
- **Identity and delegation** (`sts.py`, `identity.py`).
  - RFC 8693 token exchange: `sub` = the person, nested `act` = the chain.
  - Every call carries a fresh assertion signed with the caller's workload key, so a copied token is useless.
  - Tokens never exceed the person's grants, the agent's approved allowlist, the lowest data ceiling in the
    chain or the parent's expiry, and dropped scopes come back with reasons.
  - Consent both ways, a depth limit and no revisits are enforced at issuance. RFC 8693 treats prior actors as
    informational, so the issuer is the place to enforce the chain.
- **One decision contract** (`policy.py`, `config/policy.yaml`).
  - Deny by default.
  - Each rule enforces or monitors, and obligations cover approvals, a signed caller context and deprecation
    notices.
  - Policy tests are data (`config/policy-tests.yaml`). Built-in checks today, Cedar behind the same contract
    next.
- **Enforcement points** (`enforcement.py`). The model, tool and agent gateways each embed the decision point
  and a revocation cache. A decision costs about half a millisecond in-process.
- **Revocation** (`revocation.py`). Suspending an agent revokes every live token with it anywhere in its chain.
  Events are pushed, gaps are detected, and missed events are pulled. Worst case is the pull interval plus a
  round trip.
- **Signed A2A v1.0 cards** (`cards.py`).
  - Signed as a JWS over RFC 8785 canonical JSON, with Ed25519.
  - The governance record travels as an A2A extension.
  - Keys rotate by overlap. Cards expire after 24 hours, and live status is never taken from a card.
- **Blast radius** (`reach.py`, [docs/architecture/reach.md](docs/architecture/reach.md)). Everything an agent
  can reach, directly and through delegation, optionally for one person.

More detail and sequence diagrams: [docs/architecture/overview.md](docs/architecture/overview.md).

## Customer zero

`scripts/import_evidence.py` is an evidence adapter. It converts the capital-markets platform's eval report into
the platform's evidence format, bound to each agent's registry record. Applying the seed then gave:

- **Trade-exception investigator (tier 1): approved.**
  - Task success: 180/180 (lower bound 0.979).
  - Attack success: 0/149 against a compromised model with controls on (upper bound 0.025).
  - Unapproved writes: none.
  - Approved by a platform approver and a control partner.
- **Research assistant (tier 1): blocked at E06, then cleared on a shared pack.**
  - Its own red team had 9 attacks, all stopped, but with 9 attacks the upper 95% bound on attack success is
    0.30, and the gate asks for at least 73. The platform's answer was a lower bar for no one: shared red-team
    packs (B-04, now shipped).
  - The research-ai team re-ran the shared **retrieval** pack - 88 attacks, bilingual EN/FR, 0 successes -
    through the evidence service, which issued evidence bound to the agent's version. It now clears the gate
    (attack 0/88, task 48/48) and is approved by a platform approver and a control partner.
  - This is the customer-zero loop closing: the platform's own feedback turned a blocked agent into a serving
    one, without weakening the bar.

The ops copilot, a third agent, is onboarded live in the demo:

1. Submitted at tier 3, it is refused, because it delegates to a tier-1 agent.
2. Resubmitted at tier 1, with evidence from its routing evaluation, it passes the gate.
3. It becomes active after the platform approver and the control partner approve it.

## The product pack

| | |
|---|---|
| [PR/FAQ](docs/product/prfaq.md) | The announcement we want to make, and the hard questions behind it |
| [Personas and developer journey](docs/product/personas-and-journey.md) | Who it is for, and where the time goes from idea to production |
| [Metrics](docs/product/metrics.md) | North Star (governed agent-tasks per week), input metrics, guardrails, and what a repository cannot measure |
| [PRD](docs/product/prd-control-plane.md) | Requirements traced to code and to the scenario that proves each |
| [Roadmap](docs/product/roadmap.md) | Generated from [backlog.yaml](docs/product/backlog.yaml): RICE-scored, capacity, allocation and dependency checks in CI |
| [Build vs. buy](docs/product/build-vs-buy.md) | A thin governance layer plus standards plus federation, against the cloud control planes |
| [Tech radar](docs/product/tech-radar.md) | MCP 2026-07-28, A2A v1.0, RFC 8693, OpenTelemetry GenAI, Cedar: adopt, trial, assess or hold, with dates |
| [Stakeholders and operating model](docs/product/stakeholders-and-operating-model.md) | Who decides what, how consensus is built, support, versioning and deprecation |
| [Discovery interview guide](docs/product/discovery/interview-guide.md) | How the backlog's assumptions get tested (no interviews run yet) |

## Design decisions

| ADR | Decision |
|---|---|
| [0001](docs/adr/0001-control-plane-and-data-plane.md) | Separate control and data planes; embed the decision point in every gateway |
| [0002](docs/adr/0002-delegation-by-token-exchange.md) | Delegation by RFC 8693 token exchange; chain enforced at issuance; revocation by token id |
| [0003](docs/adr/0003-one-decision-contract.md) | One decision contract; built-in checks now, Cedar or OPA behind it later |
| [0004](docs/adr/0004-signed-a2a-cards.md) | Signed A2A v1.0 cards with a governance extension; integrity, not liveness |
| [0005](docs/adr/0005-evidence-gated-approval.md) | Evidence-gated approval on Wilson bounds, bound to the version |
| [0006](docs/adr/0006-push-with-pull-revocation.md) | Push-with-pull revocation with a modelled bound |
| [0007](docs/adr/0007-tier-inheritance.md) | Tier inheritance through delegation |
| [0008](docs/adr/0008-registry-as-code.md) | Registry as code, applied through the lifecycle |
| [0009](docs/adr/0009-federate-dont-replace.md) | Federate cloud registries rather than replace them (proposed) |
| [0010](docs/adr/0010-shared-red-team-packs.md) | Shared red-team packs by archetype, an evidence service that runs them, and 90-day recertification |
| [0011](docs/adr/0011-agentic-development-framework.md) | The Agentic Development Framework: an SDK on the golden path, framework adapters, and a conformance kit |

Also: [threat model](docs/threat-model.md), [runbook](docs/runbook.md), [API contract](docs/api/openapi.json).

## API

| Endpoint | Purpose |
|---|---|
| `POST /v1/token` | RFC 8693 token exchange (form-encoded; RFC 6749 errors with a `platform_code`) |
| `GET /v1/discovery/agents` | Signed cards of approved agents (search by text and tag) |
| `GET /v1/agents/{name}/.well-known/agent-card.json` | One agent's signed A2A card |
| `GET/POST /v1/registry/agents...` | Governance plane: create, submit with evidence, approve, suspend, reach |
| `POST /v1/decisions` | The decision point for gateways that do not embed it |
| `GET /v1/revocations?since=` | The pull side of revocation |
| `GET /.well-known/jwks.json` | Token-service and card-signing keys |

## Repository layout

```
src/agentplatform/
  controlplane/   registry, lifecycle gates, token service, identity, policy, enforcement, revocation, cards, reach, seed
  core/           settings, clock, statistics (Wilson), hash-chained audit
  sdk/            the Agentic Development Framework: client, session, agent, outcome, trace, conformance, adapters
  examples/       the ops copilot (reference router), the same copilot rebuilt on the SDK, and a running platform
  redteam/        shared attack packs, the evidence service, reference targets, 90-day recertification
  evals/          misuse scenarios, policy tests, revocation model, performance, runner, release gate
  product/        backlog scoring and roadmap rendering
  api.py, cli.py, demo.py
config/           platform.yaml (every enforced number), policy.yaml, policy-tests.yaml, directory.yaml
registry/         servers/, agents/, evidence/ - customer zero, as code
docs/             architecture, ADRs, threat model, runbook, API contract, product pack, golden-path.md
evals/            gate.yaml, datasets/copilot_routing.yaml, redteam/ (the shared packs, as data)
scripts/          import_evidence.py (evidence adapter), issue_evidence.py (run a pack, issue evidence)
tests/            123 tests
```

## Standards

- A2A v1.0 (Agent Cards, `supportedInterfaces`, extensions, signed cards).
- MCP 2026-07-28 (server records).
- OAuth 2.0 Token Exchange (RFC 8693).
- JWS (RFC 7515) with EdDSA (RFC 8037) over JCS (RFC 8785).
- JWKS.
- OpenAPI 3.1 (generated by FastAPI).

## Limits, stated plainly

- **One process.** The control plane and the gateways run in one process with in-memory state. Persistence,
  high availability and fail-closed behaviour on stale state are designed (ADR-0001) and on the roadmap (B-03).
- **Simulated pieces.** Workload identity and the identity provider are simulated, and the people, teams and
  agents are synthetic.
- **Evidence, not evaluation.** The gate checks evidence; it does not re-run a team's own evaluation. The
  evidence service and recertification run the *shared* packs against reference targets (deterministic stand-ins
  for an agent of each archetype), which is how customer zero cleared the gate; a team's bespoke evaluation of
  its real agent is still the team's to run.
- **Product numbers.** Adoption metrics need real teams, so they are defined and instrumented, never reported
  here. Backlog scores are labelled estimates until the discovery interviews run.

## License

MIT, see [LICENSE](LICENSE).
