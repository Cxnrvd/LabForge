"""After a failed build: "Retry <machine> only", "Retry from this step" and "Rebuild everything".

All run in the background with their output in build.log, and create machines that the failed
build never got to.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from labforge_core.api.main import app
from labforge_core.models import Lab, get_session
from labforge_core.services import build_runner, docker_runtime

HOSTS = ("kali", "dc01", "wks01")
# Stands in for Vagrant: remembers what it was asked, and makes and sets up the machines.
VAGRANT = '''#!{python}
import json, pathlib, sys
args = sys.argv[1:]
if args[:1] != ["up"]:
    sys.exit(0)
with open("calls.jsonl", "a") as fh:
    fh.write(json.dumps(args) + "\\n")
hosts = [a for a in args if a in {hosts!r}] or list({hosts!r})
for host in hosts:
    folder = pathlib.Path(".vagrant/machines", host, "vmware_desktop")
    folder.mkdir(parents=True, exist_ok=True)
    done = folder / "action_provision"
    (folder / "id").write_text("x.vmx")
    if done.exists() and "--provision" not in args:
        print(f"==> {{host}}: Machine already provisioned.")
        continue
    done.write_text("1.5:x")
    print(f"==> {{host}}: Running provisioner: shell...")
    print(f"    {{host}}: === LabForge provisioner complete for {{host}} ===")
'''
FAILED_LOG = (
    "--- build start ---\n"
    "==> dc01: Running provisioner: shell...\n    dc01: === LabForge provisioner complete for dc01 ===\n"
    "==> wks01: Running provisioner: shell...\n    wks01: error: download.example could not be resolved\n"
)


@pytest.fixture
def lab(tmp_path, monkeypatch):
    """dc01 is ready, the setup of wks01 broke off, kali was never created."""
    workspace = tmp_path / "lab"
    workspace.mkdir()
    (workspace / "Vagrantfile").write_text("")
    (workspace / "topology.json").write_text(json.dumps({"nodes": [{"config": {"hostname": h}} for h in HOSTS]}))
    for host in ("dc01", "wks01"):
        folder = workspace / ".vagrant/machines" / host / "vmware_desktop"
        folder.mkdir(parents=True)
        (folder / "id").write_text("x.vmx")
        (folder / "action_provision").write_text("1.5:x")
    (workspace / build_runner.BUILD_LOG).write_text(FAILED_LOG)
    (workspace / build_runner.BUILD_EXIT).write_text("1\n1790000000\n")
    monkeypatch.setattr(build_runner, "vagrant_available", lambda: True)
    monkeypatch.setattr(build_runner, "_spawn_daemon", lambda *a: None)
    monkeypatch.setattr(build_runner, "_provider_vms_running",
                        lambda ws: len(list(ws.glob(".vagrant/machines/*/*/id"))))
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        row = Lab(topology_slug="lab", name="lab", provider="vmware", status="partial", workspace_path=str(workspace))
        session.add(row)
        session.commit()
        session.refresh(row)
        app.dependency_overrides[get_session] = lambda: session
        yield row
        app.dependency_overrides.pop(get_session, None)


@pytest.fixture
def vagrant(lab, tmp_path, monkeypatch):
    if os.name == "nt":
        pytest.skip("the stand-in for Vagrant is a Unix script")
    folder = tmp_path / "bin"
    folder.mkdir()
    (folder / "vagrant").write_text(VAGRANT.format(python=sys.executable, hosts=HOSTS))
    (folder / "vagrant").chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")


def _post(lab: Lab, query: str = ""):
    with TestClient(app) as client:
        return client.post(f"/api/v1/labs/{lab.id}/rebuild{query}")


def _wait(lab: Lab) -> tuple[Path, dict]:
    workspace = Path(lab.workspace_path)
    deadline = time.monotonic() + 30
    while not (workspace / build_runner.BUILD_EXIT).exists():
        assert time.monotonic() < deadline, (workspace / build_runner.BUILD_LOG).read_text()
        time.sleep(0.05)
    time.sleep(0.05)
    return workspace, build_runner.read_build_status(workspace)


def test_rebuild_everything_creates_the_missing_machine_and_sets_up_all(lab, vagrant):
    answer = _post(lab)
    assert answer.status_code == 200 and answer.json()["status"] == "building"
    workspace, status = _wait(lab)
    assert json.loads((workspace / "calls.jsonl").read_text()) == [
        "up", "--provider", "vmware_desktop", "--no-parallel", "--provision"]
    assert status["phase"] == "succeeded"
    assert build_runner.parse_per_vm_phases(workspace) == dict.fromkeys(HOSTS, "ready")


def test_retry_runs_the_setup_of_that_machine_and_shows_it_in_the_log(lab, vagrant):
    assert _post(lab, "?hostname=wks01").status_code == 200
    workspace, status = _wait(lab)
    assert json.loads((workspace / "calls.jsonl").read_text())[-2:] == ["--provision", "wks01"]
    log = (workspace / build_runner.BUILD_LOG).read_text()
    assert log.startswith(FAILED_LOG) and "provisioner complete for wks01" in log
    # The error of the first try is over, and what the other machines did is still known.
    assert build_runner.parse_per_vm_phases(workspace) == {"dc01": "ready", "wks01": "ready"}
    # kali is still missing, so the build has not succeeded, and the page keeps its buttons.
    assert status["phase"] == "partial" and status["exit_code"] != 0
    assert (status["failed_host"], status["failed_step"]) == ("kali", "not_created")

    lab.status = "partial"
    assert _post(lab, "?hostname=kali").status_code == 200
    assert _wait(lab)[1]["phase"] == "succeeded"


def _resume(lab: Lab) -> None:
    with TestClient(app) as client:
        assert client.post(f"/api/v1/labs/{lab.id}/resume").status_code == 200


def test_retry_from_this_step_finishes_what_broke_off_and_skips_what_is_done(lab, vagrant):
    _resume(lab)
    workspace, status = _wait(lab)
    assert json.loads((workspace / "calls.jsonl").read_text()) == ["up"]
    log = (workspace / build_runner.BUILD_LOG).read_text()
    assert "provisioner complete for wks01" in log and "provisioner complete for kali" in log
    assert "dc01: Machine already provisioned." in log
    assert status["phase"] == "succeeded"

    # Everything is done now, so the next start sets nothing up again.
    lab.status = "stopped"
    _resume(lab)
    workspace, _ = _wait(lab)
    assert "Running provisioner" not in (workspace / build_runner.BUILD_LOG).read_text()


def test_the_radio_step_of_a_finished_machine_is_not_an_unfinished_setup(lab):
    workspace = Path(lab.workspace_path)
    (workspace / build_runner.BUILD_LOG).write_text(
        "==> dc01: Running provisioner: usb-radio-recover (shell)...\n"
        "==> wks01: Running provisioner: labforge-first-login (labforge_windows_ready)...\n")
    assert build_runner._unfinished_setups(workspace) == {"wks01"}


def test_a_half_set_up_machine_that_freezes_is_not_deleted(lab, vagrant, tmp_path, monkeypatch):
    monkeypatch.setenv("LABFORGE_VAGRANT_WAIT", "0")
    (tmp_path / "bin/vagrant").write_text(
        "#!/bin/sh\necho \"$*\" >> calls.txt\n[ \"$1\" = up ] || exit 0\n"
        "echo '==> wks01: Waiting for the machine to boot...'\n"
        "echo 'Timed out while waiting for the machine to boot'\nexit 1\n")
    _resume(lab)
    workspace, _ = _wait(lab)
    calls = (workspace / "calls.txt").read_text()
    assert "up" in calls and "destroy" not in calls


def test_an_unknown_machine_or_a_running_lab_is_refused(lab, monkeypatch):
    monkeypatch.setattr(build_runner, "_spawn_build", lambda *a, **k: pytest.fail("nothing may start"))
    assert _post(lab, "?hostname=--debug").status_code == 404
    lab.status = "running"
    answer = _post(lab)
    assert answer.status_code == 409 and answer.json()["detail"]["code"] == "rebuild_failed"


@pytest.mark.parametrize(("query", "end"), [
    ("", ["--force-recreate"]), ("?hostname=web", ["--force-recreate", "--no-deps", "web"])])
def test_docker_labs_make_the_containers_again(lab, monkeypatch, query, end):
    workspace = Path(lab.workspace_path)
    (workspace / docker_runtime.COMPOSE_FILE).write_text("services:\n  web: {}\n  db: {}\n")
    (workspace / ".labforge-project").write_text("lf1")
    monkeypatch.setattr(build_runner, "runtime_of", lambda ws: "docker")
    monkeypatch.setattr(docker_runtime, "prereq_problem", lambda: None)
    started: list[list[str]] = []
    monkeypatch.setattr(build_runner, "_spawn_build", lambda ws, argv, **k: (started.append(argv), 1)[1])
    assert _post(lab, query).status_code == 200
    assert "up" in started[0] and started[0][-len(end):] == end
