"""Evidence records and the lab journal."""

from __future__ import annotations

import hashlib
import subprocess

import pytest

from labforge_core.services import evidence, evidence_store, journal, machine_ops


def test_collecting_keeps_a_file_with_its_hash(monkeypatch, tmp_path):
    monkeypatch.setattr(evidence, "triage", lambda ws, h, use_docker: b"\x1f\x8bhello")
    monkeypatch.setattr(evidence, "processes", lambda ws, h, use_docker: [{"pid": 1}])
    rec = evidence_store.collect(tmp_path, "web01", "triage", use_docker=True)
    assert rec["sha256"] == hashlib.sha256(b"\x1f\x8bhello").hexdigest() and rec["size"] == 7 and rec["status"] == "ready"
    evidence_store.collect(tmp_path, "db01", "processes", use_docker=True)
    assert [r["host"] for r in evidence_store.list_items(tmp_path)] == ["db01", "web01"]
    assert [r["host"] for r in evidence_store.list_items(tmp_path, kind="triage")] == ["web01"]
    assert evidence_store.read(tmp_path, rec["id"])[1] == b"\x1f\x8bhello"
    assert evidence_store.delete(tmp_path, rec["id"]) is True and evidence_store.delete(tmp_path, rec["id"]) is False
    with pytest.raises(machine_ops.MachineOpError):
        evidence_store.read(tmp_path, rec["id"])
    with pytest.raises(machine_ops.MachineOpError, match="cannot be collected"):
        evidence_store.collect(tmp_path, "web01", "memory", use_docker=True)


def test_a_failed_collection_keeps_nothing(monkeypatch, tmp_path):
    def boom(*a, **k):
        raise machine_ops.MachineOpError("no such container")

    monkeypatch.setattr(evidence, "triage", boom)
    with pytest.raises(machine_ops.MachineOpError):
        evidence_store.collect(tmp_path, "web01", "triage", use_docker=True)
    assert evidence_store.list_items(tmp_path) == []


def test_journal_entries_are_validated_and_exported(tmp_path):
    a = journal.create(tmp_path, "Webshell found", "On web01 /tmp/shell.php", "web01", ["T1505.003", "T1505.003"])
    assert a["techniques"] == ["T1505.003"]
    with pytest.raises(machine_ops.MachineOpError):
        journal.create(tmp_path, " ", "x", None, [])
    with pytest.raises(machine_ops.MachineOpError, match="technique"):
        journal.create(tmp_path, "t", "x", None, ["bad"])
    assert journal.update(tmp_path, a["id"], "Webshell", "changed", None, [])["body"] == "changed"
    assert journal.update(tmp_path, "nope", "t", "", None, []) is None
    md = journal.to_markdown(tmp_path, "Acme")
    assert "# Acme: journal" in md and "## Webshell" in md and "changed" in md
    assert journal.delete(tmp_path, a["id"]) and journal.list_entries(tmp_path) == []


def test_routes(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from labforge_core.api.routers import labs as labs_router

    class _Lab:
        workspace_path = str(tmp_path)
        status = "running"
        provider = "docker"
        name = "Acme lab"

    lab = _Lab()
    monkeypatch.setattr(labs_router, "_lookup_lab", lambda lab_id: lab)
    monkeypatch.setattr(machine_ops, "_run", lambda *a, **k: subprocess.CompletedProcess([], 0, "  1  0 root 0.0 0.1 00:01 /sbin/init\n", ""))
    c = TestClient(_app(labs_router))
    rec = c.post("/api/v1/labs/1/evidence", json={"host": "web01", "kind": "processes"}).json()
    assert rec["kind"] == "processes"
    assert c.get("/api/v1/labs/1/evidence", params={"host": "web01"}).json()["items"][0]["id"] == rec["id"]
    assert b"init" in c.get(f"/api/v1/labs/1/evidence/{rec['id']}/file").content
    lab.status = "stopped"  # evidence stays reachable when the lab is stopped
    assert c.get("/api/v1/labs/1/evidence").status_code == 200
    assert c.delete(f"/api/v1/labs/1/evidence/{rec['id']}").json() == {"deleted": True}
    assert c.delete(f"/api/v1/labs/1/evidence/{rec['id']}").status_code == 404

    e = c.post("/api/v1/labs/1/journal", json={"title": "First", "body": "hi", "techniques": ["T1190"]}).json()
    assert c.post("/api/v1/labs/1/journal", json={"title": "x", "techniques": ["zz"]}).status_code == 409
    assert c.put(f"/api/v1/labs/1/journal/{e['id']}", json={"title": "First", "body": "edited"}).json()["body"] == "edited"
    assert c.get("/api/v1/labs/1/journal").json()["entries"][0]["id"] == e["id"]
    ex = c.get("/api/v1/labs/1/journal/export")
    assert "## First" in ex.text and "Acme_lab-journal.md" in ex.headers["content-disposition"]
    assert c.delete(f"/api/v1/labs/1/journal/{e['id']}").status_code == 200
    assert c.put("/api/v1/labs/1/journal/zzz", json={"title": "a"}).status_code == 404


def _app(labs_router):
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(labs_router.router, prefix="/api/v1")
    return app


def test_guide_loads_and_tracks_progress(tmp_path):
    import json

    from labforge_core.services import guide

    assert guide.load(tmp_path) is None
    (tmp_path / "guide.json").write_text(json.dumps({"title": "Web attack", "steps": [
        {"id": "a", "title": "Scan", "commands": [{"host": "kali", "command": "nmap x"}]}, {"title": "Exploit"}, {"body": "no title"}]}))
    g = guide.load(tmp_path)
    assert g and [s["id"] for s in g["steps"]] == ["a", "s2"] and g["done"] == []
    assert guide.set_done(tmp_path, "a", True) == ["a"]
    assert guide.set_done(tmp_path, "nope", True) is None
    assert guide.load(tmp_path)["done"] == ["a"]
    assert guide.set_done(tmp_path, "a", False) == []


def test_detection_events_come_from_wazuh(monkeypatch, tmp_path):
    import json
    import subprocess

    from labforge_core.services import atomics

    (tmp_path / "topology.json").write_text(json.dumps({"nodes": [{"id": "a", "config": {"hostname": "siem01", "roles": ["wazuh-manager"]}}]}))
    hi = {"timestamp": "2026-12-21T14:02:00.000+0000", "agent": {"name": "web01"}, "rule": {"id": "31103", "level": 9, "description": "Web attack"}}
    lo = {**hi, "rule": {"id": "1", "level": 3, "description": "noise"}}
    monkeypatch.setattr(machine_ops, "_run", lambda *a, **k: subprocess.CompletedProcess([], 0, json.dumps(lo) + "\n" + json.dumps(hi) + "\n", ""))
    ev = atomics.detection_events(tmp_path, use_docker=True)
    assert [e["title"] for e in ev] == ["Detection on siem01"] and "Web attack" in ev[0]["detail"]
    assert atomics.detection_events(tmp_path / "none", use_docker=True) == []
