from __future__ import annotations

from pathlib import Path

import yaml

from agentplatform.product import roadmap


def test_committed_backlog_passes_every_check_and_the_roadmap_is_current():
    plan = roadmap.load()
    assert plan.findings == []
    assert not roadmap.stale(plan)
    assert sum(i.effort for i in plan.committed) <= plan.plannable
    assert all(i.status != "later" for i in plan.items if i.mandatory)


def _variant(tmp_path: Path, mutate) -> roadmap.Plan:
    raw = yaml.safe_load(roadmap.BACKLOG.read_text(encoding="utf-8"))
    mutate(raw)
    path = tmp_path / "backlog.yaml"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    return roadmap.load(path)


def _item(raw, item_id):
    return next(i for i in raw["items"] if i["id"] == item_id)


def test_capacity_and_allocation_are_enforced(tmp_path):
    plan = _variant(tmp_path, lambda raw: _item(raw, "B-11").update(status="now"))
    assert any("exceeds" in f for f in plan.findings)
    plan = _variant(tmp_path, lambda raw: _item(raw, "B-09").update(status="next"))
    assert any("defects gets 0%" in f for f in plan.findings)


def test_dependencies_and_mandatory_items(tmp_path):
    plan = _variant(tmp_path, lambda raw: _item(raw, "B-01").update(status="later"))
    # B-02 (shipped this quarter) may only depend on work that is itself done; B-01 pushed to later breaks that.
    assert any("B-02 (done) depends on B-01 (later)" in f for f in plan.findings)
    plan = _variant(tmp_path, lambda raw: _item(raw, "B-03").update(status="later"))
    assert any("mandatory" in f for f in plan.findings)
    plan = _variant(tmp_path, lambda raw: _item(raw, "B-02").update(depends_on=["B-99"]))
    assert any("unknown B-99" in f for f in plan.findings)


def test_malformed_items_are_reported(tmp_path):
    def mutate(raw):
        _item(raw, "B-20").update(bucket="vanity", status="someday", impact="huge", confidence=2)
        raw["items"].append(dict(_item(raw, "B-19")))

    plan = _variant(tmp_path, mutate)
    text = " | ".join(plan.findings)
    for expected in ("unknown bucket", "unknown status", "unknown impact", "confidence", "duplicate"):
        assert expected in text


def test_render_lists_assumptions_and_checks(tmp_path):
    text = roadmap.render(roadmap.load())
    assert "## Assumptions to test in discovery" in text and "All checks pass" in text
    assert text.index("B-05") < text.index("B-09")  # within Now: mandatory first, then by score


def test_shipped_work_is_rendered_and_still_counts_against_capacity():
    plan = roadmap.load()
    assert {"B-04", "B-16"} <= {i.id for i in plan.shipped}
    text = roadmap.render(plan)
    assert "## Shipped this quarter" in text
    assert text.index("## Shipped this quarter") < text.index("## Now")  # delivered work leads
    # shipped effort is part of this quarter's capacity and allocation, not silently freed
    assert sum(i.effort for i in plan.this_quarter) == sum(i.effort for i in plan.committed) + sum(
        i.effort for i in plan.shipped
    )
    assert plan.findings == []
