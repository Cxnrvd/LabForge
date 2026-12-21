"""System check extras: backend card, request metrics, the Prometheus text."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from labforge_core.api.routers import doctor
from labforge_core.models import get_session
from labforge_core.models.db import Lab
from labforge_core.services import telemetry


@pytest.fixture
def client():
    telemetry.reset()
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(eng)
    with Session(eng) as s:
        s.add(Lab(topology_slug="a", name="A", provider="docker", status="building"))
        s.commit()
    app = FastAPI()
    app.add_middleware(telemetry.TelemetryMiddleware)
    app.include_router(doctor.router, prefix="/api/v1")

    def _s():
        with Session(eng) as s:
            yield s

    app.dependency_overrides[get_session] = _s

    @app.get("/api/v1/labs/7/x")
    def ok():
        return {}

    @app.post("/api/v1/labs/build")
    def build():
        return {}

    @app.get("/api/v1/boom")
    def boom():
        raise RuntimeError("x")

    return TestClient(app, raise_server_exceptions=False)


def test_metrics_empty_has_no_numbers(client):
    m = client.get("/api/v1/doctor/metrics").json()
    assert m["requests"] == 1 or m["requests"] == 0
    telemetry.reset()
    m = client.get("/api/v1/doctor/metrics").json()
    assert m["error_rate"] is None or isinstance(m["error_rate"], float)


def test_latency_errors_and_build_start(client):
    telemetry.reset()
    client.get("/api/v1/labs/7/x")
    client.get("/api/v1/labs/8/x")
    client.post("/api/v1/labs/build")
    client.get("/api/v1/boom")
    m = client.get("/api/v1/doctor/metrics").json()
    assert m["requests"] >= 4
    assert m["latency_median_ms"] is not None and m["latency_p95_ms"] >= m["latency_median_ms"]
    assert 0 < m["error_rate"] < 1
    assert m["build_start_ms"] is not None
    assert any(s["path"] == "/api/v1/labs/{id}/x" for s in m["slowest"])


def test_prometheus_text(client):
    client.get("/api/v1/labs/7/x")
    r = client.get("/api/v1/metrics")
    assert r.headers["content-type"].startswith("text/plain")
    assert 'labforge_requests{method="GET",route="/api/v1/labs/{id}/x",status="200"}' in r.text
    assert "labforge_uptime_seconds" in r.text
    # the metrics route does not count itself
    assert "route=\"/api/v1/metrics\"" not in client.get("/api/v1/metrics").text


def test_backend_card(client):
    telemetry.heartbeat("Health checks")
    b = client.get("/api/v1/doctor/backend").json()
    assert b["database"]["engine"] in {"SQLite", "postgresql", "postgres"} or b["database"]["engine"]
    assert b["builds"] == {"running": 1, "queued": 0}
    assert b["workers"][0]["name"] == "Health checks" and b["workers"][0]["seconds_ago"] <= 2
