"""A GET must never run vagrant (retest item 3).

_reconcile_stale_statuses runs on every GET /labs and GET /labs/{id}. After
609449c it called _live_lab_status for every stopped/partial/building lab, and
for a VM lab that runs `vagrant status`, which blocks for seconds per lab while
the dashboard polls /labs every few seconds. The live runtime read is now done
for Docker labs only (a quick `docker compose ps`); VM labs move only on the
build sentinel here, and the heartbeat and explicit actions keep them current.

These tests fail if a GET reaches the vagrant status path, and confirm a VM
lab still leaves "building" on its sentinel and a Docker lab still reconciles.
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
def client_and_db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    session = Session(engine)
    app.dependency_overrides[get_session] = lambda: session
    try:
        yield TestClient(app), session
    finally:
        app.dependency_overrides.pop(get_session, None)
        session.close()


@pytest.fixture
def no_vagrant(monkeypatch):
    """Trip the test if anything runs `vagrant` while it is installed."""
    from labforge_agent import daemon

    calls: list[list[str]] = []

    def _spy_vagrant_status(workspace: Path):
        calls.append(["vagrant", "status", str(workspace)])
        return "running", []

    monkeypatch.setattr(daemon, "_vagrant_status", _spy_vagrant_status)

    # Belt and braces: also flag a raw `vagrant`/`vmrun` subprocess, in case a
    # future change runs one without going through _vagrant_status.
    real_run = subprocess.run

    def _guard_run(args, *a, **k):
        argv = args if isinstance(args, (list, tuple)) else [args]
        if argv and str(argv[0]) in ("vagrant", "vmrun"):
            calls.append([str(x) for x in argv])
        return real_run(args, *a, **k)

    monkeypatch.setattr(daemon.subprocess, "run", _guard_run)
    return calls


def _vm_workspace(tmp_path: Path, name: str, *, build_exit: str | None = None) -> Path:
    # No docker-compose.yml, so runtime_of() reads this as a vagrant workspace.
    ws = tmp_path / name
    ws.mkdir()
    (ws / "Vagrantfile").write_text("# vm lab\n")
    if build_exit is not None:
        (ws / ".build.exit").write_text(build_exit + "\n")
    return ws


def _add_lab(session, ws: Path, status: str) -> int:
    lab = Lab(topology_slug=ws.name, name=ws.name, status=status, provider="virtualbox", workspace_path=str(ws))
    session.add(lab)
    session.commit()
    session.refresh(lab)
    return lab.id


@pytest.mark.parametrize("status", ["partial", "stopped"])
def test_get_labs_does_not_run_vagrant_for_a_vm_lab(client_and_db, no_vagrant, tmp_path, status):
    client, session = client_and_db
    ws = _vm_workspace(tmp_path, f"vm-{status}")
    lab_id = _add_lab(session, ws, status)

    client.get("/api/v1/labs").raise_for_status()
    client.get(f"/api/v1/labs/{lab_id}").raise_for_status()

    assert no_vagrant == [], f"a GET ran vagrant: {no_vagrant}"
    # A VM lab's steady-state status is left untouched by a GET.
    assert session.get(Lab, lab_id).status == status


def test_a_vm_lab_still_leaves_building_on_its_sentinel_without_vagrant(client_and_db, no_vagrant, tmp_path):
    client, session = client_and_db
    ws = _vm_workspace(tmp_path, "vm-building", build_exit="0")  # build succeeded
    lab_id = _add_lab(session, ws, "building")

    client.get("/api/v1/labs").raise_for_status()

    assert no_vagrant == [], f"a GET ran vagrant: {no_vagrant}"
    assert session.get(Lab, lab_id).status == "running"


def test_a_docker_lab_is_still_reconciled_from_the_live_runtime(client_and_db, no_vagrant, tmp_path, monkeypatch):
    # Positive control: the fix must not stop Docker labs reconciling. A
    # "partial" docker lab with every container up reads "running" on GET,
    # driven by the real _compose_status over a faked `docker compose ps`.
    client, session = client_and_db
    ws = tmp_path / "docker-lab"
    ws.mkdir()
    (ws / "docker-compose.yml").write_text("services: {}\n")
    (ws / ".labforge-project").write_text("labforge-demo\n")
    (ws / ".build.exit").write_text("0\n")
    lab = Lab(topology_slug="docker-lab", name="docker-lab", status="partial", provider="docker", workspace_path=str(ws))
    session.add(lab)
    session.commit()
    session.refresh(lab)

    real_run = subprocess.run
    rows = json.dumps([{"Service": "web", "Name": "web", "State": "running", "Health": ""}])

    def fake_run(args, *a, **k):
        argv = args if isinstance(args, (list, tuple)) else [args]
        if "compose" in argv and "ps" in argv:
            return subprocess.CompletedProcess(argv, 0, rows + "\n", "")
        return real_run(args, *a, **k)

    from labforge_agent import daemon
    monkeypatch.setattr(daemon.subprocess, "run", fake_run)

    client.get("/api/v1/labs").raise_for_status()
    assert session.get(Lab, lab.id).status == "running"
