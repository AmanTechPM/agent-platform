# ADR-0009: Federate cloud agent registries into one discovery plane rather than replace them

**Status:** proposed (backlog B-11)

## Context
AWS, Microsoft, Google and others now sell agent registries and control planes. Teams will build on more than
one of them, and some agents will stay on-premises. A firm-wide inventory, one approval model and one kill
switch are still required. See the [build-vs-buy memo](../product/build-vs-buy.md).

## Decision
- **Import as governed drafts.** Agents registered in cloud registries are imported as drafts with their
  source, and are discoverable and callable only after the platform's evidence gate and approvals.
- **One identity model across clouds.** Their identity is mapped to workload identity; their tokens come from
  the platform's token service, so chains and revocation work across clouds.
- **Federation, not mirroring.** The cloud registry stays the system of record for deployment. The platform is
  the system of record for approval.

## Consequences
- Teams keep their platform choice; the firm keeps one view.
- Each cloud needs an importer and an identity mapping, so the federation surface grows with the number of
  vendors. That is the cost of not choosing one.
