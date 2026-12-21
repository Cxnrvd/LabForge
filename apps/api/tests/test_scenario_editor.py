"""Scenario editor backend: validate, save and read back the file format."""

from __future__ import annotations

import copy
import shutil

import pytest
from fastapi.testclient import TestClient

from labforge_core.api.main import app
from labforge_core.api.routers import scenarios as scenarios_router
from labforge_core.scenarios import compile as scenarios_compile

SPEC = {
    "id": "editor-test",
    "title": "Editor test",
    "slots": {"attacker": {"types": ["attacker"]}, "victim": {"os_family": "linux"}},
    "params": {"fname": {"type": "word"}},
    "steps": [
        {"at": "+0s", "name": "Plant a file", "host": "victim", "do": "write_file", "with": {"path": "/tmp/{{ seed.fname }}", "content": "x"}},
        {"at": "+1m", "name": "Look around", "host": "attacker", "do": "exec", "with": {"command": "ls"}, "technique": "T1083"},
    ],
    "questions": [{"id": "q1", "text": "Which file?", "answer": "{{ seed.fname }}", "points": 5}],
}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(scenarios_compile, "user_scenarios_dir", lambda: tmp_path / "scenarios")
    monkeypatch.setattr(scenarios_router, "user_scenarios_dir", lambda: tmp_path / "scenarios")
    scenarios_compile.reload_scenarios()
    yield TestClient(app)
    shutil.rmtree(tmp_path / "scenarios", ignore_errors=True)
    scenarios_compile.reload_scenarios()


def test_validate_returns_yaml_or_plain_problems(client):
    ok = client.post("/api/v1/scenarios/validate", json={"spec": SPEC}).json()
    assert ok["valid"] and "with:" in ok["yaml"] and ok["duration_seconds"] == 60
    bad = copy.deepcopy(SPEC)
    bad["steps"][0]["host"] = "nobody"
    bad["steps"][1]["at"] = "later"
    res = client.post("/api/v1/scenarios/validate", json={"spec": bad}).json()
    assert not res["valid"] and res["yaml"] is None and len(res["problems"]) >= 1


def test_save_reads_back_and_refuses_bad_or_bundled(client):
    r = client.post("/api/v1/scenarios/save", json={"spec": SPEC})
    assert r.status_code == 200 and r.json()["saved"]
    back = client.get("/api/v1/scenarios/editor-test/spec").json()
    assert back["source"] == "imported" and back["spec"]["steps"][0]["with"]["path"] == "/tmp/{{ seed.fname }}"
    # what the editor gets back saves again without change
    assert client.post("/api/v1/scenarios/save", json={"spec": back["spec"]}).json()["replaces"] is True
    bad = copy.deepcopy(SPEC)
    bad["steps"] = []
    assert client.post("/api/v1/scenarios/save", json={"spec": bad}).status_code == 422
    bundled = client.get("/api/v1/scenarios").json()["scenarios"][0]["id"]
    clash = copy.deepcopy(SPEC)
    clash["id"] = bundled
    assert client.post("/api/v1/scenarios/save", json={"spec": clash}).status_code == 409
    assert client.get("/api/v1/scenarios/none-such/spec").status_code == 404
