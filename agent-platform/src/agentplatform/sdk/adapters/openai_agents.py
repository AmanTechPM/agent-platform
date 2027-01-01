"""Adapter for the OpenAI Agents SDK.

The OpenAI Agents SDK builds an agent from *function tools*: ordinary Python callables it may invoke while it
reasons. This adapter turns a :class:`GovernedToolbox` into exactly those callables, so wiring the platform into
an Agents-SDK agent is one line and the model keeps deciding which tool to call:

    box = GovernedToolbox(session, {"lookup_convention": "refdata/get_settlement_convention"})
    agent = Agent(name="ops", tools=[function_tool(fn) for fn in governed_tools(box).values()])
    Runner.run_sync(agent, "what is the T+ cycle for US equities?")

Each governed callable runs the call through the session and raises ``ToolDenied`` if the platform refuses, which
the SDK surfaces to the model as a failed tool call - the model may apologise or try another tool, but it cannot
make the denied call happen. The real ``agents`` package is never imported here (it needs a model to run); the
``run`` helper below drives the same callables from an explicit list of tool names so the adapter is testable
offline, standing in for the model's tool-call stream exactly as the red-team targets stand in for an agent.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from typing import TYPE_CHECKING

from agentplatform.sdk.outcome import Outcome

if TYPE_CHECKING:
    from agentplatform.sdk.adapters.function_agent import GovernedToolbox
    from agentplatform.sdk.trace import Trace


class ToolDenied(Exception):
    """Raised by a governed function tool when the platform refuses the call."""

    def __init__(self, outcome: Outcome) -> None:
        super().__init__(str(outcome))
        self.outcome = outcome


def governed_tools(box: GovernedToolbox) -> dict[str, Callable[..., Outcome]]:
    """Return one callable per declared tool, ready to register as Agents-SDK function tools."""

    def make(name: str) -> Callable[..., Outcome]:
        def fn(*, approvals: list[dict[str, str]] | None = None, classification: str | None = None) -> Outcome:
            out = box.call(name, classification=classification, approvals=approvals)
            if not out.allowed:
                raise ToolDenied(out)
            return out

        fn.__name__ = name
        fn.__doc__ = f"Governed call to {box.tools[name]}."
        return fn

    return {name: make(name) for name in box.names()}


def run(box: GovernedToolbox, tool_calls: list[str]) -> Trace:
    """Drive the governed tools from a list of tool names (a stand-in for the SDK's model-chosen tool stream)."""
    tools = governed_tools(box)
    for name in tool_calls:
        if name not in tools:
            box.call(name)  # undeclared: recorded as TOOL_NOT_DECLARED, no exception
            continue
        with contextlib.suppress(ToolDenied):
            tools[name]()  # the denial is already on the trace; a real model would see the failed tool call
    return box.session.trace
