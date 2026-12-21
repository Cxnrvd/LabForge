"""Fault injection: what runs in the machine, what is remembered, and the routes."""

from __future__ import annotations

import json
import subprocess

import pytest

from labforge_core.services import faults, machine_ops


def _proc(out: str = "", rc: int = 0, err: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], rc, out, err)


@pytest.fixture
def ran(monkeypatch):
    scripts: list[str] = []

    def fake(workspace, host, script, *, use_docker, timeout):
        scripts.append(script)
        return _proc("applied\n")

    monkeypatch.setattr(machine_ops, "_run", fake)
    return scripts


def test_the_catalog_lists_the_five_kinds():
    assert [k["id"] for k in faults.catalog()] == ["stop-service", "fill-disk", "cut-link", "drift-clock", "spike-cpu"]


def test_inputs_are_checked_before_anything_runs(ran, tmp_path):
    for kind, value in (("stop-service", "a;rm -rf /"), ("stop-service", "$(x)"), ("fill-disk", "-5"), ("fill-disk", "99999"),
                        ("drift-clock", "abc"), ("nope", None)):
        with pytest.raises(machine_ops.MachineOpError):
            faults.inject(tmp_path, "web01", kind, value, 60, use_docker=True)
    for secs in (1, 99999):
        with pytest.raises(machine_ops.MachineOpError, match="between"):
            faults.inject(tmp_path, "web01", "spike-cpu", None, secs, use_docker=True)
    assert ran == []


def test_injecting_runs_the_fault_with_a_timer_and_remembers_it(ran, tmp_path):
    rec = faults.inject(tmp_path, "web01", "stop-service", "apache2", 30, use_docker=True)
    assert "systemctl stop apache2" in ran[0] and "sleep 30" in ran[0] and "systemctl start apache2" in ran[0]
    assert faults.active(tmp_path)["web01"][0]["id"] == rec["id"]
    assert faults.active(tmp_path, "db01") == {}
    with pytest.raises(machine_ops.MachineOpError, match="already"):
        faults.inject(tmp_path, "web01", "stop-service", "apache2", 30, use_docker=True)
    # After the time is up it no longer counts as running.
    assert faults.active(tmp_path, now=rec["ends"] + 1) == {}


def test_a_failed_injection_is_not_remembered(monkeypatch, tmp_path):
    monkeypatch.setattr(machine_ops, "_run", lambda *a, **k: _proc("", 1, "date: cannot set date: Operation not permitted"))
    with pytest.raises(machine_ops.MachineOpError, match="not permitted"):
        faults.inject(tmp_path, "web01", "drift-clock", "60", 30, use_docker=True)
    assert faults.active(tmp_path) == {}


def test_undo_runs_the_undo_scripts_and_clears_the_record(ran, tmp_path):
    faults.inject(tmp_path, "web01", "cut-link", None, 60, use_docker=True)
    faults.inject(tmp_path, "web01", "drift-clock", "120", 60, use_docker=True)
    ran.clear()
    assert faults.undo(tmp_path, "web01", use_docker=True) == 2
    assert any("iptables -D INPUT" in s for s in ran) and any("- 120" in s for s in ran)
    assert faults.active(tmp_path) == {}
    assert json.loads((tmp_path / "faults.json").read_text()) == {}
    assert faults.undo(tmp_path, "web01", use_docker=True) == 0


def test_routes_inject_list_and_undo(monkeypatch, tmp_path, ran):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from labforge_core.api.routers import labs as labs_router

    class _Lab:
        workspace_path = str(tmp_path)
        status = "running"
        provider = "docker"

    monkeypatch.setattr(labs_router, "_lookup_lab", lambda lab_id: _Lab())
    app = FastAPI()
    app.include_router(labs_router.router, prefix="/api/v1")
    client = TestClient(app)

    body = {"kind": "spike-cpu", "seconds": 20}
    assert client.post("/api/v1/labs/1/nodes/web01/faults", json=body).json()["kind"] == "spike-cpu"
    listing = client.get("/api/v1/labs/1/faults").json()
    assert len(listing["kinds"]) == 5 and listing["active"]["web01"][0]["kind"] == "spike-cpu"
    bad = client.post("/api/v1/labs/1/nodes/web01/faults", json={"kind": "stop-service", "value": "x y", "seconds": 20})
    assert bad.status_code == 409 and bad.json()["detail"]["code"] == "machine_op_failed"
    assert client.delete("/api/v1/labs/1/nodes/web01/faults").json() == {"hostname": "web01", "undone": 1}
    assert client.get("/api/v1/labs/1/faults").json()["active"] == {}


def test_a_fault_that_cannot_be_applied_is_reported_not_recorded(monkeypatch, tmp_path):
    scripts: list[str] = []

    def fake_run(workspace, hostname, script, **kw):
        scripts.append(script)
        return _proc("", 1, "iptables: not found")

    monkeypatch.setattr(machine_ops, "_run", fake_run)
    with pytest.raises(machine_ops.MachineOpError):
        faults.inject(tmp_path, "db", "cut-link", None, 20, use_docker=True)
    # Each fault runs in a subshell so a failing `a && b` cannot slip past `set -e`.
    assert "( " in scripts[0] and "could not be applied" in scripts[0]
    assert not faults.active(tmp_path)
