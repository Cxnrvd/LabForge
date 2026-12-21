"""Live edit planning: what a topology change would do to a running lab."""

from __future__ import annotations

from labforge_schema.topology import LabConfig

from labforge_core.services import live_edit
from tests.test_scenarios import FULL_LAB


def _lab():
    return LabConfig.model_validate(FULL_LAB.model_dump(mode="json"))


def test_no_change_is_empty():
    p = live_edit.plan(_lab(), _lab())
    assert p["empty"] and not p["needs_rebuild"]


def test_added_removed_and_changed_machines():
    base = _lab()
    data = base.model_dump(mode="json")
    removed = {**data, "nodes": data["nodes"][1:]}
    p = live_edit.plan(base, LabConfig.model_validate(removed))
    assert [r["id"] for r in p["removed"]] == [data["nodes"][0]["id"]] and p["needs_rebuild"]
    p = live_edit.plan(LabConfig.model_validate(removed), base)
    assert [a["id"] for a in p["added"]] == [data["nodes"][0]["id"]]
    edited = {**data, "nodes": [{**data["nodes"][0], "config": {**data["nodes"][0]["config"], "memory_mb": 4096}}, *data["nodes"][1:]]}
    c = live_edit.plan(base, LabConfig.model_validate(edited))["changed"]
    assert c and c[0]["fields"] == ["memory_mb"] and c[0]["action"] == "rebuild"
