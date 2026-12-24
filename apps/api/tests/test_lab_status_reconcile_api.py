"""Stale-status reconcile, exercised through the real API (retest item 2).

Stopping one machine of a running lab sets its status to "partial". The
/labs list and /labs/{id} detail endpoints run _reconcile_stale_statuses on
every read, and that used to flip a "partial" lab back to "running" the
moment the (historical) build phase said "succeeded" — so a stopped machine
reappeared as running on the next poll.

These tests drive the real reconcile path end to end: a real workspace, the
real _compose_status computation, and the real HTTP endpoints. Nothing mocks
_live_lab_status (the earlier unit test did, which is why the bug slipped
through); only the `docker compose ps` subprocess is faked, at the CLI
boundary, so the status is computed from genuine container states.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from labforge_core.api.main import app
from labforge_core.models import Lab, get_session


@pytest.fixture
def client_and_db(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    session = Session(engine)
    app.dependency_overrides[get_session] = lambda: session
    try:
        yield TestClient(app), session
    finally:
        app.dependency_overrides.pop(get_session, None)
        session.close()


def _docker_workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    ws.mkdir()
    # Markers that make this a docker workspace with a known compose project.
    (ws / "docker-compose.yml").write_text("services: {}\n")
    (ws / ".labforge-project").write_text("labforge-demo\n")
    # The lab built successfully (exit 0), then a machine was stopped. It is
    # this succeeded sentinel that the old reconcile wrongly promoted on.
    (ws / ".build.exit").write_text("0\n")
    return ws


def _fake_compose_ps(states: dict[str, str]):
    """Return a subprocess.run replacement that answers `docker compose ps`
    with the given {service: state} and passes everything else through."""
    real_run = subprocess.run
    rows = json.dumps([{"Service": svc, "Name": svc, "State": st, "Health": ""} for svc, st in states.items()])

    def fake(cmd, *a, **k):
        if isinstance(cmd, list) and "compose" in cmd and "ps" in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout=rows, stderr="")
        return real_run(cmd, *a, **k)

    return fake


def _insert_lab(session: Session, workspace: Path, status: str) -> int:
    lab = Lab(topology_slug="demo", name="Demo", provider="docker", status=status, workspace_path=str(workspace))
    session.add(lab)
    session.commit()
    session.refresh(lab)
    return lab.id or 0


def test_partial_lab_with_a_stopped_machine_stays_partial(client_and_db, tmp_path, monkeypatch):
    client, session = client_and_db
    ws = _docker_workspace(tmp_path)
    lab_id = _insert_lab(session, ws, "partial")
    # web01 is up, db01 was stopped by the user.
    monkeypatch.setattr(
        "labforge_agent.daemon.subprocess.run",
        _fake_compose_ps({"web01": "running", "db01": "exited"}),
    )

    assert client.get("/api/v1/labs").json()[0]["status"] == "partial"
    assert client.get(f"/api/v1/labs/{lab_id}").json()["status"] == "partial"


def test_partial_lab_promotes_only_when_every_machine_is_running(client_and_db, tmp_path, monkeypatch):
    client, session = client_and_db
    ws = _docker_workspace(tmp_path)
    lab_id = _insert_lab(session, ws, "partial")
    monkeypatch.setattr(
        "labforge_agent.daemon.subprocess.run",
        _fake_compose_ps({"web01": "running", "db01": "running"}),
    )

    assert client.get("/api/v1/labs").json()[0]["status"] == "running"
    assert client.get(f"/api/v1/labs/{lab_id}").json()["status"] == "running"


def test_stopped_lab_promotes_to_running_only_when_all_up(client_and_db, tmp_path, monkeypatch):
    client, session = client_and_db
    ws = _docker_workspace(tmp_path)
    lab_id = _insert_lab(session, ws, "stopped")
    # One container came back but another is still down: not "running".
    monkeypatch.setattr(
        "labforge_agent.daemon.subprocess.run",
        _fake_compose_ps({"web01": "running", "db01": "exited"}),
    )
    assert client.get(f"/api/v1/labs/{lab_id}").json()["status"] == "partial"

    # Everything up: now it is honestly running.
    monkeypatch.setattr(
        "labforge_agent.daemon.subprocess.run",
        _fake_compose_ps({"web01": "running", "db01": "running"}),
    )
    assert client.get(f"/api/v1/labs/{lab_id}").json()["status"] == "running"
