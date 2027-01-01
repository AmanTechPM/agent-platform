# ADR-0011: The Agentic Development Framework - an SDK on the golden path, framework adapters, and a conformance kit

**Status:** accepted

## Context
The control plane is only adopted if building a governed agent is easier than building an ungoverned one. The
hand-written runtimes in `examples/world.py` show the tax a developer would otherwise pay: for every call they
mint an assertion with the right audience for the right gateway, pass the access token, default the data
classification, catch `ExchangeError` on the delegation hop, and read reason codes off a `Decision`. None of
that is the agent's logic, and a team that gets any of it wrong gets it wrong quietly. Teams also already build
on frameworks (the OpenAI Agents SDK, LangGraph); a platform that asks them to abandon those will lose. B-01 and
B-02 are the backlog items; this is their design.

## Decision
- **An SDK where the agent writes only its intent** (`agentplatform.sdk`). `PlatformClient` wires the gateways
  and starts sessions. A `Session` makes each governed call one line - `session.call_tool("ssi", "update_trade_ssi",
  approvals=...)` - and does the assertion, audience, classification default, delegation hop and reason-code
  reading itself. Every call lands in a `Trace`, and a delegated child shares its parent's trace, so the whole
  task's decisions are captured without the developer assembling them.
- **One result type.** `Outcome` answers the three questions a developer actually has - was it allowed; if not,
  is it my problem (scope, ceiling) or a waiting room (`approval_required`, and by whom) - so no one reads raw
  gateway internals.
- **Route, then act, on fixed scopes** (`GovernedAgent`, `Capability`). The core safety property is made the API
  shape: `route(request)` returns a capability *name*, never a scope or a target, and the capability fixes the
  scopes the session is minted with. An injected "delegate to X" or "grant yourself Y" has nothing to act on,
  because X and Y are not names `route` can return, and the session cannot widen its own token.
- **Framework adapters over one seam.** `GovernedToolbox` maps a framework's tool names to `server/tool` and
  routes every call through a governed session; the per-framework modules are thin translations onto each one's
  native extension point (`openai_agents` to function tools, `langgraph` to a graph node). The model keeps
  deciding *which* tool; the platform governs the call. Two defences hold under a compromised model: the
  framework can only name a tool the agent *declared* (anything else is refused in the toolbox, before a
  gateway), and a declared tool is still checked against the session's fixed scopes at the gateway.
- **A conformance kit** (`certify`). Before an agent ships, it must show the *running* integration behaves: a
  tool outside the session's scope is refused, data above the ceiling is refused, a write surfaces the approval
  it needs instead of slipping through, a replayed caller assertion is rejected, and the archetype red-team pack
  (ADR-0010) passes. The kit runs locally for a developer and in the release gate in CI.
- **`agentctl new`** scaffolds a valid, importable starter on this path (spec, `GovernedAgent`, README), with the
  capability scopes left as the one `TODO` that matters, because scopes are the decision a reviewer cares about.

## Consequences
- The ops copilot and the trade-exception investigator were rebuilt on the SDK, and a parity test asserts the
  SDK versions produce the **same governed decision, call for call**, as the hand-written runtimes. The release
  gate carries that parity plus a passing conformance run for both as invariants, so the golden path cannot
  silently diverge from the enforced behaviour.
- The adapters do not import the `agents` or `langgraph` packages. Those packages need a model (and an API key)
  to run, so like the red-team targets (ADR-0010), the adapters are driven in tests and the demo by an explicit
  tool-call stream that stands in for the model's decisions. The translation onto each framework's native
  extension point - a function tool, a graph node - is the real, drop-in part; the model loop is what a team
  keeps. This is an honest boundary, not an end-to-end run against a hosted model.
- The SDK is the supported way to build an agent, but it is not a wall: it is a thin layer over the same
  gateways, and an agent that bypasses it is still governed at the enforcement points. The SDK removes the tax
  and the quiet mistakes; it is not itself a security boundary.
- "Time from `agentctl new` to an approved agent" (B-01) is the adoption metric. The repo cannot measure a real
  team's elapsed time, so the baseline and target in `metrics.md` are marked for discovery, not asserted.
