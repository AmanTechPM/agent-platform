# Stakeholders and operating model

## Who decides what

R = responsible, A = accountable, C = consulted, I = informed.

| Decision | Product owner | Platform engineering | Architecture board | Control partners (risk, model risk, compliance) | Security | Application teams |
|---|---|---|---|---|---|---|
| Vision, roadmap, prioritisation | A/R | C | C | C | C | C |
| Platform architecture and standards (A2A, MCP, token exchange) | C | R | A | I | C | I |
| Policy rules and their mode (enforce/monitor) | R | C | I | A | C | C |
| Evidence thresholds per risk tier (`config/platform.yaml`) | R | C | I | A | I | C |
| Approving an agent version | I | I | I | A (control partner) + R (platform approver) | C | R (submits) |
| Suspending an agent (kill switch) | I | R (operator) | I | A | R | R (own agent) |
| API changes and deprecations | A | R | C | I | I | C |
| Build vs. buy | R | C | A | C | C | I |

## How consensus gets built

- **Write it down first.** Decisions with trade-offs get a short decision record (`docs/adr/`) before the
  meeting, so the meeting discusses options rather than discovering them.
- **Show it running.** Policy changes arrive as policy tests and a monitor-mode rollout with the would-be
  denials counted, not as prose. Control partners can read and add cases in `config/policy-tests.yaml`.
- **Make trade-offs explicit and numeric.** Capacity allocation per bucket is a checked rule in the backlog,
  so "more strategic work" visibly means less technical debt.
- **Disagree and commit, on the record.** When consensus is not reached, the accountable party decides, and the
  dissent and the conditions for revisiting go into the decision record.

## Cadence

| Forum | Frequency | Content |
|---|---|---|
| Platform review | Weekly | Guardrails, incidents, gate results, top denials |
| Product review | Monthly | Input metrics, roadmap progress, discovery findings, tech radar changes |
| Roadmap and capacity | Quarterly | The scored backlog, allocation, North Star review |
| Release notes and changelog | Every release | What changed, what is deprecated, migration steps |

## Support and engagement model

- **Self-service first:** the quickstart, `agentctl` help, denials with reason codes (and hints, B-09), policy
  tests as examples.
- **Office hours** twice a week for teams onboarding an agent.
- **Champions:** one engineer per adopting division, with early access to new features in exchange for
  feedback.
- **InnerSource:** adapters, red-team packs and policy tests accept contributions from application teams,
  reviewed by the platform team.

## Versioning and deprecation policy

- **APIs:** versioned paths (`/v1/...`). The OpenAPI contract is committed and diffed in CI, so a breaking
  change is never accidental. A deprecated endpoint keeps working for 12 months, the same window MCP gives
  deprecated protocol features.
- **Agent versions:** activating a new version deprecates the previous one with a 30-day sunset; callers see a
  deprecation notice in every decision.
- **Policy rules:** a new rule starts in monitor mode with its would-be denials reported; it moves to enforce
  after review with the teams it affects.
- **Protocol versions:** the tech radar records when a protocol version moves rings, and a migration kit ships
  before an old version is removed.
