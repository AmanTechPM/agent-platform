# Contributing

1. Open an issue or a short design note for anything that changes what agents may do.
2. `make check` locally (lint, tests, release gate, roadmap and generated-docs checks). CI runs the same steps
   plus security scans.
3. Use a pull request with the template's checklist filled in. Changes to `config/`, `registry/`, the control plane
   and the product pack need the owner's review.

## Rules of the repository

1. **Deny by default.** No allow path may skip the decision point, the caller assertion or the revocation check.
2. **Every new control comes with planted misuse:** a scenario with the exact reason code that must stop it, and a
   legitimate flow if the control could over-block.
3. **Do not weaken a gate to make a test pass.** If evidence fails, the evidence or the agent changes, not the
   thresholds.
4. **Registry records go through the lifecycle.** Seeds are applied through `apply_seed`, never written directly.
5. **Tokens follow RFC 8693.** `sub` is the person and the outermost `act` is the current actor; chain rules belong in
   `sts.py`, at issuance.
6. **Cards contain no floats** (RFC 8785 canonicalisation). Use integer counts.
7. **Synthetic data only.** People, teams and agents are fictional, domains are `.example`, and keys are generated in
   memory and never written to disk.
8. **Do not invent product evidence.** Backlog scores are labelled estimates, and discovery results do not exist until
   interviews are run.
9. **Generated files are never edited by hand:** `docs/api/openapi.json`, `docs/architecture/reach.md`,
   `docs/product/roadmap.md` and the README results.

## What each kind of change needs

| Change | Also needs |
|---|---|
| New policy rule | `mode: monitor` first, policy tests, a scenario with its reason code; switch to `enforce` in a separate reviewed change |
| New lifecycle or evidence check | A planted violation in the scenarios, a README results check, an ADR if it changes the bar |
| Evidence thresholds, approval rules, ceilings (`config/platform.yaml`) | Control-partner review; the reason in the PR description |
| New MCP server or tool | A record in `registry/servers/`; write or external tools need approvals or a written `approval_exemption` |
| New agent (or new version) | A record in `registry/agents/` with evidence in `registry/evidence/`; it must reach its `desired_state` through the gates |
| API change | Regenerated `docs/api/openapi.json` (`agentctl docs`); backward compatible, or a new version path |
| Backlog change | Edit `docs/product/backlog.yaml`, run `agentctl product roadmap`; capacity and allocation checks must pass |
| Architecture decision with trade-offs | An ADR in `docs/adr/` |

## Commit messages
Conventional commits (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`), present tense, with the why in the body.
