# Architecture

The platform separates a **control plane** from a **data plane**:

- **Control plane:** decides who may do what, and records it.
- **Data plane:** sits in the path of every model call, tool call and agent-to-agent call, and enforces those
  decisions locally.

Agents are built in any framework. They meet the platform only through standard interfaces: OAuth 2.0 Token
Exchange for delegation, A2A for agent cards and agent-to-agent calls, and MCP for tools.

```mermaid
flowchart LR
  subgraph People
    U["Analyst"]
    CP["Control partner"]
    DEV["Agent developer"]
  end
  subgraph ControlPlane["Control plane"]
    REG["Registry: governance plane (all records) and discovery plane (approved only)"]
    LIFE["Lifecycle: registration checks, evidence gate, approvals"]
    STS["Token service (RFC 8693)"]
    REV["Revocation service and token index"]
    KEYS["Key rings and JWKS"]
    AUD["Hash-chained audit log"]
  end
  subgraph DataPlane["Data plane (each embeds the decision point and a revocation cache)"]
    MGW["Model gateway"]
    TGW["Tool gateway (MCP)"]
    AGW["Agent gateway (A2A)"]
  end
  IDP["Corporate IdP"]
  WID["Workload identity"]
  A1(["Ops copilot"])
  A2(["Trade-exception investigator"])
  MCP["MCP servers: trade store, SSI, refdata, comms, research index"]
  LLM["Model tiers: internal and external"]
  DEV -->|spec + evidence| LIFE
  CP -->|approve, suspend| LIFE
  LIFE --> REG
  U -->|signs in| IDP
  IDP -->|user token| A1
  WID -->|workload key| A1
  WID -->|workload key| A2
  A1 -->|token exchange| STS
  A2 -->|token exchange| STS
  STS --> REV
  A1 -->|delegate| AGW
  AGW --> A2
  A2 -->|tool call| TGW
  TGW --> MCP
  A1 -->|model call| MGW
  MGW --> LLM
  REV -.->|push + pull| TGW
  REV -.->|push + pull| AGW
  REV -.->|push + pull| MGW
  KEYS -.->|JWKS| TGW
  REG -.->|signed A2A cards| A1
  STS --> AUD
  TGW --> AUD
  LIFE --> AUD
```

## Components

| Component | Code | Responsibility |
|---|---|---|
| Registry | `controlplane/registry.py` | MCP server records (tool contracts) and agent versions. Governance plane for every record, discovery plane for approved agents only. |
| Lifecycle gates | `controlplane/evidence.py` | Registration checks (R01-R05), the evidence gate (E01-E07) and approval checks (A01-A05). |
| Token service | `controlplane/sts.py` | Token exchange with nested `act` chains. Enforces consent, depth, cycles and attenuation at issuance. |
| Identity | `controlplane/identity.py` | Dev IdP (stands in for the corporate IdP), workload identity, signed caller assertions, replay protection. |
| Policy decision point | `controlplane/policy.py` + `config/policy.yaml` | One decision contract, deny by default, enforce or monitor per rule, obligations. |
| Enforcement points | `controlplane/enforcement.py` | Model, tool and agent gateways. They verify the caller and the token, check revocation, then decide. |
| Revocation | `controlplane/revocation.py` | Token index, cascade by chain, push events plus pull. |
| Cards | `controlplane/cards.py` | A2A v1.0 cards with the governance extension, JWS over RFC 8785 JCS, rotation by overlap. |
| Reach | `controlplane/reach.py` | Blast radius from the registry, optionally for one user. |
| API | `api.py` | The HTTP surface: token endpoint, discovery, governance, decisions, revocations. |

## Onboarding an agent

```mermaid
sequenceDiagram
  participant D as Agent developer
  participant R as Registry
  participant G as Gates
  participant P as Platform approver
  participant C as Control partner
  participant W as Workload identity
  D->>R: create draft (spec)
  D->>R: submit version with evidence
  R->>G: registration checks R01-R05 and evidence gate E01-E07
  G-->>R: passed (or every failing check, with the reason)
  P->>R: approve (role, segregation of duties, evidence fresh)
  R-->>P: still submitted, tier 1 needs a control partner too
  C->>R: approve
  R->>W: enroll the agent
  W-->>R: public key (the private key stays with the agent)
  R-->>D: active, discoverable, signed A2A card issued
```

## A delegated call through two agents

```mermaid
sequenceDiagram
  participant A as Ana (analyst)
  participant CO as Ops copilot
  participant S as Token service
  participant AG as Agent gateway
  participant IN as Investigator
  participant TG as Tool gateway
  A->>CO: Why did trade T-1042 fail to settle?
  CO->>S: exchange (Ana's IdP token, copilot assertion, scope agents:investigator/invoke)
  S-->>CO: token sub=Ana, act=copilot
  CO->>AG: delegate to investigator (token + fresh assertion)
  AG-->>CO: allow (consent both ways, scope, target active, ceiling)
  CO->>IN: task + token
  IN->>S: exchange (copilot's token, investigator assertion, tool scopes)
  S-->>IN: token sub=Ana, act=investigator, nested act=copilot
  IN->>TG: ssi/get_ssi_history (token + fresh assertion)
  TG-->>IN: allow
  IN->>TG: ssi/update_trade_ssi
  TG-->>IN: deny APPROVAL_REQUIRED, obligation two ops supervisors
```

## The kill switch

```mermaid
sequenceDiagram
  participant C as Control partner
  participant R as Registry
  participant V as Revocation service
  participant G1 as Gateway (push received)
  participant G2 as Gateway (push lost)
  C->>R: suspend ops copilot
  R->>V: suspend actor
  V->>V: revoke every live token with the copilot anywhere in its chain
  V-->>G1: event (pushed, about 20 ms)
  V--xG2: event (lost)
  G2->>V: periodic pull (every 2 s)
  V-->>G2: missed events
  Note over G1,G2: both now refuse the copilot's tokens and everything delegated from them
```

## Design choices that matter

| Choice | Why | ADR |
|---|---|---|
| Control plane separate from data plane; the decision point embedded in each gateway | No network call per decision. The control plane distributes policy, registry data and revocations. | [0001](../adr/0001-control-plane-and-data-plane.md) |
| Delegation by RFC 8693 token exchange, chain enforced at issuance | RFC 8693 treats prior actors as informational, so the issuer is the place to enforce the chain. Revocation by token id keeps gateways standard. | [0002](../adr/0002-delegation-by-token-exchange.md) |
| One decision contract, built-in checks now, Cedar or OPA later | The contract is the long-lived part. The engine can change behind it. | [0003](../adr/0003-one-decision-contract.md) |
| Signed A2A cards with a governance extension | Integrity of what agents learn about each other. Live status is never taken from the card. | [0004](../adr/0004-signed-a2a-cards.md) |
| Evidence-gated approval on confidence bounds | A catalogue does not say whether an agent works. The bar scales with risk and sample size. | [0005](../adr/0005-evidence-gated-approval.md) |
| Push-with-pull revocation | Push is fast, pull bounds the worst case. The pull interval is a priced setting. | [0006](../adr/0006-push-with-pull-revocation.md) |
| Tier inheritance through delegation | Risk cannot be laundered through an orchestrator. | [0007](../adr/0007-tier-inheritance.md) |
| Registry as code, applied through the lifecycle | Reviewed in pull requests, and a seed cannot do what a person could not. | [0008](../adr/0008-registry-as-code.md) |
| Federate cloud registries rather than replace them | Teams build where it suits them; the firm keeps one view and one kill switch. | [0009](../adr/0009-federate-dont-replace.md) |
| Shared red-team packs by archetype, run by an evidence service, re-run at 90 days | 73 attacks per agent does not scale; attacks are reusable across agents of the same shape. The platform's answer to a weak sample is a shared asset, not a lower bar. | [0010](../adr/0010-shared-red-team-packs.md) |
| An SDK on the golden path, framework adapters, and a conformance kit | The control plane is adopted only if a governed agent is easier to build than an ungoverned one; teams keep their framework and inherit the controls. | [0011](../adr/0011-agentic-development-framework.md) |

The blast radius of every serving agent is in [reach.md](reach.md), generated from the registry.
