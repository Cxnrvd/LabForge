"""Detection coverage: what counts as detected, missed or not run, and how it is laid out."""

from __future__ import annotations

import json

from labforge_core.services import atomics, coverage


def _run(technique, state, host="web", started=1000.0, alerts=None):
    return {"id": "r", "host": host, "test_id": f"{technique}#1", "technique": technique, "name": f"Test {technique}",
            "started": started, "detection": {"state": state, "alerts": alerts or [], "other_alerts": 0}}


def _lab(tmp_path, name, rows):
    ws = tmp_path / name
    ws.mkdir()
    (ws / "atomic-history.json").write_text(json.dumps(rows))
    return ws


def _find(result, technique):
    for col in result["columns"]:
        for t in col["techniques"]:
            if t["technique"] == technique:
                return t
    raise AssertionError(technique)


def test_techniques_are_not_run_until_a_test_covers_them():
    r = coverage.build([])
    assert r["counts"]["detected"] == 0 and r["counts"]["not-run"] > 0
    assert _find(r, "T1033")["status"] == "not-run"


def test_a_detected_run_marks_the_technique_and_keeps_the_rule(tmp_path):
    alert = {"rule_id": "5402", "description": "Successful sudo to ROOT", "level": 3}
    ws = _lab(tmp_path, "a", [_run("T1033", "detected", alerts=[alert])])
    t = _find(coverage.build([(1, "Acme IR lab", ws)]), "T1033")
    assert t["status"] == "detected" and t["runs"] == 1
    assert t["rules"] == [{"lab": "Acme IR lab", "rule_id": "5402", "description": "Successful sudo to ROOT", "level": 3}]


def test_missed_never_beats_detected(tmp_path):
    ws1 = _lab(tmp_path, "a", [_run("T1057", "not-detected")])
    ws2 = _lab(tmp_path, "b", [_run("T1057", "detected")])
    assert _find(coverage.build([(1, "A", ws1)]), "T1057")["status"] == "missed"
    assert _find(coverage.build([(1, "A", ws1), (2, "B", ws2)]), "T1057")["status"] == "detected"


def test_runs_with_no_siem_or_still_waiting_do_not_count(tmp_path):
    ws = _lab(tmp_path, "a", [_run("T1082", "no-source"), _run("T1083", "waiting")])
    r = coverage.build([(1, "A", ws)])
    assert _find(r, "T1082")["status"] == "not-run" and _find(r, "T1083")["status"] == "not-run"


def test_lab_filter_ignores_other_labs(tmp_path):
    ws1 = _lab(tmp_path, "a", [_run("T1033", "detected")])
    ws2 = _lab(tmp_path, "b", [])
    r = coverage.build([(1, "A", ws1), (2, "B", ws2)], lab_id=2)
    assert _find(r, "T1033")["status"] == "not-run"


def test_scenario_techniques_are_listed_with_their_step():
    r = coverage.build([])
    some = next(t for c in r["columns"] for t in c["techniques"] if t["scenarios"])
    assert {"id", "title", "step"} <= set(some["scenarios"][0])
    only = coverage.build([], scenario_id=r["scenarios"][0]["id"])
    assert all(t["scenarios"] for c in only["columns"] for t in c["techniques"])


def test_columns_follow_the_kill_chain_order():
    r = coverage.build([])
    order = [tid for tid, _ in coverage.TACTICS]
    ids = [c["id"] for c in r["columns"] if c["id"] != "other"]
    assert ids == sorted(ids, key=order.index)
    assert atomics.recorded_history(__import__("pathlib").Path("/nonexistent")) == []
