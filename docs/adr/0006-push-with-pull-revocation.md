# ADR-0006: Revoke by push, with a periodic pull that bounds the worst case

**Status:** accepted

## Context
A kill switch that usually works is not a kill switch. Push alone is fast but loses messages; pull alone is
reliable but slow on average.

## Decision
- **Push and pull.** The control plane publishes every revocation event to all enforcement points. Each point
  also pulls missed events every `pull_interval_seconds` (2 s), and detects gaps in event sequence numbers. In
  the MVP, the cache implements push, gap detection and pull; scheduling the pull is the gateway runtime's job.
- **Expectations, from the model in the revocation suite** (lognormal push delay with a 20 ms median, 2% of
  events lost):
  - Per enforcement point: refusal in about 20 ms at the median.
  - Fleet-wide (every point refusing): about 60 ms at the median, and at most the pull interval plus one round
    trip.
  - With twelve enforcement points, roughly a quarter of suspensions wait for a pull somewhere, so the pull
    interval sets the fleet-wide tail.
- **The pull interval is a setting with a cost** (pull traffic). The service level, "refused everywhere within
  2.1 s", is derived from it.

## Consequences
- The guarantee is a bound, not a hope, and it is checked in the release gate.
- These numbers come from a model with stated assumptions, not from production measurement. The dashboard (B-06)
  replaces the assumptions with measured delivery latency and loss.
