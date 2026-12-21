"""Chaos plan: checking steps, running them in order, stopping, and the routes."""

from __future__ import annotations

import json
import threading

import pytest

from labforge_core.services import chaos
from labforge_core.services.machine_ops import MachineOpError

HOSTS = {"web", "db"}


def _step(**over):
    base = {"at": 0, "host": "web", "kind": "fill-disk", "value": "10", "seconds": 30}
    base.update(over)
    return base


def test_steps_are_checked_and_sorted(tmp_path):
    saved = chaos.set_steps(tmp_path, [_step(at=60, host="db"), _step(at=5)], HOSTS)
    assert [s["at"] for s in saved] == [5, 60]
    assert all(s["id"] for s in saved)


@pytest.mark.parametrize(
    "bad",
    [
        _step(host="nope"),
        _step(kind="melt"),
        _step(at=-1),
        _step(at=90_000),
        _step(seconds=1),
        _step(kind="fill-disk", value="x"),
        _step(host="bad host!"),
    ],
)
def test_bad_steps_are_refused(tmp_path, bad):
    with pytest.raises(MachineOpError):
        chaos.set_steps(tmp_path, [bad], HOSTS)


def test_a_plan_is_limited_in_size(tmp_path):
    with pytest.raises(MachineOpError):
        chaos.set_steps(tmp_path, [_step()] * (chaos.MAX_STEPS + 1), HOSTS)


def test_starting_needs_steps(tmp_path):
    with pytest.raises(MachineOpError):
        chaos.start(tmp_path, use_docker=True)


def test_a_run_starts_each_step_in_order_and_records_failures(tmp_path):
    chaos.set_steps(tmp_path, [_step(at=0, host="web"), _step(at=10, host="db"), _step(at=20, host="web", kind="spike-cpu", value=None)], HOSTS)
    calls: list[tuple[str, str]] = []
    waits: list[float] = []

    def inject(ws, host, kind, value, seconds, *, use_docker):
        calls.append((host, kind))
        if host == "db":
            raise MachineOpError("db would not take it")
        return {}

    clock = iter(range(1000, 2000))
    out = chaos.start(tmp_path, use_docker=True, clock=lambda: float(next(clock)), wait=lambda ev, s: waits.append(s) or False, inject=inject, background=False)
    assert calls == [("web", "fill-disk"), ("db", "fill-disk"), ("web", "spike-cpu")]
    states = [out["run"]["steps"][s["id"]]["state"] for s in out["steps"]]
    assert states == ["done", "failed", "done"]
    assert out["run"]["state"] == "finished"
    assert "db would not take it" in json.dumps(out["run"])


def test_stopping_skips_what_has_not_started(tmp_path):
    chaos.set_steps(tmp_path, [_step(at=0), _step(at=3600, host="db")], HOSTS)
    reached = threading.Event()
    seen: list[str] = []

    def wait(ev, secs):
        if secs > 100:
            reached.set()
            ev.wait(5)
            return True
        return False

    def inject(ws, host, kind, value, seconds, *, use_docker):
        seen.append(host)
        return {}

    chaos.start(tmp_path, use_docker=True, wait=wait, inject=inject)
    assert reached.wait(5)
    assert chaos.is_running(tmp_path)
    with pytest.raises(MachineOpError):
        chaos.set_steps(tmp_path, [_step()], HOSTS)
    out = chaos.stop(tmp_path)
    assert seen == ["web"] and out["run"]["state"] == "stopped"
    states = [out["run"]["steps"][s["id"]]["state"] for s in out["steps"]]
    assert states == ["done", "skipped"]
    assert not chaos.is_running(tmp_path)


def test_a_run_whose_thread_is_gone_shows_as_interrupted(tmp_path):
    chaos.set_steps(tmp_path, [_step()], HOSTS)
    data = json.loads((tmp_path / "chaos-plan.json").read_text())
    data["run"] = {"state": "running", "started": 1.0, "steps": {}}
    (tmp_path / "chaos-plan.json").write_text(json.dumps(data))
    assert chaos.get(tmp_path)["run"]["state"] == "interrupted"


def test_hosts_come_from_the_saved_topology(tmp_path):
    (tmp_path / "topology.json").write_text(json.dumps({"nodes": [{"type": "server", "config": {"hostname": "web"}}, {"type": "internet", "config": {"hostname": "net"}}]}))
    assert chaos.hosts_in(tmp_path) == {"web"}
    assert chaos.hosts_in(tmp_path / "missing") == set()
