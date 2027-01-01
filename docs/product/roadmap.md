# Roadmap - 2027-Q1

Generated from [`backlog.yaml`](backlog.yaml) by `agentctl product roadmap`; do not edit by hand. Scores are
RICE (reach x impact x confidence / effort in team-weeks) on the product owner's current estimates, which the
discovery interviews are meant to correct. Mandatory items are committed whatever their score.

## Capacity and allocation

This quarter commits **46** of **46.8** plannable team-weeks (52 less a 10% buffer), of which **23** have already shipped.

| Bucket | Team-weeks this quarter | Share | Agreed minimum | |
|---|---|---|---|---|
| strategic | 18 | 39% | 35% | ok |
| developer demand | 8 | 17% | 15% | ok |
| tech debt | 13 | 28% | 15% | ok |
| operational | 6 | 13% | 10% | ok |
| defects | 1 | 2% | 2% | ok |

## Shipped this quarter

| Id | Item | Bucket | Effort | Delivered |
|---|---|---|---|---|
| B-01 | Golden path - `agentctl new` scaffolds a governed agent (SDK, CI, evals, registry record) | strategic | 10 | The agentplatform.sdk package (PlatformClient, Session, GovernedAgent/Capability, Outcome, Trace) so an agent's code is route-then-act with no token, assertion or audience handling; `agentctl new` scaffolds a valid, importable starter; the ops copilot and investigator were rebuilt on it with a parity test; a conformance kit (`certify` / `agentctl certify`) and a release-gate framework suite |
| B-02 | Framework adapters, starting with the OpenAI Agents SDK and LangGraph | developer demand | 6 | A GovernedToolbox seam and thin adapters onto each framework's native extension point - openai_agents (function tools) and langgraph (a graph node) - plus FunctionToolAgent for the framework-agnostic case. A framework's tool call routes through a governed session; an undeclared tool is refused in the toolbox, a declared one is still scope- and ceiling-checked at the gateway |
| B-04 | Shared red-team packs, so teams can reach tier-1 sample sizes without writing 73 attacks each | strategic | 4 | Three archetype packs (retrieval, tool-using, orchestrator), bilingual EN/FR, each expanding to 88 attacks (>= the 73-attack tier-1 floor); an evidence service that runs a pack against a target and issues gate-shaped Evidence; the research assistant re-ran the retrieval pack (0/88) and cleared the gate |
| B-16 | Evidence recertification - re-run tier-1 evaluations every 90 days; suspend on regression | operational | 3 | A recertification driver over the registry's stale-evidence sweep that re-runs the shared pack through the evidence service; a clean re-run refreshes evidence in place, a regression suspends the agent at once (E06), and an agent the platform cannot re-evaluate is reported for its owning team to revalidate |

## Now - committed this quarter

| Id | Item | Bucket | Score | Effort | Outcome | Depends on |
|---|---|---|---|---|---|---|
| B-03 | Persistent, highly available registry, token index and revocation store *(mandatory: Production readiness - the MVP keeps state in memory)* | tech debt | 9 | 8 | Control plane survives a node loss with no lost approvals or revocations; RPO 0, RTO under 5 minutes | - |
| B-05 | MCP 2026-07-28 migration kit - stateless servers, deprecated roots/sampling/logging, conformance checks *(mandatory: Deprecated MCP features have a twelve-month window; migrating late means a flag day)* | tech debt | 6.4 | 5 | Every registered MCP server declares 2026-07-28 and passes the conformance check | - |
| B-09 | Denials carry a remediation hint, not only a reason code | defects | 24 | 1 | Fewer "why was I denied?" support tickets per onboarded team (baseline to be measured) | - |
| B-07 | Tool-contract drift check - registered tools vs what each MCP server exposes at runtime | strategic | 14 | 4 | A tool added to a server without a registry change is refused and reported within one deploy | - |
| B-06 | Revocation service-level dashboard and alerts (fleet-wide time to refuse, push delivery loss) | operational | 10.67 | 3 | Alert when fleet-wide time to refuse exceeds 2 s at p99 or push loss exceeds 2% | - |
| B-10 | Discovery ranking by skill and tag, with a "similar agents exist" warning at registration | developer demand | 7 | 2 | Fewer duplicate agents registered for the same job | - |

## Next - shaped, not committed

| Id | Item | Bucket | Score | Effort | Outcome | Depends on |
|---|---|---|---|---|---|---|
| B-13 | OpenTelemetry GenAI export with pinned convention versions (the conventions are still in development) | operational | 7 | 4 | Traces for every delegation chain in the firm's observability stack; a convention change is a config change | - |
| B-12 | Cost attribution and chargeback per agent and team from gateway telemetry | strategic | 4.67 | 6 | Every model and tool call attributed to an agent, a team and a use case; monthly statement per team | B-13 |
| B-08 | Cedar policy engine behind the same decision contract, shadow-run against the built-in checks | tech debt | 4 | 6 | Identical decisions on every policy test and a week of shadow traffic before switching | - |
| B-11 | Federation - import agents from cloud registries (AWS, Microsoft, Google) as governed drafts | strategic | 2.5 | 8 | One discovery plane across cloud and on-premises agents; no cloud agent serves without platform approval | B-03 |
| B-15 | Self-service onboarding portal - submit, see gate results, request and track approvals | developer demand | 2.25 | 8 | No onboarding step needs a ticket to the platform team | B-01, B-03 |
| B-14 | Progressive tool discovery for large MCP catalogues | strategic | 1.5 | 5 | Agents with access to hundreds of tools load only what a task needs | B-05 |

## Later - direction

| Id | Item | Bucket | Score | Effort | Outcome | Depends on |
|---|---|---|---|---|---|---|
| B-18 | Policy what-if - control partners replay a week of decisions against a proposed rule | strategic | 1.5 | 4 | Every new enforce-mode rule ships with its measured impact on real traffic | B-08 |
| B-19 | Caller-attenuated delegation - the caller narrows what the callee may do | strategic | 1.25 | 4 | An orchestrator can delegate read-only work to an agent that also holds write tools | - |
| B-20 | A2A multi-tenancy (the v1.0 tenant field) for shared agents serving several desks | tech debt | 0.83 | 3 | One agent deployment serves several desks with separate entitlements and audit | - |
| B-17 | Inbound gateway for clients' agents (A2A, signed cards, per-client entitlements) | strategic | 0.5 | 12 | External agents use firm services under the same identity, policy and audit as internal ones | B-03, B-11 |

## Assumptions to test in discovery

- **B-09** - Most support load in a new platform is developers decoding denials
- **B-10** - Teams build agents that already exist because they cannot find them
- **B-11** - Teams will keep building on cloud agent platforms; replacing them is neither possible nor desirable
- **B-14** - Tool-selection accuracy is already a problem for the largest agents; measure before building

## Checks

- All checks pass: capacity, allocation, dependencies, mandatory items.
