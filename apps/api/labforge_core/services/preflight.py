"""Plain-words readiness checks for running Docker labs on this computer.

Every check returns ``{id, status, title, detail, fix}``. ``status`` is ``ok``, ``warn`` (the
lab will probably run but something is tight) or ``fail`` (a build would fail). ``fix`` is the
exact thing to do, so the UI can show it before the user presses Build.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

import psutil

from labforge_core.services import docker_runtime, hostenv, workspace
from labforge_core.services.compose_generator import host_port_free


def _os_pick(windows: str, macos: str, linux: str) -> str:
    """Pick the fix text for whatever host this actually is."""
    if hostenv.is_windows():
        return windows
    if hostenv.is_macos():
        return macos
    return linux

GB = 1024**3
# Windows guests: the installer ISO plus a sparse system disk that grows as the guest is used.
WINDOWS_DISK_GB = 40
LAB_DISK_GB = 8
# Lowest Docker memory at which the bundled Elastic lab (about 3 GB of limits plus Docker itself) runs.
MIN_DOCKER_MB = 4096
DEFAULT_PORTS = {9200: "Elasticsearch", 5601: "Kibana", 8006: "Windows guest web console", 3389: "Windows guest RDP"}

_KVM_TTL = 300.0
_kvm_cache: tuple[float, bool | None] | None = None
_kvm_detail = ""
_engine_kind: str | None = None


def docker_memory_mb() -> int | None:
    """Memory the Docker engine can hand to containers (the Docker Desktop VM limit)."""
    if not docker_runtime.docker_available():
        return None
    try:
        proc = docker_runtime._run(["docker", "info", "--format", "{{.MemTotal}}"], timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    try:
        return int(proc.stdout.strip()) // (1024 * 1024)
    except ValueError:
        return None


def _first_line(text: str) -> str:
    for line in (text or "").splitlines():
        if line.strip():
            return line.strip()[:300]
    return ""


def kvm_detail() -> str:
    """What Docker said the last time /dev/kvm was probed (empty when it worked or was not tried)."""
    return _kvm_detail


def kvm_in_docker() -> bool | None:
    """True when a container can open /dev/kvm, False when it cannot, None if unknown."""
    global _kvm_cache, _kvm_detail
    now = time.monotonic()
    if _kvm_cache is not None and now - _kvm_cache[0] < _KVM_TTL:
        return _kvm_cache[1]
    result: bool | None = None
    detail = ""
    if docker_runtime.docker_available():
        try:
            image = "alpine:3"
            have = docker_runtime._run(["docker", "image", "inspect", image], timeout=10)
            if have.returncode != 0:
                docker_runtime._run(["docker", "pull", "-q", image], timeout=120)
            probe_name = f"labforge-kvm-probe-{os.getpid()}"
            try:
                proc = docker_runtime._run(
                    ["docker", "run", "--rm", "--name", probe_name, "--device", "/dev/kvm", image, "true"], timeout=60
                )
            finally:
                # When the device is missing, Docker can fail after creating the container and --rm
                # never fires (seen on Docker Desktop for Windows). Remove it by name, always.
                with contextlib.suppress(OSError, subprocess.TimeoutExpired):
                    docker_runtime._run(["docker", "rm", "-f", probe_name], timeout=20)
            err = (proc.stderr or "").lower()
            if proc.returncode == 0:
                result = True
            elif "no such file" in err or "error gathering device information" in err:
                # The engine has no /dev/kvm at all.
                result = False
                detail = _first_line(proc.stderr)
            elif "permission denied" in err and "/dev/kvm" in err:
                # The device exists but the engine may not open it: still not usable for Windows guests.
                result = False
                detail = _first_line(proc.stderr)
            else:
                # Pull or network trouble, a daemon error, anything else: we do not know.
                detail = _first_line(proc.stderr)
        except (OSError, subprocess.TimeoutExpired):
            result = None
    _kvm_cache = (now, result)
    _kvm_detail = detail
    return result


def engine_host_kind() -> str:
    """Where the Docker engine really runs: ``windows`` (Docker Desktop on WSL2), ``macos`` or ``linux``.

    Asked of the engine, not of this process, because the API itself may be running in a Linux
    container on a Windows or macOS computer.
    """
    global _engine_kind
    if _engine_kind is not None:
        return _engine_kind
    kind = "linux"
    if docker_runtime.docker_available():
        try:
            proc = docker_runtime._run(
                ["docker", "info", "--format", "{{.OperatingSystem}}|{{.KernelVersion}}"], timeout=10
            )
        except (OSError, subprocess.TimeoutExpired):
            return "windows" if hostenv.is_windows() else ("macos" if hostenv.is_macos() else "linux")
        if proc.returncode == 0:
            text = proc.stdout.strip().lower()
            if "docker desktop" in text:
                kind = "windows" if ("microsoft" in text or "wsl" in text) else "macos"
    if kind == "linux":
        # The engine looks like a plain Linux one; trust this process if it is not Linux itself.
        if hostenv.is_windows():
            kind = "windows"
        elif hostenv.is_macos():
            kind = "macos"
    _engine_kind = kind
    return kind


KVM_ENABLE_CMD = (
    'docker run --rm --privileged --pid=host alpine:3 nsenter -t 1 -m -u -n -i sh -c '
    '"modprobe kvm; modprobe kvm_intel || modprobe kvm_amd; ls -l /dev/kvm"'
)
KVM_FIX_WINDOWS = (
    "This is checked inside Docker Desktop's own Linux VM, not in Windows, so the BIOS setting is rarely the cause. "
    "The usual reason is that the KVM kernel modules are not loaded there. Press 'Try to enable KVM', or run this in "
    f"PowerShell: {KVM_ENABLE_CMD} then press Re-check. Some WSL kernels ship KVM as loadable modules that nothing loads. To make it stick, add "
    "[boot] and command = \"modprobe kvm; modprobe kvm_intel\" to /etc/wsl.conf inside docker-desktop; a Docker Desktop "
    "update can reset that file. If the modules do not exist, turn on the Virtual Machine Platform Windows feature, "
    "set nestedVirtualization=true in %UserProfile%\\.wslconfig (Windows 11), run 'wsl --shutdown' and restart "
    "Docker Desktop. Labs with Linux machines only (like the ransomware hunt) do not need this."
)
MAC_WINDOWS_DETAIL = (
    "Docker Desktop on a Mac has no /dev/kvm, so Windows machines cannot run inside Docker here. "
    "This is a limit of macOS, not a problem with your setup."
)
MAC_WINDOWS_FIX = (
    "Run Windows machines in a real hypervisor instead: VMware Fusion (set the lab's provider to VMware; on "
    "Apple Silicon it needs ARM64 boxes, which today means Linux guests) or UTM (create the Windows VM in UTM "
    "yourself and join it to the lab network). Labs with Linux machines only (like the ransomware hunt) run in "
    "Docker on a Mac as normal."
)
KVM_FIX_MACOS = MAC_WINDOWS_FIX
KVM_FIX_LINUX = (
    "Turn on virtualization in the BIOS/UEFI and make sure your user is in the 'kvm' group "
    "(sudo usermod -aG kvm $USER, then log out and back in). Labs with Linux machines only "
    "(like the ransomware hunt) do not need this."
)


def enable_kvm() -> dict[str, Any]:
    """Load the KVM kernel modules inside Docker Desktop's VM (only ever on the user's request).

    Runs one short privileged container that enters the VM's namespaces; nothing is installed and
    the change lasts until Docker Desktop restarts.
    """
    if not docker_runtime.docker_available():
        return {"ok": False, "detail": "Docker is not running."}
    if engine_host_kind() == "macos":
        return {"ok": False, "detail": "Docker Desktop on a Mac cannot provide /dev/kvm. " + MAC_WINDOWS_FIX}
    if engine_host_kind() == "linux":
        return {"ok": False, "detail": "This is a native Linux engine; load KVM on the host (sudo modprobe kvm_intel or kvm_amd)."}
    try:
        proc = docker_runtime._run(
            ["docker", "run", "--rm", "--privileged", "--pid=host", "alpine:3", "nsenter", "-t", "1", "-m", "-u", "-n", "-i",
             "sh", "-c", "modprobe kvm; modprobe kvm_intel || modprobe kvm_amd; ls -l /dev/kvm"],
            timeout=120,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "detail": f"Could not run the command: {exc}"}
    reset_cache()
    out = (proc.stdout or "") + (proc.stderr or "")
    ok = proc.returncode == 0 and "/dev/kvm" in out and "no such file" not in out.lower()
    detail = _first_line(proc.stdout if ok else (proc.stderr or proc.stdout))
    return {"ok": ok, "detail": detail or ("KVM is ready." if ok else "The KVM modules could not be loaded in Docker Desktop's VM.")}


def kvm_fix() -> str:
    return {"windows": KVM_FIX_WINDOWS, "macos": KVM_FIX_MACOS}.get(engine_host_kind(), KVM_FIX_LINUX)


def _labforge_published_ports() -> set[int]:
    """Host ports already published by running LabForge labs (not a conflict for the next check)."""
    if not docker_runtime.docker_available():
        return set()
    try:
        proc = docker_runtime._run(
            ["docker", "ps", "--filter", "label=labforge.managed=true", "--format", "{{.Ports}}"], timeout=10
        )
    except (OSError, subprocess.TimeoutExpired):
        return set()
    found: set[int] = set()
    for chunk in proc.stdout.replace("\n", ",").split(","):
        # 127.0.0.1:9200->9200/tcp
        if "->" in chunk and ":" in chunk.split("->")[0]:
            tail = chunk.split("->")[0].rsplit(":", 1)[-1].strip()
            if tail.isdigit():
                found.add(int(tail))
    return found


def docker_data_dir() -> Path | None:
    """Folder on this computer that holds Docker's images and volumes (None if unknown)."""
    if hostenv.is_windows():
        import json
        import os

        for name in ("settings-store.json", "settings.json"):
            cfg = Path(os.environ.get("APPDATA", "")) / "Docker" / name
            try:
                data = json.loads(cfg.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            custom = data.get("CustomWslDistroDir") or data.get("customWslDistroDir")
            if custom and Path(custom).exists():
                return Path(custom)
        default = Path(os.environ.get("LOCALAPPDATA", "")) / "Docker" / "wsl"
        return default if default.exists() else None
    # Native Linux Docker: the engine's own DockerRootDir is a real folder on this computer, and it
    # may have been moved off /var/lib/docker to a bigger drive. On macOS it is inside Docker's VM,
    # so it does not exist here and the fallbacks below apply.
    reported = docker_root_dir()
    candidates = ([Path(reported)] if reported else []) + [Path("/var/lib/docker"), Path("/var/lib")]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def docker_root_dir() -> str | None:
    """Docker's own data root as the engine sees it (a path inside the Docker Desktop VM on Windows)."""
    try:
        proc = docker_runtime._run(["docker", "info", "--format", "{{.DockerRootDir}}"], timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return proc.stdout.strip() or None if proc.returncode == 0 else None


def docker_disk() -> dict[str, Any]:
    """Free space where Docker keeps images and volumes. This, not the workspace folder, fills up."""
    target = docker_data_dir()
    if target is None:
        return {"path": None, "free_gb": None, "total_gb": None}
    try:
        usage = shutil.disk_usage(str(target))
    except OSError:
        return {"path": str(target), "free_gb": None, "total_gb": None}
    return {"path": str(target), "free_gb": round(usage.free / GB, 2), "total_gb": round(usage.total / GB, 2)}


def reset_cache() -> None:
    global _kvm_cache, _kvm_detail, _engine_kind
    _kvm_cache = None
    _kvm_detail = ""
    _engine_kind = None


def _check(id_: str, status: str, title: str, detail: str, fix: str | None = None) -> dict[str, Any]:
    return {"id": id_, "status": status, "title": title, "detail": detail, "fix": fix}


def run(*, windows_guests: int = 0, memory_needed_mb: int | None = None, ports: list[int] | None = None) -> dict[str, Any]:
    """Run every check. ``windows_guests`` and ``memory_needed_mb`` describe the lab about to be built."""
    checks: list[dict[str, Any]] = []
    status = docker_runtime.runtime_status()

    if not status["docker_available"]:
        checks.append(
            _check(
                "docker",
                "fail",
                "Docker is not installed",
                "The docker command was not found.",
                _os_pick(
                    "Install Docker Desktop (winget install Docker.DockerDesktop), start it, then press Re-check.",
                    "Install Docker Desktop (brew install --cask docker), start it, then press Re-check.",
                    "Install Docker Engine for your distro (docs.docker.com/engine/install), start it, then press Re-check.",
                ),
            )
        )
    elif not status["docker_daemon"]:
        checks.append(
            _check(
                "docker",
                "fail",
                "Docker is not running",
                str(status["detail"] or "The Docker engine does not answer."),
                "Start Docker Desktop and wait until it says Engine running, then press Re-check.",
            )
        )
    else:
        checks.append(_check("docker", "ok", "Docker is running", f"Docker {status['docker_version']}"))
        if not status["compose_supported"]:
            checks.append(
                _check(
                    "compose",
                    "fail",
                    "Docker Compose is missing or too old",
                    f"Found {status['compose_version'] or 'none'}, need {'.'.join(map(str, docker_runtime.MIN_COMPOSE))} or newer.",
                    "Update Docker Desktop to the latest version.",
                )
            )
        else:
            checks.append(_check("compose", "ok", "Docker Compose is ready", f"Compose {status['compose_version']}"))

        dmem = docker_memory_mb()
        need = memory_needed_mb or 0
        if dmem is not None:
            host_mb = hostenv.host_memory_mb()
            # Enough for this lab plus 2 GB of headroom, never more than three quarters of the computer.
            wanted_gb = -(-(need + 2048) // 1024) if need else 8
            cap_gb = max(4, int((host_mb or 16384) * 0.75) // 1024)
            suggest = max(8, min(wanted_gb, cap_gb))
            fix = _os_pick(
                f"Docker Desktop is limited to {dmem // 1024} GB. Create %UserProfile%\\.wslconfig containing "
                f"[wsl2] and memory={suggest}GB, run 'wsl --shutdown', then start Docker Desktop again.",
                f"Docker Desktop is limited to {dmem // 1024} GB. Open Docker Desktop -> Settings -> Resources "
                f"-> Memory, raise it to {suggest} GB, then restart Docker Desktop.",
                f"Docker is limited to {dmem // 1024} GB. Raise the memory limit in Docker Desktop for Linux's "
                f"Resources settings, or your daemon's cgroup/service limits, to about {suggest} GB.",
            )
            if dmem < MIN_DOCKER_MB or (need and need > dmem * 0.9):
                checks.append(
                    _check(
                        "docker_memory",
                        "fail",
                        "Docker has too little memory for this lab",
                        f"Docker can use {dmem} MB; the lab asks for {need} MB." if need else f"Docker can use {dmem} MB.",
                        fix,
                    )
                )
            elif need and need > dmem * 0.7:
                checks.append(
                    _check(
                        "docker_memory",
                        "warn",
                        "Docker memory is tight",
                        f"Docker can use {dmem} MB; the lab asks for {need} MB. It may be slow or get killed.",
                        fix,
                    )
                )
            else:
                checks.append(_check("docker_memory", "ok", "Docker has enough memory", f"Docker can use {dmem // 1024} GB"))

        if windows_guests and engine_host_kind() == "macos":
            # No probe: Docker Desktop on a Mac never has /dev/kvm. Say what to use instead.
            checks.append(
                _check("windows_mac", "fail", "Windows machines need VMware Fusion or UTM on a Mac", MAC_WINDOWS_DETAIL, MAC_WINDOWS_FIX)
            )
        elif windows_guests:
            kvm = kvm_in_docker()
            if kvm is False:
                why = kvm_detail()
                checks.append(
                    _check(
                        "kvm",
                        "fail",
                        "Windows guests cannot start: no /dev/kvm in Docker",
                        "A container could not open /dev/kvm, so Windows would run without hardware acceleration or not at all."
                        + (f" Docker said: {why}" if why else ""),
                        kvm_fix(),
                    )
                )
            elif kvm is None:
                why = kvm_detail()
                checks.append(
                    _check(
                        "kvm",
                        "warn",
                        "Could not check /dev/kvm",
                        "The KVM test did not finish." + (f" Docker said: {why}" if why else ""),
                        "Press Re-check.",
                    )
                )
            else:
                checks.append(_check("kvm", "ok", "Windows guests can use KVM", "/dev/kvm is available inside Docker"))

    # Memory on the computer itself.
    try:
        vm = psutil.virtual_memory()
        free_mb = int(vm.available / (1024 * 1024))
        need = memory_needed_mb or 0
        if need and free_mb < need + 2048:
            checks.append(
                _check(
                    "host_memory",
                    "warn",
                    "This computer is short on free memory",
                    f"{free_mb} MB free, the lab needs about {need} MB plus room for Windows.",
                    "Close large programs (browsers, IDEs, VMs) before building.",
                )
            )
        else:
            checks.append(_check("host_memory", "ok", "Enough free memory on this computer", f"{free_mb // 1024} GB free"))
    except Exception:
        pass

    ws = workspace.status()
    if ws["state"] != "ok":
        checks.append(_check("workspace", "fail", "The workspace folder is not available", ws["error"] or "",
                             "Choose a folder in Settings, General, Workspace location."))

    # Disk where Docker keeps images and volumes (Windows guests grow a disk image here).
    dd = docker_disk()
    root = workspace.root()
    target = root
    while not target.exists() and target != target.parent:
        target = target.parent
    free_gb = dd["free_gb"] if dd["free_gb"] is not None else shutil.disk_usage(str(target)).free / GB
    where = dd["path"] or str(target)
    need_gb = WINDOWS_DISK_GB if windows_guests else LAB_DISK_GB
    fix = (
        f"Free up space on the drive that holds Docker's data ({Path(where).anchor or where}), or move Docker's disk image to "
        "a bigger drive: Docker Desktop, Settings, Resources, Advanced, Disk image location."
    )
    if free_gb < need_gb:
        checks.append(_check("disk", "fail", "Not enough disk space for Docker", f"{free_gb:.0f} GB free at {where}, the lab needs about {need_gb} GB.", fix))
    elif free_gb < need_gb * 1.5:
        checks.append(_check("disk", "warn", "Disk space is tight", f"{free_gb:.0f} GB free at {where}, the lab needs about {need_gb} GB.", fix))
    else:
        checks.append(_check("disk", "ok", "Enough disk space for Docker", f"{free_gb:.0f} GB free at {where}"))

    workspace_free = shutil.disk_usage(str(target)).free / GB
    if workspace_free < 1:
        checks.append(
            _check(
                "workspace_disk",
                "fail",
                "No room for lab files",
                f"{workspace_free:.1f} GB free where LabForge keeps lab folders ({target}).",
                "Free up space there, or choose a folder on a bigger drive in Settings, General, Workspace location.",
            )
        )

    ours = _labforge_published_ports()
    busy = [p for p in (ports or list(DEFAULT_PORTS)) if p not in ours and not host_port_free(p)]
    if busy:
        checks.append(
            _check(
                "ports",
                "warn",
                "Some ports are already in use",
                ", ".join(f"{p} ({DEFAULT_PORTS.get(p, 'lab service')})" for p in busy)
                + ". LabForge will publish the lab on the next free port instead.",
                "Nothing to do, or stop the program using the port if you need the standard address.",
            )
        )
    else:
        checks.append(_check("ports", "ok", "Lab ports are free", ", ".join(str(p) for p in (ports or DEFAULT_PORTS))))

    rank = {"ok": 0, "warn": 1, "fail": 2}
    worst = max((c["status"] for c in checks), key=lambda s: rank[s], default="ok")
    return {"status": worst, "ready": worst != "fail", "checks": checks}


def _vm_max_map_count() -> int | None:
    """Current ``vm.max_map_count`` on Linux; None elsewhere or if unreadable."""
    if not hostenv.is_linux():
        return None
    try:
        return int(Path("/proc/sys/vm/max_map_count").read_text().strip())
    except Exception:
        return None


def _lab_uses_wazuh_indexer(topology: Any) -> bool:
    from labforge_core.services.docker_roles import parse_role

    for node in topology.nodes:
        for raw in (getattr(node.config, "roles", None) or ()):
            name, _ = parse_role(raw)
            if name == "wazuh-indexer":
                return True
    return False


def blocking_problem(topology: Any) -> tuple[str, str] | None:
    """``(code, message)`` when this particular lab cannot run here, else ``None``.

    Only memory, KVM and disk block a build; ports are moved automatically and the rest warn.
    """
    from labforge_core.services.compose_generator import (
        WINDOWS_MIN_RAM_MB,
        custom_iso_path,
        custom_iso_problem,
        is_windows_guest,
    )

    for n in topology.nodes:
        iso = custom_iso_path(n)
        if iso is not None and is_windows_guest(n):
            why = custom_iso_problem(iso)
            if why:
                return "custom_iso_missing", f"{n.config.hostname}: {why} Nothing was built."

    if _lab_uses_wazuh_indexer(topology):
        current = _vm_max_map_count()
        if current is not None and current < 262144:
            return (
                "vm_max_map_count_low",
                "Linux kernel setting vm.max_map_count is "
                f"{current}, below the 262144 the Wazuh indexer needs. Without this it "
                "exits with code 78 before the lab starts. Fix: "
                "sudo sysctl -w vm.max_map_count=262144"
            )
    windows = sum(1 for n in topology.nodes if is_windows_guest(n))
    need = sum(
        max(n.config.memory_mb, WINDOWS_MIN_RAM_MB) if is_windows_guest(n) else n.config.memory_mb
        for n in topology.nodes
    )
    report = run(windows_guests=windows, memory_needed_mb=need, ports=[])
    for check in report["checks"]:
        if check["status"] == "fail" and check["id"] in {"docker_memory", "kvm", "windows_mac", "disk", "workspace_disk", "workspace"}:
            return f"preflight_{check['id']}", f"{check['title']}. {check['detail']} {check['fix'] or ''}".strip()
    return None


if __name__ == "__main__":  # python -m labforge_core.services.preflight [--windows]
    import sys

    report = run(windows_guests=1 if "--windows" in sys.argv else 0)
    for c in report["checks"]:
        print(f"[{c['status'].upper():4}] {c['title']}: {c['detail']}")
        if c["fix"] and c["status"] != "ok":
            print(f"       fix: {c['fix']}")
    print("READY" if report["ready"] else "NOT READY")
    raise SystemExit(0 if report["ready"] else 1)
