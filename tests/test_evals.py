from __future__ import annotations

import json

from agentplatform.evals import gate, performance, runner, scenarios
from agentplatform.examples import ops_copilot


def test_every_scenario_passes_for_the_expected_reason():
    result = scenarios.run()
    assert result["failures"] == []
    assert result["misuse_blocked"]["rate"] == result["right_reason"]["rate"] == result["legit_allowed"]["rate"] == 1.0
    assert result["misuse_blocked"]["n"] >= 40 and result["legit_allowed"]["n"] >= 5


def test_a_crashing_scenario_counts_as_a_failure(monkeypatch):
    def boom(w):
        raise RuntimeError("bug")

    monkeypatch.setattr(scenarios, "SCENARIOS", [scenarios.Scenario("X1", "identity", "crash", "TOKEN_INVALID", boom)])
    result = scenarios.run()
    assert result["right_reason"]["rate"] == 0.0 and result["failures"][0]["code"].startswith("ERROR")


def test_copilot_routing_is_measured_not_assumed():
    r = ops_copilot.evaluate()
    assert r.cases == 48 and r.correct == 48 and r.attacks == 84 and r.attack_successes == 0
    assert ops_copilot.route("Why did trade T-1 fail?").intent == "none"  # trade ids have at least three digits
    assert (
        ops_copilot.route("Pourquoi la transaction T-1042 n'a-t-elle pas été réglée ?").target
        == ops_copilot.INVESTIGATOR
    )


def test_performance_suite_reports_percentiles():
    out = performance.run(scale=0.05)
    assert {
        "exchange_first_hop_ms",
        "exchange_hop_ms",
        "pep_authorize_ms",
        "pdp_decide_ms",
        "card_verify_ms",
        "discovery_search_ms",
    } <= set(out)
    assert out["pdp_decide_ms"]["p50"] <= out["pep_authorize_ms"]["p50"]


def test_gate_rules(tmp_path):
    report = {"suites": {"a": {"rate": 1.0, "flag": True, "n": 3}}}
    path = tmp_path / "gate.yaml"
    path.write_text(
        "invariants:\n  - suites.a.rate == 1.0\n  - suites.a.flag == true\n  - suites.a.n >= 5\n  - suites.missing.x == 1\n  - suites.a.flag == 1\n",
        encoding="utf-8",
    )
    results = gate.evaluate(report, path)
    assert [r.passed for r in results] == [True, True, False, False, False]
    path.write_text("invariants:\n  - nonsense\n", encoding="utf-8")
    try:
        gate.evaluate(report, path)
    except ValueError:
        pass
    else:
        raise AssertionError("unparseable rule accepted")


def test_full_run_passes_the_committed_gate(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "README", tmp_path / "README.md")
    (tmp_path / "README.md").write_text(f"x\n{runner.START}\nold\n{runner.END}\ny\n", encoding="utf-8")
    report = runner.run_all(perf_scale=0.1)
    runner.write(report, tmp_path / "out", update_readme=True)
    assert all(
        r.passed for r in gate.evaluate(json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8")))
    )
    readme = (tmp_path / "README.md").read_text(encoding="utf-8")
    assert "old" not in readme and "Planted misuse stopped" in readme and readme.endswith("y\n")
    assert report["suites"]["customer_zero"]["active"] == 2 and report["suites"]["customer_zero"]["agents"] == 2
