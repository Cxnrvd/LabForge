"""A per-node stop/pause/start must update lab.status straight away (A9).

Stopping one machine used to leave lab.status on "running" until a
heartbeat happened to arrive and reconcile it; the audit saw a lab still
reading "running" 40 s after a machine was stopped. stop_node/pause_node/
start_node now read the live runtime and set the new status in the same
request.
"""

from __future__ import annotations

import pytest
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from labforge_core.models.db import Lab
from labforge_core.services import build_runner


@pytest.fixture
def session_and_lab(tmp_path, monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(engine)
    ws = tmp_path / "workspace"
    ws.mkdir()
    session = Session(engine)
    lab = Lab(topology_slug="demo", name="Demo", provider="docker",
              status="running", workspace_path=str(ws))
    session.add(lab)
    session.commit()
    session.refresh(lab)

    # Take the docker branch and skip the real container action.
    monkeypatch.setattr(build_runner, "runtime_of", lambda ws: "docker")
    monkeypatch.setattr(build_runner, "_docker_node_action", lambda ws, host, verb: None)
    return session, lab, ws


def test_stop_node_flips_running_to_partial(session_and_lab, monkeypatch):
    session, lab, _ws = session_and_lab
    monkeypatch.setattr(build_runner, "_live_lab_status", lambda ws: "partial")
    before = lab.updated_at
    build_runner.stop_node(lab, session, "web01")
    assert lab.status == "partial"
    assert lab.updated_at >= before


def test_stop_last_node_flips_to_stopped(session_and_lab, monkeypatch):
    session, lab, _ws = session_and_lab
    monkeypatch.setattr(build_runner, "_live_lab_status", lambda ws: "stopped")
    build_runner.stop_node(lab, session, "web01")
    assert lab.status == "stopped"


def test_start_node_flips_back_to_running(session_and_lab, monkeypatch):
    session, lab, _ws = session_and_lab
    lab.status = "partial"
    session.add(lab)
    session.commit()
    monkeypatch.setattr(build_runner, "_live_lab_status", lambda ws: "running")
    build_runner.start_node(lab, session, "web01")
    assert lab.status == "running"


def test_unreadable_status_leaves_it_unchanged(session_and_lab, monkeypatch):
    session, lab, _ws = session_and_lab
    monkeypatch.setattr(build_runner, "_live_lab_status", lambda ws: None)
    build_runner.stop_node(lab, session, "web01")
    assert lab.status == "running"
