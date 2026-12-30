"""Lab lifecycle with a mocked Docker layer: build, status, stop, start, destroy."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine, select
from sqlmodel.pool import StaticPool

from labforge_core.api.routers import labs as labs_router
from labforge_core.models import Lab, get_session
from labforge_core.services import build_runner, docker_runtime
from labforge_core.services.template_loader import get_template


class FakeDocker:
    """Records what the runner asked Docker to do and answers like a healthy daemon."""

    def __init__(self) -> None:
        self.spawned: list[list[str]] = []
        self.daemons = 0
        self.halts = 0
        self.teardowns = 0
        self.halt_ok = True
        self.teardown_ok = True
        self.running = 4


@pytest.fixture
def fake(monkeypatch) -> FakeDocker:
    f = FakeDocker()
    monkeypatch.setattr(docker_runtime, "prereq_problem", lambda: None)
    monkeypatch.setattr(docker_runtime, "subnet_conflicts", lambda *a, **k: [])
    monkeypatch.setattr(docker_runtime, "running_count", lambda ws: f.running)
    monkeypatch.setattr(docker_runtime, "healthy_running_count", lambda ws: f.running)
    monkeypatch.setattr(build_runner.preflight, "blocking_problem", lambda topology: None)
    monkeypatch.setattr(build_runner, "host_port_free", lambda port: True)

    def spawn(workspace: Path, argv: list[str], **kw) -> int:
        f.spawned.append(argv)
        (workspace / build_runner.BUILD_PID).write_text("4242", encoding="utf-8")
        return 4242

    def halt(ws, project=None, **kw):
        f.halts += 1
        return docker_runtime.TeardownResult(ok=f.halt_ok, error=None if f.halt_ok else "boom")

    def teardown(ws, project=None, **kw):
        f.teardowns += 1
        return docker_runtime.TeardownResult(ok=f.teardown_ok, error=None if f.teardown_ok else "stuck")

    monkeypatch.setattr(build_runner, "_spawn_build", spawn)
    monkeypatch.setattr(build_runner, "_spawn_daemon", lambda lab, ws: setattr(f, "daemons", f.daemons + 1))
    monkeypatch.setattr(build_runner, "_stop_daemon", lambda ws: None)
    monkeypatch.setattr(build_runner, "is_pid_alive", lambda pid: False)
    monkeypatch.setattr(docker_runtime, "halt", halt)
    monkeypatch.setattr(docker_runtime, "teardown", teardown)
    return f


@pytest.fixture
def session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s
    engine.dispose()


def _build(session, tmp_path) -> Lab:
    return build_runner.start_build_detailed(get_template("ransomware-intrusion-linux-lab"), session, tmp_path).lab


def _finish_build(lab: Lab, code: int = 0) -> None:
    assert lab.workspace_path is not None
    (Path(lab.workspace_path) / build_runner.BUILD_EXIT).write_text(f"{code}\n1790000000\n", encoding="utf-8")


def test_build_writes_the_bundle_and_starts_compose(fake, session, tmp_path):
    lab = _build(session, tmp_path)
    ws = Path(lab.workspace_path)
    assert lab.status == "building"
    assert (ws / "docker-compose.yml").exists()
    assert (ws / ".labforge-project").read_text().strip().startswith("lf")
    assert fake.spawned[0][:3] == ["docker", "compose", "-p"]
    assert "up" in fake.spawned[0] and "--wait" in fake.spawned[0]
    assert fake.daemons == 1


def test_status_follows_the_exit_sentinel(fake, session, tmp_path):
    lab = _build(session, tmp_path)
    ws = Path(lab.workspace_path)
    assert build_runner.read_build_status(ws)["phase"] == "running"
    _finish_build(lab, 0)
    assert build_runner.read_build_status(ws)["phase"] == "succeeded"
    (ws / build_runner.BUILD_EXIT).write_text("1\n1790000000\n", encoding="utf-8")
    fake.running = 0
    assert build_runner.read_build_status(ws)["phase"] == "failed"
    fake.running = 2
    assert build_runner.read_build_status(ws)["phase"] == "partial"


def test_halt_keeps_the_workspace_and_marks_the_lab_stopped(fake, session, tmp_path):
    lab = _build(session, tmp_path)
    _finish_build(lab)
    lab.status = "running"
    build_runner.halt_lab(lab, session)
    assert fake.halts == 1
    assert session.get(Lab, lab.id).status == "stopped"
    assert Path(lab.workspace_path).exists()


def test_failed_halt_leaves_the_lab_running(fake, session, tmp_path):
    lab = _build(session, tmp_path)
    _finish_build(lab)
    lab.status = "running"
    fake.halt_ok = False
    with pytest.raises(build_runner.HaltFailed, match="boom"):
        build_runner.halt_lab(lab, session)
    assert session.get(Lab, lab.id).status == "running"


def test_resume_reruns_compose_up_and_clears_old_sentinels(fake, session, tmp_path):
    lab = _build(session, tmp_path)
    ws = Path(lab.workspace_path)
    _finish_build(lab)
    (ws / ".labforge-daemon-stop").write_text("stop")
    lab.status = "stopped"
    fake.spawned.clear()
    build_runner.resume_lab(lab, session)
    assert session.get(Lab, lab.id).status == "building"
    assert not (ws / build_runner.BUILD_EXIT).exists()
    assert not (ws / ".labforge-daemon-stop").exists()
    assert "up" in fake.spawned[0]
    assert fake.daemons == 2


def test_only_a_stopped_lab_can_be_started(fake, session, tmp_path):
    lab = _build(session, tmp_path)
    lab.status = "running"
    with pytest.raises(build_runner.HaltFailed, match="only a stopped or paused lab"):
        build_runner.resume_lab(lab, session)


def test_a_stopped_lab_still_blocks_a_second_build_of_the_same_template(fake, session, tmp_path):
    lab = _build(session, tmp_path)
    lab.status = "stopped"
    session.add(lab)
    session.commit()
    with pytest.raises(build_runner.LabExistsError):
        _build(session, tmp_path)


def test_cancelling_a_build_stops_the_containers_it_already_made(fake, session, tmp_path, monkeypatch):
    lab = _build(session, tmp_path)
    monkeypatch.setattr(build_runner.hostenv, "is_windows", lambda: False)
    monkeypatch.setattr(build_runner.os, "killpg", lambda *a: None, raising=False)
    monkeypatch.setattr(build_runner.os, "kill", lambda *a: None)
    result = build_runner.stop_build(Path(lab.workspace_path), kill_timeout_s=0.1)
    assert result["phase"] == "aborted"
    assert fake.halts == 1


def test_destroy_tears_down_then_removes_workspace_and_row(fake, session, tmp_path):
    lab = _build(session, tmp_path)
    _finish_build(lab)
    ws = Path(lab.workspace_path)
    build_runner.destroy_lab(lab, session)
    assert fake.teardowns == 1
    assert fake.halts == 0
    assert not ws.exists()
    assert session.get(Lab, lab.id) is None


def test_failed_destroy_keeps_the_lab_unless_forced(fake, session, tmp_path):
    lab = _build(session, tmp_path)
    _finish_build(lab)
    fake.teardown_ok = False
    with pytest.raises(build_runner.DestroyFailed, match="stuck"):
        build_runner.destroy_lab(lab, session)
    assert session.get(Lab, lab.id).status == "destroy_failed"
    build_runner.destroy_lab(lab, session, force=True)
    assert session.get(Lab, lab.id) is None


def test_api_restart_restarts_the_heartbeat_daemon_of_running_labs(fake, session, tmp_path):
    lab = _build(session, tmp_path)
    lab.status = "running"
    session.add(lab)
    session.commit()
    fake.daemons = 0
    assert build_runner.reattach_daemons(session) == 1
    assert fake.daemons == 1


def test_labforge_agent_is_importable_by_the_api_environment():
    # The build runner starts the heartbeat daemon with this interpreter; without the
    # package every Docker lab shows 0/0 machines in the monitor.
    from labforge_agent import daemon

    assert callable(daemon.spawn_detached)


def test_halt_and_resume_routes(fake, session, tmp_path):
    lab = _build(session, tmp_path)
    _finish_build(lab)
    lab.status = "running"
    session.add(lab)
    session.commit()
    app = FastAPI()
    app.include_router(labs_router.router, prefix="/api/v1")
    app.dependency_overrides[get_session] = lambda: session
    client = TestClient(app)

    assert client.post(f"/api/v1/labs/{lab.id}/halt").json()["status"] == "stopped"
    assert client.post(f"/api/v1/labs/{lab.id}/resume").json()["status"] == "building"
    assert client.post(f"/api/v1/labs/{lab.id}/resume").status_code == 409
    assert client.post("/api/v1/labs/999/halt").status_code == 404
    fake.halt_ok = False
    session.get(Lab, lab.id).status = "running"
    assert client.post(f"/api/v1/labs/{lab.id}/halt").json()["detail"]["code"] == "halt_failed"


def test_build_shim_drops_pull_progress_noise_and_writes_the_exit_file(tmp_path):
    import subprocess
    import sys

    noisy = (
        "import sys\n"
        "print('Container x Creating')\n"
        "for i in range(500):\n"
        "    print(' 7084f65aba35 Downloading ' + str(i) + 'MB')\n"
        "print('Container x Started')\n"
    )
    script = tmp_path / "noisy.py"
    script.write_text(noisy, encoding="utf-8")
    shim = tmp_path / "shim.py"
    shim.write_text(build_runner._BUILD_SHIM, encoding="utf-8")
    import json

    out = subprocess.run(
        [sys.executable, str(shim), str(tmp_path), json.dumps([sys.executable, str(script)])],
        capture_output=True, text=True, check=True,
    ).stdout
    assert "Container x Creating" in out and "Container x Started" in out
    assert out.count("Downloading") <= 2
    code, _stamp = (tmp_path / ".build.exit").read_text().split()
    assert code == "0"


def test_endpoints_are_read_back_from_a_built_workspace(tmp_path):
    from labforge_core.services.compose_generator import build_bundle, endpoints_from_workspace

    files, _ = build_bundle(get_template("ransomware-intrusion-linux-lab"), project="lf7-x", port_free=lambda p: p != 9200)
    for rel, content in files.items():
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content if isinstance(content, bytes) else content.encode())

    found = {ep["host"]: ep for ep in endpoints_from_workspace(tmp_path)}
    assert found["kibana"]["url"] == "http://127.0.0.1:5601/"
    assert found["kibana"]["label"] == "Kibana"
    assert found["elastic"]["host_port"] == 10200  # 9200 was busy
    assert endpoints_from_workspace(tmp_path / "missing") == []


def test_the_wazuh_dashboard_gets_a_link_that_opens(tmp_path):
    from labforge_core.services.compose_generator import build_bundle, endpoints_from_workspace

    files, _ = build_bundle(get_template("beast-ransomware-walkthrough"), project="lf8-x", port_free=lambda p: p != 443)
    for rel, content in files.items():
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content if isinstance(content, bytes) else content.encode())

    found = {ep["host"]: ep for ep in endpoints_from_workspace(tmp_path)}
    assert found["wazuh-dashboard"]["url"] == "https://127.0.0.1:1443/"  # 443 was busy
    assert found["wazuh-dashboard"]["label"] == "Wazuh dashboard"
    assert found["wazuh-manager"]["url"] is None


def test_endpoints_route(fake, session, tmp_path):
    lab = _build(session, tmp_path)
    app = FastAPI()
    app.include_router(labs_router.router, prefix="/api/v1")
    app.dependency_overrides[get_session] = lambda: session
    client = TestClient(app)
    urls = {ep["label"]: ep["url"] for ep in client.get(f"/api/v1/labs/{lab.id}/endpoints").json()}
    assert urls["Kibana"].startswith("http://127.0.0.1:")
    assert client.get("/api/v1/labs/404/endpoints").status_code == 404


def test_lifecycle_routes_are_rate_limited(fake, session, tmp_path):
    from labforge_core.api import rate_limit

    rate_limit.reset_for_tests()
    app = FastAPI()
    app.include_router(labs_router.router, prefix="/api/v1")
    app.dependency_overrides[get_session] = lambda: session
    client = TestClient(app)
    codes = [client.post("/api/v1/labs/999/halt").status_code for _ in range(22)]
    assert codes[:20] == [404] * 20
    assert codes[20:] == [429, 429]
    body = client.post("/api/v1/labs/999/halt").json()
    assert body["detail"]["code"] == "rate_limited"
    # The build trigger has its own, tighter bucket.
    builds = [client.post("/api/v1/labs/build", json={}).status_code for _ in range(8)]
    assert builds[-1] == 429
    rate_limit.reset_for_tests()


def test_absurd_lab_ids_are_rejected_not_a_500(fake, session):
    app = FastAPI()
    app.include_router(labs_router.router, prefix="/api/v1")
    app.dependency_overrides[get_session] = lambda: session
    client = TestClient(app)
    for path in ("", "/build/status", "/endpoints", "/topology", "/heartbeat"):
        assert client.get(f"/api/v1/labs/99999999999999999999{path}").status_code == 422, path
        assert client.get(f"/api/v1/labs/0{path}").status_code == 422, path
    assert client.post("/api/v1/labs/99999999999999999999/halt").status_code == 422


def test_build_log_banners_the_nodes_docker_cannot_run(fake, session, tmp_path):
    """red-team-range loses its domain controller on Docker (firewall/router now survive, see
    compose_generator's soft-VM-only fix) — build.log must say so plainly, not bury it."""
    from labforge_schema import Provider

    topology = get_template("red-team-range").model_copy(update={"provider": Provider.DOCKER})
    _lab, workspace = build_runner.start_build(topology, session, tmp_path)
    log = (workspace / build_runner.BUILD_LOG).read_text(encoding="utf-8")
    assert "[labforge] NOTE: 6 of 7 nodes will run. 1 cannot run on Docker:" in log
    assert "DC01:" in log and "needs a full VM" in log


def test_build_log_has_no_coverage_note_when_every_node_runs(fake, session, tmp_path):
    lab = _build(session, tmp_path)
    log = (Path(lab.workspace_path) / build_runner.BUILD_LOG).read_text(encoding="utf-8")
    assert "cannot run on Docker" not in log


def test_heartbeat_accepts_aware_and_naive_captured_at_without_raising(fake, session, tmp_path):
    """The agent now sends a timezone-aware captured_at (datetime.now(UTC).isoformat()); older
    payloads, or one with no captured_at at all, must still work. Regression for a real
    inconsistency: the API's own fallback used to be naive (datetime.utcnow()) while the agent
    started sending aware timestamps, which never crashed (SQLAlchemy strips tzinfo on write) but
    was worth closing so every timestamp in this path is produced the same, non-deprecated way."""
    lab = _build(session, tmp_path)
    app = FastAPI()
    app.include_router(labs_router.router, prefix="/api/v1")
    app.dependency_overrides[get_session] = lambda: session
    client = TestClient(app)

    # Relative to "now", not a fixed date — /activity/recent only returns the
    # last 24h, so a hardcoded past timestamp eventually ages out of that
    # window and starts failing for a reason unrelated to what this test
    # actually checks (naive/aware timestamps not raising).
    now = datetime.now(UTC)
    aware = client.post(
        f"/api/v1/labs/{lab.id}/heartbeat",
        json={"captured_at": (now - timedelta(minutes=2)).isoformat()},
    )
    assert aware.status_code == 200
    naive = client.post(
        f"/api/v1/labs/{lab.id}/heartbeat",
        json={"captured_at": (now - timedelta(minutes=1)).replace(tzinfo=None).isoformat()},
    )
    assert naive.status_code == 200
    no_timestamp = client.post(f"/api/v1/labs/{lab.id}/heartbeat", json={})
    assert no_timestamp.status_code == 200

    recent = client.get("/api/v1/labs/activity/recent")
    assert recent.status_code == 200


def test_heartbeat_does_not_clobber_a_fresh_pause_with_a_stale_status(fake, session, tmp_path):
    # Regression: pause_lab sets lab.status = "paused" and stops the daemon
    # with a soft sentinel file, but a heartbeat already in flight can still
    # land a moment later reporting the pre-pause state (e.g. "running" or
    # "stopped"), which used to overwrite "paused" unconditionally.
    lab = _build(session, tmp_path)
    _finish_build(lab)
    lab.status = "paused"
    lab.updated_at = datetime.now(UTC)
    session.add(lab)
    session.commit()

    app = FastAPI()
    app.include_router(labs_router.router, prefix="/api/v1")
    app.dependency_overrides[get_session] = lambda: session
    client = TestClient(app)

    # A stale heartbeat sampled just after the pause took effect (well
    # inside the grace window) must not win over the explicit "paused".
    stale = client.post(
        f"/api/v1/labs/{lab.id}/heartbeat",
        json={"lab_status": "stopped", "captured_at": (lab.updated_at + timedelta(seconds=3)).isoformat()},
    )
    assert stale.status_code == 200
    assert session.get(Lab, lab.id).status == "paused"

    # Once the grace window has genuinely elapsed, a heartbeat is trusted
    # again — this is not a permanent lock on "paused".
    later = client.post(
        f"/api/v1/labs/{lab.id}/heartbeat",
        json={"lab_status": "stopped", "captured_at": (lab.updated_at + timedelta(seconds=30)).isoformat()},
    )
    assert later.status_code == 200
    assert session.get(Lab, lab.id).status == "stopped"


def test_reconcile_if_dead_marks_failed_when_the_shim_died_without_exit(fake, session, tmp_path, monkeypatch):
    lab = _build(session, tmp_path)
    ws = Path(lab.workspace_path)
    assert build_runner.read_build_status(ws)["phase"] == "running"
    # Make is_pid_alive report that the recorded pid is gone.
    monkeypatch.setattr(build_runner, "is_pid_alive", lambda _pid: False)
    # Age build.log past the grace window so reconcile does not assume the
    # build is still producing output through a transient pid-check miss.
    log = ws / build_runner.BUILD_LOG
    stale = time.time() - (build_runner._SHIM_GRACE_SECONDS + 5)
    import os
    os.utime(log, (stale, stale))
    snap = build_runner.reconcile_if_dead(ws)
    assert snap["phase"] == "failed"
    # Sentinel is on disk so future reads can read it rather than guessing from the pid.
    assert (ws / build_runner.BUILD_EXIT).exists()


def test_reconcile_if_dead_keeps_running_while_build_log_is_still_moving(fake, session, tmp_path, monkeypatch):
    """A transient pid-check miss during a slow BuildKit install must not flip
    the lab to failed while build.log is still being written to."""
    lab = _build(session, tmp_path)
    ws = Path(lab.workspace_path)
    monkeypatch.setattr(build_runner, "is_pid_alive", lambda _pid: False)
    # build.log was just written by _build, so mtime is fresh.
    snap = build_runner.reconcile_if_dead(ws)
    assert snap["phase"] == "running"
    assert not (ws / build_runner.BUILD_EXIT).exists()


def test_reconcile_if_dead_leaves_a_live_build_alone(fake, session, tmp_path, monkeypatch):
    lab = _build(session, tmp_path)
    ws = Path(lab.workspace_path)
    monkeypatch.setattr(build_runner, "is_pid_alive", lambda _pid: True)
    snap = build_runner.reconcile_if_dead(ws)
    assert snap["phase"] == "running"
    assert not (ws / build_runner.BUILD_EXIT).exists()


def test_a_look_at_the_lab_while_its_files_are_written_does_not_fail_the_build(
    fake, session, tmp_path, monkeypatch
):
    """telecom-ad-rts, 28 December: the dashboard asked between the first file and the start of the
    build, and a healthy build was marked as failed with exit code -2."""
    app = FastAPI()
    app.include_router(labs_router.router, prefix="/api/v1")
    app.dependency_overrides[get_session] = lambda: session
    client = TestClient(app)
    write = build_runner._write_docker_bundle
    seen = []

    def write_and_look(topology, workspace, **kwargs):
        result = write(topology, workspace, **kwargs)
        assert not (workspace / build_runner.BUILD_LOG).exists()
        lab = session.exec(select(Lab)).one()
        seen.append(client.get(f"/api/v1/labs/{lab.id}/build/status").json()["phase"])
        seen.append({row["id"]: row["status"] for row in client.get("/api/v1/labs").json()}[lab.id])
        assert not (workspace / build_runner.BUILD_EXIT).exists()
        return result

    monkeypatch.setattr(build_runner, "_write_docker_bundle", write_and_look)
    lab = _build(session, tmp_path)
    assert seen == ["unknown", "building"]
    assert build_runner.read_build_status(Path(lab.workspace_path))["phase"] == "running"


def test_a_lab_whose_build_never_started_ends_up_failed(fake, session, tmp_path):
    lab = _build(session, tmp_path)
    ws = Path(lab.workspace_path)
    for left_over in (build_runner.BUILD_PID, build_runner.BUILD_LOG, build_runner.BUILD_EXIT):
        (ws / left_over).unlink(missing_ok=True)
    app = FastAPI()
    app.include_router(labs_router.router, prefix="/api/v1")
    app.dependency_overrides[get_session] = lambda: session
    client = TestClient(app)
    for minutes, status in ((1, "building"), (11, "failed")):
        lab.updated_at = datetime.now(UTC) - timedelta(minutes=minutes)
        session.add(lab)
        session.commit()
        client.get(f"/api/v1/labs/{lab.id}/build/status")
        session.refresh(lab)
        assert lab.status == status


def test_a_new_build_forgets_the_exit_code_of_an_earlier_one(tmp_path, monkeypatch):
    left_over = tmp_path / build_runner.BUILD_EXIT
    left_over.write_text("-2\n1\n", encoding="utf-8")
    monkeypatch.setattr(build_runner.subprocess, "Popen", lambda *a, **k: SimpleNamespace(pid=4242))
    assert build_runner._spawn_build(tmp_path, ["vagrant", "up"], banner="again") == 4242
    assert not left_over.exists()


def test_partial_heartbeat_clears_back_to_running_when_the_build_succeeded(
    fake, session, tmp_path
):
    # S44: a healthy lab that briefly shows one VM off (agent samples "partial"
    # once between two "running" ticks) must not stay stuck on partial. The
    # heartbeat downgrade rule only applies when the build itself did not
    # succeed; if read_build_status says succeeded, let the next "running"
    # heartbeat clear the transient partial.
    lab = _build(session, tmp_path)
    _finish_build(lab, 0)
    lab.status = "partial"
    lab.updated_at = datetime.now(UTC) - timedelta(minutes=5)
    session.add(lab)
    session.commit()

    app = FastAPI()
    app.include_router(labs_router.router, prefix="/api/v1")
    app.dependency_overrides[get_session] = lambda: session
    client = TestClient(app)

    r = client.post(
        f"/api/v1/labs/{lab.id}/heartbeat",
        json={"lab_status": "running", "captured_at": datetime.now(UTC).isoformat()},
    )
    assert r.status_code == 200
    assert session.get(Lab, lab.id).status == "running"


def test_partial_heartbeat_still_held_when_the_build_did_not_succeed(
    fake, session, tmp_path
):
    # The carve-out above is scoped: a genuinely partial build (non-zero exit
    # with not every VM ready) keeps blocking "running" heartbeats, so a
    # "running" tick can't launder a failed build back to running.
    lab = _build(session, tmp_path)
    _finish_build(lab, 1)  # non-zero; and no VMs healthy in the fake runtime
    fake.running = 0
    lab.status = "partial"
    lab.updated_at = datetime.now(UTC) - timedelta(minutes=5)
    session.add(lab)
    session.commit()

    app = FastAPI()
    app.include_router(labs_router.router, prefix="/api/v1")
    app.dependency_overrides[get_session] = lambda: session
    client = TestClient(app)

    r = client.post(
        f"/api/v1/labs/{lab.id}/heartbeat",
        json={"lab_status": "running", "captured_at": datetime.now(UTC).isoformat()},
    )
    assert r.status_code == 200
    assert session.get(Lab, lab.id).status == "partial"
