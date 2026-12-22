"""Which lab providers really work on this computer, and why the others do not.

The Launch dialog and the System check use this so nobody has to find out by launching.
"""

from __future__ import annotations

from typing import Any

from labforge_schema import Provider

from labforge_core.services import docker_runtime, hostenv
from labforge_core.services.hostenv import is_windows

NAMES = {
    "docker": "Docker",
    "virtualbox": "VirtualBox",
    "vmware": "VMware Workstation",
    "libvirt": "libvirt (KVM)",
}

# What to do for each blocking code. Commands are the ones a person would paste.
FIXES: dict[str, str] = {
    "vagrant_missing": "Install Vagrant 2.4 or newer from developer.hashicorp.com/vagrant, then check again.",
    "virtualbox_missing": "Install VirtualBox 7.0 or newer from virtualbox.org, then check again.",
    "vmware_missing": "Install VMware Workstation (or Fusion on a Mac), then check again.",
    "vmware_plugin_missing": "vagrant plugin install vagrant-vmware-desktop",
    "vmware_utility_down": (
        "Get-Service VagrantVMware" if is_windows()
        else "sudo launchctl list | grep vagrant" if hostenv.is_macos()
        else "sudo systemctl status vagrant-vmware-utility"
    ),
    "libvirt_unsupported_host": "Use Docker or VirtualBox on this computer. libvirt only runs on a Linux host.",
}


def _docker() -> dict[str, Any]:
    status = docker_runtime.runtime_status()
    if not status.get("docker_available"):
        return {"usable": False, "code": "docker_missing", "reason": "Docker is not installed.",
                "fix": "Install Docker Desktop, start it, then check again."}
    if not status.get("docker_daemon"):
        return {"usable": False, "code": "docker_stopped",
                "reason": "Docker is installed, but its engine is not answering.",
                "fix": "Start Docker Desktop and wait until it says the engine is running, then check again."}
    return {"usable": True, "code": None, "reason": None, "fix": None}


def providers() -> list[dict[str, Any]]:
    """One row per provider: ``{id, name, usable, code, reason, fix, recommended}``."""
    vm_status = hostenv.vm_runtime_status()
    rows: list[dict[str, Any]] = []
    for pid in ("docker", "virtualbox", "vmware", "libvirt"):
        if pid == "libvirt" and (is_windows() or hostenv.is_macos()):
            continue
        if pid == "docker":
            info = _docker()
        else:
            problem = hostenv.provider_problem(Provider(pid), vm_status)
            info = ({"usable": True, "code": None, "reason": None, "fix": None} if problem is None else
                    {"usable": False, "code": problem[0], "reason": problem[1], "fix": FIXES.get(problem[0])})
        rows.append({"id": pid, "name": NAMES[pid], **info, "recommended": False})
    usable = [r for r in rows if r["usable"]]
    # Docker first: it is lighter and needs no VM tooling. Otherwise the first VM provider that works.
    if usable:
        usable[0]["recommended"] = True
    return rows
