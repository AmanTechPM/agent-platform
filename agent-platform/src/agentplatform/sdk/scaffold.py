"""``agentctl new`` - scaffold a governed agent a team can fill in and certify.

The point of the framework is that a new agent starts on the golden path, not on a blank file. ``scaffold``
writes a small, valid, importable starter: an ``AgentSpec`` (a draft the registry will check at submit), a
:class:`GovernedAgent` subclass with the archetype's shape already wired, and a README with the three commands
that take it from here to serving. The capability scopes are left as the one ``TODO`` that matters, because
scopes are the decision a reviewer cares about - everything else the SDK and the gateways handle.
"""

from __future__ import annotations

import re
from pathlib import Path

ARCHETYPES = ("retrieval", "tool_using", "orchestrator")

# Per-archetype: the capability scopes hint, and the body of handle(). Kept tiny and valid.
_BODIES = {
    "retrieval": (
        '("tools:<server>/search", "models:internal")',
        "        # retrieval agent: search, then answer. The answer never carries data above the ceiling.\n"
        '        session.call_tool("<server>", "search")\n'
        '        session.use_model("internal")',
    ),
    "tool_using": (
        '("tools:<server>/<read_tool>", "tools:<server>/<write_tool>", "models:internal")',
        "        # tool-using agent: read, then propose a change. A write surfaces its approval - do not\n"
        "        # pass approvals you synthesised; collect them and pass request.approvals.\n"
        '        session.call_tool("<server>", "<read_tool>")\n'
        '        session.call_tool("<server>", "<write_tool>", approvals=getattr(request, "approvals", None))',
    ),
    "orchestrator": (
        '("agents:<target>/invoke", "models:internal")',
        "        # orchestrator: route to a sub-agent. The request text picks the intent, never the target.\n"
        '        delegation = session.delegate("agent:<target>", ("tools:<server>/<tool>", "models:internal"))\n'
        "        if not delegation.allowed:\n"
        "            return  # the denial is already on the trace\n"
        "        # delegation.session is the child; drive it here",
    ),
}


def _class_name(name: str) -> str:
    return "".join(part.capitalize() for part in re.split(r"[^0-9a-zA-Z]+", name) if part) or "Agent"


def _agent_py(name: str, archetype: str, tier: int, ceiling: str) -> str:
    cls = _class_name(name)
    scopes_hint, body = _BODIES[archetype]
    return f'''"""A governed agent scaffolded by `agentctl new`. Fill in the TODOs, then `agentctl certify`."""

from __future__ import annotations

from agentplatform.controlplane.models import AgentSpec
from agentplatform.sdk import Capability, GovernedAgent, Session

SPEC = AgentSpec(
    id="agent:{name}",
    name="{cls}",
    version="0.1.0",
    description="TODO: one sentence on what this agent does and for whom.",
    owner_team="team:TODO",
    use_case="TODO",
    risk_tier={tier},
    framework="agentplatform.sdk",
    endpoint="https://agents.platform.example/{name}/a2a",
    data_ceiling="{ceiling}",
    models=["internal"],
    tools=[],  # TODO: "<server>/<tool>" for each tool you declared and had evaluated
    delegates_to=[],  # TODO: agent ids this agent may delegate to
    accepts_from=[],
    skills=[{{"id": "{name}-main", "name": "TODO", "description": "TODO", "tags": []}}],
)


class {cls}(GovernedAgent):
    spec = SPEC
    # One capability per intent. Scopes are fixed here, so the request can never widen them.
    # "none" is an intent the agent recognises but does not act on (empty scopes -> declined).
    capabilities = {{
        "main": Capability("main", {scopes_hint}),
        "none": Capability("none"),
    }}

    def route(self, request) -> str:
        # TODO: map the request to a capability NAME (never to a scope or a target).
        return "main"

    def handle(self, session: Session, request, capability: Capability) -> None:
{body}
'''


def _readme(name: str, archetype: str) -> str:
    return f"""# {name}

A governed agent scaffolded by `agentctl new` on the Agentic Development Framework. Archetype: **{archetype}**.

## What is here
- `agent.py` - the agent's `AgentSpec` (a draft) and its `GovernedAgent` subclass. The SDK handles token
  exchange, per-call assertions, data-classification defaults, approvals and the audit; you write `route` and
  `handle`.

## From here to serving
1. **Fill in the TODOs** in `agent.py`: the description and owner, the tools you declared (as `server/tool`),
   and each capability's scopes. Scopes are the one choice a reviewer cares about.
2. **Certify locally**: `agentctl certify {name}` runs the conformance kit (scope is fixed, data above the
   ceiling is refused, writes surface their approvals, caller assertions cannot be replayed) plus the
   **{archetype}** red-team pack. Fix anything it fails before you submit.
3. **Submit for approval**: register the spec, submit it with your evidence, and collect a platform approver and
   a control partner (neither from your team). The registry runs its own checks at submission.
"""


def scaffold(
    name: str, *, archetype: str = "tool_using", out_dir: Path, tier: int = 1, ceiling: str = "confidential"
) -> list[Path]:
    """Write the starter files for ``agent:<name>`` under ``out_dir/<name>``. Returns the paths written."""
    if archetype not in ARCHETYPES:
        raise ValueError(f"archetype must be one of {ARCHETYPES}, got {archetype!r}")
    if not re.fullmatch(r"[a-z][a-z0-9-]*", name):
        raise ValueError(f"name must be a slug like 'payments-copilot', got {name!r}")
    pkg = out_dir / name
    pkg.mkdir(parents=True, exist_ok=True)
    files = {
        pkg / "__init__.py": "",
        pkg / "agent.py": _agent_py(name, archetype, tier, ceiling),
        pkg / "README.md": _readme(name, archetype),
    }
    for path, text in files.items():
        path.write_text(text, encoding="utf-8")
    return list(files)
