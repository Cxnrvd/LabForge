"""What the machine running LabForge looks like, and what that means for a build.

LabForge builds VMs through Vagrant and containers through Docker. Both behave
differently depending on the host, and Windows is where most of the sharp edges
are, so everything host-specific lives here:

* line endings: scripts written for Linux guests must be LF even when the API
  runs on Windows (a CRLF shebang makes the guest fail with ``bad interpreter``);
* which hypervisor is installed and usable (VirtualBox, VMware Workstation);
* whether Hyper-V / WSL2 is holding the CPU virtualisation features;
* whether the lab will fit in the host's RAM and disk;
* whether the lab's network collides with one the host already has.

Nothing here raises: every probe returns a value describing what it found, so
the preflight endpoint, the build and ``python -m labforge_core.services.hostenv``
all report the same facts.
"""

from __future__ import annotations

import ctypes
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterable
from ipaddress import ip_address, ip_network
from pathlib import Path

from labforge_schema import LabConfig, Provider

# Windows tooling that is not on PATH after a default install.
_VBOX_WINDOWS = Path(r"C:\Program Files\Oracle\VirtualBox\VBoxManage.exe")
_VMRUN_WINDOWS = (
    Path(r"C:\Program Files (x86)\VMware\VMware Workstation\vmrun.exe"),
    Path(r"C:\Program Files\VMware\VMware Workstation\vmrun.exe"),
)

# macOS tooling that is not on PATH after a default .app install.
_VBOX_MACOS = Path("/Applications/VirtualBox.app/Contents/MacOS/VBoxManage")
_VMRUN_MACOS = Path("/Applications/VMware Fusion.app/Contents/Library/vmrun")

# Vagrant and VirtualBox both choke on very long Windows paths.
MAX_SAFE_WORKSPACE_PATH = 120

TEXT_SUFFIXES = {
    ".sh", ".py", ".ps1", ".yml", ".yaml", ".json", ".md", ".txt", ".env", ".c", ".h",
    ".xml", ".cpp", ".yar", ".conf", ".cfg", ".ini", ".service", ".j2", ".rb", "",
}
TEXT_NAMES = {"Dockerfile", "Vagrantfile", "esq", "triage", "motd.sh", "hosts"}


def is_windows() -> bool:
    return os.name == "nt"


def is_macos() -> bool:
    return sys.platform == "darwin"


def is_linux() -> bool:
    return sys.platform.startswith("linux")


def normalize_architecture(cpu: str) -> str:
    """Canonical Vagrant architecture for a host or advertised box CPU."""
    cpu = cpu.strip().lower()
    return {
        "x86_64": "amd64",
        "x64": "amd64",
        "aarch64": "arm64",
    }.get(cpu, cpu)


def host_architecture() -> str:
    """Detect the native host CPU, including under Rosetta on Apple Silicon."""
    if is_macos():
        try:
            result = subprocess.run(
                ["/usr/sbin/sysctl", "-n", "hw.optional.arm64"],
                capture_output=True, text=True, timeout=5, check=False,
            )
            if result.returncode == 0 and result.stdout.strip() == "1":
                return "arm64"
        except (OSError, subprocess.SubprocessError):
            pass
    return normalize_architecture(platform.machine())


# --------------------------------------------------------------- line endings


def normalize_eol(data: bytes) -> bytes:
    """CRLF and lone CR to LF."""
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def looks_like_text(relative_name: str, data: bytes) -> bool:
    name = Path(relative_name).name
    if name in TEXT_NAMES or Path(name).suffix.lower() in TEXT_SUFFIXES:
        return b"\x00" not in data[:4096]
    return False


def write_text_lf(path: Path, content: str, *, bom: bool = False) -> None:
    """Write text with LF endings on every platform.

    ``Path.write_text`` translates ``\\n`` to ``\\r\\n`` on Windows, which breaks
    shell scripts and Dockerfiles that run inside Linux guests. ``bom=True`` adds
    a UTF-8 byte order mark, which Windows PowerShell 5.1 needs to read
    non-ASCII characters in a ``.ps1`` correctly.
    """
    data = normalize_eol(content.encode("utf-8"))
    if bom:
        data = b"\xef\xbb\xbf" + data
    path.write_bytes(data)


def write_guest_file(path: Path, content: str | bytes, relative_name: str | None = None) -> None:
    """Write a generated file for a guest or container, normalising text to LF."""
    name = relative_name or path.name
    if isinstance(content, str):
        write_text_lf(path, content, bom=path.suffix.lower() == ".ps1")
        return
    path.write_bytes(normalize_eol(content) if looks_like_text(name, content) else content)


# ------------------------------------------------------------------ resources


def host_memory_mb() -> int | None:
    """Total physical RAM in MB, or ``None`` if it cannot be read."""
    try:
        if is_windows():

            class _MemStatus(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            status = _MemStatus()
            status.dwLength = ctypes.sizeof(_MemStatus)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))  # type: ignore[attr-defined]
            return int(status.ullTotalPhys // (1024 * 1024))
        if is_macos():
            out = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, errors="replace", timeout=5, check=False)
            return int(out.stdout.strip()) // (1024 * 1024)
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) // 1024
    except (OSError, ValueError, subprocess.SubprocessError, AttributeError):
        return None
    return None


def lab_memory_mb(topology: LabConfig) -> int:
    return sum(n.config.memory_mb for n in topology.nodes if n.type.value != "internet")


def resource_warnings(topology: LabConfig, workspace_root: Path) -> list[str]:
    """Things that make a build slow or fail on this machine, as plain sentences."""
    warnings: list[str] = []
    need = lab_memory_mb(topology)
    total = host_memory_mb()
    if total and need > total * 0.75:
        warnings.append(
            f"This lab asks for {need} MB of RAM and the machine has {total} MB. "
            "Leave room for Windows itself: lower node memory or close other programs."
        )
    probe = workspace_root
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        free_gb = shutil.disk_usage(probe).free / 1024**3
        windows_nodes = sum(1 for n in topology.nodes if n.config.os.value.startswith("windows"))
        needed_gb = 12 + 25 * windows_nodes
        if free_gb < needed_gb:
            warnings.append(
                f"Only {free_gb:.0f} GB free where the lab is built; about {needed_gb} GB is needed "
                "for the box downloads and VM disks."
            )
    except OSError:
        pass
    if len(str(workspace_root)) > MAX_SAFE_WORKSPACE_PATH and is_windows():
        warnings.append(
            "The workspace path is long. Windows path limits can break Vagrant; set "
            "LABFORGE_WORKSPACE_ROOT to something short such as C:\\lf."
        )
    return warnings


def host_ip_conflicts(cidr: str) -> list[str]:
    """Host addresses that already sit inside the lab network."""
    try:
        net = ip_network(cidr, strict=False)
    except ValueError:
        return []
    found: set[str] = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            addr = str(info[4][0])
            if ip_address(addr) in net and not addr.endswith(".1"):
                found.add(addr)
    except OSError:
        return []
    return sorted(found)


# ---------------------------------------------------------------- hypervisors


def _run(args: list[str], timeout: float = 15) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        return None


def vboxmanage_command() -> list[str]:
    found = shutil.which("VBoxManage") or shutil.which("vboxmanage")
    if found:
        return [found]
    if is_windows() and _VBOX_WINDOWS.exists():
        return [str(_VBOX_WINDOWS)]
    if is_macos() and _VBOX_MACOS.exists():
        return [str(_VBOX_MACOS)]
    return ["VBoxManage"]


def vmware_window_needs_admin() -> bool:
    """True when Windows always runs vmware.exe as administrator and LabForge itself does not.

    ``vmrun start ... gui`` opens vmware.exe. With "Run this program as an administrator" set on it
    (Properties, Compatibility), a normal program may not open it, and vmrun only says "Error: Unknown
    error". Such machines have to be started without a window.
    """
    if not is_windows():
        return False
    try:
        import ctypes
        import winreg

        if ctypes.windll.shell32.IsUserAnAdmin():  # type: ignore[attr-defined]
            return False
        layers = r"Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers"
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):  # type: ignore[attr-defined]
            try:
                with winreg.OpenKey(hive, layers) as key:  # type: ignore[attr-defined]
                    for i in range(winreg.QueryInfoKey(key)[1]):  # type: ignore[attr-defined]
                        name, value, _ = winreg.EnumValue(key, i)  # type: ignore[attr-defined]
                        if name.lower().endswith("\\vmware.exe") and "RUNASADMIN" in str(value).upper():
                            return True
            except OSError:
                continue
    except (ImportError, AttributeError, OSError):
        return False
    return False


def vmrun_path() -> str | None:
    found = shutil.which("vmrun")
    if found:
        return found
    if is_windows():
        for candidate in _VMRUN_WINDOWS:
            if candidate.exists():
                return str(candidate)
    if is_macos() and _VMRUN_MACOS.exists():
        return str(_VMRUN_MACOS)
    return None


def virtualbox_version() -> str | None:
    cmd = vboxmanage_command()
    if cmd == ["VBoxManage"] and shutil.which("VBoxManage") is None:
        return None
    proc = _run([*cmd, "--version"], timeout=10)
    if proc and proc.returncode == 0 and proc.stdout.strip():
        return proc.stdout.strip()
    return None


def vagrant_version() -> str | None:
    if shutil.which("vagrant") is None:
        return None
    proc = _run(["vagrant", "--version"], timeout=15)
    if proc is None:
        # Vagrant is there but gave no answer in time (a busy computer). That is not "not installed".
        return "unknown"
    if proc.returncode == 0:
        match = re.search(r"(\d+\.\d+\.\d+)", proc.stdout)
        return match.group(1) if match else proc.stdout.strip()
    return None


def usb_devices() -> list[dict[str, str]]:
    """USB devices VirtualBox can see on this host, for the Launch dialog's device picker.

    Parses ``VBoxManage list usbhost``, which is the same enumeration VirtualBox
    itself uses for passthrough, so a vendor/product ID returned here is
    guaranteed to be one ``usbfilter add`` can actually match. Read-only: this
    does not touch, claim, or configure any device, and returns [] (never
    raises) if VirtualBox isn't installed or the host has no USB controller
    VirtualBox can query.
    """
    cmd = vboxmanage_command()
    if cmd == ["VBoxManage"] and shutil.which("VBoxManage") is None:
        return []
    proc = _run([*cmd, "list", "usbhost"], timeout=10)
    if not proc or proc.returncode != 0 or not proc.stdout.strip():
        return []

    devices: list[dict[str, str]] = []
    current: dict[str, str] = {}
    for raw_line in proc.stdout.splitlines():
        line = raw_line.rstrip()
        if not line.strip():
            if current.get("vendor_id") and current.get("product_id"):
                devices.append(current)
            current = {}
            continue
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip().lower()
        value = value.strip()
        if key == "uuid":
            current = {}  # start of a new device block
        elif key == "vendorid":
            # e.g. "0x0bda (Realtek Semiconductor Corp.)" -> "0bda"
            m = re.search(r"0x([0-9a-fA-F]{1,4})", value)
            if m:
                current["vendor_id"] = m.group(1).lower().zfill(4)
        elif key == "productid":
            m = re.search(r"0x([0-9a-fA-F]{1,4})", value)
            if m:
                current["product_id"] = m.group(1).lower().zfill(4)
        elif key == "product":
            current["name"] = value
        elif key == "manufacturer":
            current.setdefault("manufacturer", value)
        elif key in ("state", "current state"):
            current["state"] = value
    if current.get("vendor_id") and current.get("product_id"):
        devices.append(current)
    return devices


def virtualbox_extpack_installed() -> bool:
    """Whether the (proprietary, separately-licensed) Oracle VirtualBox Extension
    Pack is installed — without it, VirtualBox only emulates a USB 1.1 (OHCI)
    controller. A real USB 2.0 device passed through that way still enumerates
    (it shows up in the guest's USB tree) but its endpoints get forced into
    full-speed mode, which can leave the driver never registering a working
    wiphy — i.e. a USB wifi dongle that appears to pass through but never
    actually comes up as a usable wireless interface. Never raises.
    """
    cmd = vboxmanage_command()
    if cmd == ["VBoxManage"] and shutil.which("VBoxManage") is None:
        return False
    proc = _run([*cmd, "list", "extpacks"], timeout=10)
    if not proc or proc.returncode != 0:
        return False
    # First line reads "Extension Packs: <count>".
    match = re.search(r"Extension Packs:\s*(\d+)", proc.stdout)
    return bool(match and int(match.group(1)) > 0)


def vagrant_plugins() -> list[str] | None:
    """Names of the installed plugins, or None when Vagrant could not tell (too slow, or an error)."""
    proc = _run(["vagrant", "plugin", "list"], timeout=30)
    if proc is None or proc.returncode != 0:
        proc = _run(["vagrant", "plugin", "list"], timeout=60)
    if proc is None or proc.returncode != 0:
        return None
    return [line.split()[0] for line in proc.stdout.splitlines() if line.strip() and not line.startswith(" ")]


def vmware_utility_running(port: int = 9922) -> bool:
    """True when the Vagrant VMware Utility answers on its local port (the plugin needs it)."""
    import socket

    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1.0):
            return True
    except OSError:
        return False


def hypervisor_present() -> bool | None:
    """True when Hyper-V, WSL2 or Windows Sandbox is holding the virtualisation features."""
    if not is_windows():
        return None
    proc = _run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", "(Get-CimInstance Win32_ComputerSystem).HypervisorPresent"],
        timeout=20,
    )
    if not proc or proc.returncode != 0:
        return None
    return proc.stdout.strip().lower() == "true"


# GET /labs/build/preflight is polled every 10s while the Launch dialog is open. Uncached, that
# call is `vagrant --version` (up to 15s timeout) + `vagrant plugin list` (up to 30s, a second
# Ruby process start) + `VBoxManage --version` (10s) every single poll — on a host where any of
# those are genuinely slow to start, that reads as "the app is slow" exactly when someone is
# looking at it deciding whether to build. None of this changes second to second.
_VM_STATUS_TTL = 20.0
_vm_status_cache: tuple[float, dict[str, object]] | None = None
_vm_status_lock = threading.Lock()


def reset_vm_status_cache() -> None:
    """Force the next vm_runtime_status() call to probe again (the Launch dialog's Re-check)."""
    global _vm_status_cache
    _vm_status_cache = None


def vm_runtime_status() -> dict[str, object]:
    """Everything the preflight reports about VM support, cached for a few seconds. Never raises."""
    global _vm_status_cache
    # One probe at a time: the pages ask often, and Vagrant answers more slowly the more of them run.
    # Whoever waited gets the answer that came in meanwhile.
    with _vm_status_lock:
        if _vm_status_cache is not None and time.monotonic() - _vm_status_cache[0] < _VM_STATUS_TTL:
            return dict(_vm_status_cache[1])
        result = _vm_runtime_status_uncached()
        # The time after the probe: a probe slower than the TTL would otherwise be old at once.
        _vm_status_cache = (time.monotonic(), result)
        return dict(result)


def _vm_runtime_status_uncached() -> dict[str, object]:
    plugins = vagrant_plugins() if shutil.which("vagrant") else []
    vmware_plugin = None if plugins is None else "vagrant-vmware-desktop" in plugins
    return {
        "host_os": "windows" if is_windows() else ("macos" if is_macos() else "linux"),
        "host_arch": os.uname().machine if hasattr(os, "uname") else os.environ.get("PROCESSOR_ARCHITECTURE", ""),
        "vagrant_version": vagrant_version(),
        "virtualbox_version": virtualbox_version(),
        "virtualbox_extpack": virtualbox_extpack_installed(),
        "vmware_vmrun": vmrun_path(),
        "vmware_plugin": vmware_plugin,
        "vmware_utility": None if vmware_plugin is False else vmware_utility_running(),
        "hypervisor_present": hypervisor_present(),
        "memory_mb": host_memory_mb(),
    }


def provider_problem(provider: Provider, status: dict[str, object] | None = None) -> tuple[str, str] | None:
    """``(code, message)`` when VMs for this provider cannot be built here."""
    if provider is Provider.DOCKER:
        return None
    status = status or vm_runtime_status()
    if not status["vagrant_version"]:
        return "vagrant_missing", "Vagrant is not installed or not on PATH. Install Vagrant 2.4 or newer."
    if provider is Provider.VIRTUALBOX and not status["virtualbox_version"]:
        return "virtualbox_missing", "VirtualBox is not installed (VBoxManage was not found). Install VirtualBox 7.0 or newer."
    if provider is Provider.VMWARE:
        if not status["vmware_vmrun"]:
            return "vmware_missing", "VMware Workstation was not found (vmrun is missing)."
        # None means nobody could tell: let the build try rather than call an installed plugin missing.
        if status["vmware_plugin"] is False:
            return (
                "vmware_plugin_missing",
                "The Vagrant VMware plugin is missing. Run: vagrant plugin install vagrant-vmware-desktop "
                "and install the Vagrant VMware Utility.",
            )
        if status.get("vmware_utility") is False:
            return (
                "vmware_utility_down",
                "The Vagrant VMware Utility is not answering on 127.0.0.1:9922, so VMware VMs cannot start. "
                "Install it or start its service (on Windows: the VagrantVMware service, from an administrator "
                "prompt). If the service will not start, the installed VMware version may be too new for the "
                "Utility; check its log or use VirtualBox.",
            )
    if provider is Provider.LIBVIRT and (is_windows() or is_macos()):
        return "libvirt_unsupported_host", "libvirt/KVM only works on a Linux host. Pick VirtualBox or VMware."
    return None


def provider_warnings(provider: Provider, status: dict[str, object] | None = None) -> list[str]:
    """Non-blocking advice for this provider on this host."""
    if provider is Provider.DOCKER:
        return []
    status = status or vm_runtime_status()
    out: list[str] = []
    if is_windows() and status.get("hypervisor_present") and provider is Provider.VIRTUALBOX:
        out.append(
            "Hyper-V, WSL2 or Virtualization-Based Security is active, so VirtualBox falls back "
            "to the slow NEM path ('VT-x is not available' in VBox.log). Linux guests usually "
            "boot; Windows guests often take 30+ min to reach WinRM or never do at all on this "
            "path (seen on real Server 2019 and Windows 10 boxes). If a lab has Windows guests, "
            "use VMware Workstation instead, or on an admin prompt run "
            "`bcdedit /set hypervisorlaunchtype off` and reboot. Turning it off stops Docker "
            "Desktop's WSL2 backend."
        )
    # Not on a Mac: USB wifi passthrough is a Linux/Windows host feature, so the advice only confuses.
    if provider is Provider.VIRTUALBOX and not is_macos() and not status.get("virtualbox_extpack"):
        out.append(
            "The VirtualBox Extension Pack is not installed, so USB passthrough only gets a "
            "USB 1.1 (OHCI) controller. A real USB 2.0 wifi dongle still shows up in the guest "
            "but its driver often never brings up a usable wireless interface. If a node needs a "
            "passed-through USB adapter, install the matching Extension Pack from "
            "virtualbox.org/wiki/Downloads first."
        )
    return out


# ------------------------------------------------------------------------ CLI


def report(provider: Provider = Provider.VIRTUALBOX) -> dict[str, object]:
    status = vm_runtime_status()
    problem = provider_problem(provider, status)
    return {
        "status": status,
        "provider": provider.value,
        "problem": {"code": problem[0], "message": problem[1]} if problem else None,
        "warnings": provider_warnings(provider, status),
    }


def _main(argv: Iterable[str]) -> int:
    args = list(argv)
    provider = Provider(args[0]) if args else Provider.VIRTUALBOX
    data = report(provider)
    print(json.dumps(data, indent=2))
    return 1 if data["problem"] else 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
