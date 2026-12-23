"""VMware vmnet-aware subnet remapping for a non-admin Workstation install.

LabForge templates ship with arbitrary CIDRs (``192.168.150.0/24`` on the-beacon,
``10.80.30.0/24`` on edge-breach-to-ransom and so on). A fresh VMware Workstation install
serves its own subnets on vmnet1 (host-only) and vmnet8 (NAT), picked when the host was
first set up. Adding a new vmnetN needs admin: the Virtual Network Editor elevates and
vagrant-vmware-utility elevates. A non-admin user who tries to boot a template on a
mismatched subnet gets a UAC prompt they cannot answer.

This module reads the host's own ``vmnetdhcp.conf`` / ``vmnetnat.conf``, finds the host
vmnet that best fits each template network, and rewrites every static IP in the topology
to land on the host vmnet instead. Nothing on the host is changed; the rewrite is purely
to the generated workspace. Only works for prefix-matched networks (same /24 as the host
vmnet); templates with a /16 or a prefix that no vmnet matches are a hard fail with a
message naming what did not fit.

Scope of this first slice: ``LabConfig.network_cidr`` and any ``Zone.cidr`` are remapped;
host-only matching only (no user --map override, no DHCP collision warnings, no NAT
preference). The CLI side mirrors ``labforge-vmnet check`` and lives in the Node bin.
"""

from __future__ import annotations

import contextlib
import ipaddress
import json
import os
import re
import sys
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from labforge_schema import LabConfig

__all__ = [
    "HostVmnet",
    "NetworkMap",
    "RemapFailed",
    "RemapPlan",
    "discover_host_vmnets",
    "remap_topology",
]

# Where VMware keeps its network configs. Overridable for tests.
_WIN_CONF_DIR = "VMware"
_FUSION_CONF = Path("/Library/Preferences/VMware Fusion/networking")


@dataclass(frozen=True)
class HostVmnet:
    name: str  # vmnet1, vmnet8, ...
    subnet: str  # 192.168.95.0
    prefix: int  # 24
    role: Literal["host-only", "nat"]

    @property
    def cidr(self) -> str:
        return f"{self.subnet}/{self.prefix}"


@dataclass(frozen=True)
class NetworkMap:
    template_cidr: str  # 192.168.150.0/24
    host_cidr: str  # 192.168.95.0/24
    host_vmnet: str  # vmnet1
    network_type: Literal["host-only", "nat"]


@dataclass(frozen=True)
class RemapPlan:
    mappings: tuple[NetworkMap, ...] = ()
    warnings: tuple[str, ...] = ()
    unmapped: tuple[str, ...] = ()

    @property
    def is_complete(self) -> bool:
        return not self.unmapped

    def to_dict(self) -> dict[str, object]:
        return {
            "mappings": [asdict(m) for m in self.mappings],
            "warnings": list(self.warnings),
            "unmapped": list(self.unmapped),
        }


class RemapFailed(RuntimeError):
    """One or more template networks could not be placed on an existing vmnet."""

    def __init__(self, plan: RemapPlan) -> None:
        super().__init__(
            "No existing vmnet fits these template networks: "
            + ", ".join(plan.unmapped)
        )
        self.plan = plan


def _conf_dir(platform: str) -> Path:
    """Where to read VMware's conf files on this host. ``LABFORGE_VMNET_CONF_DIR`` wins for tests."""
    override = os.environ.get("LABFORGE_VMNET_CONF_DIR")
    if override:
        return Path(override)
    if platform == "win32":
        program_data = os.environ.get("ProgramData") or os.environ.get("PROGRAMDATA") or r"C:\ProgramData"  # noqa: SIM112
        return Path(program_data) / _WIN_CONF_DIR
    if platform == "darwin":
        return _FUSION_CONF.parent
    return Path("/etc/vmware")


def _mask_to_prefix(mask: str) -> int:
    try:
        return ipaddress.IPv4Network(f"0.0.0.0/{mask}").prefixlen
    except (ipaddress.AddressValueError, ValueError, ipaddress.NetmaskValueError):
        return 0


def _parse_dhcp(text: str) -> list[HostVmnet]:
    """Pull host-only subnets from vmnetdhcp.conf.

    VMware Workstation has used two header styles for the comment that names each
    subnet's adapter, and newer versions emit neither. We try the explicit comment
    first, then a sequential-numbering fallback: VMware assigns subnets to vmnet1,
    vmnet2 (and so on), skipping vmnet8 which is reserved for the NAT adapter.
    """
    nets: list[tuple[str | None, str, int]] = []
    current: str | None = None
    for line in text.splitlines():
        m = re.match(r"^#\s*VMnet(\d+)\b", line, re.IGNORECASE)
        if m:
            current = f"vmnet{m.group(1)}"
            continue
        # Newer Workstation emits `# Virtual ethernet segment N` instead of `# VMnet N`.
        m = re.match(r"^#\s*Virtual ethernet segment\s+(\d+)\b", line, re.IGNORECASE)
        if m:
            current = f"vmnet{m.group(1)}"
            continue
        m = re.match(r"^subnet\s+(\d+\.\d+\.\d+\.\d+)\s+netmask\s+(\d+\.\d+\.\d+\.\d+)", line, re.IGNORECASE)
        if m:
            nets.append((current, m.group(1), _mask_to_prefix(m.group(2))))
            current = None
    # Sequential fallback for any subnet whose comment did not name a vmnet. Numbers
    # start at 1 and skip 8 (reserved for NAT), so the first unnamed host-only subnet
    # becomes vmnet1 on a default install where the comments are absent.
    used = {name for name, _s, _p in nets if name}
    counter = 1
    out: list[HostVmnet] = []
    for name, subnet, prefix in nets:
        if name is None:
            while True:
                candidate = f"vmnet{counter}"
                counter += 1
                if counter == 8:
                    counter = 9  # skip NAT
                if candidate not in used:
                    used.add(candidate)
                    name = candidate
                    break
        out.append(HostVmnet(name=name, subnet=subnet, prefix=prefix, role="host-only"))
    return out


def _parse_nat(text: str) -> HostVmnet | None:
    ip_m = re.search(r"^\s*ip\s*=\s*(\d+\.\d+\.\d+\.\d+)", text, re.IGNORECASE | re.MULTILINE)
    if not ip_m:
        return None
    mask_m = re.search(r"^\s*netmask\s*=\s*(\d+\.\d+\.\d+\.\d+)", text, re.IGNORECASE | re.MULTILINE)
    return HostVmnet(name="vmnet8", subnet=ip_m.group(1), prefix=_mask_to_prefix(mask_m.group(1) if mask_m else "255.255.255.0"), role="nat")


def discover_host_vmnets(platform: str | None = None) -> list[HostVmnet]:
    """Return the host's existing vmnets. Empty list when VMware is not installed or unreadable."""
    plat = platform or sys.platform
    conf_dir = _conf_dir(plat)
    nets: list[HostVmnet] = []
    dhcp = conf_dir / "vmnetdhcp.conf"
    if dhcp.is_file():
        with contextlib.suppress(OSError):
            nets.extend(_parse_dhcp(dhcp.read_text(encoding="utf-8", errors="replace")))
    nat = conf_dir / "vmnetnat.conf"
    if nat.is_file():
        try:
            parsed = _parse_nat(nat.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            parsed = None
        if parsed is not None:
            existing = next((i for i, n in enumerate(nets) if n.name == parsed.name), -1)
            if existing >= 0:
                nets[existing] = parsed
            else:
                nets.append(parsed)
    return nets


def _pick_vmnet(template_cidr: str, host_nets: list[HostVmnet], already_used: set[str]) -> HostVmnet | None:
    """First host vmnet (preferring host-only, then NAT) whose prefix matches."""
    try:
        template = ipaddress.IPv4Network(template_cidr, strict=False)
    except (ipaddress.AddressValueError, ValueError):
        return None
    candidates = [n for n in host_nets if n.prefix == template.prefixlen and n.name not in already_used]
    # Host-only first, then NAT. Keeps the common case (an isolated lab) off the NAT edge.
    candidates.sort(key=lambda n: (0 if n.role == "host-only" else 1, n.name))
    return candidates[0] if candidates else None


def _rewrite_ip(ip: str, from_cidr: str, to_cidr: str) -> str:
    """Move an IP from one /N into another /N, keeping its host portion.

    Only called when both CIDRs have the same prefix length. ``192.168.150.10`` with a
    150→95 move becomes ``192.168.95.10``. For a /24 move this reduces to replacing the
    first three octets.
    """
    src = ipaddress.IPv4Network(from_cidr, strict=False)
    dst = ipaddress.IPv4Network(to_cidr, strict=False)
    addr = int(ipaddress.IPv4Address(ip))
    host_bits = 32 - src.prefixlen
    host_portion = addr & ((1 << host_bits) - 1)
    new_addr = (int(dst.network_address) & ~((1 << host_bits) - 1)) | host_portion
    return str(ipaddress.IPv4Address(new_addr))


def _cidrs_in(topo: LabConfig) -> list[str]:
    """Every distinct CIDR the topology references. Order preserved for stable plans."""
    out: list[str] = [topo.network_cidr]
    for z in topo.zones:
        if z.cidr and z.cidr not in out:
            out.append(z.cidr)
    return out


def remap_topology(
    topo: LabConfig,
    platform: str | None = None,
    *,
    overrides: dict[str, str] | None = None,
    reserved_vmnets: dict[str, str] | None = None,
) -> tuple[LabConfig, RemapPlan]:
    """Rewrite static IPs so the topology fits the host's existing vmnets.

    ``overrides`` is an optional ``{template_cidr: vmnet_name}`` map the operator can
    supply through the CLI (``--map 192.168.150.0/24=vmnet2``) when they want to pin a
    template network to a specific adapter instead of letting the auto-picker choose.
    An override that names an unknown vmnet, or one whose prefix length does not match,
    raises :class:`RemapFailed` with a plan.warnings entry that names the mismatch.

    ``reserved_vmnets`` is ``{vmnet_name: holder_label}`` for adapters other live labs
    are already using (the auto-picker skips them; an override that names one fails with
    a 'already used by ...' warning). Seeded by the caller from vmnet-plan.json files of
    other live vmware labs so two labs cannot silently share a host-only subnet and
    collide on the same guest IPs.

    No-op on providers other than vmware_desktop/vmware. When every template network
    already fits a host vmnet exactly, the topology is returned unchanged with an empty
    plan. Raises :class:`RemapFailed` when any template network cannot be placed.
    """
    if topo.provider.value not in {"vmware", "vmware_desktop", "vmware_workstation"}:
        return topo, RemapPlan()

    host_nets = discover_host_vmnets(platform)
    if not host_nets:
        # No VMware install visible. Let the build continue; vagrant-vmware-utility will
        # fail with its own clearer message about the missing utility.
        return topo, RemapPlan()

    by_name = {n.name: n for n in host_nets}
    reserved = dict(reserved_vmnets or {})
    mappings: list[NetworkMap] = []
    unmapped: list[str] = []
    warnings: list[str] = []
    used: set[str] = set(reserved)

    for cidr in _cidrs_in(topo):
        override_name = (overrides or {}).get(cidr)
        if override_name is not None:
            host_net = by_name.get(override_name)
            if host_net is None:
                warnings.append(f"--map override for {cidr} names {override_name}, which does not exist on this host")
                unmapped.append(cidr)
                continue
            try:
                template = ipaddress.IPv4Network(cidr, strict=False)
            except (ipaddress.AddressValueError, ValueError):
                unmapped.append(cidr)
                continue
            if host_net.prefix != template.prefixlen:
                warnings.append(
                    f"--map override for {cidr} names {override_name} (/{host_net.prefix}); "
                    f"prefix lengths must match"
                )
                unmapped.append(cidr)
                continue
            if host_net.name in reserved:
                warnings.append(
                    f"--map override for {cidr} names {override_name}, "
                    f"which is already used by {reserved[host_net.name]}"
                )
                unmapped.append(cidr)
                continue
            if host_net.name in used:
                warnings.append(f"--map override for {cidr} names {override_name}, which is already taken by another leg")
                unmapped.append(cidr)
                continue
            used.add(host_net.name)
            mappings.append(NetworkMap(template_cidr=cidr, host_cidr=host_net.cidr, host_vmnet=host_net.name, network_type=host_net.role))
            continue

        # No override: existing match wins, then auto-pick.
        exact = next((n for n in host_nets if n.cidr == cidr and n.name not in used), None)
        if exact is not None:
            used.add(exact.name)
            mappings.append(NetworkMap(template_cidr=cidr, host_cidr=exact.cidr, host_vmnet=exact.name, network_type=exact.role))
            continue
        chosen = _pick_vmnet(cidr, host_nets, used)
        if chosen is None:
            unmapped.append(cidr)
            continue
        used.add(chosen.name)
        mappings.append(NetworkMap(template_cidr=cidr, host_cidr=chosen.cidr, host_vmnet=chosen.name, network_type=chosen.role))

    plan = RemapPlan(mappings=tuple(mappings), unmapped=tuple(unmapped), warnings=tuple(warnings))
    if unmapped:
        raise RemapFailed(plan)

    # Build a {template_cidr -> host_cidr} lookup. For cidrs that already matched exactly
    # we skip the rewrite below.
    rewrite_map = {
        m.template_cidr: m.host_cidr for m in mappings if m.template_cidr != m.host_cidr
    }
    if not rewrite_map:
        return topo, plan

    data = topo.model_dump(mode="json")
    if data.get("network_cidr") in rewrite_map:
        data["network_cidr"] = rewrite_map[data["network_cidr"]]
    for z in data.get("zones") or []:
        if z.get("cidr") in rewrite_map:
            z["cidr"] = rewrite_map[z["cidr"]]

    for node in data.get("nodes") or []:
        cfg = node.get("config") or {}
        ip = cfg.get("ip")
        if ip:
            from_cidr = _which_cidr(ip, rewrite_map.keys())
            if from_cidr:
                cfg["ip"] = _rewrite_ip(ip, from_cidr, rewrite_map[from_cidr])
        gw = cfg.get("gateway")
        if gw:
            from_cidr = _which_cidr(gw, rewrite_map.keys())
            if from_cidr:
                cfg["gateway"] = _rewrite_ip(gw, from_cidr, rewrite_map[from_cidr])
        for iface in cfg.get("interfaces") or []:
            iface_ip = iface.get("ip")
            if iface_ip:
                from_cidr = _which_cidr(iface_ip, rewrite_map.keys())
                if from_cidr:
                    iface["ip"] = _rewrite_ip(iface_ip, from_cidr, rewrite_map[from_cidr])

    return LabConfig.model_validate(data), plan


def _which_cidr(ip: str, cidrs: Iterable[str]) -> str | None:
    try:
        addr = ipaddress.IPv4Address(ip)
    except (ipaddress.AddressValueError, ValueError):
        return None
    for c in cidrs:
        if addr in ipaddress.IPv4Network(c, strict=False):
            return c
    return None


_LIVE_LAB_STATUSES = frozenset({"building", "running", "partial", "paused"})


def read_plan_file(workspace: Path) -> RemapPlan | None:
    """Read back a ``vmnet-plan.json`` a previous build dropped. ``None`` if absent or malformed."""
    path = workspace / "vmnet-plan.json"
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    try:
        mappings = tuple(NetworkMap(**m) for m in raw.get("mappings") or [])
    except TypeError:
        return None
    return RemapPlan(mappings=mappings, warnings=tuple(raw.get("warnings") or ()), unmapped=tuple(raw.get("unmapped") or ()))


def collect_reserved_vmnets(
    labs: Iterable[tuple[str, str, str | None, int | None]],
    exclude_lab_id: int | None = None,
) -> dict[str, str]:
    """{vmnet_name: 'lab <name>'} from live vmware labs whose vmnet-plan.json is still on disk.

    ``labs`` is ``(provider, status, workspace_path, lab_id)`` rows. The caller hands us
    those columns rather than the full Lab objects so this service stays database-free
    and testable with plain tuples.
    """
    reserved: dict[str, str] = {}
    for provider, status, workspace_path, lab_id in labs:
        if lab_id is not None and lab_id == exclude_lab_id:
            continue
        if status not in _LIVE_LAB_STATUSES:
            continue
        if provider not in {"vmware", "vmware_desktop", "vmware_workstation"}:
            continue
        if not workspace_path:
            continue
        plan = read_plan_file(Path(workspace_path))
        if plan is None:
            continue
        label = f"lab {lab_id}" if lab_id is not None else "another lab"
        for m in plan.mappings:
            # First writer wins. Two labs on the same vmnet is the exact case we are
            # trying to prevent, so a later lab's plan does not overwrite an earlier one.
            reserved.setdefault(m.host_vmnet, label)
    return reserved


def write_plan_file(plan: RemapPlan, workspace: Path) -> Path:
    """Drop ``vmnet-plan.json`` into the workspace for the UI and build-time forensics.

    Called during ``start_build_detailed`` between topology validation and artifact write,
    so the workspace folder may not exist yet. Create it if missing rather than crashing
    the whole build on a FileNotFoundError before any artifact lands.
    """
    workspace.mkdir(parents=True, exist_ok=True)
    path = workspace / "vmnet-plan.json"
    path.write_text(json.dumps(plan.to_dict(), indent=2) + "\n", encoding="utf-8")
    return path
