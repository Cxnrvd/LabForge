"""Snapshots of one machine, and removing a machine from a lab."""

from __future__ import annotations

import json
import subprocess

import pytest

from labforge_core.services import machine_ops, snapshots


def _proc(out: str = "", rc: int = 0, err: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], rc, out, err)


def test_snapshot_names_are_checked():
    assert snapshots.check_snapshot_name("before-patch_1.2") == "before-patch_1.2"
    for bad in ("", "-x", "a b", "a;b", "a/b", "x" * 42):
        with pytest.raises(machine_ops.MachineOpError):
            snapshots.check_snapshot_name(bad)


def test_parsers_read_vagrant_and_docker_output():
    assert snapshots.parse_vagrant_list("==> web01: No snapshots have been taken yet!\n") == []
    assert [s["name"] for s in snapshots.parse_vagrant_list("clean\nafter-exploit\n")] == ["clean", "after-exploit"]
    rows = snapshots.parse_image_list('{"Tag":"clean","CreatedAt":"2026-01-02"}\n{"Tag":"<none>"}\nnoise\n')
    assert rows == [{"name": "clean", "created": "2026-01-02"}]


def test_vm_snapshots_use_vagrant_verbs(monkeypatch, tmp_path):
    folder = tmp_path / ".vagrant" / "machines" / "web01" / "vmware_desktop"
    folder.mkdir(parents=True)
    (folder / "id").write_text("C:/x/machine.vmx")
    seen: list[list[str]] = []

    def fake(ws, args, timeout):
        seen.append(args)
        return _proc("clean\n" if args[:2] == ["snapshot", "list"] else "")

    monkeypatch.setattr(snapshots, "_vagrant", fake)
    snapshots.take(tmp_path, "web01", "second", use_docker=False)
    snapshots.restore(tmp_path, "web01", "clean", use_docker=False)
    snapshots.delete(tmp_path, "web01", "clean", use_docker=False)
    assert ["snapshot", "save", "web01", "second"] in seen
    assert ["snapshot", "restore", "web01", "clean", "--no-provision"] in seen
    assert ["snapshot", "delete", "web01", "clean"] in seen
    with pytest.raises(machine_ops.MachineOpError, match="already has"):
        snapshots.take(tmp_path, "web01", "clean", use_docker=False)
    with pytest.raises(machine_ops.MachineOpError, match="no snapshot"):
        snapshots.restore(tmp_path, "web01", "missing", use_docker=False)


def test_docker_snapshots_commit_and_restore_through_an_override(monkeypatch, tmp_path):
    monkeypatch.setattr(snapshots.docker_runtime, "read_project", lambda ws: "lab1")
    monkeypatch.setattr(snapshots.docker_runtime, "docker_available", lambda: True)
    cmds: list[list[str]] = []
    override_text: list[str] = []

    def fake(argv, cwd, timeout):
        cmds.append(argv)
        if argv[:3] == ["docker", "image", "ls"]:
            return _proc('{"Tag":"clean","CreatedAt":"now"}\n')
        if argv[:2] == ["docker", "compose"] and "ps" in argv:
            return _proc("abc123\n")
        if "-f" in argv:
            override_text.append((tmp_path / "snapshot-override.yml").read_text())
        return _proc()

    monkeypatch.setattr(snapshots.docker_runtime, "_run", fake)
    snapshots.take(tmp_path, "web01", "second", use_docker=True)
    assert ["docker", "commit", "--pause=false", "abc123", "labforge-snap/lab1-web01:second"] in cmds
    snapshots.restore(tmp_path, "web01", "clean", use_docker=True)
    assert "labforge-snap/lab1-web01:clean" in override_text[0]
    assert not (tmp_path / "snapshot-override.yml").exists()
    snapshots.delete(tmp_path, "web01", "clean", use_docker=True)
    assert ["docker", "image", "rm", "labforge-snap/lab1-web01:clean"] in cmds


def test_removing_a_machine_updates_the_topology(tmp_path):
    topo = {
        "nodes": [
            {"id": "a", "label": "kali", "config": {"hostname": "kali"}},
            {"id": "b", "label": "web", "config": {"hostname": "web01"}},
        ],
        "edges": [{"id": "e", "source": "a", "target": "b"}],
    }
    (tmp_path / "topology.json").write_text(json.dumps(topo))
    assert snapshots.drop_from_topology(tmp_path, "web01", dry_run=True) is True
    assert len(json.loads((tmp_path / "topology.json").read_text())["nodes"]) == 2
    assert snapshots.drop_from_topology(tmp_path, "web01") is True
    left = json.loads((tmp_path / "topology.json").read_text())
    assert [n["id"] for n in left["nodes"]] == ["a"] and left["edges"] == []
    assert snapshots.drop_from_topology(tmp_path, "nobody") is False
    with pytest.raises(machine_ops.MachineOpError, match="at least one"):
        snapshots.drop_from_topology(tmp_path, "kali")


def test_routes_for_snapshots_and_removal(monkeypatch, tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from labforge_core.api.routers import labs as labs_router

    class _Lab:
        workspace_path = str(tmp_path)
        status = "running"
        provider = "virtualbox"

    lab = _Lab()
    monkeypatch.setattr(labs_router, "_lookup_lab", lambda lab_id: lab)
    calls: list[tuple] = []
    monkeypatch.setattr(snapshots, "list_snapshots", lambda ws, h, use_docker: [{"name": "clean", "created": ""}])
    monkeypatch.setattr(snapshots, "take", lambda ws, h, n, use_docker: calls.append(("take", h, n)))
    monkeypatch.setattr(snapshots, "restore", lambda ws, h, n, use_docker: calls.append(("restore", h, n)))
    monkeypatch.setattr(snapshots, "delete", lambda ws, h, n, use_docker: calls.append(("delete", h, n)))
    monkeypatch.setattr(snapshots, "remove_machine", lambda ws, h, use_docker: calls.append(("remove", h)))
    app = FastAPI()
    app.include_router(labs_router.router, prefix="/api/v1")
    client = TestClient(app)

    got = client.get("/api/v1/labs/1/nodes/web01/snapshots").json()
    assert got == {"snapshots": [{"name": "clean", "created": ""}], "memory": True}
    assert client.post("/api/v1/labs/1/nodes/web01/snapshots", json={"name": "s2"}).status_code == 200
    assert client.post("/api/v1/labs/1/nodes/web01/snapshots/restore", json={"name": "clean"}).status_code == 200
    assert client.delete("/api/v1/labs/1/nodes/web01/snapshots/clean").status_code == 200
    assert calls == [("take", "web01", "s2"), ("restore", "web01", "clean"), ("delete", "web01", "clean")]

    (tmp_path / "topology.json").write_text(json.dumps({
        "nodes": [{"id": "a", "label": "kali", "config": {"hostname": "kali"}},
                  {"id": "b", "label": "web", "config": {"hostname": "web01"}}],
        "edges": []}))
    assert client.delete("/api/v1/labs/1/nodes/ghost").status_code == 404
    assert client.delete("/api/v1/labs/1/nodes/web01").json() == {"hostname": "web01", "action": "remove"}
    assert ("remove", "web01") in calls
    assert len(json.loads((tmp_path / "topology.json").read_text())["nodes"]) == 1
    lab.status = "stopped"
    assert client.delete("/api/v1/labs/1/nodes/kali").json()["detail"]["code"] == "lab_not_running"
