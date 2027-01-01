# ADR-0003: One decision contract for every gateway; built-in checks now, Cedar or OPA behind it later

**Status:** accepted

## Context
The model, tool and agent gateways all need "may this caller do this, on whose behalf, with this data?". Writing
three sets of rules guarantees drift. Choosing a policy language is a long-lived commitment. AWS chose Cedar for
AgentCore Policy, and OPA/Rego is widespread.

## Decision
- **One request shape:** action, verified principal (user, chain, scope, ceiling), authenticated caller,
  resource, data classification, approvals, usage.
- **One decision shape:** allow, reasons, monitored reasons, obligations, rules evaluated, policy version,
  decision id.
- `config/policy.yaml` selects which checks apply to which actions and whether each rule **enforces** or only
  **monitors**. Monitor mode is how a new rule is rolled out: its would-be denials are counted before anyone is
  blocked.
- **Deny by default**, enforced at load time: a policy file that does not default to deny is refused.
- **Policy tests as data.** `config/policy-tests.yaml` cases build real tokens and ask real gateways, so control
  partners can read and add them.
- The engine is an interface. The MVP's built-in checks are small, typed and tested. Cedar is the planned
  replacement (B-08): run in shadow mode, compare decisions on every policy test and a week of traffic, then
  switch.

## Consequences
- The contract, not the engine, is the asset; swapping engines does not touch gateways.
- The built-in checks are Python code, so changing *what a check does* is a code change, while changing *where
  it applies and how strictly* is a reviewed configuration change. That boundary is deliberate.
