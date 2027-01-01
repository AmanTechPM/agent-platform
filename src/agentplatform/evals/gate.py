"""The release gate: invariants over the eval report (``evals/gate.yaml``). Any failure blocks the release."""

from __future__ import annotations

import operator
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from agentplatform.core.config import REPO_ROOT

GATE = REPO_ROOT / "evals" / "gate.yaml"
OPS = {"==": operator.eq, "<=": operator.le, ">=": operator.ge, "<": operator.lt, ">": operator.gt}
_RULE = re.compile(r"^\s*([\w.\-]+)\s*(==|<=|>=|<|>)\s*(.+?)\s*$")


@dataclass(frozen=True)
class GateResult:
    rule: str
    passed: bool
    actual: Any


def _lookup(report: dict[str, Any], path: str) -> Any:
    node: Any = report
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            raise KeyError(path)
        node = node[part]
    return node


def _value(text: str) -> Any:
    lowered = text.lower()
    if lowered in ("true", "false"):
        return lowered == "true"
    try:
        return float(text)
    except ValueError:
        return text  # a bare string, compared with ==


def evaluate(report: dict[str, Any], gate_path: Path = GATE) -> list[GateResult]:
    rules = yaml.safe_load(gate_path.read_text(encoding="utf-8"))["invariants"]
    results = []
    for rule in rules:
        m = _RULE.match(rule)
        if not m:
            raise ValueError(f"cannot parse gate rule: {rule}")
        path, op, expected = m.groups()
        try:
            actual = _lookup(report, path)
        except KeyError:
            results.append(GateResult(rule, False, "missing"))
            continue
        want = _value(expected)
        ok = OPS[op](actual, want) if isinstance(want, bool) == isinstance(actual, bool) else False
        results.append(GateResult(rule, bool(ok), actual))
    return results
