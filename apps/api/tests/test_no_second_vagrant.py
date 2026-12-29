"""A second `vagrant` command must not run for a machine that is still being made.

Vagrant empties `.vagrant/machines/<name>/<provider>` when it loads a machine that has no id yet.
On Windows with VMware that deleted the copy a build was making, and the build ended with
"No such file or directory ... ubuntu-22.04-amd64.vmx".
"""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from labforge_agent import daemon

from labforge_core.services import build_runner, machine_ops, snapshots


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch) -> Path:
    """A lab whose only machine is being copied: its folder is there, its id is not."""
    (tmp_path / ".vagrant/machines/victim/vmware_desktop/550ae3be").mkdir(parents=True)
    (tmp_path / "topology.json").write_text(json.dumps({"nodes": [{"config": {"hostname": "victim"}}]}))
    monkeypatch.setattr(build_runner, "vagrant_available", lambda: True)
    return tmp_path


@pytest.fixture
def commands(monkeypatch) -> list[list[str]]:
    seen: list[list[str]] = []

    def record(argv, **_):
        seen.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(build_runner, "_run_killtree", record)
    monkeypatch.setattr(daemon, "_run_killtree", record)
    return seen


def _create(workspace: Path) -> None:
    (workspace / ".vagrant/machines/victim/vmware_desktop/id").write_text("C:/x/ubuntu.vmx")


def test_nothing_asks_vagrant_about_a_machine_without_an_id(workspace, commands):
    assert build_runner._ssh_info(workspace, "victim") is None
    assert build_runner.guest_exec(workspace, "victim", "true").returncode != 0
    assert snapshots.list_snapshots(workspace, "victim", use_docker=False) == []
    for call in (
        lambda: machine_ops.restart(workspace, "victim", use_docker=False),
        lambda: machine_ops.reprovision(workspace, "victim", use_docker=False),
        lambda: snapshots.delete(workspace, "victim", "one", use_docker=False),
    ):
        with pytest.raises(machine_ops.MachineOpError, match="not been created"):
            call()
    status, machines = daemon._vagrant_status(workspace)
    assert status == "stopped"
    assert [m["state"] for m in machines] == ["not_created"]
    assert commands == []


def test_an_empty_id_file_does_not_count(workspace):
    (workspace / ".vagrant/machines/victim/vmware_desktop/id").write_text("")
    assert not build_runner.machine_created(workspace, "victim")
    assert not daemon._any_machine_created(workspace)


def test_a_created_machine_is_reached_as_before(workspace, commands):
    _create(workspace)
    snapshots.list_snapshots(workspace, "victim", use_docker=False)
    machine_ops.restart(workspace, "victim", use_docker=False)
    assert [c[1] for c in commands] == ["snapshot", "reload"]


def test_deleting_a_lab_ends_the_commands_in_its_folder(tmp_path):
    results: list[int] = []

    def run() -> None:
        proc = build_runner._run_killtree(
            [sys.executable, "-c", "import time; time.sleep(60)"], cwd=str(tmp_path), timeout=60)
        results.append(proc.returncode)

    thread = threading.Thread(target=run)
    thread.start()
    deadline = time.monotonic() + 10
    while str(tmp_path) not in build_runner._RUNNING.values() and time.monotonic() < deadline:
        time.sleep(0.02)
    build_runner._end_commands_in(tmp_path / "another-lab")
    assert thread.is_alive()
    build_runner._end_commands_in(tmp_path)
    thread.join(timeout=10)
    assert results and results[0] != 0
    assert str(tmp_path) not in build_runner._RUNNING.values()


def test_a_monitor_stops_when_its_folder_belongs_to_a_new_lab(tmp_path, monkeypatch):
    monkeypatch.delenv("LABFORGE_MONITOR_ID", raising=False)
    assert not daemon._replaced(tmp_path)  # started by hand
    monkeypatch.setenv("LABFORGE_MONITOR_ID", "old")
    (tmp_path / daemon.MONITOR_ID).write_text("old")
    assert not daemon._replaced(tmp_path)
    (tmp_path / daemon.MONITOR_ID).write_text("new")
    assert daemon._replaced(tmp_path)
    assert daemon.run(lab_id=1, workspace=tmp_path, interval=60) == 0


def test_a_machine_is_found_from_the_build_log_without_vagrant(workspace, commands, monkeypatch):
    _create(workspace)
    key = workspace / ".vagrant/machines/victim/vmware_desktop/private_key"
    key.write_text("")
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = str(server.getsockname()[1])
        (workspace / build_runner.BUILD_LOG).write_text(
            "    victim: SSH address: 10.0.0.9:22\n    not-victim: SSH address: 10.0.0.8:22\n"
            f"    victim: SSH address: 127.0.0.1:{port}\r\n    victim: SSH username: vagrant\r\n"
        )
        info = {"HostName": "127.0.0.1", "Port": port, "User": "vagrant", "IdentityFile": str(key)}
        assert build_runner._ssh_info(workspace, "victim") == info
    assert commands == []
    # Nobody answers there any more: ask Vagrant.
    (workspace / build_runner._SSH_CACHE_FILE).unlink()
    assert build_runner._ssh_info(workspace, "victim") is None
    assert commands == [["vagrant", "ssh-config", "victim"]]
