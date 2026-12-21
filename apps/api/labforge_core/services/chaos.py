"""Chaos plan: faults set to start at chosen times after you press Start.

The plan and its progress live in ``chaos-plan.json`` in the lab's workspace. A plan runs on a thread
inside the API, so it stops if the API restarts; a run that lost its thread is shown as interrupted.
Faults a plan has already started undo themselves on their own timers.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from labforge_core.services import faults
from labforge_core.services.machine_ops import MachineOpError, check_hostname

_FILE = "chaos-plan.json"
MAX_STEPS = 40
MAX_START_SECONDS = 24 * 3600

_THREADS: dict[str, tuple[threading.Thread, threading.Event]] = {}
_LOCK = threading.Lock()


def _read(workspace: Path) -> dict[str, Any]:
    try:
        data = json.loads((workspace / _FILE).read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {"steps": [], "run": None}


def _write(workspace: Path, data: dict[str, Any]) -> None:
    tmp = workspace / (_FILE + ".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(workspace / _FILE)


def get(workspace: Path) -> dict[str, Any]:
    data = _read(workspace)
    run = data.get("run")
    if run and run.get("state") == "running" and str(workspace) not in _THREADS:
        # The API restarted while this plan was running.
        run["state"] = "interrupted"
        _write(workspace, data)
    return {"steps": data.get("steps", []), "run": data.get("run")}


def _clean(step: dict[str, Any]) -> dict[str, Any]:
    kind = faults.KINDS.get(str(step.get("kind", "")))
    if kind is None:
        raise MachineOpError(f"Unknown fault {step.get('kind')!r}")
    host = str(step.get("host", ""))
    check_hostname(host)
    at = int(step.get("at", -1))
    if not 0 <= at <= MAX_START_SECONDS:
        raise MachineOpError("A step must start between 0 seconds and 24 hours after the plan starts")
    seconds = int(step.get("seconds", 0))
    if not faults.MIN_SECONDS <= seconds <= faults.MAX_SECONDS:
        raise MachineOpError(f"Undo after must be between {faults.MIN_SECONDS} and {faults.MAX_SECONDS} seconds")
    value = faults._clean_param(kind, step.get("value"))
    return {"id": str(step.get("id") or uuid.uuid4().hex[:8]), "at": at, "host": host, "kind": kind.id, "value": value, "seconds": seconds}


def set_steps(workspace: Path, steps: list[dict[str, Any]], known_hosts: set[str]) -> list[dict[str, Any]]:
    if len(steps) > MAX_STEPS:
        raise MachineOpError(f"A plan can have at most {MAX_STEPS} steps")
    if is_running(workspace):
        raise MachineOpError("The plan is running. Stop it before changing it")
    cleaned = [_clean(s) for s in steps]
    for s in cleaned:
        if s["host"] not in known_hosts:
            raise MachineOpError(f"{s['host']} is not a machine in this lab")
    cleaned.sort(key=lambda s: (s["at"], s["host"]))
    data = _read(workspace)
    data["steps"] = cleaned
    data["run"] = None
    _write(workspace, data)
    return cleaned


def is_running(workspace: Path) -> bool:
    with _LOCK:
        t = _THREADS.get(str(workspace))
        return bool(t and t[0].is_alive())


def start(
    workspace: Path,
    *,
    use_docker: bool,
    clock: Callable[[], float] = time.time,
    wait: Callable[[threading.Event, float], bool] | None = None,
    inject: Callable[..., dict[str, Any]] | None = None,
    background: bool = True,
) -> dict[str, Any]:
    """Begin the plan. ``wait`` and ``inject`` can be replaced so tests do not sleep or touch machines."""
    data = _read(workspace)
    steps = data.get("steps", [])
    if not steps:
        raise MachineOpError("Add at least one step first")
    if is_running(workspace):
        raise MachineOpError("The plan is already running")
    t0 = clock()
    data["run"] = {"state": "running", "started": t0, "steps": {s["id"]: {"state": "waiting"} for s in steps}}
    _write(workspace, data)
    stop_event = threading.Event()
    do_wait = wait or (lambda ev, secs: ev.wait(max(0.0, secs)))
    do_inject = inject or faults.inject

    def work() -> None:
        for s in steps:
            if do_wait(stop_event, t0 + s["at"] - clock()) or stop_event.is_set():
                break
            state: dict[str, Any]
            try:
                do_inject(workspace, s["host"], s["kind"], s["value"], s["seconds"], use_docker=use_docker)
                state = {"state": "done", "at": clock()}
            except MachineOpError as exc:
                state = {"state": "failed", "error": str(exc), "at": clock()}
            with _LOCK:
                cur = _read(workspace)
                if cur.get("run"):
                    cur["run"]["steps"][s["id"]] = state
                    _write(workspace, cur)
        with _LOCK:
            cur = _read(workspace)
            run = cur.get("run")
            if run and run.get("state") == "running":
                run["state"] = "stopped" if stop_event.is_set() else "finished"
                for sid, st in run["steps"].items():
                    if st["state"] == "waiting" and stop_event.is_set():
                        run["steps"][sid] = {"state": "skipped"}
                _write(workspace, cur)
            _THREADS.pop(str(workspace), None)

    th = threading.Thread(target=work, name=f"chaos-{workspace.name}", daemon=True)
    with _LOCK:
        _THREADS[str(workspace)] = (th, stop_event)
    if background:
        th.start()
    else:
        th.run()
    return get(workspace)


def stop(workspace: Path) -> dict[str, Any]:
    """Stop starting new steps. Faults already started keep their own undo timers."""
    with _LOCK:
        t = _THREADS.get(str(workspace))
    if t:
        t[1].set()
        t[0].join(timeout=5)
    return get(workspace)


def hosts_in(workspace: Path) -> set[str]:
    """Machine names in the lab, from the topology saved with it."""
    try:
        topo = json.loads((workspace / "topology.json").read_text(encoding="utf-8"))
        return {str(n["config"]["hostname"]) for n in topo.get("nodes", []) if n.get("type") != "internet"}
    except (OSError, ValueError, KeyError, TypeError):
        return set()
