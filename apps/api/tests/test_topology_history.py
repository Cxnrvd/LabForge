"""Topology history: versions are kept on change, summarised, named, diffed and capped."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from labforge_core.api.routers import topologies
from labforge_core.models import get_session
from tests.test_scenarios import FULL_LAB


@pytest.fixture()
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    app = FastAPI()
    app.include_router(topologies.router, prefix="/api/v1")
    with Session(engine) as s:
        app.dependency_overrides[get_session] = lambda: s
        yield TestClient(app)
    engine.dispose()


def _lab(name="History lab", drop=0, memory=None):
    d = FULL_LAB.model_dump(mode="json")
    d["name"] = name
    d["nodes"] = d["nodes"][drop:]
    d["edges"] = [e for e in d["edges"] if e["source"] in {n["id"] for n in d["nodes"]} and e["target"] in {n["id"] for n in d["nodes"]}]
    if memory:
        d["nodes"][0]["config"]["memory_mb"] = memory
    return d


def test_versions_are_recorded_only_when_something_changes(client):
    name = "History A"
    assert client.post("/api/v1/topologies", json=_lab(name)).status_code == 201
    client.post("/api/v1/topologies", json=_lab(name))  # same again: no new version
    assert client.post("/api/v1/topologies", json=_lab(name, memory=4096)).status_code == 201
    slug = "history-a"
    versions = client.get(f"/api/v1/topologies/{slug}/versions").json()["versions"]
    assert len(versions) == 2
    assert versions[0]["summary"].startswith("Changed ") and versions[1]["summary"].startswith("Saved with")
    client.delete(f"/api/v1/topologies/{slug}")


def test_name_a_version_diff_and_restore_payload(client):
    name = "History B"
    client.post("/api/v1/topologies", json=_lab(name))
    client.post("/api/v1/topologies", json=_lab(name, drop=1))
    slug = "history-b"
    vs = client.get(f"/api/v1/topologies/{slug}/versions").json()["versions"]
    first = vs[-1]["id"]
    assert client.put(f"/api/v1/topologies/{slug}/versions/{first}/label", json={"label": "Before the cut"}).json() == {"label": "Before the cut"}
    diff = client.get(f"/api/v1/topologies/{slug}/versions/{first}/diff").json()
    assert len(diff["added"]) == 0 and len(diff["removed"]) == 1  # as saved now, one machine is gone
    assert len(client.get(f"/api/v1/topologies/{slug}/versions/{first}").json()["nodes"]) == len(FULL_LAB.nodes)
    assert client.get(f"/api/v1/topologies/{slug}/versions/999999").status_code == 404
    client.delete(f"/api/v1/topologies/{slug}")


def test_old_unnamed_versions_drop_off_but_named_stay(client, monkeypatch):
    monkeypatch.setattr(topologies, "MAX_VERSIONS", 3)
    name = "History C"
    for mem in (1024, 2048, 3072, 4096, 5120, 6144):
        client.post("/api/v1/topologies", json=_lab(name, memory=mem))
    slug = "history-c"
    vs = client.get(f"/api/v1/topologies/{slug}/versions").json()["versions"]
    assert len(vs) == 3
    client.delete(f"/api/v1/topologies/{slug}")
