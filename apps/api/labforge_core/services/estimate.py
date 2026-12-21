"""Rough size, memory and time for a lab before it is launched.

These are planning figures from the operating system and the way the machine runs, not a
measurement: they ignore what is already downloaded, and the host figures are this computer's totals.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from labforge_schema import LabConfig

from labforge_core.services import hostenv
from labforge_core.services.docker_roles import parse_role

# (download GB, disk GB, minutes) per machine.
_VM_WINDOWS = (6.0, 40.0, 25.0)
_VM_LINUX = (1.0, 8.0, 5.0)
_DOCKER_WINDOWS = (6.0, 40.0, 40.0)
_DOCKER = (0.4, 1.0, 1.0)
# A Windows machine that starts from a saved golden disk downloads nothing and skips the install.
_GOLDEN = (0.0, 40.0, 3.0)
GOLDEN_ROLE = "golden-image"
# Machine operating system -> the Windows base a golden image is recorded against.
_OS_TO_BASE = {
    "windows_10": "windows-10",
    "windows_11": "windows-11",
    "windows_server_2019": "windows-2019",
    "windows_server_2022": "windows-2022",
}


def golden_name(roles: list[str]) -> str | None:
    """The golden image a machine starts from, if it has the role."""
    for r in roles:
        name, version = parse_role(r)
        if name == GOLDEN_ROLE and version:
            return version
    return None


def _figures(os_name: str, docker: bool) -> tuple[float, float, float]:
    windows = os_name.startswith("windows")
    if docker:
        return _DOCKER_WINDOWS if windows else _DOCKER
    return _VM_WINDOWS if windows else _VM_LINUX


def estimate(
    topology: LabConfig,
    workspace_root: Path,
    *,
    ram_total_mb: int | None = None,
    disk_free_gb: float | None = None,
    goldens: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """``goldens`` are the ready golden images on this computer, as ``{name, os}`` (os is a Windows base id)."""
    docker = topology.provider.value == "docker"
    rows = []
    for n in topology.nodes:
        if n.type.value == "internet":
            continue
        golden = golden_name(n.config.roles) if docker and n.config.os.value.startswith("windows") else None
        dl, disk, mins = _GOLDEN if golden else _figures(n.config.os.value, docker)
        rows.append({"hostname": n.config.hostname, "os": n.config.os.value, "ram_mb": n.config.memory_mb,
                     "download_gb": dl, "disk_gb": disk, "minutes": mins, "golden": golden})
    # For each Windows version that has a golden image: the image to use and the machines it would speed up.
    options: list[dict[str, Any]] = []
    for g in goldens or []:
        hosts = [n.config.hostname for n in topology.nodes
                 if docker and _OS_TO_BASE.get(n.config.os.value) == g.get("os")]
        if hosts:
            options.append({"name": g["name"], "os": g["os"], "machines": hosts})
    # Machines start together on a Docker lab and one after another on a VM lab, so time adds up less for Docker.
    total_min = max((r["minutes"] for r in rows), default=0.0) + 0.3 * len(rows) if docker else sum(r["minutes"] for r in rows)
    ram = sum(r["ram_mb"] for r in rows)
    disk = round(sum(r["disk_gb"] for r in rows), 1)
    if ram_total_mb is None:
        ram_total_mb = hostenv.host_memory_mb()
    if disk_free_gb is None:
        probe = workspace_root
        while not probe.exists() and probe != probe.parent:
            probe = probe.parent
        try:
            disk_free_gb = shutil.disk_usage(probe).free / 1024**3
        except OSError:
            disk_free_gb = None
    over_ram = bool(ram_total_mb and ram > ram_total_mb * 0.75)
    over_disk = bool(disk_free_gb is not None and disk > disk_free_gb)
    suggestions: list[str] = []
    if over_ram or over_disk:
        if any(r["os"].startswith("windows") for r in rows):
            suggestions.append("Start Windows machines from a golden image")
        biggest = max(rows, key=lambda r: r["ram_mb"], default=None)
        if biggest:
            suggestions.append(f"Lower the memory of {biggest['hostname']} or remove a machine")
    return {
        "machines": rows,
        "download_gb": round(sum(r["download_gb"] for r in rows), 1),
        "disk_gb": disk,
        "ram_mb": ram,
        "minutes": round(total_min),
        "host": {"ram_total_mb": ram_total_mb, "disk_free_gb": None if disk_free_gb is None else round(disk_free_gb, 1)},
        "over_capacity": over_ram or over_disk,
        "over_ram": over_ram,
        "over_disk": over_disk,
        "suggestions": suggestions,
        "cache_checked": False,
        "golden_options": options,
        "golden_in_use": any(r["golden"] for r in rows),
    }
