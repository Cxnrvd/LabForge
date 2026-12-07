"""Select Vagrant boxes that match the provider and native host architecture.

Prefer installed boxes with a confirmed architecture, then matching published
builds. Architecture-less legacy boxes are an AMD64 compatibility fallback.
For an unverified download, Vagrant still enforces the requested architecture.
"""

from __future__ import annotations

import json
import subprocess
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field

from labforge_schema import LabConfig, OsType

from labforge_core.services.hostenv import host_architecture, normalize_architecture
from labforge_core.settings import get_settings

# Extra candidates tried after BOX_MAP's own choice. Windows boxes are unofficial
# evaluation images (licence timer: 90 to 180 days), so keep alternatives handy.
EXTRA_CANDIDATES: dict[OsType, tuple[str, ...]] = {
    OsType.WINDOWS_10: ("gusztavvargadr/windows-10", "StefanScherer/windows_10"),
    OsType.WINDOWS_11: ("gusztavvargadr/windows-11", "StefanScherer/windows_11"),
    OsType.WINDOWS_SERVER_2019: (
        "gusztavvargadr/windows-server-2019-standard",
        "StefanScherer/windows_2019",
    ),
    OsType.WINDOWS_SERVER_2022: (
        "gusztavvargadr/windows-server-2022-standard",
        "StefanScherer/windows_2022",
    ),
    OsType.UBUNTU_2204: ("bento/ubuntu-22.04", "generic/ubuntu2204"),
    OsType.UBUNTU_2404: ("bento/ubuntu-24.04", "generic/ubuntu2404"),
    OsType.DEBIAN_12: ("debian/bookworm64", "bento/debian-12"),
}

# What Vagrant Cloud calls each provider.
_CLOUD_NAMES: dict[str, set[str]] = {
    "virtualbox": {"virtualbox"},
    "vmware_desktop": {"vmware_desktop", "vmware_workstation", "vmware_fusion"},
    "libvirt": {"libvirt"},
}

Fetch = Callable[[str], dict | None]
CachedBox = tuple[str, str, str | None]
Cached = Callable[[], set[CachedBox]]


class BoxUnavailable(RuntimeError):
    """No candidate box fits the build host and provider."""


@dataclass
class BoxResolution:
    overrides: dict[OsType, str] = field(default_factory=dict)
    architectures: dict[OsType, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    report: list[dict[str, str]] = field(default_factory=list)


def fetch_cloud_box(name: str, timeout: float = 8) -> dict | None:
    """Vagrant Cloud record for ``org/box``, ``{}`` if it does not exist, ``None`` if unreachable."""
    req = urllib.request.Request(
        f"https://app.vagrantup.com/api/v1/box/{name}",
        headers={"Accept": "application/json", "User-Agent": "labforge"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        return {} if exc.code == 404 else None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None


def _parse_cached_boxes(output: str) -> set[CachedBox]:
    found: set[CachedBox] = set()
    name = provider = ""
    architecture = None
    for line in output.splitlines():
        fields = line.split(",", 3)
        if len(fields) != 4 or fields[1]:
            continue
        _, _, kind, value = fields
        if kind == "box-name":
            if name and provider:
                found.add((name, provider, architecture))
            name, provider, architecture = value, "", None
        elif kind == "box-provider":
            provider = value
        elif kind == "box-architecture":
            architecture = _box_architecture(value)
    if name and provider:
        found.add((name, provider, architecture))
    return found


def cached_boxes() -> set[CachedBox]:
    """Read the architecture field from Vagrant's local box inventory."""
    try:
        proc = subprocess.run(
            ["vagrant", "box", "list", "--machine-readable"],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return set()
    return _parse_cached_boxes(proc.stdout) if proc.returncode == 0 else set()


def _box_architecture(value: str | None) -> str | None:
    architecture = normalize_architecture(value or "")
    return architecture if architecture not in ("", "n/a", "unknown") else None


def _published_builds(record: dict, provider_names: set[str]) -> set[str | None]:
    # The current release can lack a provider or architecture still offered by
    # another active release. Vagrant itself finds the newest compatible version.
    versions = [record.get("current_version"), *(record.get("versions") or [])]
    builds: set[str | None] = set()
    for version in versions:
        if not version or version.get("status", "active") != "active":
            continue
        for provider in version.get("providers") or []:
            if provider.get("name") not in provider_names:
                continue
            arch = _box_architecture(provider.get("architecture"))
            if arch is not None or provider.get("default_architecture") is not False:
                builds.add(arch)
    return builds


def candidates_for(os_type: OsType, default_box: str) -> list[str]:
    seen: list[str] = []
    override = get_settings().box_overrides.get(os_type.value)
    for name in ([override] if override else []) + [
        default_box,
        *EXTRA_CANDIDATES.get(os_type, ()),
    ]:
        if name and name not in seen:
            seen.append(name)
    return seen


def resolve_boxes(
    topology: LabConfig,
    provider: str,
    default_boxes: dict[OsType, str],
    *,
    architecture: str | None = None,
    fetch: Fetch = fetch_cloud_box,
    cached: Cached = cached_boxes,
    verify: bool | None = None,
) -> BoxResolution:
    """Select an installed or downloadable box for each guest OS."""
    architecture = (
        normalize_architecture(architecture) if architecture is not None else host_architecture()
    )
    if architecture not in ("amd64", "arm64"):
        raise BoxUnavailable(
            f"Unsupported host CPU architecture: {architecture!r}. Expected amd64 or arm64."
        )
    result = BoxResolution()
    verify = get_settings().verify_boxes if verify is None else verify
    provider_names = _CLOUD_NAMES.get(provider, {provider})
    installed: dict[str, set[str | None]] = {}
    for name, fmt, arch in cached():
        if fmt in provider_names:
            installed.setdefault(name, set()).add(arch)
    cloud: dict[str, dict | None] = {}
    seen_os: set[OsType] = set()

    for node in topology.nodes:
        os_type = node.config.os
        if os_type in seen_os or node.type.value == "internet":
            continue
        seen_os.add(os_type)
        default = default_boxes.get(os_type, "")
        options = candidates_for(os_type, default)
        target = f"{os_type.value} on {provider}/{architecture}"
        if not options:
            raise BoxUnavailable(f"No Vagrant box candidates configured for {target}.")

        chosen = next(
            (name for name in options if architecture in installed.get(name, set())), None
        )
        how = "already downloaded"
        legacy = (
            next((name for name in options if None in installed.get(name, set())), None)
            if architecture == "amd64"
            else None
        )
        tried: list[str] = []
        unreachable: list[str] = []
        if chosen is None and verify:
            for name in options:
                if name not in cloud:
                    cloud[name] = fetch(name)
                record = cloud[name]
                if record is None:
                    unreachable.append(name)
                    continue
                builds = _published_builds(record, provider_names)
                if architecture in builds:
                    chosen, how = name, "confirmed on Vagrant Cloud"
                    break
                if architecture == "amd64" and legacy is None and None in builds:
                    legacy = name
                available = ", ".join(sorted(arch or "unlabelled" for arch in builds))
                detail = (
                    f"available: {available}"
                    if available
                    else (f"no active {provider} build" if record else "not found")
                )
                tried.append(f"{name} ({detail})")

        box_architecture = architecture
        if chosen is None and legacy is not None:
            chosen, how, box_architecture = legacy, "legacy AMD64 fallback", "auto"
            result.warnings.append(
                f"Using legacy box {chosen} for {target}. Its metadata does not declare a CPU architecture."
            )

        if chosen is None:
            if verify and not unreachable:
                raise BoxUnavailable(
                    f"No compatible Vagrant box found for {target}. Tried: {', '.join(tried)}. "
                    "Install a box for this provider and architecture, or set "
                    f'LABFORGE_BOX_OVERRIDES=\'{{"{os_type.value}": "org/box"}}\'.'
                )
            # Skip confirmed misses when only some lookups failed.
            chosen = unreachable[0] if verify else options[0]
            how = "not verified"
            if architecture == "amd64" and provider != "vmware_desktop":
                box_architecture = "auto"
            result.warnings.append(
                f"Could not verify a box for {target} (Vagrant Cloud unreachable or unavailable); "
                f"trying {chosen} with Vagrant. A first build needs internet access to download it."
                if verify
                else f"Box check is off; using {chosen} for {target}."
            )

        if chosen != default:
            result.overrides[os_type] = chosen
        result.architectures[os_type] = box_architecture
        result.report.append(
            {"os": os_type.value, "box": chosen, "source": how, "architecture": architecture}
        )
    return result
