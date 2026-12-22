"""Process list and triage bundle."""

from __future__ import annotations

import io
import subprocess
import tarfile

import pytest

from labforge_core.services import evidence, machine_ops
from tests.shell_helpers import needs_posix

PS = """    1     0 root      0.0  0.1    02:11:09 /sbin/init splash
 4021     1 www-data  12.5  3.2       05:01 /usr/sbin/apache2 -k start
garbage line
 abc     1 root      0.0  0.0       00:01 not-a-pid
"""


def _proc(out: str = "", rc: int = 0, err: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], rc, out, err)


def test_ps_output_becomes_rows_and_skips_junk():
    rows = evidence.parse_ps(PS)
    assert [r["pid"] for r in rows] == [1, 4021]
    assert rows[1] == {"pid": 4021, "ppid": 1, "user": "www-data", "cpu": 12.5, "mem": 3.2,
                       "elapsed": "05:01", "command": "/usr/sbin/apache2 -k start"}


def test_processes_reports_failures(monkeypatch, tmp_path):
    monkeypatch.setattr(machine_ops, "_run", lambda *a, **k: _proc(PS))
    assert len(evidence.processes(tmp_path, "web01", use_docker=True)) == 2
    monkeypatch.setattr(machine_ops, "_run", lambda *a, **k: _proc("", 1, "no such container"))
    with pytest.raises(machine_ops.MachineOpError, match="no such container"):
        evidence.processes(tmp_path, "web01", use_docker=True)
    with pytest.raises(machine_ops.MachineOpError):
        evidence.processes(tmp_path, "bad host", use_docker=True)


@needs_posix
def test_triage_runs_for_real_in_a_shell_and_returns_an_archive(monkeypatch, tmp_path):
    def fake(workspace, host, script, *, use_docker, timeout):
        return subprocess.run(["sh", "-c", script], capture_output=True, text=True, timeout=60)

    monkeypatch.setattr(machine_ops, "_run", fake)
    data = evidence.triage(tmp_path, "web01", use_docker=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        names = tar.getnames()
    assert any(n.endswith("system.txt") for n in names) and any(n.endswith("processes.txt") for n in names)


def test_triage_refuses_empty_and_broken_output(monkeypatch, tmp_path):
    monkeypatch.setattr(machine_ops, "_run", lambda *a, **k: _proc(""))
    with pytest.raises(machine_ops.MachineOpError, match="no evidence"):
        evidence.triage(tmp_path, "web01", use_docker=True)
    monkeypatch.setattr(machine_ops, "_run", lambda *a, **k: _proc("!!!"))
    with pytest.raises(machine_ops.MachineOpError, match="not an archive"):
        evidence.triage(tmp_path, "web01", use_docker=True)


def test_routes(monkeypatch, tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from labforge_core.api.routers import labs as labs_router

    class _Lab:
        workspace_path = str(tmp_path)
        status = "running"
        provider = "docker"

    monkeypatch.setattr(labs_router, "_lookup_lab", lambda lab_id: _Lab())
    monkeypatch.setattr(machine_ops, "_run", lambda *a, **k: _proc(PS))
    monkeypatch.setattr(evidence, "triage", lambda ws, h, use_docker: b"\x1f\x8bdata")
    app = FastAPI()
    app.include_router(labs_router.router, prefix="/api/v1")
    client = TestClient(app)
    got = client.get("/api/v1/labs/1/nodes/web01/processes").json()
    assert got["hostname"] == "web01" and got["processes"][1]["user"] == "www-data"
    t = client.get("/api/v1/labs/1/nodes/web01/triage")
    assert t.content == b"\x1f\x8bdata" and "triage-web01.tar.gz" in t.headers["content-disposition"]


def test_process_script_falls_back_to_proc_when_ps_is_missing():
    # Slim container images ship without ps, so the script must read /proc instead.
    assert "command -v ps" in evidence._PS
    assert "/proc/" in evidence._PS
    assert "PPid:" in evidence._PS
