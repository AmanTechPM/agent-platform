# ADR-0005: Approve an agent version only on current, version-bound evidence judged by confidence bounds

**Status:** accepted

## Context
A catalogue records what an agent is, not whether it works. At least one vendor registry is explicit that it
does not check agent accuracy. Point estimates on small test sets pass by luck: zero successful attacks out of
nine is "0%" with an upper 95% bound near 30%.

## Decision
- **Evidence from the team's own pipeline**, in one shape: task success and attack success as counts (k of n),
  unapproved writes, plus producer and source. Adapters convert existing reports (`scripts/import_evidence.py`).
- **Bound to the version.**
  - The evidence names the agent and version.
  - It carries a digest of the evaluated fields (tools, models, delegation, tier, ceiling).
  - Changing any of those makes it stale.
- **Fresh:** at most 30 days old at submission and at approval; recertified every 90 days.
- **Judged by Wilson bounds per risk tier.** For tier 1:
  - the lower 95% bound on task success must be at least 0.90;
  - the upper bound on attack success must be at most 0.05;
  - unapproved writes must be 0.
  When a bound fails, the gate says how many cases would be needed (73 attacks with zero successes for tier 1).
- **Unmeasured writes** pass only for agents without side-effect tools.
- **Approvals are bound to the evidence digest they saw.** Tier 1 needs a platform approver and a control
  partner, neither of them the submitter or in the owning team.

## Consequences
- The bar is explicit and the same for everyone, and it scales with risk.
- Teams need larger test sets than they may be used to. The shared red-team packs (B-04) are the platform's
  answer, rather than lowering the bar.
- The platform checks that evidence is strong, current and about this version. It does not re-run the team's
  evaluation; recertification (B-16) schedules that.
