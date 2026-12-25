"""Regression for read_build_status's `partial` promotion.

When the shim writes a non-zero `.build.exit` but at least one of the
workspace's VMs is still alive in the hypervisor, read_build_status
should report ``phase: partial`` rather than ``failed``. We exercise
that by monkey-patching the ``_provider_vms_running`` probe — running
real VBox/VMware in a unit test is out of scope.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from labforge_core.services import build_runner


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    ws.mkdir()
    return ws


def _write_exit(ws: Path, code: int, ts: int = 1779_000_000) -> None:
    (ws / build_runner.BUILD_EXIT).write_text(f"{code}\n{ts}\n", encoding="utf-8")


def test_failed_when_no_vms_alive(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(build_runner, "_provider_vms_running", lambda _: 0)
    _write_exit(workspace, code=1)
    snap = build_runner.read_build_status(workspace)
    assert snap["phase"] == "failed"
    assert snap["exit_code"] == 1


def test_partial_when_vms_alive_after_failure(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # One VM survived even though vagrant exited non-zero — exactly the
    # SSH-timeout-on-last-VM case we hit in real builds.
    monkeypatch.setattr(build_runner, "_provider_vms_running", lambda _: 1)
    _write_exit(workspace, code=1)
    snap = build_runner.read_build_status(workspace)
    assert snap["phase"] == "partial"
    assert snap["exit_code"] == 1


def test_unknown_probe_does_not_promote(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # -1 means "we can't tell" — caller must NOT promote a failure into
    # partial in that case, because that would hide a real failure.
    monkeypatch.setattr(build_runner, "_provider_vms_running", lambda _: -1)
    _write_exit(workspace, code=1)
    snap = build_runner.read_build_status(workspace)
    assert snap["phase"] == "failed"


def test_aborted_overrides_vm_state(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A user-initiated abort should remain `aborted` even if some VMs
    # happened to come up before the stop signal landed.
    monkeypatch.setattr(build_runner, "_provider_vms_running", lambda _: 2)
    _write_exit(workspace, code=-1)
    (workspace / build_runner.BUILD_ABORTED).write_text("2026-01-01T00:00:00", encoding="utf-8")
    snap = build_runner.read_build_status(workspace)
    assert snap["phase"] == "aborted"


def test_succeeded_does_not_consult_probe(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Exit code 0 means everything reported clean — the probe shouldn't
    # be able to overrule that. Patch it to a value that would otherwise
    # downgrade (-1) and confirm the result stays succeeded.
    def _never_called(_: Path) -> int:
        raise AssertionError("probe should not be called for a clean build")

    monkeypatch.setattr(build_runner, "_provider_vms_running", _never_called)
    _write_exit(workspace, code=0)
    snap = build_runner.read_build_status(workspace)
    assert snap["phase"] == "succeeded"


def test_no_machines_dir_returns_minus_one(workspace: Path) -> None:
    # Real call (no monkeypatch) — workspace has no .vagrant dir, so
    # the probe should return -1 without raising.
    assert build_runner._provider_vms_running(workspace) == -1


def test_succeeded_when_every_expected_vm_is_alive(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Regression for a real repro: `siem` hit a transient boot-SSH flake,
    # `vagrant up` exited 1, yet `vmrun list` showed every VM this workspace
    # defines (including siem) genuinely running moments later AND every
    # one of them had already reached the provisioner-complete marker.
    # Reporting "partial" in that case just leaves a stale retry prompt
    # for a lab that's actually fully up — it should read as succeeded.
    hosts = [f"vm{i}" for i in range(5)]
    (workspace / "topology.json").write_text(
        json.dumps(
            {"nodes": [{"type": "host", "config": {"hostname": h}} for h in hosts]}
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(build_runner, "_provider_vms_running", lambda _: 5)
    monkeypatch.setattr(
        build_runner, "parse_per_vm_phases", lambda _: dict.fromkeys(hosts, "ready")
    )
    _write_exit(workspace, code=1)
    snap = build_runner.read_build_status(workspace)
    assert snap["phase"] == "succeeded"


def test_partial_when_some_but_not_all_expected_vms_are_alive(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (workspace / "topology.json").write_text(
        '{"nodes": [{}, {}, {}, {}, {}]}', encoding="utf-8"
    )
    monkeypatch.setattr(build_runner, "_provider_vms_running", lambda _: 3)
    _write_exit(workspace, code=1)
    snap = build_runner.read_build_status(workspace)
    assert snap["phase"] == "partial"


def _docker_ws(ws: Path, monkeypatch: pytest.MonkeyPatch, *, running: int, healthy: int, services: int) -> None:
    from labforge_core.services import docker_runtime

    monkeypatch.setattr(build_runner, "runtime_of", lambda _w: "docker")
    monkeypatch.setattr(build_runner, "_compose_services", lambda _w: [f"s{i}" for i in range(services)])
    monkeypatch.setattr(docker_runtime, "running_count", lambda _w: running)
    monkeypatch.setattr(docker_runtime, "healthy_running_count", lambda _w: healthy)
    _write_exit(ws, code=1)


def test_docker_partial_while_one_container_is_unhealthy(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _docker_ws(workspace, monkeypatch, running=6, healthy=5, services=6)
    assert build_runner.read_build_status(workspace)["phase"] == "partial"


def test_docker_succeeds_once_the_slow_container_turns_healthy(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _docker_ws(workspace, monkeypatch, running=6, healthy=6, services=6)
    assert build_runner.read_build_status(workspace)["phase"] == "succeeded"


def test_docker_failed_when_nothing_is_running(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _docker_ws(workspace, monkeypatch, running=0, healthy=0, services=6)
    assert build_runner.read_build_status(workspace)["phase"] == "failed"


def test_docker_phases_mark_the_unhealthy_machine_failed(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from labforge_core.services import docker_runtime

    (workspace / build_runner.BUILD_LOG).write_text(
        "Container proj-kali-1  Started\nContainer proj-db-1  Started\n", encoding="utf-8"
    )
    _write_exit(workspace, code=1)
    monkeypatch.setattr(build_runner, "runtime_of", lambda _w: "docker")
    monkeypatch.setattr(build_runner, "_compose_services", lambda _w: ["kali", "db"])
    monkeypatch.setattr(docker_runtime, "read_project", lambda _w: "proj")
    monkeypatch.setattr(docker_runtime, "service_health", lambda _w: {"kali": "ready", "db": "failed"})
    phases = build_runner.parse_per_vm_phases(workspace)
    assert phases["db"] == "failed"
    assert phases["kali"] == "ready"


def test_docker_phases_keep_the_log_when_nothing_is_up(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from labforge_core.services import docker_runtime

    (workspace / build_runner.BUILD_LOG).write_text("Container proj-kali-1  Started\n", encoding="utf-8")
    _write_exit(workspace, code=1)
    monkeypatch.setattr(build_runner, "runtime_of", lambda _w: "docker")
    monkeypatch.setattr(build_runner, "_compose_services", lambda _w: ["kali", "db"])
    monkeypatch.setattr(docker_runtime, "read_project", lambda _w: "proj")
    monkeypatch.setattr(docker_runtime, "service_health", lambda _w: {"kali": None, "db": None})
    assert build_runner.parse_per_vm_phases(workspace).get("db") != "failed"


def test_service_health_verdicts(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import json
    import subprocess

    from labforge_core.services import docker_runtime

    rows = [
        {"Service": "ok", "State": "running", "Health": ""},
        {"Service": "slow", "State": "running", "Health": "starting"},
        {"Service": "sick", "State": "running", "Health": "unhealthy"},
        {"Service": "stopped", "State": "exited", "ExitCode": 143},
        {"Service": "crashed", "State": "exited", "ExitCode": 1},
    ]
    monkeypatch.setattr(docker_runtime, "read_project", lambda _w: "proj")
    monkeypatch.setattr(
        docker_runtime, "_run",
        lambda *a, **k: subprocess.CompletedProcess(a, 0, json.dumps(rows), ""),
    )
    assert docker_runtime.service_health(workspace) == {
        "ok": "ready", "slow": None, "sick": "failed", "stopped": None, "crashed": "failed",
    }


def test_docker_unhealthy_machine_is_named_from_the_log_even_when_stopped(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from labforge_core.services import docker_runtime

    (workspace / build_runner.BUILD_LOG).write_text(
        "Container proj-kali-1  Started\n"
        "dependency failed to start: container proj-db-1 is unhealthy\n",
        encoding="utf-8",
    )
    _write_exit(workspace, code=1)
    monkeypatch.setattr(build_runner, "runtime_of", lambda _w: "docker")
    monkeypatch.setattr(build_runner, "_compose_services", lambda _w: ["kali", "db"])
    monkeypatch.setattr(docker_runtime, "read_project", lambda _w: "proj")
    monkeypatch.setattr(docker_runtime, "service_health", lambda _w: {"kali": None, "db": None})
    phases = build_runner.parse_per_vm_phases(workspace)
    assert phases["db"] == "failed"
    assert phases["kali"] != "failed"


def test_docker_exit_code_reads_zero_once_everything_is_healthy(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _docker_ws(workspace, monkeypatch, running=6, healthy=6, services=6)
    snap = build_runner.read_build_status(workspace)
    assert snap["phase"] == "succeeded"
    assert snap["exit_code"] == 0
