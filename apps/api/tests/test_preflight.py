"""Preflight: busy ports are skipped, and every blocker explains itself with a fix."""

from __future__ import annotations

import socket

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from labforge_core.api.routers import host as host_router
from labforge_core.services import compose_generator, docker_runtime, hostenv, preflight
from labforge_core.services.template_loader import get_template

GB = 1024**3
_REAL_KVM_PROBE = preflight.kvm_in_docker


@pytest.fixture
def healthy(monkeypatch):
    monkeypatch.setattr(
        docker_runtime,
        "runtime_status",
        lambda: {
            "docker_available": True,
            "docker_daemon": True,
            "docker_version": "29.0",
            "compose_version": "2.40",
            "compose_supported": True,
            "detail": None,
        },
    )
    monkeypatch.setattr(preflight, "docker_memory_mb", lambda: 16000)
    monkeypatch.setattr(preflight, "kvm_in_docker", lambda: True)
    # Where the engine runs depends on the machine running the tests; pin it.
    monkeypatch.setattr(preflight, "_engine_kind", "linux")
    monkeypatch.setattr(preflight, "docker_disk", lambda: {"path": "D:\\docker", "free_gb": 200.0, "total_gb": 500.0})
    monkeypatch.setattr(preflight, "_labforge_published_ports", lambda: set())
    monkeypatch.setattr(preflight, "host_port_free", lambda p: True)


def _by_id(report):
    return {c["id"]: c for c in report["checks"]}


def _force_os(monkeypatch, *, windows: bool = False, macos: bool = False) -> None:
    """CI runs on Linux; these tests check one specific OS's wording."""
    monkeypatch.setattr(hostenv, "is_windows", lambda: windows)
    monkeypatch.setattr(hostenv, "is_macos", lambda: macos)


def test_busy_port_is_skipped():
    taken: set[int] = set()
    assert compose_generator._pick_host_port(9200, taken, lambda p: p != 9200) == 10200
    assert compose_generator._pick_host_port(9200, taken, lambda p: p != 9200) == 11200


def test_host_port_free_sees_a_listener():
    with socket.socket() as srv:
        srv.bind(("127.0.0.1", 0))
        srv.listen()
        busy = srv.getsockname()[1]
        assert compose_generator.host_port_free(busy) is False
    assert compose_generator.host_port_free(busy) is True


def test_build_moves_a_busy_port_and_says_so():
    topology = get_template("ransomware-intrusion-linux-lab")
    art = compose_generator.render(topology, port_free=lambda p: p != 9200)
    assert any(host_port == 10200 for ports in art.published_ports.values() for host_port, _ in ports)
    assert any("10200" in w for w in art.warnings)
    assert "127.0.0.1:10200:9200" in art.compose_yaml


def test_everything_ok(healthy):
    report = preflight.run(windows_guests=1, memory_needed_mb=6000, ports=[])
    assert report["ready"] is True
    assert {c["status"] for c in report["checks"]} <= {"ok", "warn"}


def test_docker_not_running_says_how_to_start_it(healthy, monkeypatch):
    monkeypatch.setattr(
        docker_runtime,
        "runtime_status",
        lambda: {"docker_available": True, "docker_daemon": False, "detail": "pipe not found", "compose_supported": False},
    )
    check = _by_id(preflight.run(ports=[]))["docker"]
    assert check["status"] == "fail"
    assert "Start Docker Desktop" in check["fix"]


def test_docker_missing(healthy, monkeypatch):
    _force_os(monkeypatch, windows=True)
    monkeypatch.setattr(
        docker_runtime,
        "runtime_status",
        lambda: {"docker_available": False, "docker_daemon": False, "detail": None, "compose_supported": False},
    )
    check = _by_id(preflight.run(ports=[]))["docker"]
    assert check["status"] == "fail" and "Install Docker Desktop" in check["fix"]


def test_docker_missing_on_macos_suggests_brew(healthy, monkeypatch):
    _force_os(monkeypatch, macos=True)
    monkeypatch.setattr(
        docker_runtime,
        "runtime_status",
        lambda: {"docker_available": False, "docker_daemon": False, "detail": None, "compose_supported": False},
    )
    check = _by_id(preflight.run(ports=[]))["docker"]
    assert check["status"] == "fail" and "brew install --cask docker" in check["fix"]


def test_low_docker_memory_gives_the_wslconfig_fix(healthy, monkeypatch):
    _force_os(monkeypatch, windows=True)
    monkeypatch.setattr(preflight, "docker_memory_mb", lambda: 2048)
    check = _by_id(preflight.run(memory_needed_mb=3000, ports=[]))["docker_memory"]
    assert check["status"] == "fail"
    assert ".wslconfig" in check["fix"] and "wsl --shutdown" in check["fix"]


def test_low_docker_memory_on_macos_points_at_settings(healthy, monkeypatch):
    _force_os(monkeypatch, macos=True)
    monkeypatch.setattr(preflight, "docker_memory_mb", lambda: 2048)
    check = _by_id(preflight.run(memory_needed_mb=3000, ports=[]))["docker_memory"]
    assert check["status"] == "fail"
    assert "Settings -> Resources -> Memory" in check["fix"]


def test_tight_docker_memory_is_only_a_warning(healthy, monkeypatch):
    monkeypatch.setattr(preflight, "docker_memory_mb", lambda: 8000)
    assert _by_id(preflight.run(memory_needed_mb=6500, ports=[]))["docker_memory"]["status"] == "warn"


def test_missing_kvm_blocks_windows_guests_only(healthy, monkeypatch):
    monkeypatch.setattr(preflight, "kvm_in_docker", lambda: False)
    assert _by_id(preflight.run(windows_guests=1, ports=[]))["kvm"]["status"] == "fail"
    assert "kvm" not in _by_id(preflight.run(windows_guests=0, ports=[]))


def test_disk_is_measured_where_docker_keeps_its_data(healthy, monkeypatch):
    monkeypatch.setattr(preflight, "docker_disk", lambda: {"path": "F:\\Docker", "free_gb": 12.0, "total_gb": 500.0})
    check = _by_id(preflight.run(windows_guests=1, ports=[]))["disk"]
    assert check["status"] == "fail" and "F:\\Docker" in check["detail"]
    assert "Disk image location" in check["fix"]


def test_busy_ports_are_a_warning_not_a_blocker(healthy, monkeypatch):
    monkeypatch.setattr(preflight, "host_port_free", lambda p: p != 5601)
    report = preflight.run(ports=[9200, 5601])
    assert _by_id(report)["ports"]["status"] == "warn"
    assert report["ready"] is True


def test_ports_published_by_our_own_labs_are_not_conflicts(healthy, monkeypatch):
    monkeypatch.setattr(preflight, "host_port_free", lambda p: False)
    monkeypatch.setattr(preflight, "_labforge_published_ports", lambda: {9200, 5601})
    assert _by_id(preflight.run(ports=[9200, 5601]))["ports"]["status"] == "ok"


def test_blocking_problem_names_the_check(healthy, monkeypatch):
    _force_os(monkeypatch, windows=True)
    monkeypatch.setattr(preflight, "docker_memory_mb", lambda: 2048)
    code, message = preflight.blocking_problem(get_template("ransomware-intrusion-linux-lab"))
    assert code == "preflight_docker_memory"
    assert "wsl --shutdown" in message


def test_blocking_problem_is_none_when_ready(healthy):
    assert preflight.blocking_problem(get_template("ransomware-intrusion-linux-lab")) is None


def test_preflight_route(healthy):
    app = FastAPI()
    app.include_router(host_router.router, prefix="/api/v1")
    body = TestClient(app).get("/api/v1/host/preflight?windows_guests=1&memory_mb=6000").json()
    assert body["ready"] is True
    assert {c["id"] for c in body["checks"]} >= {"docker", "compose", "docker_memory", "kvm", "disk", "ports"}
    assert TestClient(app).get("/api/v1/host/preflight?windows_guests=-1").status_code == 422


class _Proc:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode, self.stdout, self.stderr = returncode, stdout, stderr


def _fake_docker(monkeypatch, *, kvm: _Proc, info: str = "Docker Desktop|5.15.0-microsoft-standard-WSL2"):
    monkeypatch.setattr(docker_runtime, "docker_available", lambda: True)

    def run(cmd, timeout=None):
        if "image" in cmd and "inspect" in cmd:
            return _Proc(0)
        if "info" in cmd:
            return _Proc(0, stdout=info)
        return kvm

    monkeypatch.setattr(docker_runtime, "_run", run)
    preflight.reset_cache()


def test_kvm_probe_failure_keeps_dockers_own_error(monkeypatch):
    err = "docker: Error response from daemon: error gathering device information: stat /dev/kvm: no such file or directory"
    _fake_docker(monkeypatch, kvm=_Proc(125, stderr=err + "\nSee 'docker run --help'."))
    assert preflight.kvm_in_docker() is False
    assert "stat /dev/kvm: no such file" in preflight.kvm_detail()
    preflight.reset_cache()


def test_kvm_probe_other_errors_are_unknown_not_a_fail(monkeypatch):
    _fake_docker(monkeypatch, kvm=_Proc(125, stderr="Unable to find image 'alpine:3' locally\ndial tcp: lookup failed"))
    assert preflight.kvm_in_docker() is None
    assert "Unable to find image" in preflight.kvm_detail()
    preflight.reset_cache()


def test_kvm_probe_success(monkeypatch):
    _fake_docker(monkeypatch, kvm=_Proc(0))
    assert preflight.kvm_in_docker() is True
    assert preflight.kvm_detail() == ""
    preflight.reset_cache()


def test_kvm_advice_follows_the_engine_not_the_api_process(healthy, monkeypatch):
    """The API in a Linux container on a Windows PC must not tell the user to join the kvm group."""
    _force_os(monkeypatch)  # this process looks like Linux
    _fake_docker(monkeypatch, kvm=_Proc(125, stderr="error gathering device information: stat /dev/kvm: no such file"))
    # `healthy` stubbed the probe; put the real one back for this test.
    monkeypatch.setattr(preflight, "kvm_in_docker", _REAL_KVM_PROBE)
    check = _by_id(preflight.run(windows_guests=1, ports=[]))["kvm"]
    assert check["status"] == "fail"
    assert "docker-desktop" in check["fix"] and "modprobe kvm" in check["fix"] and "kvm' group" not in check["fix"]
    assert "stat /dev/kvm" in check["detail"]
    preflight.reset_cache()


def test_engine_host_kind_detection(monkeypatch):
    _force_os(monkeypatch)
    _fake_docker(monkeypatch, kvm=_Proc(0), info="Docker Desktop|6.6.0-linuxkit")
    assert preflight.engine_host_kind() == "macos"
    preflight.reset_cache()
    _fake_docker(monkeypatch, kvm=_Proc(0), info="Ubuntu 24.04|6.8.0-generic")
    assert preflight.engine_host_kind() == "linux"
    preflight.reset_cache()


def test_enable_kvm_reports_success_and_clears_the_cache(monkeypatch):
    seen: list[list[str]] = []

    def run(args, timeout=0):
        seen.append(list(args))
        if args[:2] == ["docker", "info"]:
            return _Proc(0, stdout="Docker Desktop|5.15.0-microsoft-standard-WSL2")
        return _Proc(0, stdout="crw-rw---- 1 root root 10, 232 /dev/kvm")

    monkeypatch.setattr(preflight.docker_runtime, "docker_available", lambda: True)
    monkeypatch.setattr(preflight.docker_runtime, "_run", run)
    preflight.reset_cache()
    out = preflight.enable_kvm()
    assert out["ok"] is True
    assert any("--privileged" in a and "nsenter" in a for a in seen)
    preflight.reset_cache()


def test_enable_kvm_failure_and_route(monkeypatch):
    monkeypatch.setattr(preflight.docker_runtime, "docker_available", lambda: True)
    monkeypatch.setattr(
        preflight.docker_runtime,
        "_run",
        lambda args, timeout=0: _Proc(0, stdout="Docker Desktop|x-microsoft-WSL2")
        if args[:2] == ["docker", "info"]
        else _Proc(1, stderr="modprobe: module kvm not found"),
    )
    preflight.reset_cache()
    out = preflight.enable_kvm()
    assert out["ok"] is False and "not found" in out["detail"]
    preflight.reset_cache()


def test_kvm_probe_permission_denied_is_a_fail(monkeypatch):
    _fake_docker(monkeypatch, kvm=_Proc(125, stderr="docker: open /dev/kvm: permission denied."))
    assert preflight.kvm_in_docker() is False
    assert "permission denied" in preflight.kvm_detail()
    preflight.reset_cache()


def test_macos_gets_vmware_or_utm_advice_not_a_kvm_error(healthy, monkeypatch):
    _fake_docker(monkeypatch, kvm=_Proc(125, stderr="no such file"), info="Docker Desktop|6.6.0-linuxkit")
    preflight.reset_cache()
    check = _by_id(preflight.run(windows_guests=1))["windows_mac"]
    assert check["status"] == "fail"  # Windows guests still cannot run in Docker on a Mac
    assert "VMware Fusion" in check["fix"] and "UTM" in check["fix"]
    assert "kvm" not in check["title"].lower()
    assert "kvm" not in _by_id(preflight.run(windows_guests=1))
    preflight.reset_cache()


def test_macos_linux_only_labs_see_nothing(healthy, monkeypatch):
    _fake_docker(monkeypatch, kvm=_Proc(125, stderr="no such file"), info="Docker Desktop|6.6.0-linuxkit")
    preflight.reset_cache()
    ids = _by_id(preflight.run(windows_guests=0))
    assert "windows_mac" not in ids and "kvm" not in ids
    preflight.reset_cache()


def test_enable_kvm_on_macos_points_at_fusion_and_utm(monkeypatch):
    _fake_docker(monkeypatch, kvm=_Proc(0), info="Docker Desktop|6.6.0-linuxkit")
    preflight.reset_cache()
    out = preflight.enable_kvm()
    assert out["ok"] is False and "VMware Fusion" in out["detail"] and "UTM" in out["detail"]
    preflight.reset_cache()
