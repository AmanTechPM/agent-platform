# Security

This is a portfolio project with synthetic data. It is not deployed anywhere and holds no real credentials: every
key (token service, card signing, identity provider, agent workload keys) is generated in memory when the
platform starts and is never written to disk.

## Reporting a vulnerability
Please open a private security advisory on the repository rather than a public issue. Include the scenario, the
expected and actual decision, and the reason code if there was one.

## What is in scope
Anything that lets an agent act beyond what the token service, the decision point and the lifecycle intend:

- a token accepted that should be refused;
- a delegation chain the token service should not issue;
- an agent approved on evidence that should fail the gate;
- a card that verifies after tampering;
- a revocation that does not reach an enforcement point.

## Known limits
See "Residual risks and limits" in [docs/threat-model.md](docs/threat-model.md). In particular, the MVP runs in
one process with in-memory state, and workload identity is simulated.
