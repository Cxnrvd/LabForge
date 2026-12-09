"""Start, stop and pause ONE container of a Docker lab."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from labforge_core.services import build_runner, docker_runtime


class _Proc:
    def __init__(self, rc=0, out="", err=""):
        self.returncode, self.stdout, self.stderr = rc, out, err


@pytest.fixture
def compose(monkeypatch, tmp_path):
    """A fake compose project with two machines; records every docker call."""
    calls: list[list[str]] = []
    states = {"analysis": "running", "fakenet": "exited"}
    (tmp_path / ".labforge-project").write_text("lf1-demo\n")

    monkeypatch.setattr(docker_runtime, "docker_available", lambda: True)

    def run(argv, cwd=None, timeout=0):
        calls.append(list(argv))
        if argv[4:] == ["ps", "-a", "--format", "json"]:
            rows = "\n".join(
                f'{{"Service":"{s}","Name":"lf1-{s}-1","State":"{st}"}}' for s, st in states.items()
            )
            return _Proc(0, rows)
        return _Proc(0)

    monkeypatch.setattr(docker_runtime, "_run", run)
    return tmp_path, calls, states


def _verbs(calls):
    return [c[4:] for c in calls if len(c) > 4 and c[4] in ("start", "stop", "pause", "unpause")]


def test_stop_one_machine_only_touches_that_service(compose):
    ws, calls, _ = compose
    build_runner._docker_node_action(ws, "analysis", "stop")
    assert _verbs(calls) == [["stop", "analysis"]]


def test_start_a_stopped_machine(compose):
    ws, calls, _ = compose
    build_runner._docker_node_action(ws, "fakenet", "start")
    assert _verbs(calls) == [["start", "fakenet"]]


def test_start_on_a_paused_machine_unpauses_it(compose):
    ws, calls, states = compose
    states["analysis"] = "paused"
    build_runner._docker_node_action(ws, "analysis", "start")
    assert _verbs(calls) == [["unpause", "analysis"]]


def test_pause_a_running_machine_and_refuse_a_stopped_one(compose):
    ws, calls, _ = compose
    build_runner._docker_node_action(ws, "analysis", "pause")
    assert _verbs(calls) == [["pause", "analysis"]]
    with pytest.raises(build_runner.HaltFailed, match="exited"):
        build_runner._docker_node_action(ws, "fakenet", "pause")


def test_unknown_machine_is_not_found(compose):
    ws, _, _ = compose
    with pytest.raises(build_runner.NodeNotFound):
        build_runner._docker_node_action(ws, "nope", "stop")


def test_docker_error_is_reported(monkeypatch, compose):
    ws, _, _ = compose
    real = docker_runtime._run

    def run(argv, cwd=None, timeout=0):
        if argv[4] == "stop":
            return _Proc(1, "", "Error response from daemon: boom")
        return real(argv, cwd=cwd, timeout=timeout)

    monkeypatch.setattr(docker_runtime, "_run", run)
    with pytest.raises(build_runner.HaltFailed, match="boom"):
        build_runner._docker_node_action(ws, "analysis", "stop")


def test_timeout_is_reported(monkeypatch, compose):
    ws, _, _ = compose
    real = docker_runtime._run

    def run(argv, cwd=None, timeout=0):
        if argv[4] == "stop":
            raise subprocess.TimeoutExpired(argv, 1)
        return real(argv, cwd=cwd, timeout=timeout)

    monkeypatch.setattr(docker_runtime, "_run", run)
    with pytest.raises(build_runner.HaltFailed, match="timed out"):
        build_runner._docker_node_action(ws, "analysis", "stop")


def test_a_docker_lab_no_longer_refuses_per_machine_control():
    # Guards the old message that blocked the buttons.
    src = Path(build_runner.__file__).read_text()
    assert "Per-VM control isn't available for container labs" not in src
