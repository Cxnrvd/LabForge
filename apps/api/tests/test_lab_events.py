from __future__ import annotations

from datetime import UTC, datetime, timedelta

from labforge_core.services.lab_events import events_from_heartbeats

T0 = datetime(2026, 12, 11, 14, 0, tzinfo=UTC)


def _hb(minute: int, lab: str, **states: str):
    return T0 + timedelta(minutes=minute), {"lab_status": lab, "vms": [{"hostname": h, "state": s} for h, s in states.items()]}


def test_a_crash_and_return_is_one_restart_and_noise_is_dropped():
    rows = [_hb(0, "running", web01="running", db01="running"), _hb(1, "running", web01="running", db01="running"),
            _hb(2, "running", web01="exited", db01="running"), _hb(3, "running", web01="running", db01="running")]
    out = events_from_heartbeats(rows)
    kinds = [(e["kind"], e["machine"]) for e in out["events"]]
    assert kinds == [("healed", "web01"), ("down", "web01")]
    assert out["restarts"] == {"web01": 1}
    assert out["events"][0]["detail"] == "It was stopped and came back on its own."


def test_a_machine_started_by_hand_is_up_not_restarted():
    rows = [_hb(0, "running", web01="poweroff"), _hb(1, "running", web01="running")]
    out = events_from_heartbeats(rows)
    assert [e["kind"] for e in out["events"]] == ["up"] and out["restarts"] == {}


def test_build_finishing_and_lab_state_changes_are_listed_newest_first():
    rows = [_hb(0, "building", a="starting", b="starting"), _hb(1, "running", a="running", b="running"), _hb(2, "stopped", a="exited", b="exited")]
    titles = [e["title"] for e in events_from_heartbeats(rows)["events"]]
    assert titles[0] == "Lab is stopped" and "All 2 machines up" in titles
    assert events_from_heartbeats(rows, limit=1)["events"][0]["title"] == "Lab is stopped"
    assert events_from_heartbeats([]) == {"events": [], "restarts": {}}


def test_events_route_reads_the_stored_heartbeats():
    import json

    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy.pool import StaticPool
    from sqlmodel import Session, SQLModel, create_engine

    from labforge_core.api.routers import labs as labs_router
    from labforge_core.models import Lab, LabHeartbeat, get_session

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        s.add(Lab(topology_slug="x", name="X", provider="docker", status="running"))
        for minute, state in enumerate(["running", "exited", "running"]):
            at, payload = _hb(minute, "running", web01=state)
            s.add(LabHeartbeat(lab_id=1, captured_at=at, payload_json=json.dumps(payload)))
        s.commit()

    def session():
        with Session(engine) as s:
            yield s

    app = FastAPI()
    app.include_router(labs_router.router, prefix="/api/v1")
    app.dependency_overrides[get_session] = session
    client = TestClient(app)
    body = client.get("/api/v1/labs/1/events").json()
    assert body["restarts"] == {"web01": 1} and body["events"][0]["kind"] == "healed"
    assert client.get("/api/v1/labs/9/events").status_code == 404


def test_times_without_a_zone_are_read_as_utc():
    naive = [(T0.replace(tzinfo=None), {"lab_status": "building", "vms": [{"hostname": "a", "state": "starting"}]}),
             (T0.replace(tzinfo=None) + timedelta(minutes=1), {"lab_status": "stopped", "vms": [{"hostname": "a", "state": "exited"}]})]
    at = events_from_heartbeats(naive)["events"][0]["at"]
    assert at.endswith("+00:00")
