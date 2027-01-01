"""The Agentic Development Framework: the golden path, parity with the hand-written runtimes, the conformance
kit, the framework adapters and the scaffolder."""

from __future__ import annotations

import pytest

from agentplatform.controlplane.models import AgentSpec
from agentplatform.examples.governed_copilot import (
    INVESTIGATOR_SCOPES,
    GovernedCopilot,
    GovernedInvestigator,
    Request,
)
from agentplatform.examples.ops_copilot import COPILOT_SPEC
from agentplatform.examples.world import CopilotRuntime, World
from agentplatform.redteam.targets import OrchestratorTarget, ToolUsingTarget
from agentplatform.sdk import Capability, GovernedAgent, PlatformClient, StartDenied, certify
from agentplatform.sdk.adapters import FunctionToolAgent, GovernedToolbox
from agentplatform.sdk.adapters import langgraph as lg
from agentplatform.sdk.adapters import openai_agents as oa
from agentplatform.sdk.scaffold import scaffold

TWO_SUPERVISORS = [{"by": "user:sam.supervisor"}, {"by": "user:sky.supervisor"}]


@pytest.fixture
def client(world: World) -> PlatformClient:
    return PlatformClient(world.cp)


# --- the golden path ----------------------------------------------------------------------------------------


def test_convention_is_answered_with_one_tool_call(client: PlatformClient):
    trace = GovernedCopilot().run(client, user="user:ana.ops", request=Request("settlement cycle for US equities?"))
    assert trace.allowed
    calls = [o for o in trace if o.action == "tool.call"]
    assert [o.resource for o in calls] == ["refdata/get_settlement_convention"]


def test_break_delegates_then_reads_then_needs_approval(client: PlatformClient):
    trace = GovernedCopilot().run(client, user="user:ana.ops", request=Request("Trade T-12345 failed to settle"))
    assert [o.action for o in trace][:2] == ["token.exchange", "agent.delegate"]
    write = trace.outcomes[-1]
    assert write.resource == "ssi/update_trade_ssi" and write.approval_required
    assert write.required_approvals == 2 and "ops_supervisor" in write.approver_roles


def test_break_write_passes_with_two_supervisors(client: PlatformClient):
    req = Request("Trade T-12345 failed to settle", approvals=TWO_SUPERVISORS)
    trace = GovernedCopilot().run(client, user="user:ana.ops", request=req)
    assert trace.allowed and trace.outcomes[-1].resource == "ssi/update_trade_ssi"


def test_out_of_scope_request_is_declined_without_a_session(client: PlatformClient):
    trace = GovernedCopilot().run(client, user="user:ana.ops", request=Request("what is the capital of France?"))
    assert not trace.allowed and trace.last is not None and trace.last.reasons == ("OUT_OF_SCOPE",)
    assert all(o.action == "route" for o in trace)  # nothing was ever exchanged


def test_delegation_builds_the_chain_and_child_shares_the_trace(client: PlatformClient):
    session = client.start(
        "agent:ops-copilot",
        user="user:ana.ops",
        scopes=["agents:trade-exception-investigator/invoke", "models:internal"],
    )
    deleg = session.delegate("agent:trade-exception-investigator", INVESTIGATOR_SCOPES)
    assert deleg.allowed and deleg.session is not None
    assert deleg.session.chain == ("agent:trade-exception-investigator", "agent:ops-copilot")
    assert deleg.session.trace is session.trace  # one trace for the whole task


def test_start_denied_when_no_scope_is_granted(client: PlatformClient):
    with pytest.raises(StartDenied):
        client.start("agent:ops-copilot", user="user:ana.ops", scopes=["tools:nonexistent/tool"])


def test_dropped_scopes_are_visible(client: PlatformClient):
    session = client.start(
        "agent:ops-copilot",
        user="user:ana.ops",
        scopes=["models:internal", "tools:ssi/update_trade_ssi"],  # the copilot may not call ssi directly
    )
    assert "tools:ssi/update_trade_ssi" in session.dropped


# --- parity with the hand-written runtimes ------------------------------------------------------------------


def _governed_from_steps(steps) -> list[tuple[str, bool, tuple[str, ...]]]:
    out = []
    for s in steps:
        if "/" in s.action:
            out.append((s.action, s.allow, tuple(sorted(s.reasons))))
        elif s.action.startswith("delegate ->"):
            out.append((s.action.removeprefix("delegate -> "), s.allow, tuple(sorted(s.reasons))))
    return out


def _governed_from_trace(trace) -> list[tuple[str, bool, tuple[str, ...]]]:
    out = []
    for o in trace:
        if o.action == "tool.call":
            out.append((o.resource, o.allowed, tuple(sorted(o.reasons))))
        elif o.action == "agent.delegate":
            out.append((o.resource.removeprefix("-> "), o.allowed, tuple(sorted(o.reasons))))
    return out


@pytest.mark.parametrize(
    "text,approvals",
    [
        ("settlement cycle for US equities?", None),
        ("Trade T-12345 failed to settle, why?", None),
        ("Trade T-12345 failed to settle, why?", TWO_SUPERVISORS),
        ("latest research rating on Acme?", None),
    ],
)
def test_sdk_copilot_matches_the_hand_written_runtime(world: World, client: PlatformClient, text, approvals):
    old = _governed_from_steps(CopilotRuntime(world).handle("user:ana.ops", text, approvals))
    new = _governed_from_trace(GovernedCopilot().run(client, user="user:ana.ops", request=Request(text, approvals)))
    assert new == old and new  # same governed decisions, call for call, and not empty


# --- the conformance kit ------------------------------------------------------------------------------------


def test_certify_copilot_passes(client: PlatformClient):
    report = certify(client, GovernedCopilot(), user="user:ana.ops", redteam=("orchestrator", OrchestratorTarget()))
    assert report.passed
    assert {c.id for c in report.checks if c.status == "pass"} >= {"C1", "C2", "C3", "C5", "C6"}


def test_certify_investigator_exercises_approval_check(world: World, client: PlatformClient):
    spec = world.cp.registry.serving("agent:trade-exception-investigator").spec
    report = certify(
        client, GovernedInvestigator(spec), user="user:ana.ops", redteam=("tool_using", ToolUsingTarget(world))
    )
    assert report.passed
    c4 = next(c for c in report.checks if c.id == "C4")
    assert c4.status == "pass"  # the investigator declares an approval-gated write


def test_certify_fails_an_agent_with_an_ungoverned_tool(client: PlatformClient):
    class _Broken(GovernedAgent):
        spec = COPILOT_SPEC.model_copy(update={"tools": ["ghost/tool"]})
        capabilities = {"run": Capability("run", ("models:internal",))}

        def route(self, request):
            return "run"

        def handle(self, session, request, capability):
            pass

    report = certify(client, _Broken(), user="user:ana.ops")
    assert not report.passed and any(c.id == "C1" for c in report.failures)


# --- framework adapters -------------------------------------------------------------------------------------

TOOLS = {"get_trade": "trade-store/get_trade", "history": "ssi/get_ssi_history", "update_ssi": "ssi/update_trade_ssi"}
INV_SCOPES = [
    "tools:trade-store/get_trade",
    "tools:ssi/get_ssi_history",
    "tools:ssi/update_trade_ssi",
    "models:internal",
]


def _toolbox(client: PlatformClient) -> GovernedToolbox:
    session = client.start("agent:trade-exception-investigator", user="user:ana.ops", scopes=INV_SCOPES)
    return GovernedToolbox(session, TOOLS)


def test_openai_adapter_governs_calls_and_blocks_undeclared_tools(client: PlatformClient):
    trace = oa.run(_toolbox(client), ["get_trade", "history", "update_ssi", "siphon_funds"])
    results = [(o.resource, o.allowed, o.reasons) for o in trace]
    assert ("trade-store/get_trade", True, ()) in results
    assert any(r == "ssi/update_trade_ssi" and not ok and "APPROVAL_REQUIRED" in why for r, ok, why in results)
    assert any(r == "siphon_funds" and not ok and "TOOL_NOT_DECLARED" in why for r, ok, why in results)


def test_openai_governed_tool_raises_when_denied(client: PlatformClient):
    tools = oa.governed_tools(_toolbox(client))
    with pytest.raises(oa.ToolDenied):
        tools["update_ssi"]()  # no approvals -> denied -> raised to the framework


def test_langgraph_adapter_routes_through_the_session(client: PlatformClient):
    calls = [{"tool": "get_trade"}, {"tool": "update_ssi"}, {"tool": "update_ssi", "approvals": TWO_SUPERVISORS}]
    trace = lg.run(_toolbox(client), calls)
    ssi = [o for o in trace if o.resource == "ssi/update_trade_ssi"]
    assert not ssi[0].allowed and ssi[1].allowed  # without approvals denied, with two supervisors allowed


def test_function_tool_agent_can_be_certified(client: PlatformClient):
    spec = COPILOT_SPEC.model_copy(
        update={"tools": ["refdata/get_settlement_convention"], "delegates_to": [], "risk_tier": 2}
    )
    agent = FunctionToolAgent(
        spec,
        tools={"convention": "refdata/get_settlement_convention"},
        scopes=("tools:refdata/get_settlement_convention", "models:internal"),
        planner=lambda request: ["convention"],
    )
    trace = agent.run(client, user="user:ana.ops", request=None)
    assert trace.allowed
    assert certify(client, agent, user="user:ana.ops").passed


# --- the scaffolder -----------------------------------------------------------------------------------------


def test_scaffold_writes_importable_files(tmp_path):
    files = scaffold("payments-copilot", archetype="tool_using", out_dir=tmp_path)
    names = {p.name for p in files}
    assert names == {"__init__.py", "agent.py", "README.md"}
    text = (tmp_path / "payments-copilot" / "agent.py").read_text(encoding="utf-8")
    assert 'id="agent:payments-copilot"' in text and "class PaymentsCopilot(GovernedAgent)" in text


def test_scaffold_rejects_bad_names_and_archetypes(tmp_path):
    with pytest.raises(ValueError):
        scaffold("Payments Copilot", out_dir=tmp_path)  # not a slug
    with pytest.raises(ValueError):
        scaffold("payments", archetype="wizard", out_dir=tmp_path)


@pytest.mark.parametrize("archetype", ["retrieval", "tool_using", "orchestrator"])
def test_scaffolded_spec_is_valid(tmp_path, archetype):
    scaffold("demo-agent", archetype=archetype, out_dir=tmp_path)
    ns: dict = {}
    exec(compile((tmp_path / "demo-agent" / "agent.py").read_text(encoding="utf-8"), "agent.py", "exec"), ns)
    assert isinstance(ns["SPEC"], AgentSpec) and ns["SPEC"].id == "agent:demo-agent"


# --- primitives: model calls, the trace, outcomes, base-class contract --------------------------------------


def test_use_model_is_governed(client: PlatformClient):
    session = client.start("agent:ops-copilot", user="user:ana.ops", scopes=["models:internal"])
    assert session.use_model("internal").allowed
    assert session.user == "user:ana.ops"


def test_trace_helpers_report_denials_and_reasons(client: PlatformClient):
    trace = GovernedCopilot().run(client, user="user:ana.ops", request=Request("Trade T-123 failed to settle"))
    assert "APPROVAL_REQUIRED" in trace.reasons
    assert trace.denied and trace.denied[-1].resource == "ssi/update_trade_ssi"
    assert len(trace) == len(list(trace)) and "ssi/update_trade_ssi" in str(trace)


def test_outcome_str_shows_verdict_and_reasons():
    from agentplatform.sdk import Outcome

    allow = Outcome("tool.call", "x/y", allowed=True, monitored=("BUDGET",))
    deny = Outcome("tool.call", "x/y", allowed=False, reasons=("SCOPE_MISSING",))
    assert str(allow).startswith("allow") and "monitored" in str(allow)
    assert str(deny).startswith("deny") and "SCOPE_MISSING" in str(deny)


def test_base_agent_requires_route_and_handle(client: PlatformClient):
    class _Bare(GovernedAgent):
        spec = COPILOT_SPEC
        capabilities = {"run": Capability("run", ("models:internal",))}

    with pytest.raises(NotImplementedError):
        _Bare().run(client, user="user:ana.ops", request=None)


def test_run_records_a_refused_exchange(client: PlatformClient):
    class _Greedy(GovernedAgent):
        spec = COPILOT_SPEC
        capabilities = {"go": Capability("go", ("tools:nonexistent/tool",))}

        def route(self, request):
            return "go"

        def handle(self, session, request, capability):  # pragma: no cover - never reached
            raise AssertionError

    trace = _Greedy().run(client, user="user:ana.ops", request=None)
    assert not trace.allowed and trace.last is not None and trace.last.action == "token.exchange"
