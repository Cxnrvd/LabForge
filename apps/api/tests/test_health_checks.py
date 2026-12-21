"""Nightly health checks: the checks of one template, the stored runs, the schedule and the routes."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from labforge_core.api.routers import health_checks as router
from labforge_core.models import get_session
from labforge_core.services import health_checks as hc
from labforge_core.services import images, template_loader


@pytest.fixture
def engine(monkeypatch):
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(eng)
    monkeypatch.setattr(hc, "get_engine", lambda: eng)
    monkeypatch.setattr(hc, "_batch", None)
    return eng


@pytest.fixture
def two_templates(monkeypatch):
    ids = sorted(template_loader._template_index().keys())
    pick = ids[:2]
    monkeypatch.setattr(hc, "template_ids", lambda: pick)
    return pick


@pytest.fixture
def client(engine):
    app = FastAPI()
    app.include_router(router.router, prefix="/api/v1")

    def _s():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = _s
    return TestClient(app)


def test_everything_present_is_healthy(monkeypatch, engine, two_templates):
    monkeypatch.setattr(images, "is_present", lambda _i: True)
    monkeypatch.setattr(images, "engine_up", lambda: True)
    out = hc.check_template(two_templates[0])
    assert out["status"] == "healthy"
    assert out["passed"] == out["total"] >= 2
    assert out["reason"] == ""
    assert [s["state"] for s in out["steps"]] == ["done", "done", "done"]


def test_missing_image_fails_with_reason(monkeypatch, engine, two_templates):
    monkeypatch.setattr(images, "is_present", lambda _i: False)
    monkeypatch.setattr(images, "engine_up", lambda: True)
    for tid in two_templates:
        if images.topology_images(template_loader.get_template(tid)):
            break
    out = hc.check_template(tid)
    assert out["status"] == "failing"
    assert out["passed"] < out["total"]
    assert out["reason"].startswith("Not on this computer:")


def test_docker_not_running_is_the_reason(monkeypatch, engine, two_templates):
    monkeypatch.setattr(images, "is_present", lambda _i: True)
    monkeypatch.setattr(images, "engine_up", lambda: False)
    docker_tpl = next(
        (t for t in two_templates if template_loader.get_template(t).provider.value == "docker"), None
    )
    if docker_tpl is None:
        pytest.skip("no docker template in the first two")
    assert hc.check_template(docker_tpl)["reason"] == "Docker is not running"


def test_unknown_template_fails_cleanly(engine):
    out = hc.check_template("no-such-template")
    assert out["status"] == "failing" and out["reason"].startswith("Template could not be read")


def test_timeout_makes_it_slow(monkeypatch, engine, two_templates):
    monkeypatch.setattr(images, "is_present", lambda _i: True)
    monkeypatch.setattr(images, "engine_up", lambda: True)
    monkeypatch.setattr(hc, "TEMPLATE_BUDGET_S", -1.0)
    tid = next(t for t in two_templates if images.topology_images(template_loader.get_template(t)))
    out = hc.check_template(tid)
    assert out["status"] == "slow"
    assert "timed out" in out["reason"]


def test_run_stores_history_and_overview(monkeypatch, engine, two_templates, client):
    monkeypatch.setattr(images, "is_present", lambda _i: True)
    monkeypatch.setattr(images, "engine_up", lambda: True)
    hc.start_batch("manual", wait=True)
    hc.start_batch("manual", wait=True)
    body = client.get("/api/v1/health-checks").json()
    assert body["checked"] == 2 and body["healthy"] == 2
    assert [len(t["history"]) for t in body["templates"]] == [2, 2]
    assert body["batch"] == {"running": False}
    tid = two_templates[0]
    runs = client.get(f"/api/v1/health-checks/templates/{tid}/runs").json()["runs"]
    detail = client.get(f"/api/v1/health-checks/runs/{runs[0]['id']}").json()
    assert detail["steps"] and "Topology" in detail["log"]
    assert client.get("/api/v1/health-checks/runs/9999").status_code == 404


def test_only_one_batch_at_a_time(monkeypatch, engine, two_templates, client):
    monkeypatch.setattr(hc, "_batch", {"running": True})
    r = client.post("/api/v1/health-checks/run")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "already_running"


def test_run_one_unknown_template(client, engine):
    assert client.post("/api/v1/health-checks/templates/nope/run").status_code == 404


def test_schedule_validates_and_saves(client):
    assert client.put("/api/v1/health-checks/schedule", json={"run_at": "25:00"}).status_code == 400
    assert client.put("/api/v1/health-checks/schedule", json={"run_at": "2:5"}).status_code == 400
    ok = client.put("/api/v1/health-checks/schedule", json={"run_at": "03:30", "enabled": True}).json()
    assert ok == {"run_at": "03:30", "enabled": True}
    assert client.get("/api/v1/health-checks").json()["schedule"]["run_at"] == "03:30"


def test_tick_runs_once_per_night(monkeypatch, engine, two_templates):
    monkeypatch.setattr(images, "is_present", lambda _i: True)
    monkeypatch.setattr(images, "engine_up", lambda: True)
    monkeypatch.setattr(hc, "_now", lambda: datetime(2026, 12, 21, 12, 0, tzinfo=UTC))
    with Session(engine) as s:
        hc.set_schedule(s, "00:00", True)
    assert hc.tick() is True
    while hc.batch_state().get("running"):
        pass
    assert hc.tick() is False


def test_disabled_schedule_does_not_run(monkeypatch, engine):
    with Session(engine) as s:
        hc.set_schedule(s, "00:00", False)
    assert hc.tick() is False


def test_reconcile_marks_stuck_runs(engine):
    from labforge_core.models.db import HealthRun

    with Session(engine) as s:
        s.add(HealthRun(template_id="x", status="running"))
        s.commit()
    assert hc.reconcile() == 1
    with Session(engine) as s:
        assert s.exec(__import__("sqlmodel").select(HealthRun)).one().status == "failing"
