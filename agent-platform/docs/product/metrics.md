# Metrics: what success means and how it is measured

## North Star

**Governed agent-tasks completed per week**: tasks completed by approved agents, through the platform's
enforcement points, with a complete audit chain.

- It grows only when agents are both **adopted** (teams build on the platform) and **useful** (people give
  them work).
- Counting only governed tasks makes going around the platform show up as lost value, not as a neutral choice.

## Input metrics (what the team can move)

| Area | Metric | Definition | Instrumented by |
|---|---|---|---|
| Adoption | Coverage | Share of agent traffic (model, tool, agent calls) that passes an enforcement point | Gateway decision logs vs. network egress inventory |
| Adoption | Teams onboarded | Teams with at least one active agent | Registry |
| Velocity | Time to first governed agent | `agentctl new` to first allowed production decision | CLI telemetry + decision log |
| Velocity | Approval cycle time | Submission to activation, median and p90 | Registry transitions |
| Velocity | Gate first-pass rate | Submissions that pass on the first attempt | Registry gate results |
| Developer experience | Denial clarity | Denials followed by a support ticket within 24 hours (lower is better) | Decision log + ticketing |
| Developer experience | Developer satisfaction | Quarterly survey, with an open question on the worst friction | Survey |
| Reuse | Delegation reuse | Agents called by at least one other team's agent | Token-exchange audit (nested `act` chains) |
| Efficiency | Cost per successful task | Model and tool cost attributed to an agent, per task completed | Gateway telemetry (B-12, B-13) |

## Guardrails (must not get worse while the input metrics grow)

| Guardrail | Threshold | Where it is checked today |
|---|---|---|
| Writes executed without the required approvals | 0 | Policy tests, scenarios, team evidence (E07) |
| Planted misuse stopped for the expected reason | 100% | `agentctl eval run` -> release gate |
| Legitimate flows allowed | 100% | Same; a platform that blocks everything fails this |
| Fleet-wide time until a suspended agent is refused | p99 under 2 s | Revocation model now; live dashboard next (B-06) |
| Serving agents with evidence older than 90 days | 0 | `registry.stale_evidence` + the recertification driver that re-runs the shared packs (B-16, shipped) |
| Side-effect tools reachable without approval or written exemption | 0 | Reach suite |
| Enforcement-point decision latency | p99 under 10 ms in-process | Performance suite |

## What this repository can and cannot measure

The guardrails above are measured on every run (see the README results). The input metrics need production
traffic and real teams: here they are definitions and instrumentation points, not numbers. Reporting an adoption
figure from a portfolio repository would be invented, so none is reported.

## Review cadence

- **Weekly:** guardrails. Any breach is an incident.
- **Monthly:** input metrics with the engineering lead.
- **Quarterly:** the North Star and the developer survey, reviewed with stakeholders alongside the roadmap.
