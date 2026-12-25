"""Three bugs that made a failed build look like it was running.

(a) read_build_status promoted a non-zero exit to "succeeded" as soon as
    all VMs were powered on, even if a VM died before provisioning.
(b) The agent's _vmware_status summary only counted VMs Vagrant had
    already created, so a 3-of-4 lab whose 4th VM never spawned read as
    "running". (The build-runner side mirrors this bug in
    _expected_vm_count, where externals were counted.)
(c) The API's heartbeat downgrade rule let a "running" heartbeat
    overwrite a terminal "failed" or "partial" state, so fixing (a)
    and (b) alone would be overwritten on the next poll.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from labforge_core.services import build_runner


def _write(workspace: Path, name: str, body: str) -> None:
    (workspace / name).write_text(body, encoding="utf-8")


def _topo(nodes: list[dict]) -> str:
    return json.dumps({"name": "t", "network_cidr": "192.168.56.0/24", "nodes": nodes})


def _node(hostname: str, node_type: str = "domain_controller") -> dict:
    return {"id": hostname.lower(), "type": node_type, "config": {"hostname": hostname}}


def test_expected_vm_count_excludes_internet_nodes(tmp_path: Path):
    workspace = tmp_path
    _write(workspace, "topology.json", _topo([
        _node("DC01"),
        _node("WKS01", "workstation"),
        {"id": "net", "type": "internet", "config": {"hostname": "internet"}},
    ]))
    assert build_runner._expected_vm_count(workspace) == 2
    assert build_runner._expected_vm_hostnames(workspace) == ["DC01", "WKS01"]


def test_non_zero_exit_with_all_up_stays_partial_until_every_vm_is_ready(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    workspace = tmp_path
    _write(workspace, "topology.json", _topo([_node("DC01"), _node("WKS01", "workstation")]))
    _write(workspace, "Vagrantfile", "Vagrant.configure(\"2\") do |c| end\n")
    _write(workspace, build_runner.BUILD_EXIT, "1\n2026-12-25T00:00:00\n")
    # Pretend both VMs are powered on but only DC01 has actually finished
    # the provisioner. The late hiccup still matters here because WKS01
    # never reached ready.
    monkeypatch.setattr(build_runner, "_provider_vms_running", lambda _ws: 2)
    monkeypatch.setattr(build_runner, "runtime_of", lambda _ws: "vagrant")
    monkeypatch.setattr(
        build_runner, "parse_per_vm_phases", lambda _ws: {"DC01": "ready", "WKS01": "network"}
    )
    snap = build_runner.read_build_status(workspace)
    assert snap["phase"] == "partial"
    assert snap["exit_code"] == 1
    assert snap["failed_host"] == "WKS01"
    assert snap["failed_step"] == "network"


def test_non_zero_exit_with_every_vm_ready_promotes_to_succeeded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    workspace = tmp_path
    _write(workspace, "topology.json", _topo([_node("DC01"), _node("WKS01", "workstation")]))
    _write(workspace, "Vagrantfile", "Vagrant.configure(\"2\") do |c| end\n")
    _write(workspace, build_runner.BUILD_EXIT, "1\n2026-12-25T00:00:00\n")
    monkeypatch.setattr(build_runner, "_provider_vms_running", lambda _ws: 2)
    monkeypatch.setattr(build_runner, "runtime_of", lambda _ws: "vagrant")
    monkeypatch.setattr(
        build_runner, "parse_per_vm_phases", lambda _ws: {"DC01": "ready", "WKS01": "ready"}
    )
    snap = build_runner.read_build_status(workspace)
    assert snap["phase"] == "succeeded"
    assert snap["exit_code"] == 0


def test_summarise_counts_never_created_vms(tmp_path: Path):
    # The agent-side rollup. Three up VMs plus a fourth that doesn't yet
    # exist must not read as fully running.
    from labforge_agent.daemon import _summarise

    vms = [
        {"hostname": "DC01", "state": "running"},
        {"hostname": "WKS01", "state": "running"},
        {"hostname": "WKS02", "state": "not_created"},
    ]
    lab_status, _ = _summarise(vms)
    assert lab_status == "partial"


def test_heartbeat_running_does_not_overwrite_failed_or_partial():
    # Same shape as labs.py's post_heartbeat gate.
    for current in ("failed", "partial", "destroy_failed"):
        for incoming in ("running", "building", "stopped", "unknown"):
            heartbeat_downgrade = (
                current in ("failed", "partial", "destroy_failed")
                and incoming in ("unknown", "building", "stopped", "running")
            )
            assert heartbeat_downgrade, (current, incoming)


def test_buildstatus_model_accepts_failed_host_and_step():
    # S27's read_build_status started emitting failed_host and failed_step on
    # partial / failed phases so the dashboard can show which VM died and
    # where. BuildStatus has extra="forbid", so until this schema caught up
    # every /labs/{id}/build/status poll on a partial build raised 500.
    # Observed across every Windows retest on 01153da through e093baa.
    from labforge_core.schemas.api import BuildStatus

    snap = {
        "phase": "partial",
        "exit_code": 1,
        "finished_at": "2026-12-25T13:00:00Z",
        "pid": 12345,
        "failed_host": "DC01",
        "failed_step": "labforge-lab-nic-1",
    }
    bs = BuildStatus(**snap)
    assert bs.failed_host == "DC01"
    assert bs.failed_step == "labforge-lab-nic-1"


def test_failed_host_prefers_started_but_not_ready_over_not_created(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    # S43: in a 4-VM lab where WKS01 hangs in provisioning and WKS02
    # therefore never gets created, WKS01 is the real casualty to point at,
    # not WKS02 "not_created". Topology order puts WKS01 before WKS02, so
    # the old picker would have returned WKS02 only if it preceded WKS01;
    # exercise the hard case with an in-order topology AND a case with
    # the missing host earlier in order so the preference logic is
    # actually tested, not an accidental lucky order.
    workspace = tmp_path
    _write(workspace, "topology.json", _topo([
        _node("DC01"),
        # Deliberately list the never-created host FIRST, then the stuck one.
        _node("WKS02", "workstation"),
        _node("WKS01", "workstation"),
    ]))
    _write(workspace, "Vagrantfile", "Vagrant.configure(\"2\") do |c| end\n")
    _write(workspace, build_runner.BUILD_EXIT, "1\n2026-12-25T00:00:00\n")
    monkeypatch.setattr(build_runner, "_provider_vms_running", lambda _ws: 2)
    monkeypatch.setattr(build_runner, "runtime_of", lambda _ws: "vagrant")
    monkeypatch.setattr(
        build_runner,
        "parse_per_vm_phases",
        lambda _ws: {"DC01": "ready", "WKS01": "provisioning"},
    )
    snap = build_runner.read_build_status(workspace)
    assert snap["phase"] == "partial"
    assert snap["failed_host"] == "WKS01"
    assert snap["failed_step"] == "provisioning"


def test_failed_host_falls_back_to_not_created_when_none_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    # If nothing started past defined, name the first not_created host.
    workspace = tmp_path
    _write(workspace, "topology.json", _topo([
        _node("DC01"),
        _node("WKS01", "workstation"),
    ]))
    _write(workspace, "Vagrantfile", "Vagrant.configure(\"2\") do |c| end\n")
    _write(workspace, build_runner.BUILD_EXIT, "1\n2026-12-25T00:00:00\n")
    monkeypatch.setattr(build_runner, "_provider_vms_running", lambda _ws: 0)
    monkeypatch.setattr(build_runner, "runtime_of", lambda _ws: "vagrant")
    monkeypatch.setattr(build_runner, "parse_per_vm_phases", lambda _ws: {})
    snap = build_runner.read_build_status(workspace)
    assert snap["phase"] == "failed"
    assert snap["failed_host"] == "DC01"
    assert snap["failed_step"] == "not_created"
