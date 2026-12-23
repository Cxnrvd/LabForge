"""Walkthrough router and service."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from labforge_schema import ScenarioStage, ScenarioStory, WalkthroughStep
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from labforge_core.api.routers import walkthroughs
from labforge_core.models import Lab, WalkthroughProgress, get_session

_ = WalkthroughProgress  # import keeps the table registered before create_all


def test_scenario_story_steps_round_trip():
    story = ScenarioStory(
        slug="t",
        headline="Test",
        stages=[
            ScenarioStage(
                index=1,
                title="A",
                narrative="",
                steps=[WalkthroughStep(title="S1", command="echo ok", on_node="n1")],
            ),
        ],
    )
    dumped = story.model_dump()
    assert dumped["stages"][0]["steps"][0]["title"] == "S1"
    assert dumped["stages"][0]["steps"][0]["on_node"] == "n1"
    again = ScenarioStory.model_validate(dumped)
    assert again.stages[0].steps[0].command == "echo ok"


def _wire(tmp: Path, story: dict | None) -> TestClient:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        s.add(Lab(topology_slug="t", name="T", provider="docker", status="running", workspace_path=str(tmp)))
        s.commit()
    topology = {
        "id": "t",
        "name": "T",
        "description": "",
        "network_cidr": "10.0.0.0/24",
        "provider": "docker",
        "nodes": [
            {
                "id": "n1",
                "type": "server",
                "label": "N1",
                "position": {"x": 0, "y": 0},
                "config": {
                    "hostname": "n1",
                    "os": "ubuntu_2204",
                    "ip": "10.0.0.10",
                    "roles": [],
                    "credentials": {"username": "admin", "password": "LabForge!2026"},
                },
            }
        ],
        "edges": [],
    }
    if story is not None:
        topology["story"] = story
    (tmp / "topology.json").write_text(json.dumps(topology))

    app = FastAPI()
    app.include_router(walkthroughs.router, prefix="/api/v1")

    def _session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = _session

    # Bypass agent auth
    from labforge_core.api import security
    app.dependency_overrides[security.require_agent_token] = lambda: None

    # Route _lookup_lab through the same test engine. _lookup_lab opens its own session;
    # patch get_engine so it finds our in-memory db.
    import labforge_core.models.db as db_mod

    db_mod.get_engine = lambda: engine  # type: ignore[assignment]
    walkthroughs.get_engine = lambda: engine  # type: ignore[assignment]

    # _resolve_workspace: return the tmp dir directly.
    from labforge_core.api.routers import labs as labs_router

    def _resolve(lab):
        return tmp

    labs_router._resolve_workspace = _resolve  # type: ignore[attr-defined]
    walkthroughs._resolve_workspace = _resolve  # type: ignore[attr-defined]

    return TestClient(app)


def test_get_walkthrough_empty_when_no_story(tmp_path):
    client = _wire(tmp_path, story=None)
    r = client.get("/api/v1/labs/1/walkthrough")
    assert r.status_code == 200
    assert r.json() == {"story": {}, "progress": []}


def test_get_walkthrough_returns_story_and_advance_writes_progress(tmp_path):
    story = {
        "slug": "t",
        "headline": "T",
        "stages": [
            {
                "index": 1,
                "title": "A",
                "steps": [
                    {"title": "S1", "command": "echo hi", "on_node": "n1"},
                    {"title": "S2", "command": "", "on_node": ""},
                ],
            }
        ],
    }
    client = _wire(tmp_path, story=story)

    r = client.get("/api/v1/labs/1/walkthrough")
    assert r.status_code == 200
    body = r.json()
    assert body["story"]["headline"] == "T"
    assert body["progress"] == []

    r = client.post("/api/v1/labs/1/walkthrough/advance", json={"stage_index": 1, "step_index": 0})
    assert r.status_code == 200
    assert r.json()["ok"] is True

    r = client.get("/api/v1/labs/1/walkthrough")
    progress = r.json()["progress"]
    assert len(progress) == 1
    assert progress[0]["stage_index"] == 1 and progress[0]["step_index"] == 0
    assert progress[0]["completed_at"] is not None
    assert progress[0]["verified_at"] is None


def test_advance_404_on_missing_step(tmp_path):
    story = {"slug": "t", "headline": "T", "stages": [{"index": 1, "title": "A", "steps": [{"title": "S1"}]}]}
    client = _wire(tmp_path, story=story)
    r = client.post("/api/v1/labs/1/walkthrough/advance", json={"stage_index": 1, "step_index": 99})
    assert r.status_code == 404
