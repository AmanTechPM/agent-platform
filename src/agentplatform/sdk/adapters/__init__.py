"""Framework adapters: plug a governed session into the agent framework a team already uses.

All of them sit on one seam, :class:`GovernedToolbox` - a framework's tool call, by the framework's own tool
name, routed through a governed session. The per-framework modules are thin translations onto each one's native
extension point: ``openai_agents`` turns the toolbox into function tools, ``langgraph`` turns it into a graph
node. :class:`FunctionToolAgent` is the framework-agnostic form for a plain tool-calling agent.
"""

from agentplatform.sdk.adapters.function_agent import FunctionToolAgent, GovernedToolbox

__all__ = ["FunctionToolAgent", "GovernedToolbox"]
