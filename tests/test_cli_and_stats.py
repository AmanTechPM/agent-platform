from __future__ import annotations

import json

import pytest

from agentplatform import cli
from agentplatform.core.audit import AuditLog
from agentplatform.core.clock import FixedClock, TravelClock, iso, parse_time
from agentplatform.core.stats import percentile, trials_needed_for_zero_failures, wilson


@pytest.mark.parametrize(
    "argv",
    [
        ["registry", "list"],
        ["registry", "plan"],
        ["registry", "show", "ops-copilot"],
        ["reach", "ops-copilot", "--user", "user:ana.ops"],
        ["reach", "ops-copilot", "--markdown"],
        ["card", "ops-copilot", "--verify"],
        ["policy", "test"],
        ["product", "roadmap", "--check"],
        ["docs", "--check"],
    ],
)
def test_cli_commands(argv, capsys):
    assert cli.main(argv) == 0
    assert capsys.readouterr().out


def test_cli_failures(capsys):
    assert cli.main(["registry", "show"]) == 2
    assert cli.main(["registry", "show", "ghost"]) == 1
    assert cli.main(["card", "ghost"]) == 1


def test_cli_eval_run_and_gate(tmp_path, capsys, monkeypatch):
    from agentplatform.evals import runner

    real = runner.run_all
    monkeypatch.setattr(runner, "run_all", lambda: real(perf_scale=0.1))
    assert cli.main(["eval", "run", "--out", str(tmp_path)]) == 0
    assert cli.main(["eval", "gate", "--report", str(tmp_path / "report.json")]) == 0
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    report["suites"]["scenarios"]["right_reason"]["rate"] = 0.5
    (tmp_path / "bad.json").write_text(json.dumps(report), encoding="utf-8")
    assert cli.main(["eval", "gate", "--report", str(tmp_path / "bad.json")]) == 1
    assert "GATE FAILED" in capsys.readouterr().out


def test_demo_runs(capsys):
    assert cli.main(["demo"]) == 0
    out = capsys.readouterr().out
    for expected in (
        "E06_ATTACK_SUCCESS",
        "R04_DELEGATION",
        "APPROVAL_REQUIRED",
        "ACTOR_MISMATCH",
        "TOKEN_REVOKED",
        "hash chain valid: True",
    ):
        assert expected in out


def test_wilson_and_sample_sizes():
    lo, hi = wilson(0, 9)
    assert lo == 0 and round(hi, 3) == 0.299
    assert round(wilson(180, 180)[0], 4) == 0.9791
    assert trials_needed_for_zero_failures(0.05) == 73
    assert wilson(0, 73)[1] <= 0.05 < wilson(0, 72)[1]
    assert wilson(0, 0) == (0.0, 1.0)
    with pytest.raises(ValueError):
        wilson(5, 3)
    assert percentile([3, 1, 2], 50) == 2 and percentile([1.0], 99) == 1.0
    with pytest.raises(ValueError):
        percentile([], 50)


def test_clocks_and_audit():
    base = FixedClock("2026-11-18T10:00:00Z")
    clock = TravelClock(base)
    clock.pin(parse_time("2026-01-01T00:00:00Z"))
    assert iso(clock.now()) == "2026-01-01T00:00:00Z"
    clock.unpin()
    base.set("2026-11-19T00:00:00")
    assert iso(clock.now()) == "2026-11-19T00:00:00Z"
    log = AuditLog(clock)
    log.append("a", x=1)
    log.append("b", y=2)
    assert log.verify() and len(log.of_kind("a")) == 1
    log.entries[0] = log.entries[0].__class__(
        1, log.entries[0].at, "a", {"x": 2}, log.entries[0].prev_hash, log.entries[0].hash
    )
    assert not log.verify()
