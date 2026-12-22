"""Atomic tests: catalog, running, cleanup, detection and history."""

from __future__ import annotations

import json
import os
import subprocess
import time

import pytest

from labforge_core.services import atomics, machine_ops


def _proc(out: str = "", rc: int = 0, err: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], rc, out, err)


@pytest.fixture
def real_shell(monkeypatch):
    if os.name == "nt":
        pytest.skip("runs a script that needs a POSIX system")
    ran: list[str] = []

    def fake(workspace, host, script, *, use_docker, timeout):
        ran.append(script)
        return subprocess.run(["sh", "-c", script], capture_output=True, text=True, timeout=30)

    monkeypatch.setattr(machine_ops, "_run", fake)
    return ran


def test_the_bundled_catalog_loads_and_filters():
    tests = atomics.load_catalog()
    ids = {t["id"] for t in tests}
    assert {"T1033#1", "T1057#1", "T1053.003#1"} <= ids
    assert all(t["command"] for t in tests)
    assert {t["technique"] for t in atomics.search("linux", "discovery")} >= {"T1033", "T1057", "T1082", "T1083"}
    assert atomics.search("windows") == []
    assert [t["id"] for t in atomics.search("linux", "T1053")] == ["T1053.003#1"]


def test_extra_folders_are_read_in_the_same_layout(monkeypatch, tmp_path):
    (tmp_path / "T1999").mkdir()
    (tmp_path / "T1999" / "T1999.yaml").write_text(
        "attack_technique: T1999\ndisplay_name: Extra\natomic_tests:\n  - name: Hello\n    supported_platforms: [linux]\n"
        "    executor: {name: bash, command: echo hi}\n  - name: Broken\n")
    (tmp_path / "notatechnique").mkdir()
    monkeypatch.setattr(atomics, "_dirs", lambda: [atomics.BUNDLED, tmp_path])
    got = [t["id"] for t in atomics.load_catalog()]
    assert "T1999#1" in got and "T1999#2" not in got


def test_inputs_fill_in_and_are_checked():
    test = atomics.find("T1057#1")
    assert "head -n 40" in atomics.render(test, None)
    assert "head -n 5" in atomics.render(test, {"lines": "5"})
    for bad in ({"nope": "1"}, {"lines": "5; rm -rf /"}, {"lines": "$(id)"}, {"lines": "`id`"}):
        with pytest.raises(machine_ops.MachineOpError):
            atomics.render(test, bad)
    assert atomics.render(atomics.find("T1053.003#1"), None, cleanup=True).strip() == "rm -f /etc/cron.d/labforge-atomic"


def test_a_run_executes_the_command_and_is_kept_in_history(real_shell, tmp_path):
    rec = atomics.run(tmp_path, "web01", "T1033#1", None, cleanup=True, use_docker=True)
    assert rec["exit_code"] == 0 and "uid=" in rec["output"] and rec["cleaned_up"] is None
    assert rec["detection"]["state"] == "waiting"
    rows = json.loads((tmp_path / "atomic-history.json").read_text())
    assert rows[0]["id"] == rec["id"]


def test_cleanup_runs_after_the_test(monkeypatch, tmp_path):
    seen: list[str] = []
    monkeypatch.setattr(machine_ops, "_run", lambda ws, h, script, **k: (seen.append(script), _proc("ok"))[1])
    rec = atomics.run(tmp_path, "web01", "T1053.003#1", {"command": "/bin/true"}, cleanup=True, use_docker=True)
    assert "/bin/true" in seen[0] and seen[1].startswith("rm -f /etc/cron.d/labforge-atomic") and rec["cleaned_up"] is True
    seen.clear()
    atomics.run(tmp_path, "web01", "T1053.003#1", None, cleanup=False, use_docker=True)
    assert len(seen) == 1


def test_unknown_tests_and_windows_executors_are_refused(monkeypatch, tmp_path):
    with pytest.raises(machine_ops.MachineOpError, match="no Atomic test"):
        atomics.run(tmp_path, "web01", "T0000#1", None, cleanup=False, use_docker=True)
    monkeypatch.setattr(atomics, "find", lambda i: {"executor": "powershell"})
    with pytest.raises(machine_ops.MachineOpError, match="shell tests"):
        atomics.run(tmp_path, "web01", "x", None, cleanup=False, use_docker=True)


ALERT = {"timestamp": "2026-12-21T10:00:30.000+0000", "agent": {"name": "web01"},
         "rule": {"id": "92213", "level": 9, "description": "Process discovery", "mitre": {"id": ["T1057"]}}}


def test_alerts_are_parsed_and_judged():
    alerts = atomics.parse_alerts(json.dumps(ALERT) + "\nnot json\n" + json.dumps({"timestamp": "bad", "rule": {"id": "1"}}))
    assert len(alerts) == 1 and alerts[0]["mitre"] == ["T1057"]
    start = alerts[0]["time"] - 20
    rec = {"host": "web01", "technique": "T1057", "started": start}
    assert atomics.judge(rec, alerts, now=start + 30)["state"] == "detected"
    assert atomics.judge({**rec, "host": "db01"}, alerts, now=start + 10)["state"] == "waiting"
    assert atomics.judge({**rec, "host": "db01"}, alerts, now=start + 120)["state"] == "not-detected"
    # A different technique on the same machine is noise, not a detection.
    other = atomics.judge({**rec, "technique": "T1033"}, alerts, now=start + 120)
    assert other["state"] == "not-detected" and other["other_alerts"] == 1
    assert atomics.judge({**rec, "technique": "T1057.001"}, alerts, now=start + 30)["state"] == "detected"


def test_history_checks_the_wazuh_manager(monkeypatch, tmp_path):
    topo = {"nodes": [{"id": "a", "config": {"hostname": "siem01", "roles": ["wazuh-manager"]}},
                      {"id": "b", "config": {"hostname": "web01", "roles": []}}]}
    (tmp_path / "topology.json").write_text(json.dumps(topo))
    assert atomics.wazuh_host(tmp_path) == "siem01"
    now = time.time()
    alert = {**ALERT, "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000+0000", time.gmtime(now))}
    hosts: list[str] = []
    monkeypatch.setattr(machine_ops, "_run", lambda ws, h, s, **k: (hosts.append(h), _proc(json.dumps(alert) + "\n"))[1])
    row = {"id": "r1", "host": "web01", "test_id": "T1057#1", "technique": "T1057", "started": now - 10,
           "detection": {"state": "waiting", "alerts": []}}
    (tmp_path / "atomic-history.json").write_text(json.dumps([row]))
    got = atomics.history(tmp_path, "web01", use_docker=True, now=now)
    assert hosts == ["siem01"] and got[0]["detection"]["state"] == "detected"
    assert got[0]["detection"]["alerts"][0]["rule_id"] == "92213"
    assert atomics.history(tmp_path, "db01", use_docker=True, now=now) == []


def test_a_lab_without_wazuh_says_so(tmp_path):
    (tmp_path / "topology.json").write_text(json.dumps({"nodes": [{"id": "b", "config": {"hostname": "web01"}}]}))
    row = {"id": "r1", "host": "web01", "technique": "T1057", "started": time.time(), "detection": {"state": "waiting"}}
    (tmp_path / "atomic-history.json").write_text(json.dumps([row]))
    assert atomics.history(tmp_path, None, use_docker=True)[0]["detection"]["state"] == "no-source"


def test_routes(monkeypatch, tmp_path, real_shell):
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
    tests = client.get("/api/v1/labs/atomics/catalog", params={"platform": "linux", "q": "T1033"}).json()["tests"]
    assert [t["id"] for t in tests] == ["T1033#1", "T1033#2"]
    run = client.post("/api/v1/labs/1/nodes/web01/atomic", json={"test_id": "T1033#1"}).json()
    assert run["exit_code"] == 0
    bad = client.post("/api/v1/labs/1/nodes/web01/atomic", json={"test_id": "T1057#1", "inputs": {"lines": "1;id"}})
    assert bad.status_code == 409
    runs = client.get("/api/v1/labs/1/nodes/web01/atomic/history").json()["runs"]
    assert runs[0]["id"] == run["id"] and runs[0]["detection"]["state"] == "no-source"
