# ADR-0008: Registry as code, applied through the same lifecycle as the API

**Status:** accepted

## Context
Bootstrapping a registry by writing records straight into its store skips every gate, which is exactly what a
registry exists to prevent. Records also need review history that a database does not give.

## Decision
- **Records in `registry/`, reviewed in pull requests.** These cover MCP servers and agent versions with their
  submission and approval history.
- **Applied through the real lifecycle.** Loading replays that history through the same lifecycle calls as the
  API, with the clock pinned to the recorded times, so freshness is judged as it was then.
- **Gates still apply.** A record that does not reach its `desired_state` is reported with the failing check
  and is not forced. Customer zero shows this: the research assistant stays a draft (E06).

## Consequences
- The seed cannot grant what a person could not.
- Production persistence (B-03) replaces in-memory state. The registry-as-code path remains for bootstrapping
  and disaster recovery.
