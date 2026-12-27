"""Render Vagrantfiles, provisioner scripts, hosts file, and README from a topology."""

from __future__ import annotations

import hashlib
import io
import ipaddress
import re
import shlex
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from labforge_schema import LabConfig, NodeType, OsType, Provider, TopologyNode

from labforge_core.packs import PackError
from labforge_core.packs.artifacts import load_lock, mirror_path
from labforge_core.packs.render import (
    NodePlan,
    install_block,
    plan_topology,
    verify_script,
    vm_artifact_files,
)
from labforge_core.provisioners.cve_lookup import resolve_cve_payload
from labforge_core.provisioners.role_installers import (
    RoleSnippet,
    linux_snippet,
    windows_snippet,
)
from labforge_core.services import hostenv, role_fidelity, segmentation, startup_order, subnets
from labforge_core.services.compose_generator import build_bundle as build_compose_bundle
from labforge_core.services.provenance import build_manifest
from labforge_core.services.validator import is_windows
from labforge_core.settings import get_settings

# Vagrant boxes per OS — every entry is a publicly-downloadable box on
# Vagrant Cloud (https://app.vagrantup.com/). Anything that doesn't have a
# real public box (macOS, RHEL/subscriptions, appliance OS like pfSense /
# OpenWrt, ICS RTOS like VxWorks / Siemens SIMATIC, IP-camera firmware)
# falls back to ubuntu/jammy64 and the provisioner sets up the appropriate
# emulator (OpenPLC, MediaMTX, dnsmasq+iptables for routers, etc.).
# Use the same Ubuntu LTS for every OS that has no public Vagrant box
# (router/firewall appliances, ICS RTOS, camera firmware, niche distros).
# Pinning to bento/ubuntu-22.04 keeps everything in the same cache
# entry as UBUNTU_2204 — one provider variant per provider, no
# duplicate downloads.
SAFE_FALLBACK_BOX = "bento/ubuntu-22.04"


def _env_box(env_var: str, fallback: str) -> str:
    """Env-driven box override: the user preps a Vagrant box from an OVA they own and
    points us at it. Keeps the OVA out of the repo and lets each user install one once per
    LabForge checkout. See scripts/prep-ova-box.sh for the import pipeline."""
    import os as _os

    name = _os.environ.get(env_var)
    return name.strip() if name and name.strip() else fallback

BOX_MAP: dict[OsType, str] = {
    # ---- Windows: StefanScherer ships eval-licensed boxes for both
    # ``virtualbox`` and ``vmware_desktop`` providers on Win10/11/2019/2022,
    # so we don't have to vendor-switch when the topology changes provider.
    OsType.WINDOWS_10: "StefanScherer/windows_10",
    OsType.WINDOWS_11: "StefanScherer/windows_11",
    OsType.WINDOWS_SERVER_2019: "StefanScherer/windows_2019",
    OsType.WINDOWS_SERVER_2022: "StefanScherer/windows_2022",
    # ---- Mainstream Linux servers. bento/ubuntu-22.04 ships both providers
    # publicly; ubuntu/jammy64 is virtualbox-only on Vagrant Cloud.
    OsType.UBUNTU_2204: "bento/ubuntu-22.04",
    OsType.UBUNTU_2404: "bento/ubuntu-24.04",
    OsType.DEBIAN_12: "debian/bookworm64",
    OsType.CENTOS_STREAM_9: "generic/centos9s",
    OsType.RHEL_9: "generic/centos9s",  # RHEL needs a subscription; CentOS Stream 9 is the upstream
    OsType.FEDORA_40: SAFE_FALLBACK_BOX,  # fedora cloud images aren't proper Vagrant boxes
    OsType.OPENSUSE_TUMBLEWEED: SAFE_FALLBACK_BOX,
    OsType.ARCH_ROLLING: "archlinux/archlinux",
    OsType.ALPINE_LATEST: "generic/alpine318",
    OsType.FREEBSD_14: "generic/freebsd14",
    # ---- macOS: no public Vagrant box exists (Apple licensing); use the fallback
    OsType.MACOS_SONOMA: SAFE_FALLBACK_BOX,
    OsType.MACOS_SEQUOIA: SAFE_FALLBACK_BOX,
    # ---- Offensive / privacy
    # Official box (kalilinux/rolling on Vagrant Cloud — verified: ships
    # virtualbox/vmware_desktop/libvirt/hyperv providers, actively
    # maintained, currently 2026.2.0). ~3-4 GB first download, but it's the
    # real Kali: full offensive toolchain (aircrack-ng, wifite, hcxtools,
    # hashcat, Wireshark, Metasploit, ...) already present, so role
    # installers don't need to re-stage any of it. No public Vagrant box
    # exists for Parrot OS, so it still bootstraps on Ubuntu.
    OsType.KALI_ROLLING: "kalilinux/rolling",
    OsType.PARROT_SECURITY: "bento/ubuntu-22.04",
    OsType.BLACKARCH_ROLLING: "archlinux/archlinux",
    OsType.TAILS_6: "debian/bookworm64",
    OsType.WHONIX_17: "debian/bookworm64",
    # ---- Router / firewall appliance OS — emulated on Ubuntu
    OsType.OPENWRT_23: SAFE_FALLBACK_BOX,
    # VyOS has no official Vagrant box but the vyos-build repo publishes a current/rolling
    # one at vyos/current. Allow the user to override it with LABFORGE_VYOS_BOX for a
    # self-built ISO; unset uses the community rolling box.
    OsType.VYOS_1_4: _env_box("LABFORGE_VYOS_BOX", "vyos/current"),
    OsType.ROUTEROS_7: SAFE_FALLBACK_BOX,
    OsType.CISCO_IOS_XE: SAFE_FALLBACK_BOX,
    OsType.JUNIPER_JUNOS_22: SAFE_FALLBACK_BOX,
    # pfSense and OPNsense: no reliable community Vagrant box exists. Users supply an OVA
    # they own, prep it into a Vagrant box once (scripts/prep-ova-box.sh), then set the
    # LABFORGE_PFSENSE_BOX / LABFORGE_OPNSENSE_BOX env to its box name. Unset → Ubuntu
    # fallback (the historical behaviour; stand-in installer kicks in).
    OsType.PFSENSE_2_7: _env_box("LABFORGE_PFSENSE_BOX", SAFE_FALLBACK_BOX),
    OsType.OPNSENSE_24: _env_box("LABFORGE_OPNSENSE_BOX", SAFE_FALLBACK_BOX),
    OsType.FORTIOS_7: SAFE_FALLBACK_BOX,
    OsType.PANOS_11: SAFE_FALLBACK_BOX,
    OsType.SOPHOS_XG_19: SAFE_FALLBACK_BOX,
    # ---- ICS / embedded — emulated on Ubuntu via OpenPLC etc.
    OsType.VXWORKS_7: SAFE_FALLBACK_BOX,
    OsType.SIEMENS_SIMATIC: SAFE_FALLBACK_BOX,
    OsType.SCHNEIDER_MODICON: SAFE_FALLBACK_BOX,
    OsType.RASPBIAN_12: "debian/bookworm64",
    OsType.QNX_NEUTRINO: SAFE_FALLBACK_BOX,
    # ---- Camera firmware — emulated on Ubuntu via MediaMTX
    OsType.IP_CAMERA_FIRMWARE: SAFE_FALLBACK_BOX,
}

# Whether a given OsType has a "real" Vagrant box (used to flag emulated
# nodes in the generated README). PARROT_SECURITY still boots on
# bento/ubuntu-22.04 (no public Parrot box exists) and is correctly flagged
# emulated for that. KALI_ROLLING now boots the real kalilinux/rolling box
# (see BOX_MAP) and belongs here.
_REAL_BOX_OSES = {
    OsType.WINDOWS_10, OsType.WINDOWS_11,
    OsType.WINDOWS_SERVER_2019, OsType.WINDOWS_SERVER_2022,
    OsType.UBUNTU_2204, OsType.UBUNTU_2404,
    OsType.DEBIAN_12, OsType.CENTOS_STREAM_9,
    OsType.ALPINE_LATEST, OsType.FREEBSD_14,
    OsType.KALI_ROLLING,
    OsType.ARCH_ROLLING,
    OsType.RASPBIAN_12,
}


def is_emulated_os(os: OsType) -> bool:
    return os not in _REAL_BOX_OSES


# Vagrant provider names differ from our LabConfig enum: the official
# Vagrant VMware plugin registers itself as ``vmware_desktop`` for
# Workstation and Fusion (including the Apple Silicon host),
# not ``vmware``. The Vagrantfile and the ``--provider`` CLI flag must
# both use the registered plugin name or Vagrant errors with "Provider
# 'vmware' could not be found". Keep this mapping in one place so the
# generator and the build runner can't drift.
_VAGRANT_PROVIDER_NAMES: dict[Provider, str] = {
    Provider.VIRTUALBOX: "virtualbox",
    Provider.VMWARE: "vmware_desktop",
    Provider.LIBVIRT: "libvirt",
}


def vagrant_provider_name(provider: Provider) -> str:
    return _VAGRANT_PROVIDER_NAMES.get(provider, provider.value)


@dataclass(frozen=True)
class GeneratedArtifacts:
    vagrantfile: str
    provisioner_scripts: dict[str, str]
    hosts_file: str
    readme: str
    # A role with no curated installer, or a CVE that is a stub or notes-only (see
    # provisioners/cve_lookup.is_fully_provisioned) — things the build will silently do nothing
    # for. Also written into build.log and the README, the same way the Docker generator's
    # warnings are.
    warnings: list[str] = field(default_factory=list)
    # Vulnerability Packs: per-host post-build check scripts (verify/<host>.sh) ...
    verify_scripts: dict[str, str] = field(default_factory=dict)
    # ... and mirrored pinned downloads to ship with the lab (artifacts/<name> -> mirror path),
    # uploaded into each machine before its provisioner runs.
    artifact_files: dict[str, Path] = field(default_factory=dict)


def _safe_slug(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", value.strip()).strip("-")
    return slug.lower() or "node"


def bash_q(value: object) -> str:
    """Render ``value`` as a POSIX-shell-safe quoted token.

    Use this filter on EVERY template interpolation that lands inside a
    bash command, even when the source field is regex-validated — the
    schema can be relaxed later, and tojson-style universal escaping is
    cheaper than auditing each callsite again.
    """
    return shlex.quote("" if value is None else str(value))


def ps_q(value: object) -> str:
    """Render ``value`` as a single-quoted PowerShell string literal.

    PowerShell single quotes are inert except for the single-quote
    character itself, which is escaped by doubling. Use this for any
    string interpolated into a PowerShell command — including SecureString
    payloads, hostnames, and IPs surfaced by the topology.
    """
    s = "" if value is None else str(value)
    return "'" + s.replace("'", "''") + "'"


def _jinja_env() -> Environment:
    settings = get_settings()
    env = Environment(
        loader=FileSystemLoader(str(settings.jinja_dir)),
        # No HTML/XML is ever produced here — only shell, PowerShell,
        # Vagrantfile and Markdown. autoescape must be fully off:
        # select_autoescape(default=False) still leaves default_for_string
        # True, so anything rendered via env.from_string (every role
        # installer snippet) had its interpolated values HTML-escaped. A
        # password containing `&`, `<` or `>` (all schema-allowed) then
        # reached the box as `&amp;`/`&lt;`/`&gt;`, breaking AD DSRM
        # SecureString setup, MySQL root passwords and Wazuh manager IPs.
        autoescape=False,
        undefined=StrictUndefined,
        keep_trailing_newline=True,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["bash_q"] = bash_q
    env.filters["ps_q"] = ps_q
    return env


def _nat_mac(topology_name: str, hostname: str, lab_id: int | None = None) -> str:
    """Stable VMware NAT-adapter MAC for a Windows node on vmware_desktop.

    Different seed prefix from _lab_mac so a NAT MAC and a lab MAC cannot
    collide for the same host, even if the hash does. Same OUI range
    (00:50:56:00:00:00 - 00:50:56:3F:FF:FF).
    """
    seed = f"nat|{lab_id}|{topology_name}|{hostname}" if lab_id is not None else f"nat|{topology_name}|{hostname}"
    digest = hashlib.sha256(seed.encode()).digest()
    host_bits = int.from_bytes(digest[:3], "big") & 0x3FFFFF
    return f"005056{host_bits:06X}"


def _nat_ip(
    nat_subnet: str,
    nat_prefix: int,
    topology_name: str,
    hostname: str,
    taken: set[str],
    lab_id: int | None = None,
) -> str | None:
    """Pick a free address in the lower half of the NAT subnet for one node.

    vagrant-vmware-desktop's base_address only accepts the lower half of the
    NAT subnet (up to .127 on a /24). .1 and .2 are the host and the gateway,
    so we start at .3 and probe deterministically from a hashed offset. Two
    hosts in the same build (same lab_id) keep different offsets because the
    hostname is in the seed; ``taken`` is the running set of IPs already
    assigned in this build so a hash collision still resolves.

    Returns None when the NAT subnet is too small to carry any free address
    in the plugin-allowed range.
    """
    try:
        net = ipaddress.IPv4Network(f"{nat_subnet}/{nat_prefix}", strict=False)
    except (ValueError, ipaddress.AddressValueError):
        return None
    base = int(net.network_address)
    half = int(net.broadcast_address) - base
    # Plugin cap: lower half only. On a /24 half=255, so usable 3..127.
    upper = min(half // 2, 127)
    if upper < 3:
        return None
    seed = f"ip|{lab_id}|{topology_name}|{hostname}" if lab_id is not None else f"ip|{topology_name}|{hostname}"
    digest = hashlib.sha256(seed.encode()).digest()
    span = upper - 3 + 1
    start = int.from_bytes(digest[:4], "big") % span
    for step in range(span):
        offset = 3 + ((start + step) % span)
        candidate = str(ipaddress.IPv4Address(base + offset))
        if candidate not in taken:
            return candidate
    return None


def _lab_mac(topology_name: str, hostname: str, leg_index: int, lab_id: int | None = None) -> str:
    """Stable MAC for a Windows-on-VMware lab adapter.

    VMware's manually-settable OUI range is 00:50:56:00:00:00 through
    00:50:56:3F:FF:FF (22 free bits). We derive those 22 bits from
    sha256(lab_id|topology_name|hostname|leg_index); same lab + same host +
    same leg always yields the same MAC. Including the lab id keeps two
    labs built from the same template on one host from handing both VMs
    the same MAC on the same vmnet, which would make Windows DAD mark the
    second one Duplicate and Vagrant hang waiting for an IP. When lab_id
    is None (the download-zip path has no lab row) the seed falls back to
    the original tuple, so zips of the same template stay reproducible.
    Returned without colons, matching the DetectionLab convention.
    """
    seed = f"{lab_id}|{topology_name}|{hostname}|{leg_index}" if lab_id is not None else f"{topology_name}|{hostname}|{leg_index}"
    digest = hashlib.sha256(seed.encode()).digest()
    host_bits = int.from_bytes(digest[:3], "big") & 0x3FFFFF
    return f"005056{host_bits:06X}"


def _prefix_from_netmask(netmask: str | None) -> int | None:
    """Convert a dotted netmask ("255.255.255.0") to a CIDR prefix (24)."""
    if not netmask:
        return None
    try:
        return ipaddress.IPv4Network(f"0.0.0.0/{netmask}", strict=False).prefixlen
    except (ValueError, ipaddress.NetmaskValueError):
        return None


def _parse_role(role: str) -> tuple[str, str | None]:
    """Split a role string like ``wazuh@4.9.0`` into ``("wazuh", "4.9.0")``."""
    if "@" in role:
        bare, version = role.split("@", 1)
        return bare, version
    return role, None


def _compute_endpoints(topology: LabConfig) -> dict[str, str]:
    """Discover well-known service IPs from the topology so role installers
    can wire agents up automatically (Wazuh agent → Wazuh manager, etc.)."""
    endpoints: dict[str, str] = {}
    role_to_endpoint = {
        # Only the manager role should populate this key. "wazuh" (the
        # agent role) must NOT map here too: it previously did, under the
        # assumption that only the manager node ever carries it — but an
        # agent node processed earlier than the manager (e.g. ap-target
        # before siem in the WiFi lab) would then claim this slot with
        # its own IP first, pointing every agent's enrollment at itself
        # instead of the real manager. Confirmed in the wild: ap-target's
        # wazuh-agent was stuck retrying enrollment against 10.71.0.20
        # (itself) instead of siem's 10.71.0.30.
        "wazuh-manager": "wazuh_manager_ip",
        "splunk-enterprise": "splunk_indexer_ip",
        "splunk-uf-receiver": "splunk_indexer_ip",
        "elasticstack": "elastic_ip",
        "elastic": "elastic_ip",
        "kibana": "kibana_ip",
        "grafana": "grafana_ip",
        "ollama": "ollama_ip",
        "mongodb": "mongodb_ip",
        "openplc": "openplc_ip",
        "mediamtx": "mediamtx_ip",
        "freeradius": "radius_server_ip",
    }
    for node in topology.nodes:
        if node.type == NodeType.INTERNET:
            continue
        for role in node.config.roles:
            bare, _ = _parse_role(role)
            key = role_to_endpoint.get(bare)
            if key and key not in endpoints:
                endpoints[key] = node.config.ip
    return endpoints


def _render_role_block(
    env: Environment,
    role: str,
    *,
    node: TopologyNode,
    topology: LabConfig,
    endpoints: dict[str, str],
    is_windows_node: bool,
) -> dict[str, str]:
    """Render the install snippet for a single role into a label + body."""
    bare, version = _parse_role(role)
    snippet: RoleSnippet | None = (
        windows_snippet(bare) if is_windows_node else linux_snippet(bare)
    )
    label_version = f" ({version})" if version else ""
    if snippet is None:
        body = (
            f"# Role '{bare}'{label_version}: no curated installer.\n"
            f"# Edit this block to provision it. See "
            f"apps/api/labforge_core/provisioners/role_installers.py to add one.\n"
        )
        return {
            "label": bare,
            "version": version or "",
            "description": "no curated installer",
            "body": body,
        }
    rendered = env.from_string(snippet.script).render(
        node=node,
        topology=topology,
        endpoints=endpoints,
        version=version,
    )
    return {
        "label": snippet.role_id + label_version,
        "version": version or "",
        "description": snippet.description,
        "body": rendered,
    }


def _coverage_warnings(topology: LabConfig, plans: dict[str, NodePlan] | None = None) -> list[str]:
    """Roles with no curated installer, and CVEs that are a stub or notes-only — the things a
    build will produce no error for but also won't actually set up. Mirrors the Docker
    generator's warnings, which the Launch dialog and README already show for that provider."""
    warnings: list[str] = []
    for node in topology.nodes:
        if not _is_provisionable(node):
            continue
        host = node.config.hostname
        windows = is_windows(node)
        for role in node.config.roles:
            bare, _ = _parse_role(role)
            snippet = windows_snippet(bare) if windows else linux_snippet(bare)
            if snippet is None:
                warnings.append(f"{host}: role '{bare}' has no curated installer, nothing was installed for it")
            elif role_fidelity.fidelity_of(
                bare, snippet.script, platform="windows" if windows else "linux"
            ) == role_fidelity.LABEL_ONLY:
                warnings.append(
                    f"{host}: role '{bare}' is label only — it tags the node for CVE matching "
                    "but installs nothing"
                )
        plan = (plans or {}).get(node.id)
        if plan is not None:
            warnings.extend(plan.warnings)
            unresolved = plan.unresolved_cves
        else:
            unresolved = list(node.config.cves)
        for cve in unresolved:
            payload = resolve_cve_payload(cve)
            if not payload.known:
                warnings.append(f"{host}: {cve} has no curated provisioner, only a stub comment was added")
            elif not payload.fully_provisioned:
                warnings.append(f"{host}: {cve} is notes only ({payload.description}) — nothing vulnerable was set up")
    return list(dict.fromkeys(warnings))


def _render_node(
    env: Environment,
    node: TopologyNode,
    *,
    topology: LabConfig,
    endpoints: dict[str, str],
    plan: NodePlan | None = None,
) -> tuple[str, str]:
    """Return (script_filename, script_contents) for a node."""
    unresolved = plan.unresolved_cves if plan is not None else list(node.config.cves)
    cve_blocks = [resolve_cve_payload(cve) for cve in unresolved]
    extension = "ps1" if is_windows(node) else "sh"
    filename = f"provision_{_safe_slug(node.config.hostname)}.{extension}"
    template_name = (
        "provision_windows.ps1.j2" if is_windows(node) else "provision_linux.sh.j2"
    )
    install_blocks = [
        _render_role_block(
            env,
            role,
            node=node,
            topology=topology,
            endpoints=endpoints,
            is_windows_node=is_windows(node),
        )
        for role in node.config.roles
    ]
    if plan is not None and plan.uses:
        lock = load_lock()
        install_blocks += [
            install_block(use, node, topology, endpoints, lock) for use in plan.uses
        ]
    if subnets.applies_to(topology, node):
        install_blocks.append(subnets.install_block(topology, node))
    if segmentation.applies_to(topology, node):
        # Last, so roles and packs install with the network still open; it filters inbound only.
        install_blocks.append(segmentation.install_block(topology, node))
    contents = env.get_template(template_name).render(
        node=node,
        topology=topology,
        is_dc=node.type == NodeType.DOMAIN_CONTROLLER,
        prefix_len=topology.network_cidr.split("/")[-1],
        cve_blocks=cve_blocks,
        install_blocks=install_blocks,
        endpoints=endpoints,
    )
    return filename, contents


def _is_provisionable(node: TopologyNode) -> bool:
    """Skip nodes that represent abstract external endpoints (e.g. internet)."""
    return node.type != NodeType.INTERNET


def generate_artifacts(
    topology: LabConfig,
    *,
    include_readme: bool = True,
    include_hosts_file: bool = True,
    box_overrides: dict[OsType, str] | None = None,
    box_architectures: dict[OsType, str] | None = None,
    lab_id: int | None = None,
    host_nat_subnet: str | None = None,
    host_nat_prefix: int | None = None,
) -> GeneratedArtifacts:
    if topology.provider is Provider.DOCKER:
        raise ValueError(
            "topology.provider is 'docker': use the docker-compose target, not the Vagrant generator"
        )
    env = _jinja_env()
    boxes = {**BOX_MAP, **(box_overrides or {})}

    provisionable_nodes = [n for n in topology.nodes if _is_provisionable(n)]
    external_nodes = [n for n in topology.nodes if not _is_provisionable(n)]
    endpoints = _compute_endpoints(topology)
    plans = plan_topology(topology)
    pack_errors = [e for plan in plans.values() for e in plan.errors]
    if pack_errors:
        raise PackError("; ".join(pack_errors))
    warnings = _coverage_warnings(topology, plans)
    upload = vm_artifact_files(plans)

    provisioners: dict[str, tuple[str, TopologyNode]] = {}
    for node in provisionable_nodes:
        filename, contents = _render_node(
            env, node, topology=topology, endpoints=endpoints, plan=plans.get(node.id)
        )
        provisioners[node.id] = (filename, node)
        provisioners[f"__contents__:{filename}"] = (contents, node)  # type: ignore[assignment]

    # Vagrant brings machines up one at a time in the order they are defined, so
    # start order is the order of the definitions: waves first, then a delay
    # trigger for machines set to wait a fixed time.
    order, _loop = startup_order.waves(topology)
    rank = {h: i for i, h in enumerate(h for wave in order for h in wave)}
    provisionable_nodes = sorted(provisionable_nodes, key=lambda n: rank.get(n.config.hostname, 0))
    vagrant_nodes = []
    provider_name = vagrant_provider_name(topology.provider)
    # NAT pinning (S48): when the host has a known vmnet8 NAT subnet,
    # give each VM a stable NAT MAC + NAT IP, and set m.winrm.host to that IP
    # on Windows. Vagrant then skips the plugin's racy dhcplease-by-MAC
    # lookup entirely for WinRM. Linux needs it as well: after Vagrant has set
    # the hostname, VMware's lease file can hold two leases for one MAC with
    # different names. The utility then refuses both ("Multiple valid lease
    # entries") and Vagrant says "not yet ready for SSH" until one runs out.
    # With a reservation it falls back to the reserved address. A downloaded
    # zip without a host context (host_nat_subnet=None) leaves these out.
    nat_pinning_available = (
        provider_name == "vmware_desktop"
        and host_nat_subnet is not None
        and host_nat_prefix is not None
    )
    nat_taken_ips: set[str] = set()
    nat_taken_macs: set[str] = set()
    for node in provisionable_nodes:
        filename = provisioners[node.id][0]
        box = boxes.get(node.config.os, SAFE_FALLBACK_BOX)
        architecture = (box_architectures or {}).get(node.config.os)
        # Windows guests on vmware_desktop need a MAC on each lab NIC plus a
        # first-provisioner that sets the inner IP by MAC. Vagrant's own
        # Windows guest cap skips the IP step on VMware (and only there) so
        # without this, the private_network attaches but the guest has no
        # lab address. See labforge_set_lab_nic.ps1 and the Vagrantfile.j2
        # Windows+VMware block.
        windows_on_vmware = provider_name == "vmware_desktop" and is_windows(node)
        node_legs = list(subnets.legs(topology, node))
        main_netmask = next((leg.netmask for leg in node_legs if leg.ip == node.config.ip), None)
        legs_list: list[dict] = []
        vmware_lab_nics: list[dict] = []
        leg_counter = 0
        node_nat_mac: str | None = None
        node_nat_ip: str | None = None
        if windows_on_vmware:
            main_prefix = _prefix_from_netmask(main_netmask) or 24
            main_mac = _lab_mac(topology.name, node.config.hostname, leg_counter, lab_id=lab_id)
            vmware_lab_nics.append({"mac": main_mac, "ip": node.config.ip, "prefix": main_prefix})
            node_main_mac: str | None = main_mac
        else:
            node_main_mac = None
        if nat_pinning_available:
            # Keep the NAT MAC off any lab MAC the build already pinned.
            candidate_mac = _nat_mac(topology.name, node.config.hostname, lab_id=lab_id)
            # One re-roll attempt with leg_counter hashed in, in the
            # unlikely case the NAT and lab OUI hashes collide.
            if candidate_mac == node_main_mac or candidate_mac in nat_taken_macs:
                candidate_mac = _nat_mac(
                    topology.name, node.config.hostname + "/retry", lab_id=lab_id
                )
            node_nat_mac = candidate_mac
            nat_taken_macs.add(node_nat_mac)
            node_nat_ip = _nat_ip(
                host_nat_subnet or "",
                host_nat_prefix or 24,
                topology.name,
                node.config.hostname,
                nat_taken_ips,
                lab_id=lab_id,
            )
            if node_nat_ip:
                nat_taken_ips.add(node_nat_ip)
            else:
                # NAT subnet too small to pin; leave the plugin on its
                # default lookup for this host, same as a download zip.
                node_nat_mac = None
        for leg in node_legs:
            if leg.ip == node.config.ip:
                continue
            leg_counter += 1
            # mac is always present so the Vagrantfile template's
            # ``{% if leg.mac %}`` guard doesn't trip StrictUndefined on
            # non-Windows-on-VMware legs that legitimately don't need one.
            leg_entry: dict = {"ip": leg.ip, "netmask": leg.netmask, "mac": None}
            if windows_on_vmware:
                mac = _lab_mac(topology.name, node.config.hostname, leg_counter, lab_id=lab_id)
                prefix = _prefix_from_netmask(leg.netmask) or 24
                leg_entry["mac"] = mac
                vmware_lab_nics.append({"mac": mac, "ip": leg.ip, "prefix": prefix})
            legs_list.append(leg_entry)
        # Portable ZIPs are resolved on the machine that runs Vagrant. The
        # default Debian publisher does not ship a VMware ARM64 build.
        arm64_box = (
            "bento/debian-12"
            if architecture is None and topology.provider is Provider.VMWARE
            and node.config.os is OsType.DEBIAN_12 and box == BOX_MAP[OsType.DEBIAN_12]
            else None
        )
        vagrant_nodes.append(
            {
                "id": node.id,
                "hostname": node.config.hostname,
                "box": box,
                "box_architecture": architecture,
                "arm64_box": arm64_box,
                "is_windows": is_windows(node),
                "is_emulated": is_emulated_os(node.config.os),
                "os_label": node.config.os.value,
                "ip": node.config.ip,
                "netmask": main_netmask,
                "main_mac": node_main_mac,
                "nat_mac": node_nat_mac,
                "nat_ip": node_nat_ip,
                "legs": legs_list,
                "vmware_lab_nics": vmware_lab_nics,
                "memory_mb": node.config.memory_mb,
                "cpus": node.config.cpus,
                "provision_script": f"provision/{filename}",
                "artifacts": upload.get(node.id, []),
                "node_type": node.type.value,
                "usb_vendor_id": node.config.usb_vendor_id,
                "usb_product_id": node.config.usb_product_id,
                "gui": node.config.gui,
                "start_delay_seconds": (
                    node.config.start_delay_seconds
                    if node.config.start_wait == "delay"
                    and any(d != node.config.hostname for d in node.config.start_after)
                    else 0
                ),
                # Out-of-tree kernel modules need headers for the running kernel;
                # the box's own kernel is usually gone from the apt archive, so
                # these nodes get a kernel upgrade + reboot before provisioning.
                "needs_kernel_upgrade": any(
                    _parse_role(r)[0] == "atbm-wifi-driver" for r in node.config.roles
                )
                and not is_windows(node),
                # RTL8188FU needs mainline AP-mode + MFP support (kernel >= 6.10),
                # which predates the box's stock 6.1 kernel and a plain
                # `linux-image-amd64` bump (still 6.1.x in bookworm's own archive) —
                # kept as its own flag rather than folded into needs_kernel_upgrade
                # because that one installs a kernel the AltoBeam driver's pinned
                # 6.1 patch (see role_installers._ATBM_PATCH_B64) is not written for.
                "needs_backports_kernel": any(
                    _parse_role(r)[0] == "rtl8188fu-wifi-driver" for r in node.config.roles
                )
                and not is_windows(node),
            }
        )

    # Only matters for nodes with usb_vendor_id/usb_product_id set, but it's
    # a single cheap probe so it's simplest to always compute: without the
    # (separately-licensed) VirtualBox Extension Pack, USB passthrough only
    # gets a USB 1.1 (OHCI) controller, which silently breaks USB 2.0 wifi
    # dongles — they enumerate but their driver never brings up a wiphy.
    usb_ehci_available = topology.provider is Provider.VIRTUALBOX and hostenv.virtualbox_extpack_installed()

    vagrantfile = env.get_template("Vagrantfile.j2").render(
        topology=topology,
        vagrant_nodes=vagrant_nodes,
        external_nodes=external_nodes,
        vagrant_provider=vagrant_provider_name(topology.provider),
        detect_architecture=any(n["box_architecture"] is None for n in vagrant_nodes),
        usb_ehci_available=usb_ehci_available,
    )

    hosts_file = ""
    if include_hosts_file:
        hosts_file = "\n".join(
            f"{n.config.ip}\t{n.config.hostname}"
            for n in provisionable_nodes
        ) + "\n"

    readme = ""
    if include_readme:
        readme = env.get_template("README.md.j2").render(
            topology=topology,
            vagrant_nodes=vagrant_nodes,
            box_map=boxes,
            external_nodes=external_nodes,
            warnings=warnings,
            cve_status=lambda cve: resolve_cve_payload(cve),
            segmentation=(
                {h: r for h, r in segmentation.summary(topology).items()
                 if any(n.config.hostname == h and segmentation.applies_to(topology, n) for n in topology.nodes)}
                if topology.enforce_edges and topology.provider.value != "docker" else None
            ),
        )

    verify_scripts: dict[str, str] = {}
    for node in provisionable_nodes:
        plan = plans.get(node.id)
        script = verify_script(node, topology, plan.uses) if plan is not None else None
        if script:
            verify_scripts[node.config.hostname] = script
    artifact_files = {
        f"artifacts/{name}": mirror_path(name) for names in upload.values() for name in names
    }

    flat_scripts: dict[str, str] = {}
    for key, value in provisioners.items():
        if key.startswith("__contents__:"):
            filename = key.split(":", 1)[1]
            flat_scripts[filename] = value[0]  # type: ignore[index]

    # Ship the lab-NIC fixer script alongside the per-node provisioners
    # whenever at least one Windows-on-VMware guest needs it. Vagrant's own
    # Windows guest cap refuses to set the private_network IP on that
    # provider pair; see labforge_set_lab_nic.ps1 for the rest.
    if any(n.get("vmware_lab_nics") for n in vagrant_nodes):
        flat_scripts["labforge_set_lab_nic.ps1"] = (
            Path(get_settings().jinja_dir) / "labforge_set_lab_nic.ps1"
        ).read_text(encoding="utf-8")

    # Ship the hostname-setter whenever any Windows guest is in the lab. We
    # own the rename instead of Vagrant on every provider, because Vagrant's
    # built-in `shutdown /r /t 5` reboot step on Windows raises WinRM
    # connection refused with no retry on vmware_desktop; same path on
    # VirtualBox is less fragile but the same script is harmless either
    # way, so keep behaviour uniform.
    if any(n["is_windows"] for n in vagrant_nodes):
        flat_scripts["labforge_set_hostname.ps1"] = (
            Path(get_settings().jinja_dir) / "labforge_set_hostname.ps1"
        ).read_text(encoding="utf-8")

    return GeneratedArtifacts(
        vagrantfile=vagrantfile,
        provisioner_scripts=flat_scripts,
        hosts_file=hosts_file,
        readme=readme,
        warnings=warnings,
        verify_scripts=verify_scripts,
        artifact_files=artifact_files,
    )


def generate_zip(
    topology: LabConfig,
    *,
    include_readme: bool = True,
    include_hosts_file: bool = True,
    target: str = "vagrant",
    publish: str = "loopback",
    project: str | None = None,
) -> bytes:
    """Build the downloadable zip for either target.

    ``target='vagrant'`` (default) — Vagrantfile + per-node provisioner
    scripts. ``target='docker-compose'`` — docker-compose.yml + env/ +
    fallback notes for nodes that need a real VM.

    Both targets ship the same ``topology.json`` source-of-truth and a
    ``manifest.json`` with sha256 digests + tool/schema versions so the
    bundle is reproducibly identifiable.
    """
    file_contents: dict[str, str | bytes] = {}

    if target == "vagrant":
        artifacts = generate_artifacts(
            topology,
            include_readme=include_readme,
            include_hosts_file=include_hosts_file,
        )
        file_contents["Vagrantfile"] = artifacts.vagrantfile
        for filename, body in artifacts.provisioner_scripts.items():
            file_contents[f"provision/{filename}"] = body
        if artifacts.hosts_file:
            file_contents["hosts"] = artifacts.hosts_file
        if artifacts.readme:
            file_contents["README.md"] = artifacts.readme
        for host, script in artifacts.verify_scripts.items():
            file_contents[f"verify/{host}.sh"] = script
        for rel, src in artifacts.artifact_files.items():
            file_contents[rel] = src.read_bytes()
    elif target == "docker-compose":
        files, _artifacts = build_compose_bundle(
            topology,
            publish=publish,
            project=project,
            include_readme=include_readme,
            include_hosts_file=include_hosts_file,
        )
        file_contents.update(files)
    else:
        raise ValueError(f"Unknown target: {target!r}")

    file_contents["topology.json"] = topology.model_dump_json(indent=2)
    manifest = build_manifest(topology, file_contents=file_contents, target=target)
    file_contents["manifest.json"] = manifest

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for zip_filename, zip_body in file_contents.items():
            zf.writestr(zip_filename, zip_body)
    return buf.getvalue()
