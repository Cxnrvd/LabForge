"""Fix-it provider checks, lab health, detection explainer, cleanup, workshops and the self-test."""

from __future__ import annotations

import subprocess
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from labforge_core.api.routers import cleanup as cleanup_router
from labforge_core.api.routers import host as host_router
from labforge_core.api.routers import workshops as workshops_router
from labforge_core.models import Lab, get_session
from labforge_core.services import (
    atomics,
    cleanup,
    docker_runtime,
    hostenv,
    lab_health,
    provider_check,
    selftest,
)

# ------------------------------------------------------------------ lab health


def test_usual_minutes_known_for_wazuh_dashboard_only_by_name():
    assert lab_health.usual_minutes("wazuh-dashboard") == (10, 15)
    assert lab_health.usual_minutes("web01") is None


@pytest.mark.parametrize(
    ("state", "health", "elapsed", "usual", "expect"),
    [
        ("running", "healthy", 3, None, "ready"),
        ("running", "", 1, None, "ready"),
        ("running", "starting", 4, (10, 15), "starting"),
        ("running", "starting", 40, (10, 15), "slow"),
        ("running", "starting", 4, None, "starting"),
        ("running", "unhealthy", 9, None, "unhealthy"),
        ("exited", "", None, None, "stopped"),
        ("paused", "", None, None, "paused"),
    ],
)
def test_health_verdicts(state, health, elapsed, usual, expect):
    assert lab_health.verdict(state, health, elapsed, usual)[0] == expect


def test_starting_message_names_the_usual_wait():
    msg = lab_health.verdict("running", "starting", 2, (10, 15))[1]
    assert "10 to 15 minutes" in msg


def test_detail_sorts_problems_first_and_counts(monkeypatch, tmp_path):
    began = datetime.now(UTC) - timedelta(minutes=6)
    rows = [
        {"service": "web", "state": "running", "health": "healthy", "id": "aaa"},
        {"service": "wazuh-dashboard", "state": "running", "health": "starting", "id": "bbb"},
    ]
    monkeypatch.setattr(docker_runtime, "ps", lambda _w: rows)
    monkeypatch.setattr(lab_health, "_started_at", lambda ids: {"aaa": began, "bbb": began})
    monkeypatch.setattr(lab_health, "_tail", lambda w, s, lines=4: ["indexer not ready"])
    out = lab_health.detail(tmp_path)
    assert [s["service"] for s in out["services"]] == ["wazuh-dashboard", "web"]
    assert out["counts"] == {"starting": 1, "ready": 1}
    dash = out["services"][0]
    assert dash["remaining_min"] == pytest.approx(9, abs=0.2)
    assert dash["logs"] == ["indexer not ready"]


# ------------------------------------------------------------------ detection explainer

REC = {"host": "web", "technique": "T1033", "started": 1000.0}


def _alert(agent, t=1010.0, mitre=None):
    return {"time": t, "agent": agent, "rule_id": "1", "description": "d", "level": 5, "mitre": mitre or []}


def test_parse_agents_reads_agent_control_output():
    text = (
        "Wazuh agent_control. List of available agents:\n"
        "   ID: 000, Name: mgr (server), IP: 127.0.0.1, Active/Local\n"
        "   ID: 001, Name: web, IP: any, Never connected\n"
        "   ID: 002, Name: db, IP: 10.0.0.5, Active\n"
    )
    assert atomics.parse_agents(text) == {"mgr (server)": "active", "web": "never connected", "db": "active"}


@pytest.mark.parametrize(
    ("alerts", "agents", "cause"),
    [
        ([], {"web": "active"}, "no_alerts"),
        ([_alert("db")], {"web": "active"}, "agent_silent"),
        ([_alert("web", t=10.0)], {"web": "active"}, "host_quiet"),
        ([_alert("web", mitre=["T1059"])], {"web": "active"}, "no_rule_match"),
        ([_alert("web")], {"db": "active"}, "agent_missing"),
        ([_alert("web")], {"web": "never connected"}, "agent_offline"),
    ],
)
def test_explain_miss_causes(alerts, agents, cause):
    assert atomics.explain_miss(REC, alerts, agents)["cause"] == cause


def test_a_miss_after_the_wait_carries_the_reason():
    out = atomics.judge(REC, [_alert("web", mitre=["T1059"])], now=1000 + atomics.DETECTION_WAIT_SECONDS + 1,
                        agents={"web": "active"})
    assert out["state"] == "not-detected" and out["why"]["cause"] == "no_rule_match"


def test_a_hit_still_wins():
    out = atomics.judge(REC, [_alert("web", mitre=["T1033"])], now=5000, agents={"web": "active"})
    assert out["state"] == "detected" and "why" not in out


# ------------------------------------------------------------------ providers


def test_provider_rows_explain_and_recommend(monkeypatch):
    monkeypatch.setattr(docker_runtime, "runtime_status", lambda: {"docker_available": True, "docker_daemon": True})
    monkeypatch.setattr(hostenv, "vm_runtime_status", lambda: {
        "vagrant_version": "2.4.9", "virtualbox_version": None, "vmware_vmrun": "vmrun",
        "vmware_plugin": True, "vmware_utility": False})
    rows = {r["id"]: r for r in provider_check.providers()}
    assert rows["docker"]["usable"] and rows["docker"]["recommended"]
    assert rows["virtualbox"]["code"] == "virtualbox_missing" and not rows["virtualbox"]["usable"]
    assert rows["vmware"]["code"] == "vmware_utility_down" and rows["vmware"]["fix"]
    assert sum(r["recommended"] for r in rows.values()) == 1


def test_when_docker_is_down_the_first_working_vm_provider_is_recommended(monkeypatch):
    monkeypatch.setattr(docker_runtime, "runtime_status", lambda: {"docker_available": True, "docker_daemon": False})
    monkeypatch.setattr(hostenv, "vm_runtime_status", lambda: {
        "vagrant_version": "2.4.9", "virtualbox_version": "7.0", "vmware_vmrun": None, "vmware_plugin": False})
    rows = {r["id"]: r for r in provider_check.providers()}
    assert not rows["docker"]["usable"] and rows["docker"]["code"] == "docker_stopped"
    assert rows["virtualbox"]["recommended"]


def test_providers_route():
    app = FastAPI()
    app.include_router(host_router.router, prefix="/api/v1")
    r = TestClient(app).get("/api/v1/host/providers")
    assert r.status_code == 200 and {p["id"] for p in r.json()["providers"]} >= {"docker", "virtualbox", "vmware"}


# ------------------------------------------------------------------ cleanup


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def _fake_docker(monkeypatch, images, in_use=()):
    ran: list[list[str]] = []

    def run(args, *, cwd=None, timeout=30):
        ran.append(args)
        if args[:3] == ["docker", "image", "ls"]:
            return subprocess.CompletedProcess(args, 0, "".join(f"{r}\t{t}\t{i}\t{s}\n" for r, t, i, s in images), "")
        if args[:2] == ["docker", "ps"] and "{{.Image}}" in args[-1]:
            return subprocess.CompletedProcess(args, 0, "\n".join(in_use), "")
        if args[:3] == ["docker", "ps", "-aq"] or args[:3] == ["docker", "network", "ls"] or args[:3] == ["docker", "volume", "ls"]:
            return subprocess.CompletedProcess(args, 0, "", "")
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(docker_runtime, "_run", run)
    return ran


def test_cleanup_lists_orphans_and_protects_owned_and_used(monkeypatch, tmp_path, db):
    from labforge_core.services import workspace

    root = tmp_path / "ws"
    (root / "empty-one").mkdir(parents=True)
    (root / "someone-elses").mkdir()
    (root / "someone-elses" / "notes.txt").write_text("keep")
    live = root / "live"
    live.mkdir()
    (live / ".labforge-project").write_text("lf1-live")
    monkeypatch.setattr(workspace, "root", lambda: root)
    monkeypatch.setattr(docker_runtime, "PROJECT_FILE", ".labforge-project", raising=False)
    db.add(Lab(topology_slug="live", name="Live", provider="docker", workspace_path=str(live)))
    db.commit()
    _fake_docker(monkeypatch, [
        ("labforge-snap/lf1-live-web", "s1", "a1", "10MB"),
        ("labforge-snap/lf9-gone-web", "s1", "b2", "20MB"),
        ("labforge/log-replay", "abc", "c3", "30MB"),
        ("labforge/fakenet", "abc", "d4", "5MB"),
    ], in_use=["labforge/fakenet:abc"])
    items = {i["id"]: i for i in cleanup.scan(db)["items"]}
    assert not items["image:labforge-snap/lf1-live-web:s1"]["removable"]
    assert items["image:labforge-snap/lf9-gone-web:s1"]["removable"]
    assert items["image:labforge/log-replay:abc"]["removable"]
    assert not items["image:labforge/fakenet:abc"]["removable"]
    assert items["workspace:empty-one"]["removable"]
    assert "workspace:someone-elses" not in items and "workspace:live" not in items


def test_cleanup_remove_only_does_what_the_scan_allows(monkeypatch, tmp_path, db):
    from labforge_core.services import workspace

    root = tmp_path / "ws"
    (root / "empty-one").mkdir(parents=True)
    monkeypatch.setattr(workspace, "root", lambda: root)
    ran = _fake_docker(monkeypatch, [("labforge-snap/lf9-gone-web", "s1", "b2", "20MB")])
    out = cleanup.remove(db, ["image:labforge-snap/lf9-gone-web:s1", "workspace:empty-one",
                              "workspace:../escape", "image:nginx:latest"])
    assert set(out["removed"]) == {"image:labforge-snap/lf9-gone-web:s1", "workspace:empty-one"}
    assert {s["id"] for s in out["skipped"]} == {"workspace:../escape", "image:nginx:latest"}
    assert not (root / "empty-one").exists()
    assert ["docker", "rmi", "labforge-snap/lf9-gone-web:s1"] in ran
    assert not any(a[:2] == ["docker", "rmi"] and "nginx" in " ".join(a) for a in ran)


def test_cleanup_routes(monkeypatch, tmp_path, db):
    from labforge_core.services import workspace

    monkeypatch.setattr(workspace, "root", lambda: tmp_path / "none")
    _fake_docker(monkeypatch, [])
    app = FastAPI()
    app.include_router(cleanup_router.router, prefix="/api/v1")
    app.dependency_overrides[get_session] = lambda: db
    c = TestClient(app)
    assert c.get("/api/v1/cleanup").json() == {"items": [], "removable": 0}
    assert c.post("/api/v1/cleanup/remove", json={"ids": ["image:x:y"]}).json()["skipped"]


# ------------------------------------------------------------------ workshops


@pytest.fixture
def wclient(tmp_path, monkeypatch, db):
    monkeypatch.setenv("LABFORGE_CONFIG_DIR", str(tmp_path / "cfg"))
    from labforge_core.services import images, workspace

    monkeypatch.setattr(workspace, "root", lambda: tmp_path)
    monkeypatch.setattr(images, "engine_up", lambda: False)
    from labforge_core.services import workshop

    monkeypatch.setattr(workshop, "_provider_choice", lambda: ({"docker": True}, "docker"))
    app = FastAPI()
    app.include_router(workshops_router.router, prefix="/api/v1")
    app.dependency_overrides[get_session] = lambda: db
    return TestClient(app)


def test_workshop_save_list_check_and_delete(wclient):
    r = wclient.post("/api/v1/workshops", json={"name": "Friday", "items": [{"kind": "template", "ref": "malware-triage-lab"}]})
    assert r.status_code == 201
    wid = r.json()["id"]
    assert wclient.get("/api/v1/workshops").json()["workshops"] == [{"id": wid, "name": "Friday", "labs": 1}]
    chk = wclient.get(f"/api/v1/workshops/{wid}/check").json()
    assert chk["labs"][0]["name"] and chk["labs"][0]["machines"] >= 1
    assert chk["totals"]["ram_mb"] == chk["labs"][0]["ram_mb"]
    assert chk["fits_one_at_a_time"] in (True, False, None)
    assert chk["engine_known"] is False  # the engine is faked as down here, so nothing may be claimed about images
    assert wclient.delete(f"/api/v1/workshops/{wid}").status_code == 204
    assert wclient.get(f"/api/v1/workshops/{wid}").status_code == 404


def test_workshop_refuses_bad_input_and_reports_missing_labs(wclient):
    assert wclient.post("/api/v1/workshops", json={"name": "", "items": [{"kind": "template", "ref": "x"}]}).status_code == 422
    assert wclient.post("/api/v1/workshops", json={"name": "A", "items": []}).status_code == 422
    assert wclient.post("/api/v1/workshops", json={"name": "A", "items": [{"kind": "zip", "ref": "x"}]}).status_code == 422
    wid = wclient.post("/api/v1/workshops", json={"name": "A", "items": [{"kind": "template", "ref": "nope"}]}).json()["id"]
    chk = wclient.get(f"/api/v1/workshops/{wid}/check").json()
    assert chk["has_errors"] and chk["labs"][0]["error"]
    assert wclient.get("/api/v1/workshops/not-an-id").status_code == 404


# ------------------------------------------------------------------ self-test


def test_selftest_runs_all_steps_and_always_destroys(monkeypatch, tmp_path, db):
    from labforge_core.services import build_runner

    destroyed: list[int] = []
    lab = Lab(id=7, topology_slug="s", name="LabForge self-test", provider="docker", workspace_path=str(tmp_path))
    db.add(lab)
    db.commit()
    selftest._STATE.update(running=True, steps=[{"id": i, "title": t, "status": "pending", "detail": "", "seconds": None} for i, t in selftest._STEPS])
    monkeypatch.setattr(selftest, "get_engine", lambda: db.get_bind())
    monkeypatch.setattr(docker_runtime, "prereq_problem", lambda: None)
    monkeypatch.setattr(build_runner, "start_build", lambda topo, s, replace=False: (lab, tmp_path))
    monkeypatch.setattr(build_runner, "read_build_status", lambda w: {"phase": "succeeded"})
    monkeypatch.setattr(atomics, "run", lambda *a, **k: {"name": "whoami", "exit_code": 0})
    monkeypatch.setattr(build_runner, "destroy_lab", lambda row, s, force=False: destroyed.append(row.id))
    selftest._run()
    st = selftest.status()
    assert st["ok"] is True and [s["status"] for s in st["steps"]] == ["ok"] * 4
    assert destroyed == [7]


def test_selftest_failure_still_destroys_and_reports(monkeypatch, tmp_path, db):
    from labforge_core.services import build_runner

    destroyed: list[int] = []
    lab = Lab(id=8, topology_slug="s", name="LabForge self-test", provider="docker", workspace_path=str(tmp_path))
    db.add(lab)
    db.commit()
    selftest._STATE.update(running=True, steps=[{"id": i, "title": t, "status": "pending", "detail": "", "seconds": None} for i, t in selftest._STEPS])
    monkeypatch.setattr(selftest, "get_engine", lambda: db.get_bind())
    monkeypatch.setattr(docker_runtime, "prereq_problem", lambda: None)
    monkeypatch.setattr(build_runner, "start_build", lambda topo, s, replace=False: (lab, tmp_path))
    monkeypatch.setattr(build_runner, "read_build_status", lambda w: {"phase": "succeeded"})
    monkeypatch.setattr(atomics, "run", lambda *a, **k: {"name": "whoami", "exit_code": 3})
    monkeypatch.setattr(build_runner, "destroy_lab", lambda row, s, force=False: destroyed.append(row.id))
    selftest._run()
    st = selftest.status()
    by = {s["id"]: s for s in st["steps"]}
    assert st["ok"] is False and by["atomic"]["status"] == "fail" and "exited 3" in by["atomic"]["detail"]
    assert by["destroy"]["status"] == "ok" and destroyed == [8]


def test_selftest_stops_early_when_docker_is_not_ready(monkeypatch):
    selftest._STATE.update(running=True, steps=[{"id": i, "title": t, "status": "pending", "detail": "", "seconds": None} for i, t in selftest._STEPS])
    monkeypatch.setattr(docker_runtime, "prereq_problem", lambda: ("docker_stopped", "Docker is not running"))
    selftest._run()
    by = {s["id"]: s for s in selftest.status()["steps"]}
    assert by["docker"]["status"] == "fail" and by["build"]["status"] == "skipped" and by["destroy"]["status"] == "skipped"


def test_selftest_topology_is_valid():
    topo = selftest.topology()
    assert topo.provider.value == "docker" and len(topo.nodes) == 1


def test_selftest_topology_does_not_use_a_common_lab_subnet():
    assert selftest.topology().network_cidr == "10.99.99.0/24"


def test_workshop_plans_for_a_provider_this_computer_can_run(wclient, monkeypatch):
    """A VM template on a computer with only Docker is planned as Docker, so no VM boxes are fetched."""
    from labforge_core.services import images, workshop

    monkeypatch.setattr(workshop, "_provider_choice", lambda: ({"docker": True, "virtualbox": False}, "docker"))
    seen: list[str] = []
    real = images.plan

    def spy(topo):
        seen.append(topo.provider.value)
        return real(topo)

    monkeypatch.setattr(images, "plan", spy)
    wid = wclient.post("/api/v1/workshops", json={"name": "W", "items": [{"kind": "template", "ref": "basic-ad"}]}).json()["id"]
    wclient.get(f"/api/v1/workshops/{wid}/check")
    assert seen and set(seen) == {"docker"}


def test_workshop_memory_uses_the_docker_limit_when_it_is_lower(wclient, monkeypatch):
    from labforge_core.services import preflight

    monkeypatch.setattr(preflight, "docker_memory_mb", lambda: 2048)
    wid = wclient.post("/api/v1/workshops", json={"name": "W", "items": [{"kind": "template", "ref": "malware-triage-lab"}]}).json()["id"]
    chk = wclient.get(f"/api/v1/workshops/{wid}/check").json()
    assert chk["ram_basis"] == "docker" and chk["host"]["ram_total_mb"] == 2048
