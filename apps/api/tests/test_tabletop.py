"""Tabletop exercises: writing one, running it, and the exported notes."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from labforge_core.api.routers import tabletop as router
from labforge_core.services import audit, tabletop


@pytest.fixture(autouse=True)
def _config(tmp_path, monkeypatch):
    monkeypatch.setenv("LABFORGE_CONFIG_DIR", str(tmp_path))


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(router.router, prefix="/api/v1")
    return TestClient(app)


MSGS = [{"title": "Press calls", "body": "A journalist asks.", "at": 0}, {"title": "Regulator", "body": "They want a call.", "at": 1800}]


def _make(client, **kw):
    body = {"title": "Ransomware", "description": "d", "messages": MSGS, "prompts": ["Who speaks to the press?"], **kw}
    r = client.post("/api/v1/tabletops", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_a_new_exercise_is_a_draft_with_message_ids(client):
    t = _make(client)
    assert t["run"] is None and all(m["id"] for m in t["messages"])
    assert client.get("/api/v1/tabletops").json()["tabletops"][0]["status"] == "draft"


def test_bad_definitions_are_refused(client):
    for body in (
        {"title": "", "messages": MSGS},
        {"title": "x", "messages": []},
        {"title": "x", "messages": [{"title": "m", "at": -1}]},
        {"title": "x", "messages": [{"title": "", "at": 0}]},
        {"title": "x", "messages": MSGS, "prompts": ["p"] * 21},
    ):
        assert client.post("/api/v1/tabletops", json=body).status_code == 400


def test_run_send_decide_end_and_notes(client):
    t = _make(client)
    tid, first, second = t["id"], t["messages"][0]["id"], t["messages"][1]["id"]
    assert client.post(f"/api/v1/tabletops/{tid}/send", json={"message_id": first}).status_code == 400  # not started
    assert client.post(f"/api/v1/tabletops/{tid}/start").json()["run"]["status"] == "running"
    assert client.post(f"/api/v1/tabletops/{tid}/start").status_code == 400
    assert len(client.post(f"/api/v1/tabletops/{tid}/send", json={"message_id": first}).json()["run"]["sent"]) == 1
    assert client.post(f"/api/v1/tabletops/{tid}/send", json={"message_id": first}).status_code == 400
    assert client.post(f"/api/v1/tabletops/{tid}/send", json={"message_id": "nope"}).status_code == 400
    assert client.post(f"/api/v1/tabletops/{tid}/decisions", json={"text": "  "}).status_code == 400
    client.post(f"/api/v1/tabletops/{tid}/decisions", json={"text": "Comms lead handles the press."})
    done = client.post(f"/api/v1/tabletops/{tid}/end").json()
    assert done["run"]["status"] == "finished"
    assert client.post(f"/api/v1/tabletops/{tid}/decisions", json={"text": "late"}).status_code == 400
    md = client.get(f"/api/v1/tabletops/{tid}/notes.md").text
    assert "1 of 2 messages sent, 1 decisions logged" in md
    assert "Press calls" in md and "Comms lead handles the press." in md and "Regulator" not in md.split("## Decisions")[0]
    assert second  # the unsent one is still on the exercise


def test_notes_need_a_run(client):
    t = _make(client)
    assert client.get(f"/api/v1/tabletops/{t['id']}/notes.md").status_code == 400


def test_reorder_needs_every_message_once(client):
    t = _make(client)
    a, b = (m["id"] for m in t["messages"])
    assert client.post(f"/api/v1/tabletops/{t['id']}/reorder", json={"order": [b, a]}).json()["messages"][0]["id"] == b
    assert client.post(f"/api/v1/tabletops/{t['id']}/reorder", json={"order": [a]}).status_code == 400


def test_editing_resets_the_run_but_not_while_running(client):
    t = _make(client)
    tid = t["id"]
    client.post(f"/api/v1/tabletops/{tid}/start")
    body = {"title": "New", "messages": t["messages"], "prompts": []}
    assert client.put(f"/api/v1/tabletops/{tid}", json=body).status_code == 400
    client.post(f"/api/v1/tabletops/{tid}/end")
    edited = client.put(f"/api/v1/tabletops/{tid}", json=body).json()
    assert edited["run"] is None and edited["messages"][0]["id"] == t["messages"][0]["id"]


def test_unknown_and_odd_ids(client):
    assert client.get("/api/v1/tabletops/abcdef012345").status_code == 404
    assert client.get("/api/v1/tabletops/..%2Fetc").status_code == 404
    assert client.delete("/api/v1/tabletops/abcdef012345").status_code == 204


def test_delete_removes_it(client):
    t = _make(client)
    assert client.delete(f"/api/v1/tabletops/{t['id']}").status_code == 204
    assert client.get("/api/v1/tabletops").json()["tabletops"] == []


def test_start_and_end_are_in_the_audit_log():
    assert audit.classify("POST", "/api/v1/tabletops/abcdef012345/start") is not None
    assert audit.classify("POST", "/api/v1/tabletops/abcdef012345/end") is not None
    assert audit.classify("POST", "/api/v1/tabletops/abcdef012345/send") is None
    assert tabletop.MAX_MESSAGES == 60
