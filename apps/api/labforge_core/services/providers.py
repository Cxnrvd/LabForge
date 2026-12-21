"""Where labs run: which providers are on this computer, and a quick check that each works.

VirtualBox, VMware, libvirt and Docker are local tools. Proxmox, AWS, Azure and Kubernetes would
need LabForge to reach another computer or a cloud account; that is not built, so they are listed
as such.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from typing import Any

from labforge_core.services import hostenv

LOCAL = ("virtualbox", "vmware", "libvirt", "docker")
REMOTE = ("proxmox", "aws", "azure", "kubevirt")
NAMES = {
    "virtualbox": "VirtualBox", "vmware": "VMware", "libvirt": "libvirt", "docker": "Docker",
    "proxmox": "Proxmox", "aws": "AWS", "azure": "Azure", "kubevirt": "Kubernetes (KubeVirt)",
}


def _run(args: list[str], timeout: float = 15) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        return None


def _version_virtualbox() -> str | None:
    return hostenv.virtualbox_version()


def _version_vmware() -> str | None:
    vmrun = hostenv.vmrun_path()
    if not vmrun:
        return None
    proc = _run([vmrun], timeout=10)
    text = ((proc.stdout or "") + (proc.stderr or "")) if proc else ""
    m = re.search(r"vmrun version ([\d.]+)", text)
    return m.group(1) if m else "installed"


def _version_libvirt() -> str | None:
    if not shutil.which("virsh"):
        return None
    proc = _run(["virsh", "--version"], timeout=10)
    return proc.stdout.strip() if proc and proc.returncode == 0 and proc.stdout.strip() else None


def _version_docker() -> str | None:
    if not shutil.which("docker"):
        return None
    proc = _run(["docker", "version", "--format", "{{.Server.Version}}"], timeout=15)
    if proc and proc.returncode == 0 and proc.stdout.strip():
        return proc.stdout.strip()
    proc = _run(["docker", "--version"], timeout=10)
    m = re.search(r"(\d+\.\d+(?:\.\d+)?)", proc.stdout) if proc and proc.returncode == 0 else None
    return m.group(1) if m else None


_VERSIONS = {
    "virtualbox": _version_virtualbox, "vmware": _version_vmware, "libvirt": _version_libvirt, "docker": _version_docker,
}


def list_providers() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for pid in LOCAL:
        version = _VERSIONS[pid]()
        out.append({"id": pid, "name": NAMES[pid], "kind": "local", "status": "installed" if version else "not_found",
                    "version": version or ""})
    for pid in REMOTE:
        out.append({"id": pid, "name": NAMES[pid], "kind": "remote", "status": "not_built", "version": ""})
    return out


def test_connection(provider: str) -> dict[str, Any]:
    """Run one harmless command against the provider and say what came back."""
    if provider in REMOTE:
        return {"id": provider, "ok": False, "message": "Not built. LabForge does not connect to other computers or cloud accounts."}
    if provider not in LOCAL:
        raise KeyError(provider)
    commands: dict[str, list[str] | None] = {
        "virtualbox": [*hostenv.vboxmanage_command(), "list", "vms"] if _version_virtualbox() else None,
        "vmware": [hostenv.vmrun_path() or "", "list"] if hostenv.vmrun_path() else None,
        "libvirt": ["virsh", "list"] if shutil.which("virsh") else None,
        "docker": ["docker", "info", "--format", "{{.ServerVersion}}"] if shutil.which("docker") else None,
    }
    cmd = commands[provider]
    if cmd is None:
        return {"id": provider, "ok": False, "message": f"{NAMES[provider]} was not found on this computer."}
    proc = _run(cmd, timeout=20)
    if proc is None:
        return {"id": provider, "ok": False, "message": f"{NAMES[provider]} did not answer."}
    if proc.returncode == 0:
        return {"id": provider, "ok": True, "message": f"{NAMES[provider]} answered."}
    detail = (proc.stderr or proc.stdout).strip().splitlines()
    return {"id": provider, "ok": False, "message": detail[-1][:200] if detail else f"{NAMES[provider]} returned an error."}
