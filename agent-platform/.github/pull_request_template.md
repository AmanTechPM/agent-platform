## What and why

## Checklist
- [ ] `make check` passes (lint, tests, release gate, roadmap and generated docs current)
- [ ] Changes a policy rule: added in `monitor` mode first, with policy tests in `config/policy-tests.yaml`
- [ ] Changes evidence thresholds, approval rules or ceilings (`config/platform.yaml`): reviewed by a control partner
- [ ] Adds or changes a registry record: it reaches its `desired_state` through the lifecycle (`agentctl registry plan`)
- [ ] Changes the API: `agentctl docs` regenerated `docs/api/openapi.json`, and the change is backward compatible or versioned
- [ ] New misuse the platform must stop: a scenario in `src/agentplatform/evals/scenarios.py` with its expected reason code
- [ ] Decision with trade-offs: an ADR in `docs/adr/`
