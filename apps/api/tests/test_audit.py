"""Audit log: which requests are recorded, what the entry says, the filters, and the CSV."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from labforge_core.api import audit_middleware
from labforge_core.api.audit_middleware import AuditMiddleware
from labforge_core.models.db import AuditEvent, Lab
from labforge_core.services import audit


@pytest.fixture
def engine(monkeypatch):
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(eng)
    monkeypatch.setattr(audit_middleware, "get_engine", lambda: eng)
    with Session(eng) as s:
        s.add(Lab(id=3, topology_slug="acme", name="Acme IR lab", provider="docker", status="running"))
        s.commit()
    return eng


@pytest.fixture
def client(engine):
    app = FastAPI()
    app.add_middleware(AuditMiddleware)

    @app.post("/api/v1/labs/3/nodes/web/snapshots")
    def snap(body: dict):  # type: ignore[type-arg]
        return {"ok": True}

    @app.delete("/api/v1/labs/3")
    def destroy():
        return None

    @app.post("/api/v1/labs/3/nodes/web/restart")
    def restart_fails():
        from fastapi import HTTPException

        raise HTTPException(500, "boom")

    @app.post("/api/v1/labs/build")
    def build(body: dict):  # type: ignore[type-arg]
        return {"lab_id": 3}

    @app.get("/api/v1/labs/3")
    def read():
        return {}

    return TestClient(app)


def _events(engine) -> list[AuditEvent]:
    with Session(engine) as s:
        return audit.query(s)


def test_classify_picks_the_action_and_the_lab():
    m = audit.classify("POST", "/api/v1/labs/7/nodes/web01/snapshots")
    assert m and m.action == "snapshot.take" and m.lab_id == 7 and m.host == "web01"
    assert audit.classify("DELETE", "/api/v1/labs/7/nodes/web01/snapshots/clean").groups["name"] == "clean"
    assert audit.classify("GET", "/api/v1/labs/7") is None
    assert audit.classify("POST", "/api/v1/labs/7/heartbeat") is None


def test_every_route_has_a_label():
    assert all(r.action in audit.ACTIONS for r in audit.ROUTES)


def test_a_successful_change_is_recorded_with_the_lab_name_and_request_detail(client, engine):
    client.post("/api/v1/labs/3/nodes/web/snapshots", json={"name": "before exploit"})
    [e] = _events(engine)
    assert e.action == "snapshot.take" and e.target == "web in Acme IR lab" and e.details == "Snapshot before exploit" and e.lab_id == 3


def test_a_destroyed_lab_keeps_its_name(client, engine):
    client.delete("/api/v1/labs/3")
    with Session(engine) as s:
        s.delete(s.get(Lab, 3))
        s.commit()
    [e] = _events(engine)
    assert e.action == "lab.destroy" and e.target == "Acme IR lab"


def test_a_launch_uses_the_lab_id_from_the_response(client, engine):
    client.post("/api/v1/labs/build", json={"topology": {"name": "OT plant"}})
    [e] = _events(engine)
    assert e.action == "lab.launch" and e.target == "OT plant" and e.lab_id == 3


def test_failed_and_read_requests_are_not_recorded(client, engine):
    client.post("/api/v1/labs/3/nodes/web/restart")
    client.get("/api/v1/labs/3")
    assert _events(engine) == []


def test_filters_by_action_and_range(engine):
    now = datetime.now(UTC)
    with Session(engine) as s:
        s.add(AuditEvent(at=now.replace(tzinfo=None) - timedelta(days=10), action="lab.launch", target="old"))
        s.add(AuditEvent(at=now.replace(tzinfo=None) - timedelta(hours=1), action="lab.destroy", target="recent"))
        s.commit()
        assert [e.target for e in audit.query(s, since="7d")] == ["recent"]
        assert [e.target for e in audit.query(s, since="30d")] == ["recent", "old"]
        assert [e.target for e in audit.query(s, action="lab.launch")] == ["old"]


def test_csv_neutralises_formula_cells():
    e = AuditEvent(at=datetime(2026, 12, 21, 12, 0), action="machine.run", target="=HYPERLINK(1)", details="+cmd", source_ip="127.0.0.1")
    text = audit.to_csv([e])
    assert "Time,Action,Target,Details,Source IP" in text
    assert "'=HYPERLINK(1)" in text and "'+cmd" in text
