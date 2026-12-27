"""Restart, re-run, file drop and download, and the load reader."""

from __future__ import annotations

import base64
import os
import subprocess

import pytest

from labforge_core.services import machine_ops
from tests.shell_helpers import needs_posix_sh


def _created(workspace, hostname):
    """What Vagrant leaves in the lab folder once a machine exists."""
    folder = workspace / ".vagrant" / "machines" / hostname / "vmware_desktop"
    folder.mkdir(parents=True)
    (folder / "id").write_text("C:/x/machine.vmx")


def _proc(out: str = "", rc: int = 0, err: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], rc, out, err)


@pytest.fixture
def machine(monkeypatch):
    """A fake machine that runs the script for real in a throwaway shell, so paths and quoting are tested."""
    if os.name == "nt":
        pytest.skip("runs a script that needs a POSIX system")
    calls: list[str] = []

    def fake(workspace, host, script, *, use_docker, timeout):
        calls.append(script)
        return subprocess.run(["sh", "-c", script], capture_output=True, text=True, timeout=20)

    monkeypatch.setattr(machine_ops, "_run", fake)
    return calls


def test_upload_writes_the_file_and_download_reads_it_back(machine, tmp_path):
    path = machine_ops.upload(tmp_path, "web01", str(tmp_path / "in"), "invoice $1.pdf", b"hello\x00bytes", use_docker=True)
    assert path.endswith("/in/invoice $1.pdf")
    assert (tmp_path / "in" / "invoice $1.pdf").read_bytes() == b"hello\x00bytes"
    assert machine_ops.download(tmp_path, "web01", path, use_docker=True) == b"hello\x00bytes"


def test_upload_and_download_refuse_unsafe_input(machine, tmp_path):
    for name in ("../x", "a/b", "", "..", "a\nb"):
        with pytest.raises(machine_ops.MachineOpError):
            machine_ops.upload(tmp_path, "web01", "/tmp", name, b"x", use_docker=True)
    for folder in ("tmp", "/tmp/../etc", "/", "/tmp/a\nb"):
        with pytest.raises(machine_ops.MachineOpError):
            machine_ops.upload(tmp_path, "web01", folder, "f", b"x", use_docker=True)
    with pytest.raises(machine_ops.MachineOpError):
        machine_ops.upload(tmp_path, "web01", "/tmp", "f", b"x" * (machine_ops.MAX_UPLOAD_BYTES + 1), use_docker=True)
    with pytest.raises(machine_ops.MachineOpError):
        machine_ops.upload(tmp_path, "web;rm", "/tmp", "f", b"x", use_docker=True)
    with pytest.raises(machine_ops.MachineOpError, match="does not exist"):
        machine_ops.download(tmp_path, "web01", str(tmp_path / "nope"), use_docker=True)
    with pytest.raises(machine_ops.MachineOpError):
        machine_ops.download(tmp_path, "web01", "relative", use_docker=True)


def test_a_failed_write_reports_what_the_machine_said(monkeypatch, tmp_path):
    monkeypatch.setattr(machine_ops, "_run", lambda *a, **k: _proc("", 1, "read-only file system"))
    with pytest.raises(machine_ops.MachineOpError, match="read-only"):
        machine_ops.upload(tmp_path, "web01", "/tmp", "f", b"x", use_docker=True)


def test_restart_and_reprovision_use_the_right_verbs(monkeypatch, tmp_path):
    seen: list[list[str]] = []
    monkeypatch.setattr(machine_ops.docker_runtime, "service_action",
                        lambda ws, verb, host: (seen.append([verb, host]), type("R", (), {"ok": True, "error": ""})())[1])
    machine_ops.restart(tmp_path, "web01", use_docker=True)
    assert seen == [["restart", "web01"]]

    _created(tmp_path, "web01")
    vagrant: list[list[str]] = []
    monkeypatch.setattr(machine_ops, "_vagrant", lambda ws, args, timeout: (vagrant.append(args), _proc())[1])
    machine_ops.restart(tmp_path, "web01", use_docker=False)
    machine_ops.reprovision(tmp_path, "web01", use_docker=False)
    assert vagrant == [["reload", "web01", "--no-provision"], ["provision", "web01"]]

    (tmp_path / ".labforge-project").write_text("lab1")
    compose: list[list[str]] = []
    monkeypatch.setattr(machine_ops.docker_runtime, "_run", lambda argv, cwd, timeout: (compose.append(argv), _proc())[1])
    machine_ops.reprovision(tmp_path, "web01", use_docker=True)
    assert compose[0][-3:] == ["--force-recreate", "--no-deps", "web01"]


def test_a_failed_vagrant_command_is_reported(monkeypatch, tmp_path):
    _created(tmp_path, "web01")
    monkeypatch.setattr(machine_ops, "_vagrant", lambda ws, args, timeout: _proc("", 1, "boom"))
    with pytest.raises(machine_ops.MachineOpError, match="boom"):
        machine_ops.restart(tmp_path, "web01", use_docker=False)


def test_docker_stats_become_percentages_per_machine():
    text = (
        '{"Name":"lab1-web01-1","CPUPerc":"22.40%","MemPerc":"44.10%"}\n'
        'noise line\n'
        '{"Name":"lab1-db01-1","CPUPerc":"0.00%","MemPerc":"52%"}\n'
        '{"Name":"odd","CPUPerc":"x","MemPerc":"1%"}\n'
    )
    assert machine_ops.parse_docker_stats(text) == {"web01": {"cpu": 22.4, "ram": 44.1}, "db01": {"cpu": 0.0, "ram": 52.0}}
    assert base64.b64decode(base64.b64encode(b"x")) == b"x"


# ------------------------------------------------------------------ routes


@pytest.fixture
def api(monkeypatch, tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from labforge_core.api.routers import labs as labs_router

    class _Lab:
        workspace_path = str(tmp_path)
        status = "running"
        provider = "docker"

    lab = _Lab()
    monkeypatch.setattr(labs_router, "_lookup_lab", lambda lab_id: lab)
    calls: list[tuple] = []

    def fake_run(workspace, host, script, *, use_docker, timeout):
        calls.append((host, use_docker))
        return subprocess.run(["sh", "-c", script], capture_output=True, text=True, timeout=20)

    monkeypatch.setattr(machine_ops, "_run", fake_run)
    monkeypatch.setattr(machine_ops, "restart", lambda ws, h, use_docker: calls.append(("restart", h, use_docker)))
    monkeypatch.setattr(machine_ops, "reprovision", lambda ws, h, use_docker: calls.append(("reprovision", h, use_docker)))
    app = FastAPI()
    app.include_router(labs_router.router, prefix="/api/v1")
    return TestClient(app), lab, calls


@needs_posix_sh
def test_routes_restart_reprovision_and_move_files(api, tmp_path):
    client, _, calls = api
    assert client.post("/api/v1/labs/1/nodes/web01/restart").json() == {"hostname": "web01", "action": "restart"}
    assert client.post("/api/v1/labs/1/nodes/web01/reprovision").status_code == 200
    assert ("restart", "web01", True) in calls and ("reprovision", "web01", True) in calls

    body = {"directory": str(tmp_path / "drop"), "name": "a.txt", "content_base64": base64.b64encode(b"hi").decode()}
    path = client.post("/api/v1/labs/1/nodes/web01/files", json=body).json()["path"]
    assert (tmp_path / "drop" / "a.txt").read_text() == "hi"
    got = client.get("/api/v1/labs/1/nodes/web01/file", params={"path": path})
    assert got.content == b"hi" and 'filename="a.txt"' in got.headers["content-disposition"]


def test_routes_refuse_bad_files_and_stopped_labs(api, tmp_path):
    client, lab, _ = api
    bad = client.post("/api/v1/labs/1/nodes/web01/files", json={"name": "a", "content_base64": "!!!"})
    assert bad.status_code == 422
    unsafe = client.post("/api/v1/labs/1/nodes/web01/files", json={"directory": "/tmp", "name": "../a", "content_base64": "aGk="})
    assert unsafe.status_code == 409 and unsafe.json()["detail"]["code"] == "machine_op_failed"
    assert client.get("/api/v1/labs/1/nodes/web01/file", params={"path": str(tmp_path / "missing")}).status_code == 409
    lab.status = "stopped"
    assert client.post("/api/v1/labs/1/nodes/web01/restart").json()["detail"]["code"] == "lab_not_running"


def test_load_is_read_for_docker_and_vm_labs(api, monkeypatch):
    client, lab, _ = api
    monkeypatch.setattr(machine_ops, "docker_load", lambda ws: {"web01": {"cpu": 5.0, "ram": 9.0}})
    assert client.get("/api/v1/labs/1/load").json() == {"machines": {"web01": {"cpu": 5.0, "ram": 9.0}}, "available": True}
    lab.provider = "virtualbox"
    monkeypatch.setattr(machine_ops, "vm_load", lambda ws, hosts: {"kali": {"cpu": 1.0, "ram": 2.0}})
    __import__("pathlib").Path(lab.workspace_path).joinpath("topology.json").write_text('{"nodes":[{"config":{"hostname":"kali"}}]}')
    assert client.get("/api/v1/labs/1/load").json() == {"machines": {"kali": {"cpu": 1.0, "ram": 2.0}}, "available": True}


# ------------------------------------------------------------------ console


@needs_posix_sh
def test_terminal_runs_a_real_shell_and_resizes(tmp_path):
    import time

    from labforge_core.services.console import Terminal

    term = Terminal(["sh"], cwd=tmp_path)
    try:
        term.write(b"echo hello-$((1+2))\n")
        seen = b""
        end = time.monotonic() + 5
        while b"hello-3" not in seen and time.monotonic() < end:
            seen += term.read(0.2) or b""
        assert b"hello-3" in seen
        term.resize(40, 120)
        term.write(b"stty size\n")
        end = time.monotonic() + 5
        while b"40 120" not in seen and time.monotonic() < end:
            seen += term.read(0.2) or b""
        assert b"40 120" in seen
        term.write(b"exit\n")
        end = time.monotonic() + 5
        while term.read(0.2) is not None and time.monotonic() < end:
            pass
        term._proc.wait(timeout=5)
        assert not term.alive
    finally:
        term.close()


def test_console_argv_checks_names_and_needs_a_project(tmp_path):
    from labforge_core.services import console

    with pytest.raises(machine_ops.MachineOpError):
        console.console_argv(tmp_path, "web;rm -rf", use_docker=True)
    with pytest.raises(machine_ops.MachineOpError, match="Compose project"):
        console.console_argv(tmp_path, "web01", use_docker=True)


@needs_posix_sh
def test_console_websocket_streams_a_shell_and_reports_errors(api, monkeypatch, tmp_path):
    client, lab, _ = api
    from labforge_core.services import console

    monkeypatch.setattr(console, "console_argv", lambda ws, host, use_docker: ["sh"])
    with client.websocket_connect("/api/v1/labs/1/nodes/web01/console") as ws:
        ws.send_text('{"type": "resize", "rows": 30, "cols": 90}')
        ws.send_bytes(b"echo ws-$((2+3))\n")
        seen = b""
        for _ in range(60):
            message = ws.receive()
            seen += message.get("bytes") or b""
            if b"ws-5" in seen:
                break
        assert b"ws-5" in seen
    lab.status = "stopped"
    with client.websocket_connect("/api/v1/labs/1/nodes/web01/console") as ws:
        assert ws.receive_json()["type"] == "error"


def test_a_failed_lab_can_re_run_one_machines_setup_but_not_restart_it(api):
    client, lab, calls = api
    lab.status = "failed"
    assert client.post("/api/v1/labs/1/nodes/web01/reprovision").status_code == 200
    assert ("reprovision", "web01", True) in calls
    assert client.post("/api/v1/labs/1/nodes/web01/restart").status_code == 409


@needs_posix_sh
def test_vm_load_reads_cpu_and_ram_from_a_real_shell(monkeypatch, tmp_path):
    import os

    if not os.path.exists("/proc/stat"):
        pytest.skip("needs /proc")
    monkeypatch.setattr(machine_ops, "_run", lambda ws, h, s, **k: subprocess.run(["sh", "-c", s], capture_output=True, text=True, timeout=20))
    got = machine_ops.vm_load(tmp_path, ["web01"])
    assert 0 <= got["web01"]["cpu"] <= 100 and 0 <= got["web01"]["ram"] <= 100


def test_parse_load_rejects_partial_output():
    assert machine_ops.parse_load("cpu 12\nram 40\n") == {"cpu": 12.0, "ram": 40.0}
    assert machine_ops.parse_load("cpu 12\n") is None
    assert machine_ops.parse_load("cpu x\nram 1\n") is None


@needs_posix_sh
def test_run_command_returns_output_and_checks_input(monkeypatch, tmp_path):
    monkeypatch.setattr(machine_ops, "_run", lambda ws, h, s, **k: subprocess.run(["sh", "-c", s], capture_output=True, text=True, timeout=20))
    assert machine_ops.run_command(tmp_path, "kali", "echo hi; exit 3", use_docker=True) == {"exit_code": 3, "output": "hi\n"}
    for bad in ("", "  ", "x" * 2001):
        with pytest.raises(machine_ops.MachineOpError):
            machine_ops.run_command(tmp_path, "kali", bad, use_docker=True)


def test_docker_stats_can_be_keyed_by_container_name():
    text = '{"Name":"lf1-lab-web-1","CPUPerc":"1.5%","MemPerc":"2.0%"}\n'
    assert machine_ops.parse_docker_stats(text, by_container=True) == {"lf1-lab-web-1": {"cpu": 1.5, "ram": 2.0}}
