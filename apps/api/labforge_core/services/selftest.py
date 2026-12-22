"""Self-test: build a tiny lab, run one atomic test on it, destroy it, and say what worked.

It is the quick answer to "will my demo work on this computer?" before a workshop. It always
destroys what it built, and it only ever touches the lab it created itself.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from labforge_schema import LabConfig
from sqlmodel import Session

from labforge_core.models import get_engine
from labforge_core.models.db import Lab
from labforge_core.services import atomics, build_runner, docker_runtime

LAB_NAME = "LabForge self-test"
HOST = "selftest"
TEST_ID = "T1033#1"
BUILD_TIMEOUT_S = 600

_STEPS = [
    ("docker", "Docker is ready"),
    ("build", "Build a one-machine lab"),
    ("atomic", "Run an atomic test on it"),
    ("destroy", "Destroy the lab"),
]
_LOCK = threading.Lock()
_STATE: dict[str, Any] = {"running": False, "steps": [], "started": None, "finished": None, "ok": None}


def topology() -> LabConfig:
    return LabConfig.model_validate({
        "name": LAB_NAME, "network_cidr": "10.99.99.0/24", "provider": "docker", "edges": [],
        "nodes": [{
            "id": "n1", "type": "server", "label": HOST, "position": {"x": 0, "y": 0},
            "config": {"os": "ubuntu_2204", "ip": "10.99.99.10", "hostname": HOST,
                       "credentials": {"username": "labuser", "password": "LabPass123!"},
                       "packs": [], "cves": []},
        }],
    })


def status() -> dict[str, Any]:
    with _LOCK:
        return {**_STATE, "steps": [dict(s) for s in _STATE["steps"]]}


def start() -> bool:
    """Start a run in the background. False when one is already going."""
    with _LOCK:
        if _STATE["running"]:
            return False
        _STATE.update(running=True, ok=None, started=time.time(), finished=None,
                      steps=[{"id": i, "title": t, "status": "pending", "detail": "", "seconds": None}
                             for i, t in _STEPS])
    threading.Thread(target=_run, name="selftest", daemon=True).start()
    return True


def _set(step_id: str, state: str, detail: str = "", seconds: float | None = None) -> None:
    with _LOCK:
        for s in _STATE["steps"]:
            if s["id"] == step_id:
                s.update(status=state, detail=detail, seconds=None if seconds is None else round(seconds, 1))


def _run() -> None:
    lab: Lab | None = None
    workspace: Path | None = None
    ok = True
    try:
        with Session(get_engine()) as session:
            t0 = time.time()
            problem = docker_runtime.prereq_problem()
            if problem:
                _set("docker", "fail", problem[1], time.time() - t0)
                ok = False
                return
            _set("docker", "ok", "Docker and Compose answer", time.time() - t0)

            t0 = time.time()
            try:
                lab, workspace = build_runner.start_build(topology(), session, replace=True)
            except Exception as exc:
                _set("build", "fail", str(exc), time.time() - t0)
                ok = False
                return
            phase = _wait_for_build(workspace)
            if phase != "succeeded":
                _set("build", "fail", f"The build ended as {phase}", time.time() - t0)
                ok = False
                return
            _set("build", "ok", "The machine is running", time.time() - t0)

            t0 = time.time()
            try:
                rec = atomics.run(workspace, HOST, TEST_ID, None, cleanup=True, use_docker=True)
            except Exception as exc:
                _set("atomic", "fail", str(exc), time.time() - t0)
                ok = False
            else:
                if rec["exit_code"] == 0:
                    _set("atomic", "ok", f"{rec['name']} ran and exited 0", time.time() - t0)
                else:
                    _set("atomic", "fail", f"{rec['name']} exited {rec['exit_code']}", time.time() - t0)
                    ok = False
    finally:
        # Always take down what this run built, even when an earlier step failed.
        t0 = time.time()
        if lab is None:
            _set("destroy", "skipped", "Nothing was built")
        else:
            try:
                with Session(get_engine()) as session:
                    row = session.get(Lab, lab.id)
                    if row is not None:
                        build_runner.destroy_lab(row, session, force=True)
                _set("destroy", "ok", "Containers, network and record are gone", time.time() - t0)
            except Exception as exc:
                _set("destroy", "fail", str(exc), time.time() - t0)
                ok = False
        with _LOCK:
            for step in _STATE["steps"]:
                if step["status"] == "pending":
                    step.update(status="skipped", detail="Not run because an earlier step failed")
            _STATE.update(running=False, ok=ok, finished=time.time())


def _wait_for_build(workspace: Path) -> str:
    deadline = time.time() + BUILD_TIMEOUT_S
    phase = "running"
    while time.time() < deadline:
        phase = str(build_runner.read_build_status(workspace).get("phase", "unknown"))
        if phase in ("succeeded", "failed", "partial", "aborted"):
            return phase
        time.sleep(3)
    return "timed out"
