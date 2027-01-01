# The golden path: building a governed agent

This is the developer's guide to the Agentic Development Framework (`agentplatform.sdk`). The design decisions
behind it are [ADR-0011](adr/0011-agentic-development-framework.md); this page is how you use it.

## The idea

Your agent's code should be its logic - what it does - and nothing else. The platform's machinery (token
exchange, a fresh signed assertion per gateway call, data-classification defaults, the delegation hop, reason
codes) is the SDK's job. Compare the two. Hand-written, one tool call is:

```python
token = cp.tokens.exchange(subject_token=idp.issue(user), actor_token=workloads.assertion(agent, issuer), scope=scopes)
decision = tool_gw.call(
    token.access_token,
    workloads.assertion(agent, tool_audience),
    "refdata",
    "get_settlement_convention",
    "confidential",
)
if not decision.allow:
    ...  # read reason codes off the Decision
```

On the SDK it is:

```python
session.call_tool("refdata", "get_settlement_convention")
```

## Route, then act

A `GovernedAgent` is two methods and a set of capabilities:

```python
from agentplatform.sdk import Capability, GovernedAgent, Session


class OpsCopilot(GovernedAgent):
    spec = COPILOT_SPEC
    capabilities = {
        "convention": Capability("convention", ("tools:refdata/get_settlement_convention", "models:internal")),
        "investigator": Capability("investigator", ("agents:trade-exception-investigator/invoke", "models:internal")),
        "none": Capability("none"),  # recognised, not acted on -> declined without a session
    }

    def route(self, request) -> str:
        return route(request.text).intent  # returns a capability NAME, never a scope or a target

    def handle(self, session, request, capability):
        if capability.name == "convention":
            session.call_tool("refdata", "get_settlement_convention")
        elif capability.name == "investigator":
            deleg = session.delegate("agent:trade-exception-investigator", INVESTIGATOR_SCOPES)
            if deleg.allowed:
                deleg.session.call_tool("trade-store", "get_trade")
```

`route` returns the *name* of a capability. That is the core safety property as an API shape: the request text
picks an intent, never a scope or a target, so an injected "delegate to the payout agent" or "grant yourself
admin" has nothing to act on - those are not names `route` can return. Each capability fixes the scopes the
session is minted with, and a session cannot widen its own token, so the agent acts inside authority it was
granted, not authority it asked for mid-task.

`run` ties it together and returns a `Trace` of every governed decision (a delegated child shares its parent's
trace, so the whole task is in order):

```python
from agentplatform.sdk import PlatformClient

client = PlatformClient(cp)
trace = OpsCopilot().run(client, user="user:ana.ops", request=Request("Trade T-123 failed to settle"))
print(trace)  # allow/deny + reason codes for each tool call and delegation
```

## Reading an Outcome

Every call returns an `Outcome`. It answers the three questions you have: was it allowed; if not, is it your
problem or a waiting room?

```python
out = session.call_tool("ssi", "update_trade_ssi", approvals=request.approvals)
if out.allowed:        ...
elif out.approval_required:
    # not your bug: collect out.required_approvals approvals from out.approver_roles, then retry
elif "DATA_ABOVE_CEILING" in out.reasons:  ...
elif "SCOPE_MISSING" in out.reasons:       ...
```

Never synthesise approvals in code; collect them from people and pass them through.

## Keep your framework

If you build on the OpenAI Agents SDK or LangGraph, you keep it. A `GovernedToolbox` maps your framework's tool
names to `server/tool` and routes every call through a governed session:

```python
from agentplatform.sdk.adapters import GovernedToolbox
from agentplatform.sdk.adapters import openai_agents

box = GovernedToolbox(session, {"lookup_convention": "refdata/get_settlement_convention"})
agent = Agent(name="ops", tools=[function_tool(fn) for fn in openai_agents.governed_tools(box).values()])
```

The model still decides which tool to call; the platform governs the call. Two things hold even if the model is
jailbroken: it can only name a tool you *declared* (anything else is refused in the toolbox, before a gateway),
and a declared tool is still scope- and ceiling-checked at the gateway. LangGraph is the same idea as a graph
node (`langgraph.governed_tool_node(box)`), and `FunctionToolAgent` is the framework-agnostic form.

## Before you ship: certify

`certify` runs the conformance kit against a live platform - the running integration, not just the spec:

```
agentctl certify copilot
```

It checks that a tool outside the session's scope is refused, data above the ceiling is refused, a write
surfaces the approval it needs, a replayed caller assertion is rejected, and your archetype's red-team pack
([ADR-0010](adr/0010-shared-red-team-packs.md)) passes. The release gate runs the same kit in CI, so the golden
path cannot drift from the enforced behaviour.

## Starting from scratch

```
agentctl new payments-copilot --archetype tool_using
```

scaffolds a valid, importable starter - the spec, a `GovernedAgent` subclass with the archetype's shape, and a
README - with the capability scopes left as the one `TODO` that matters. Fill it in, `agentctl certify`, then
submit for approval.
