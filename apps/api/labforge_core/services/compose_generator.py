"""Docker runtime generator: topology -> docker-compose project.

This is the renderer behind both the in-app **Build** button (``provider:
docker``) and ``POST /generate?target=docker-compose``. It returns a complete
project directory as ``{relative path: content}`` so callers can write it to a
workspace or zip it without caring which.

What a bundle contains::

    docker-compose.yml          services, one lab network, named volumes
    env/<host>.env              per-container environment (credentials, role env)
    build/<role>/...            Dockerfiles for the custom roles that need building
    notes/<host>.txt            why a node was NOT started as a container
    README.md                   commands, URLs, and the warnings from generation
    topology.json               the source of truth (added by the callers)

Design notes
------------
* Nothing is published to the host unless asked. ``publish="loopback"`` binds
  each role's ports to ``127.0.0.1`` only, so intentionally vulnerable services
  are never reachable from the LAN. ``publish="none"`` publishes nothing.
* There is no ``container_name``: Compose names containers after the project, so
  two labs with the same hostnames cannot collide.
* Nodes that cannot run as a container (Windows, routers, firewalls, appliance
  OSes with no image) are skipped with a note rather than silently replaced by
  an empty Alpine.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import socket
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

import yaml  # provided indirectly by uvicorn[standard] -> pyyaml
from labforge_schema import LabConfig, NodeType, Provider, TopologyNode

from labforge_core.packs import PackError
from labforge_core.packs.artifacts import load_lock
from labforge_core.packs.render import NodePlan, docker_service, plan_topology, verify_script
from labforge_core.services import (
    branch_networks,
    hostenv,
    lab_dns,
    lab_gateway,
    windows_oem,
    windows_report,
)
from labforge_core.services.docker_roles import (
    DOCKER_ROLES,
    OS_FALLBACK_BUILD,
    OS_FALLBACK_IMAGE,
    DockerRole,
    image_platform,
    lookup,
    parse_role,
    render_template,
)

ROLE_BUILD_ROOT = Path(__file__).resolve().parent.parent / "docker_roles"

# Node types with no container path at all, regardless of role: nothing today can stand in for
# a real domain controller, and "internet" is a symbolic node on every provider.
_HARD_VM_ONLY: set[NodeType] = {
    NodeType.DOMAIN_CONTROLLER,
    NodeType.INTERNET,
}
# Node types that need a real VM only when the node's own role doesn't resolve to a container.
# A firewall/router tagged 'pfsense', 'opnsense' or 'frr', or a camera tagged 'mediamtx', has a
# real Docker role (see docker_roles.py) and runs as a container like anything else; the same
# node type with no role, or an unrecognized one, still correctly falls back to "needs a VM"
# instead of silently becoming an inert bare-OS container with nothing configured.
_SOFT_VM_ONLY: set[NodeType] = {
    NodeType.FIREWALL,
    NodeType.ROUTER,
    NodeType.CAMERA,
    NodeType.ICS_HMI,
}
_VM_ONLY: set[NodeType] = _HARD_VM_ONLY | _SOFT_VM_ONLY

_PROJECT_RE = re.compile(r"[^a-z0-9_-]+")

# Windows guests run as a real Windows VM inside a container (the dockur/windows
# image, which uses KVM). This is not a "Windows container": it has a desktop,
# registry, event log and Defender, and it needs /dev/kvm in the Docker engine.
WINDOWS_IMAGE = "dockurr/windows:latest"
_WINDOWS_VERSION = {
    "windows_10": "10",
    "windows_11": "11",
    "windows_server_2019": "2019",
    "windows_server_2022": "2022",
}
# dockurr/windows itself refuses less than 2 GB for Windows 10.
WINDOWS_MIN_RAM_MB = 2048
# A Windows node with the role ``golden-image@<name>`` starts from that saved local disk
# (see services/images.py) instead of downloading and installing Windows.
GOLDEN_ROLE = "golden-image"
# A Windows node with the role ``custom-iso@<path to an .iso on this computer>`` installs from that ISO
# instead of downloading one, so a person who owns an older or deliberately unpatched Windows image can
# use it. The dockurr/windows image looks for /custom.iso at its root.
CUSTOM_ISO_ROLE = "custom-iso"
CUSTOM_ISO_TARGET = "/custom.iso"
WINDOWS_DISK = "64G"
WINDOWS_WEB_PORT = 8006  # browser console (VNC) shown in the README
WINDOWS_RDP_PORT = 3389
# The in-guest LabForge report service (see services/windows_report.py) listens here.
WINDOWS_REPORT_PORT = windows_report.REPORT_PORT

def project_name(label: str) -> str:
    """Make a valid Compose project name (lowercase alnum, ``-`` and ``_``)."""
    name = _PROJECT_RE.sub("-", label.lower()).strip("-_")
    if not name:
        name = "lab"
    return name[:60]


@dataclass(frozen=True)
class ComposeArtifacts:
    compose_yaml: str
    env_files: dict[str, str]
    fallback_notes: dict[str, str]
    # Build contexts for custom roles: ``build/<dir>/<file>`` -> bytes.
    extra_files: dict[str, bytes] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    # hostname -> [(host_port, container_port)] for everything published.
    published_ports: dict[str, list[tuple[int, int]]] = field(default_factory=dict)
    project: str = "labforge"
    # True when the lab network has no route to the internet.
    isolated: bool = False
    # Hostnames running as Windows guests (slow first boot, need KVM).
    windows_hosts: list[str] = field(default_factory=list)
    # Vulnerability Packs: hostname -> post-build check script (verify/<host>.sh).
    verify_scripts: dict[str, str] = field(default_factory=dict)


def is_windows_guest(node: TopologyNode) -> bool:
    """A Windows node that can run as a dockur/windows container (not a DC, router, ...)."""
    return node.type not in _VM_ONLY and node.config.os.value in _WINDOWS_VERSION


def has_windows_guests(topology: LabConfig) -> bool:
    return any(is_windows_guest(n) for n in topology.nodes)


# Roles whose first boot regularly runs past the default 15 min compose --wait window
# on shared / low-spec hosts: wazuh-manager starts authd/filebeat/wazuh-db in sequence
# (agent reports ~9 min under contention), splunk-enterprise pulls ~800 MB and runs its
# ansible bootstrap, elastic's first boot provisions indices. When any of these is in
# the topology the build runner uses a longer --wait-timeout so the whole stack has
# time to go healthy rather than compose dropping it as "partial" at the first timeout.
_SLOW_FIRST_BOOT_ROLES = frozenset({"wazuh-manager", "splunk-enterprise", "elastic", "kubernetes-goat"})


def has_slow_first_boot_roles(topology: LabConfig) -> bool:
    for node in topology.nodes:
        for role in (node.config.roles or ()):
            if role in _SLOW_FIRST_BOOT_ROLES:
                return True
    return False


def _is_container_capable(node: TopologyNode, primary: DockerRole | None) -> bool:
    if node.type in _HARD_VM_ONLY:
        return False
    if node.type in _SOFT_VM_ONLY and primary is None:
        return False
    return not node.config.os.value.startswith("windows") or is_windows_guest(node)


def _peer_maps(topology: LabConfig) -> tuple[dict[str, str], dict[str, str]]:
    """First hostname / IP per role across the topology."""
    host_by_role: dict[str, str] = {}
    ip_by_role: dict[str, str] = {}
    for node in topology.nodes:
        for raw in node.config.roles:
            name, _ = parse_role(raw)
            host_by_role.setdefault(name, node.config.hostname)
            ip_by_role.setdefault(name, node.config.ip)
    return host_by_role, ip_by_role


def _content_tag(files: dict[str, bytes]) -> str:
    digest = hashlib.sha256()
    for name in sorted(files):
        digest.update(name.encode())
        digest.update(b"\0")
        digest.update(files[name])
        digest.update(b"\0")
    return digest.hexdigest()[:12]


def _read_build_dir(build_dir: str) -> dict[str, bytes]:
    root = ROLE_BUILD_ROOT / build_dir
    if not root.is_dir():
        raise FileNotFoundError(f"docker role build directory missing: {root}")
    out: dict[str, bytes] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
            rel = f"build/{build_dir}/{path.relative_to(root).as_posix()}"
            data = path.read_bytes()
            # A Windows checkout with core.autocrlf turns these into CRLF, which
            # breaks shebangs inside the Linux image. Normalising here also keeps
            # the content-hash image tag identical on every OS.
            out[rel] = hostenv.normalize_eol(data) if hostenv.looks_like_text(rel, data) else data
    return out


def _env_text(node: TopologyNode, role_env: dict[str, str], roles_label: str, siem: str | None = None) -> str:
    lines = [
        f"# {node.config.hostname} environment (generated by LabForge)",
        f"# Roles: {roles_label or '(none)'}",
        f"LABFORGE_HOSTNAME={node.config.hostname}",
        f"LABFORGE_USER={node.config.credentials.username}",
        f"LABFORGE_PASSWORD={node.config.credentials.password}",
    ]
    # Scenario Story hook. A staged role reads LABFORGE_STAGE at boot (and advances
    # when /var/ossec/labforge-stage changes). Unstaged nodes get LABFORGE_STAGE=-1
    # so role scripts can still read the var without an `[ -n ]` guard.
    stage = node.config.attack_stage if node.config.attack_stage is not None else -1
    lines.append(f"LABFORGE_STAGE={stage}")
    if node.config.attack_role:
        lines.append(f"LABFORGE_ATTACK_ROLE={node.config.attack_role}")
    # SIEM pick. Victim entrypoints (ssh-victim, phantom-victim) branch on this: when
    # unset or "wazuh", they enrol with wazuh-manager as before; otherwise they skip
    # that enrolment and the operator is expected to run a shipper sidecar.
    if siem:
        lines.append(f"LABFORGE_SIEM={siem}")
    if node.config.gateway:
        lines.append(f"LABFORGE_GATEWAY={node.config.gateway}")
    lines.extend(f"{key}={value}" for key, value in role_env.items())
    return "\n".join(lines) + "\n"


def _pick_host_port(wanted: int, taken: set[int], port_free: Callable[[int], bool] | None = None) -> int:
    """First port from ``wanted`` that no other service of this lab and nothing on the host uses."""
    port = wanted
    while (port in taken or (port_free is not None and not port_free(port))) and port < 65000:
        port += 1000 if port + 1000 < 65000 else 1
    taken.add(port)
    return port


def host_port_free(port: int) -> bool:
    """True when nothing on this computer is using ``port`` on the loopback address.

    Checks by connecting (something is listening) and by an exclusive bind (also catches the
    ranges Windows reserves for Hyper-V and WSL, which fail with WinError 10013).
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.25)
        if probe.connect_ex(("127.0.0.1", port)) == 0:
            return False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        exclusive = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
        if exclusive is not None:
            sock.setsockopt(socket.SOL_SOCKET, exclusive, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def _looks_like_bare_name(path: str) -> bool:
    """A bare filename (no slashes, no drive letter) that should resolve against the image library."""
    if not path:
        return False
    if "/" in path or "\\" in path:
        return False
    # Drive letter (C:) is not a bare name.
    return not (len(path) >= 2 and path[1] == ":")


# Default Windows ISO filenames the user may drop into images/isos/. A matching file on disk
# makes dockur skip the download and install from the local copy; no custom-iso role needed.
_WINDOWS_ISO_IMPLICIT: dict[str, str] = {
    "windows_10": "windows-10.iso",
    "windows_11": "windows-11.iso",
    "windows_server_2019": "windows-2019.iso",
    "windows_server_2022": "windows-2022.iso",
}


def custom_iso_path(node: TopologyNode) -> str | None:
    """The ISO path from a ``custom-iso@<path>`` role, or None.

    A bare filename (``custom-iso@windows-2019.iso``) resolves against the user's image library
    at ``<data_dir>/images/isos/``. An absolute or relative path is returned unchanged so
    power users can point at an ISO anywhere on disk.
    """
    from labforge_core.services import local_images

    for raw in node.config.roles:
        name, path = parse_role(raw)
        if name == CUSTOM_ISO_ROLE and path:
            if _looks_like_bare_name(path):
                found = local_images.find("iso", path)
                if found is not None:
                    return str(found)
            return path
    return None


def implicit_windows_iso(node: TopologyNode) -> str | None:
    """A local ISO LabForge found by itself for this Windows node, or None.

    Convention: if the user has dropped ``images/isos/windows-<version>.iso`` into their
    image library, use it as the install image even when no ``custom-iso`` role is set. This
    is the 'you downloaded the ISO once, reuse it on every lab' path.
    """
    from labforge_core.services import local_images

    expected = _WINDOWS_ISO_IMPLICIT.get(node.config.os.value)
    if not expected:
        return None
    found = local_images.find("iso", expected)
    return str(found) if found is not None else None


def custom_iso_problem(path: str) -> str | None:
    """Why this path cannot be used as an install ISO, or None. Docker would otherwise create a
    folder at a missing path and the guest would fail with an unclear message."""
    p = Path(path).expanduser()
    if not p.is_absolute():
        # A bare filename that reached here means local_images.find() returned nothing; point
        # the user at the exact folder they should drop the file into.
        if _looks_like_bare_name(path):
            from labforge_core.services import local_images

            folder = local_images.images_dir() / "isos"
            return (
                f"No ISO called {path!r} in your image library. "
                f"Drop it in {folder} and try again, or give a full path to it."
            )
        return f"{path} is not a full path. Give the full path of the ISO file on this computer."
    if not p.is_file():
        return f"{path} is not a file on this computer."
    if p.suffix.lower() not in {".iso", ".img"}:
        return f"{path} does not look like an install image (expected .iso or .img)."
    if p.stat().st_size < 100 * 1024 * 1024:
        return f"{path} is smaller than 100 MB, too small for a Windows install image."
    return None


def _windows_service(
    node: TopologyNode,
    warnings: list[str],
    extra_files: dict[str, bytes],
    elastic_ip: str | None = None,
) -> tuple[dict[str, object], dict[str, str]]:
    host = node.config.hostname
    ram = node.config.memory_mb
    if ram < WINDOWS_MIN_RAM_MB:
        warnings.append(
            f"{host} asks for {ram} MB, below the {WINDOWS_MIN_RAM_MB} MB a Windows guest needs; using {WINDOWS_MIN_RAM_MB} MB"
        )
        ram = WINDOWS_MIN_RAM_MB
    other_roles = [r for r in node.config.roles if parse_role(r)[0] not in (GOLDEN_ROLE, CUSTOM_ISO_ROLE)]
    if other_roles:
        warnings.append(
            f"{host} is a Windows guest: roles ({', '.join(other_roles)}) are not applied in the docker runtime"
        )
    extra_files[f"oem/{host}/install.bat"] = windows_oem.install_bat(with_setup=bool(elastic_ip), with_report=True).encode()
    extra_files[f"oem/{host}/report.ps1"] = windows_report.report_ps1().encode()
    extra_files[f"oem/{host}/report.bat"] = windows_report.report_launcher_bat().encode()
    configs = [
        {"source": f"oem-{host}", "target": "/oem/install.bat", "mode": 0o444},
        {"source": f"oem-{host}-report", "target": "/oem/report.ps1", "mode": 0o444},
        {"source": f"oem-{host}-report-bat", "target": "/oem/report.bat", "mode": 0o444},
    ]
    if elastic_ip:
        extra_files[f"oem/{host}/setup.ps1"] = windows_oem.setup_ps1(hostname=host, elastic_ip=elastic_ip).encode()
        configs.append({"source": f"oem-{host}-setup", "target": "/oem/setup.ps1", "mode": 0o444})
    # dockurr/windows (v6.06+) refuses reserved Windows account names in USERNAME with
    # 'The USERNAME value "Administrator" is reserved for a built-in Windows account'.
    # Remap the usual suspects to 'labadmin'; dockurr still puts the account in the local
    # Administrators group, so the lab's own admin-level automation (WinRM, domain join)
    # keeps working. Templates can keep calling the node's credential "Administrator" in
    # their docs; only the container-created account name changes.
    _windows_reserved = {"administrator", "guest", "system", "network", "root", "admin"}
    guest_username = node.config.credentials.username
    if guest_username.lower() in _windows_reserved:
        warnings.append(
            f"{host}: Windows reserves '{guest_username}' as a built-in account name; "
            "the dockur/windows container's local admin is created as 'labadmin' instead. "
            "The lab's own scripts and docs still see the original name in their env files."
        )
        guest_username = "labadmin"
    env = {
        "VERSION": _WINDOWS_VERSION[node.config.os.value],
        "USERNAME": guest_username,
        "PASSWORD": node.config.credentials.password,
        "RAM_SIZE": f"{ram // 1024}G" if ram % 1024 == 0 else f"{ram}M",
        "CPU_CORES": str(node.config.cpus),
        "DISK_SIZE": WINDOWS_DISK,
        # dockurr/windows measures free memory as the cgroup limit minus memory.current, and
        # memory.current includes the page cache of the 6 GB installer ISO it just downloaded.
        # With a limit of RAM_SIZE + 1 GB that left 828 MB "available", so the guest refused to
        # start with "requires at least 2.0 GB of RAM". The limit below still protects the engine.
        "RAM_CHECK": "N",
    }
    service: dict[str, object] = {
        "image": node.config.compose_image or WINDOWS_IMAGE,
        "hostname": host,
        "devices": ["/dev/kvm"],
        "cap_add": ["NET_ADMIN"],
        "stop_grace_period": "2m",
        "restart": "on-failure:3",
        "mem_limit": f"{ram + 2048}m",
        "volumes": [f"{host}-storage:/storage", f"{host}-shared:{windows_oem.SHARED_DIR}"],
        # Windows installs on the first start, which takes 30 to 60 minutes.
        "healthcheck": {
            "test": ["CMD-SHELL", f"{windows_oem.OPEN_FILE_SHARING}; test -f {windows_oem.SHARED_DIR}/{windows_oem.READY_FILE}"],
            "interval": "10s",
            "timeout": "5s",
            "retries": 30,
            "start_period": "90m",
        },
        # Injected by Compose (not a bind mount), so it also works when the API itself runs in a
        # container and the workspace path means nothing to the Docker engine.
        "configs": configs,
    }
    # The explicit custom-iso role wins; otherwise, if the user has already dropped the
    # matching ISO into their image library, LabForge skips dockur's download and installs
    # from that file.
    iso = custom_iso_path(node)
    implicit = iso is None
    if iso is None:
        iso = implicit_windows_iso(node)
    if iso and custom_iso_problem(iso) is None:
        service["volumes"] = [
            *service["volumes"],  # type: ignore[misc]
            {"type": "bind", "source": str(Path(iso).expanduser()), "target": CUSTOM_ISO_TARGET, "read_only": True},
        ]
        env.pop("VERSION", None)
        if implicit:
            warnings.append(
                f"{host} is installing from your local image library ({iso}). Delete the file "
                "from images/isos/ to make LabForge download a fresh ISO instead."
            )
        else:
            warnings.append(
                f"{host} installs from your own image ({iso}). LabForge cannot tell what patch level it has, "
                "so check it inside the machine."
            )
    return service, env


def render(
    topology: LabConfig,
    *,
    publish: str = "loopback",
    project: str | None = None,
    port_free: Callable[[int], bool] | None = None,
    own_machine: lab_gateway.GatewayOptions | None = None,
) -> ComposeArtifacts:
    if publish not in {"none", "loopback"}:
        raise ValueError(f"publish must be 'none' or 'loopback', got {publish!r}")

    proj = project_name(project or f"labforge-{topology.name}")
    host_by_role, ip_by_role = _peer_maps(topology)

    services: dict[str, dict[str, object]] = {}
    env_files: dict[str, str] = {}
    notes: dict[str, str] = {}
    extra_files: dict[str, bytes] = {}
    warnings: list[str] = []
    published: dict[str, list[tuple[int, int]]] = {}
    named_volumes: set[str] = set()
    config_docs: dict[str, dict[str, str]] = {}
    taken_ports: set[int] = set()
    isolated = False
    primary_by_host: dict[str, DockerRole | None] = {}
    windows_hosts: list[str] = []

    plans = plan_topology(topology, provider=Provider.DOCKER)
    pack_errors = [e for plan in plans.values() for e in plan.errors]
    if pack_errors:
        raise PackError("; ".join(pack_errors))
    pack_primary = _pack_primaries(topology, plans, warnings)

    # First pass: decide which primary role each node runs, so ``depends_on``
    # can tell whether a dependency exposes a healthcheck. A Vulnerability Pack with a Docker
    # platform wins over a role: it is the more specific statement of what the node runs.
    for node in topology.nodes:
        primary: DockerRole | None = pack_primary.get(node.id)
        for raw in node.config.roles:
            if primary is not None:
                break
            role, _ = lookup(raw)
            if role is not None and (role.image or role.build_dir):
                primary = role
                break
        primary_by_host[node.config.hostname] = primary
        plan = plans.get(node.id)
        warnings.extend(plan.warnings if plan else [])
        if plan:
            from labforge_core.provisioners.cve_lookup import resolve_cve_payload
            for cve in plan.unresolved_cves:
                payload = resolve_cve_payload(cve)
                if not payload.known:
                    warnings.append(f"{node.config.hostname}: {cve} has no pack yet, so nothing for it was built (only a note)")
                elif not payload.fully_provisioned:
                    warnings.append(f"{node.config.hostname}: {cve} is notes only, nothing vulnerable was set up")

    gateway = str(next(ipaddress.ip_network(topology.network_cidr, strict=False).hosts()))

    for node in topology.nodes:
        host = node.config.hostname
        if node.own_machine:  # the gateway stands there instead
            continue
        node_primary = primary_by_host.get(host)
        if not _is_container_capable(node, node_primary):
            if node.type in _SOFT_VM_ONLY:
                tried = ", ".join(node.config.roles) or "none"
                notes[host] = (
                    f"{host} ({node.type.value}, {node.config.os.value}) has no role here that "
                    f"runs in Docker (roles: {tried}). Add a role such as pfsense, opnsense or "
                    "frr, or use a VM provider for it.\n"
                )
            else:
                notes[host] = (
                    f"{host} ({node.type.value}, {node.config.os.value}) needs a full VM. "
                    "It is not started in the docker runtime; use a VM provider for it.\n"
                )
            continue

        if is_windows_guest(node):
            elastic_ip = ip_by_role.get("elastic")
            service, role_env = _windows_service(node, warnings, extra_files, elastic_ip)
            if "elastic" in host_by_role:
                # Winlogbeat in the guest ships to Elasticsearch, so wait for it.
                service["depends_on"] = {host_by_role["elastic"]: {"condition": "service_healthy"}}
            service["labels"] = {
                "labforge.managed": "true",
                "labforge.project": proj,
                "labforge.node": node.id,
            }
            service["networks"] = {"labforge": {"ipv4_address": node.config.ip}}
            service["env_file"] = [f"env/{host}.env"]
            if node.config.ip == gateway:
                warnings.append(
                    f"{host} uses {gateway}, which Docker reserves as the network gateway; pick another address"
                )
            named_volumes.update({f"{host}-storage", f"{host}-shared"})
            config_docs[f"oem-{host}"] = {"content": _compose_literal(windows_oem.install_bat(with_setup=bool(elastic_ip), with_report=True))}
            config_docs[f"oem-{host}-report"] = {"content": _compose_literal(windows_report.report_ps1())}
            config_docs[f"oem-{host}-report-bat"] = {"content": _compose_literal(windows_report.report_launcher_bat())}
            if elastic_ip:
                config_docs[f"oem-{host}-setup"] = {
                    "content": _compose_literal(windows_oem.setup_ps1(hostname=host, elastic_ip=elastic_ip))
                }
            if publish == "loopback":
                mappings = []
                rendered_ports = []
                for container_port in (WINDOWS_WEB_PORT, WINDOWS_RDP_PORT, WINDOWS_REPORT_PORT):
                    host_port = _pick_host_port(container_port, taken_ports, port_free)
                    mappings.append((host_port, container_port))
                    rendered_ports.append(f"127.0.0.1:{host_port}:{container_port}")
                service["ports"] = rendered_ports
                published[host] = mappings
            services[host] = service
            env_files[f"env/{host}.env"] = _env_text(node, role_env, ", ".join(node.config.roles), topology.siem)
            windows_hosts.append(host)
            continue

        primary = primary_by_host[host]
        ignored: list[str] = []
        for raw in node.config.roles:
            role, _ = lookup(raw)
            if role is None:
                ignored.append(f"role '{parse_role(raw)[0]}' on {host} has no container preset and is ignored")
            elif role is not primary and (role.image or role.build_dir):
                if primary is not None and primary.role_id.startswith("pack:"):
                    pack_id = primary.role_id.split(":", 1)[1]
                    plan = plans.get(node.id)
                    if plan and any(
                        u.pack.id == pack_id and role.role_id in u.pack.spec.provided_by_roles
                        for u in plan.uses
                    ):
                        continue
                ignored.append(
                    f"role '{role.role_id}' on {host} is ignored: one container runs one primary role "
                    f"(this node runs '{primary.role_id if primary else 'none'}')"
                )
            elif not (role.image or role.build_dir):
                ignored.append(f"role '{role.role_id}' on {host} has no image")
        warnings.extend(ignored)

        service = {}
        role_env = {}
        version: str | None = None
        for raw in node.config.roles:
            role, ver = lookup(raw)
            if role is primary and primary is not None:
                version = ver
                break

        values = {
            "username": node.config.credentials.username,
            "password": node.config.credentials.password,
            "hostname": host,
            "ip": node.config.ip,
            "version": version or "default",
        }
        for role_id, peer_host in host_by_role.items():
            values[f"peer:{role_id}"] = peer_host
        for role_id, peer_ip in ip_by_role.items():
            values[f"peer_ip:{role_id}"] = peer_ip
        # Every machine with a role, and the login of each: for a server that serves several of them.
        for role_id in host_by_role:
            peers = [n.config for n in topology.nodes if role_id in {parse_role(r)[0] for r in n.config.roles}]
            values[f"peers:{role_id}"] = ",".join(c.hostname for c in peers)
            values[f"login:{role_id}"] = " ".join(f"{c.credentials.username}:{c.credentials.password}" for c in peers)

        def subst(text: str, _values: dict[str, str] = values, _host: str = host) -> str:
            rendered = render_template(text, _values)
            for leftover in re.findall(r"\{(?:peer|peer_ip|peers|login):([a-z0-9-]+)\}", rendered):
                warnings.append(f"{_host} expects a node with role '{leftover}' but the topology has none")
                rendered = re.sub(r"\{(?:peer|peer_ip|peers|login):" + leftover + r"\}", leftover, rendered)
            return rendered

        if primary is not None:
            if primary.build_dir:
                built = (
                    dict(primary.build_files)
                    if primary.build_files is not None
                    else _read_build_dir(primary.build_dir)
                )
                extra_files.update(built)
                service["build"] = {"context": f"./build/{primary.build_dir}"}
                # Tag by content so an unchanged role is never rebuilt (works
                # offline, no registry lookups) and a changed one always is.
                service["image"] = f"labforge/{primary.build_dir}:{_content_tag(built)}"
            else:
                service["image"] = primary.image
                if primary.platform:
                    service["platform"] = primary.platform
            if primary.command:
                service["command"] = [subst(part) for part in primary.command]
            if primary.entrypoint is not None:
                service["entrypoint"] = [subst(part) for part in primary.entrypoint]
            role_env = {key: subst(val) for key, val in primary.environment.items()}
            if primary.healthcheck:
                service["healthcheck"] = dict(primary.healthcheck)
            for vol in primary.volumes:
                service.setdefault("volumes", []).append(subst(vol))  # type: ignore[attr-defined]
                source = vol.split(":", 1)[0]
                if source and source[0] not in "./~":
                    named_volumes.add(source)
            if primary.cap_add:
                service["cap_add"] = list(primary.cap_add)
            if primary.security_opt:
                service["security_opt"] = list(primary.security_opt)
            if primary.privileged:
                service["privileged"] = True
            if not primary.use_init:
                # Mark so the default `init: true` below is skipped for this service.
                service["_no_init"] = True
            if primary.sysctls:
                service["sysctls"] = list(primary.sysctls)
            if primary.tty:
                service["tty"] = True
                service["stdin_open"] = True
            if primary.isolate_network:
                isolated = True
            if primary.dns_from:
                dns_ip = ip_by_role.get(primary.dns_from)
                if dns_ip:
                    service["dns"] = [dns_ip]
                else:
                    warnings.append(
                        f"{host} ({primary.role_id}) works best with a '{primary.dns_from}' node "
                        "as its DNS resolver; none is in the topology"
                    )
            deps: dict[str, dict[str, str]] = {}
            for dep_role in primary.depends_on:
                dep_host = host_by_role.get(dep_role)
                if dep_host is None or dep_host == host:
                    if dep_host is None:
                        warnings.append(f"{host} ({primary.role_id}) needs a '{dep_role}' node")
                    continue
                dep_primary = primary_by_host.get(dep_host)
                healthy = bool(dep_primary and dep_primary.healthcheck)
                deps[dep_host] = {"condition": "service_healthy" if healthy else "service_started"}
            if deps:
                service["depends_on"] = deps
            if primary.note and not primary.verified:
                warnings.append(f"{host} ({primary.role_id}): {primary.note}")
            elif not primary.verified:
                warnings.append(f"{host} ({primary.role_id}): preset is not covered by the integration tests")
        else:
            os_value = node.config.os.value
            build_dir = OS_FALLBACK_BUILD.get(os_value) if not node.config.compose_image else None
            if build_dir is not None:
                # Ship docker_roles/<build_dir>/ into the compose bundle under build/<dir>/
                # and point the service at it. Same mechanism DockerRole.build_dir uses:
                # tag by content so an unchanged image is never rebuilt.
                built = _read_build_dir(build_dir)
                extra_files.update(built)
                service["build"] = {"context": f"./build/{build_dir}"}
                service["image"] = f"labforge/{build_dir}:{_content_tag(built)}"
            else:
                image = node.config.compose_image or OS_FALLBACK_IMAGE.get(os_value)
                if image is None:
                    notes[host] = (
                        f"{host} ({os_value}) has no container image and no role that "
                        "provides one. Set compose_image on the node or give it a role.\n"
                    )
                    continue
                service["image"] = image
            # Bare OS images exit at once without a long-running process.
            service["command"] = ["sleep", "infinity"]
            service["tty"] = True
            service["stdin_open"] = True

        # An explicit image on the node always wins over the role preset.
        if node.config.compose_image:
            service["image"] = node.config.compose_image
            service.pop("build", None)
            service.pop("platform", None)
            if needs := image_platform(node.config.compose_image):
                service["platform"] = needs

        service.setdefault("hostname", host)
        if service.pop("_no_init", False):
            service["init"] = False
        else:
            service["init"] = True
        service["restart"] = "on-failure:3"
        service["mem_limit"] = f"{node.config.memory_mb}m"
        service["env_file"] = [f"env/{host}.env"]
        service["networks"] = {"labforge": {"ipv4_address": node.config.ip}}
        service["labels"] = {
            "labforge.managed": "true",
            "labforge.project": proj,
            "labforge.node": node.id,
        }

        if node.config.ip == gateway and not branch_networks.applies(topology):
            warnings.append(
                f"{host} uses {gateway}, which Docker reserves as the network gateway; pick another address"
            )

        if publish == "loopback" and primary is not None and primary.ports and primary.publish_to_host:
            mappings = []
            rendered_ports = []
            for container_port in primary.ports:
                host_port = _pick_host_port(container_port, taken_ports, port_free)
                mappings.append((host_port, container_port))
                rendered_ports.append(f"127.0.0.1:{host_port}:{container_port}")
            service["ports"] = rendered_ports
            published[host] = mappings

        services[host] = service
        env_files[f"env/{host}.env"] = _env_text(
            node, role_env, ", ".join(node.config.roles), topology.siem
        )

    for node in topology.nodes:
        after = [d for d in node.config.start_after if d in services and d != node.config.hostname]
        if not after or node.config.hostname not in services:
            continue
        svc_dict = services[node.config.hostname]
        current = svc_dict.get("depends_on")
        dep_map: dict[str, dict[str, str]] = {}
        if isinstance(current, list):
            dep_map = {str(d): {"condition": "service_started"} for d in current}
        elif isinstance(current, dict):
            dep_map = {str(k): dict(v) for k, v in current.items()}
        svc_dict["depends_on"] = dep_map
        for d in after:
            has_check = "healthcheck" in services[d]
            cond = "service_healthy" if node.config.start_wait == "healthy" and has_check else "service_started"
            dep_map.setdefault(d, {"condition": cond})
        if node.config.start_wait == "delay":
            warnings.append(f"{node.config.hostname}: a fixed delay is not used on Docker labs; it starts when {', '.join(after)} has started")
        elif node.config.start_wait == "healthy" and not all("healthcheck" in services[d] for d in after):
            warnings.append(f"{node.config.hostname}: not every machine it waits for reports health, so it waits for them to start")

    network: dict[str, object] = {
        "driver": "bridge",
        "ipam": {"config": [{"subnet": topology.network_cidr}]},
        "labels": {"labforge.managed": "true", "labforge.project": proj},
    }
    dns_svc = lab_dns.service(topology, proj)
    lab_dns_ip: str | None = None
    if dns_svc is not None:
        svc, dns_files, dns_warnings = dns_svc
        svc["image"] = f"labforge/{lab_dns.BUILD_DIR}:{_content_tag(dns_files)}"
        services[lab_dns.SERVICE] = svc
        extra_files.update(dns_files)
        warnings.extend(dns_warnings)
        lab_dns_ip = str(svc["networks"]["labforge"]["ipv4_address"])
        if topology.dns.point_all_at_lab_dns:
            for name, other in services.items():
                if name != lab_dns.SERVICE and "dns" not in other and "network_mode" not in other:
                    other["dns"] = [lab_dns_ip]

    if own_machine is not None and own_machine.enabled:
        if isolated and lab_gateway.own_node(topology) is not None:
            raise lab_gateway.GatewayError(
                "Your own machine cannot join this lab: it has an analysis role, so its network is closed to the outside."
            )
        if isolated:
            warnings.append(
                "The gateway for your own machine was left out: this lab's network is internal-only (it has an "
                "analysis role), and an internal network cannot publish a port to this computer."
            )
        else:
            taken_ips = {lab_dns_ip} if lab_dns_ip else set()
            low, high = lab_gateway.PORT_RANGE
            gw_port = next(
                (p for p in range(low, high + 1) if p not in taken_ports and (port_free is None or port_free(p))), None
            )
            if gw_port is None:
                raise lab_gateway.GatewayError(f"No free port between {low} and {high} for the gateway. Close a program that uses them.")
            taken_ports.add(gw_port)
            gw_svc, gw_files, gw_warnings = lab_gateway.service(
                topology, proj, own_machine, host_port=gw_port, taken_ips=taken_ips
            )
            services[lab_gateway.SERVICE] = gw_svc
            for rel, data in gw_files.items():
                extra_files[rel] = data
            warnings.extend(gw_warnings)
            if publish == "none":
                warnings.append("Lab ports are not published, but the gateway port is, because you asked for it.")

    if isolated:
        network["internal"] = True
        warnings.append(
            "This lab includes an analysis role, so its network is internal-only: containers "
            "cannot reach the internet and host ports are not published."
        )
        for host in list(published):
            services[host].pop("ports", None)
        published.clear()

    if windows_hosts:
        warnings.append(
            f"{', '.join(windows_hosts)}: Windows guests run as real VMs inside a container. They need /dev/kvm "
            "(nested virtualization) in the Docker engine, and the first start downloads Windows and installs it "
            "(30 to 60 minutes, several GB). Later starts reuse the stored disk until the lab is destroyed."
        )
        if isolated:
            warnings.append(
                "The lab network is internal-only, so a Windows guest cannot download Windows on first start. "
                "Build it once on a lab without an analysis role, or provide the ISO."
            )

    for host, mappings in published.items():
        for host_port, container_port in mappings:
            if host_port != container_port:
                warnings.append(
                    f"{host}: port {container_port} is already taken (by another service in this lab or a program on this computer), "
                    f"so it is published on 127.0.0.1:{host_port} instead."
                )

    # SIEM sidecar auto-injection. When the lab's siem pick is splunk or elastic AND the
    # matching collector (splunk-enterprise / elastic) is in the same topology, plant one
    # shipper sidecar per victim role (ssh-victim, phantom-victim). The victim's /var/log
    # is shared with its sidecar via a named volume. When the collector is not in the
    # topology (user wants to ship elsewhere or will add their own sidecar), skip injection
    # and leave the generator exactly where it was.
    siem_pick = (topology.siem or "").lower()
    if siem_pick in ("splunk", "elastic"):
        collector_role = "splunk-enterprise" if siem_pick == "splunk" else "elastic"
        if collector_role in host_by_role:
            victim_roles = {"ssh-victim", "phantom-victim"}
            victim_password_by_host: dict[str, str] = {}
            victims: list[str] = []
            for node in topology.nodes:
                role_names = {parse_role(raw)[0] for raw in node.config.roles}
                if role_names & victim_roles and node.config.hostname in services:
                    victims.append(node.config.hostname)
                    victim_password_by_host[node.config.hostname] = node.config.credentials.password
            for victim_host in victims:
                volume_name = f"{victim_host}-logs"
                named_volumes.add(volume_name)
                victim_service = services[victim_host]
                existing_volumes = victim_service.get("volumes")
                victim_volumes = list(existing_volumes) if isinstance(existing_volumes, list) else []
                mount = f"{volume_name}:/var/log"
                if mount not in victim_volumes:
                    victim_volumes.append(mount)
                victim_service["volumes"] = victim_volumes
                sidecar_host = f"{victim_host}-shipper"
                password = victim_password_by_host.get(victim_host, "LabForge!2026")
                if siem_pick == "splunk":
                    # The official splunk/universalforwarder image's env-driven ansible
                    # bootstrap breaks on named volumes (can't change ownership, so the
                    # forward-server stanza never lands in outputs.conf). Ship our own
                    # tiny alpine+curl sidecar that tails the host auth.log and posts
                    # each line to Splunk Enterprise's HEC endpoint instead. HEC is
                    # enabled on :8088 in the splunk-enterprise role's env.
                    shipper_files = _read_build_dir("splunk-hec-shipper")
                    extra_files.update(shipper_files)
                    sidecar_service: dict[str, object] = {
                        "build": {"context": "./build/splunk-hec-shipper"},
                        "image": f"labforge/splunk-hec-shipper:{_content_tag(shipper_files)}",
                        "hostname": sidecar_host,
                        "environment": {
                            "SPLUNK_HEC_HOST": host_by_role[collector_role],
                            "SPLUNK_HEC_PORT": "8088",
                            "SPLUNK_HEC_TOKEN": "labforge-hec-token",
                            "SPLUNK_SOURCETYPE": "linux_secure",
                            "SPLUNK_INDEX": "main",
                            "SOURCE_LOG": "/host/var/log/auth.log",
                        },
                        "volumes": [f"{volume_name}:/host/var/log:ro"],
                        "depends_on": [host_by_role[collector_role], victim_host],
                        "restart": "unless-stopped",
                        "networks": {"labforge": {}},
                    }
                else:
                    sidecar_service = {
                        "image": "docker.elastic.co/beats/elastic-agent:8.14.3",
                        "hostname": sidecar_host,
                        "environment": {
                            "FLEET_ENROLL": "0",
                            "ELASTIC_HOST": f"{host_by_role[collector_role]}:9200",
                            "ELASTIC_USER": "elastic",
                            "ELASTIC_PASSWORD": password,
                        },
                        "volumes": [f"{volume_name}:/host/var/log:ro"],
                        "depends_on": [host_by_role[collector_role], victim_host],
                        "restart": "unless-stopped",
                        "networks": {"labforge": {}},
                    }
                services[sidecar_host] = sidecar_service

    # Never fetch an image that is already on this computer (this is also Compose's default;
    # stating it keeps a second build from re-downloading anything, whatever the defaults are).
    for service in services.values():
        if "image" in service and "build" not in service:
            service.setdefault("pull_policy", "missing")

    networks: dict[str, object] = {"labforge": network}
    if branch_networks.applies(topology):
        branch_nets, branch_warnings = branch_networks.split(
            topology, services, {"labforge.managed": "true", "labforge.project": proj}
        )
        networks = dict(branch_nets)
        warnings.extend(branch_warnings)
        if lab_gateway.SERVICE in services:  # it has moved to another network
            attachment = next(iter(cast(dict[str, dict[str, str]], services[lab_gateway.SERVICE]["networks"]).values()))
            info = json.loads(extra_files[lab_gateway.INFO_FILE])
            extra_files[lab_gateway.INFO_FILE] = json.dumps({**info, "gateway_ip": attachment["ipv4_address"]}, indent=2).encode()

    document: dict[str, object] = {"name": proj, "services": services, "networks": networks}
    if named_volumes:
        document["volumes"] = {name: {} for name in sorted(named_volumes)}
    if config_docs:
        document["configs"] = config_docs

    verify_scripts: dict[str, str] = {}
    for node in topology.nodes:
        plan = plans.get(node.id)
        if plan is None or node.config.hostname not in services:
            continue
        # check_only packs don't bring an image; their checks still run inside
        # the role's container via compose exec, so keep them here.
        uses = [u for u in plan.uses if u.pack.supports_docker() or u.pack.spec.check_only]
        script = verify_script(node, topology, uses)
        if script:
            verify_scripts[node.config.hostname] = script
    if lab_gateway.SERVICE in services and (script := lab_gateway.own_checks(topology)):
        verify_scripts[lab_gateway.SERVICE] = script  # from the same place as your own machine

    return ComposeArtifacts(
        compose_yaml=yaml.safe_dump(document, sort_keys=False, default_flow_style=False, width=120),
        env_files=env_files,
        fallback_notes=notes,
        extra_files=extra_files,
        warnings=list(dict.fromkeys(warnings)),
        published_ports=published,
        project=proj,
        isolated=isolated,
        windows_hosts=windows_hosts,
        verify_scripts=verify_scripts,
    )


def _pack_primaries(
    topology: LabConfig, plans: dict[str, NodePlan], warnings: list[str]
) -> dict[str, DockerRole]:
    """node id -> a DockerRole made from the node's first Docker-capable pack.

    A pack satisfied by one of the node's roles (``provided_by_roles``) leaves the role in
    charge. Further Docker packs on the same node are reported and skipped: one container
    runs one primary thing.
    """
    lock = load_lock()
    out: dict[str, DockerRole] = {}
    for node in topology.nodes:
        plan = plans.get(node.id)
        if plan is None:
            continue
        for use in plan.uses:
            if use.satisfied_by_role or not use.pack.supports_docker():
                continue
            if node.id in out:
                warnings.append(
                    f"pack {use.pack.id} on {node.config.hostname} is ignored: one container runs one "
                    f"primary pack (this node runs '{out[node.id].role_id.split(':', 1)[1]}')"
                )
                continue
            svc = docker_service(use, node, topology, lock)
            out[node.id] = DockerRole(
                role_id=f"pack:{use.pack.id}",
                image=svc.image,
                build_dir=svc.build_dir,
                build_files=svc.files if svc.build_dir else None,
                command=svc.command,
                environment=svc.environment,
                ports=svc.ports,
                healthcheck=svc.healthcheck,
                cap_add=svc.cap_add,
                verified=True,
            )
    return out


# Role id -> (path, label) for the URL list in the README.
_WEB_ROLES: dict[str, tuple[str, str]] = {
    "kibana": ("/", "Kibana"),
    "elastic": ("/", "Elasticsearch API"),
    "grafana": ("/", "Grafana"),
    "apache": ("/", "Apache"),
    "nginx": ("/", "nginx"),
    "keycloak": ("/", "Keycloak"),
    "prometheus": ("/", "Prometheus"),
    "vault": ("/ui", "Vault"),
    "openplc": ("/", "OpenPLC"),
    "openplc-boiler": ("/", "Boiler PLC"),
    "openplc-conveyor": ("/", "Conveyor PLC"),
    "openplc-substation": ("/", "Substation controller"),
    "fuxa-hmi": ("/", "Control screen"),
    "fuxa-substations": ("/", "Control screen"),
    "wordpress-site": ("/", "WordPress site"),
    "git-server": ("/", "Git server"),
    "npm-registry": ("/", "Package registry"),
    "test-camera": ("/live", "Camera"),
    "wazuh-dashboard": ("/", "Wazuh dashboard"),
    "splunk-enterprise": ("/", "Splunk"),
    "caldera-lite": ("/", "Caldera"),
    "log4shell-target": ("/", "Vulnerable app"),
    "rag-chatbot": ("/", "Chatbot"),
    "orion-standin": ("/plugins", "Orion"),
}
_HTTPS_ROLES = frozenset({"wazuh-dashboard"})


def endpoints(
    topology: LabConfig,
    published: dict[str, list[tuple[int, int]]],
    windows_hosts: list[str] | tuple[str, ...] = (),
) -> list[dict[str, object]]:
    """What the user can open from this computer: ``{host, label, url, address, kind, host_port}``."""
    by_host = {n.config.hostname: n for n in topology.nodes}
    out: list[dict[str, object]] = []
    for host, mappings in published.items():
        node = by_host.get(host)
        if node is None:
            continue
        for host_port, container_port in mappings:
            address = f"127.0.0.1:{host_port}"
            if host in windows_hosts:
                if container_port == WINDOWS_WEB_PORT:
                    out.append(
                        {"host": host, "label": "Windows console", "url": f"http://{address}", "address": address,
                         "kind": "web", "host_port": host_port}
                    )
                else:
                    out.append(
                        {"host": host, "label": "Remote Desktop", "url": None, "address": address,
                         "kind": "rdp", "host_port": host_port}
                    )
                continue
            role_name = next((parse_role(r)[0] for r in node.config.roles if parse_role(r)[0] in _WEB_ROLES), None)
            if role_name and container_port in DOCKER_ROLES[role_name].ports[:1]:
                path, label = _WEB_ROLES[role_name]
                scheme = "https" if role_name in _HTTPS_ROLES else "http"
                out.append(
                    {"host": host, "label": label, "url": f"{scheme}://{address}{path}", "address": address,
                     "kind": "web", "host_port": host_port}
                )
            else:
                out.append(
                    {"host": host, "label": f"Port {container_port}", "url": None, "address": address,
                     "kind": "tcp", "host_port": host_port}
                )
    return out


def endpoints_from_workspace(workspace: Path) -> list[dict[str, object]]:
    """``endpoints`` for a lab that is already built, read back from its compose file and topology."""
    compose_path = workspace / "docker-compose.yml"
    topo_path = workspace / "topology.json"
    if not compose_path.exists() or not topo_path.exists():
        return []
    document = yaml.safe_load(compose_path.read_text(encoding="utf-8")) or {}
    topology = LabConfig.model_validate_json(topo_path.read_text(encoding="utf-8"))
    by_service = {n.config.hostname: n for n in topology.nodes}
    published: dict[str, list[tuple[int, int]]] = {}
    windows_hosts: list[str] = []
    for host, service in (document.get("services") or {}).items():
        for mapping in service.get("ports", []) or []:
            parts = str(mapping).split(":")
            if len(parts) >= 2 and parts[-1].split("/")[0].isdigit() and parts[-2].isdigit():
                published.setdefault(host, []).append((int(parts[-2]), int(parts[-1].split("/")[0])))
        node = by_service.get(host)
        if node is not None and is_windows_guest(node):
            windows_hosts.append(host)
    return endpoints(topology, published, windows_hosts)


def _compose_literal(text: str) -> str:
    """Compose interpolates ``$name`` inside config content, so literal dollars must be doubled.

    Without this every PowerShell variable in the first-boot script came out empty on the guest
    and the script failed to parse.
    """
    return text.replace("$", "$$")


def golden_seeds(topology: LabConfig, project: str) -> list[dict[str, str]]:
    """Windows nodes that start from a saved golden disk: ``[{host, golden}]``."""
    seeds = []
    for node in topology.nodes:
        if not is_windows_guest(node):
            continue
        for raw in node.config.roles:
            name, golden = parse_role(raw)
            if name == GOLDEN_ROLE and golden:
                seeds.append({"host": node.config.hostname, "golden": golden, "project": project})
    return seeds


def render_readme(topology: LabConfig, artifacts: ComposeArtifacts) -> str:
    proj = artifacts.project
    lines = [
        f"# {topology.name}",
        "",
        topology.description or "_(no description)_",
        "",
        "Runtime: **Docker** (generated by LabForge).",
        "",
        "## Commands",
        "",
        "```bash",
        f"docker compose -p {proj} up -d --build --wait   # start and wait until healthy",
        f"docker compose -p {proj} ps                      # status",
        f"docker compose -p {proj} logs -f <service>       # logs",
        f"docker compose -p {proj} exec <service> bash     # shell in a node",
        f"docker compose -p {proj} down -v --remove-orphans   # destroy everything",
        "```",
        "",
        f"Lab network: `{topology.network_cidr}` "
        + ("(internal only, no internet access)." if artifacts.isolated else "."),
        "",
        "## Services",
        "",
    ]
    by_host = {n.config.hostname: n for n in topology.nodes}
    for host in by_host:
        if host in artifacts.fallback_notes:
            continue
        node = by_host[host]
        roles = ", ".join(node.config.roles) or "bare OS"
        lines.append(f"- **{host}** ({node.config.ip}): {roles}")
    reachable = endpoints(topology, artifacts.published_ports, artifacts.windows_hosts)
    if reachable:
        lines += ["", "## Reachable from this machine", ""]
        for ep in reachable:
            lines.append(f"- {ep['label']} ({ep['host']}): {ep['url'] or ep['address']}")
    if artifacts.fallback_notes:
        lines += ["", "## Not started in Docker", ""]
        lines += [f"- {note.strip()}" for note in artifacts.fallback_notes.values()]
    if artifacts.warnings:
        lines += ["", "## Warnings", ""]
        lines += [f"- {w}" for w in artifacts.warnings]
    lines.append("")
    return "\n".join(lines)


def build_bundle(
    topology: LabConfig,
    *,
    publish: str = "loopback",
    project: str | None = None,
    include_readme: bool = True,
    include_hosts_file: bool = True,
    port_free: Callable[[int], bool] | None = None,
    own_machine: lab_gateway.GatewayOptions | None = None,
) -> tuple[dict[str, str | bytes], ComposeArtifacts]:
    """Everything that goes in the project directory, ready to write or zip."""
    artifacts = render(topology, publish=publish, project=project, port_free=port_free, own_machine=own_machine)
    files: dict[str, str | bytes] = {"docker-compose.yml": artifacts.compose_yaml}
    files.update(artifacts.env_files)
    for hostname, note in artifacts.fallback_notes.items():
        files[f"notes/{hostname}.txt"] = note
    files.update(artifacts.extra_files)
    for hostname, script in artifacts.verify_scripts.items():
        files[f"verify/{hostname}.sh"] = script
    if include_hosts_file:
        files["hosts"] = "\n".join(
            f"{n.config.ip}\t{n.config.hostname}"
            for n in topology.nodes
            if f"env/{n.config.hostname}.env" in artifacts.env_files
        ) + "\n"
    if include_readme:
        files["README.md"] = render_readme(topology, artifacts)
    files["topology.json"] = topology.model_dump_json(indent=2)
    seeds = golden_seeds(topology, artifacts.project)
    if seeds:
        files[".labforge-seeds.json"] = json.dumps(seeds, indent=2)
    files[".labforge-project"] = artifacts.project + "\n"
    return files, artifacts


def coverage_from_fallback_notes(topology: LabConfig, fallback_notes: dict[str, str]) -> dict[str, object]:
    """Turn a render's fallback_notes into the shape the Launch dialog, build log and Monitor
    page all show: how many of the topology's nodes actually run on Docker, and why any that
    don't were skipped. ``fallback_notes`` is keyed by hostname; this adds back each node's id
    and type so a caller can link it to the topology without re-deriving anything."""
    by_hostname = {n.config.hostname: n for n in topology.nodes}
    skipped = []
    for hostname, note in fallback_notes.items():
        node = by_hostname.get(hostname)
        skipped.append(
            {
                "hostname": hostname,
                "node_id": node.id if node else None,
                "node_type": node.type.value if node else None,
                "reason": note.strip(),
            }
        )
    total = len(topology.nodes)
    return {"total": total, "built": total - len(skipped), "skipped": skipped}


def docker_node_coverage(topology: LabConfig) -> dict[str, object]:
    """What a Docker build of this exact topology would actually include, regardless of the
    topology's own stored provider — this is what the Launch dialog shows before a build starts,
    computed the same way a real build's own fallback_notes are, nothing re-implemented."""
    forced = topology if topology.provider is Provider.DOCKER else topology.model_copy(update={"provider": Provider.DOCKER})
    artifacts = render(forced)
    return coverage_from_fallback_notes(topology, artifacts.fallback_notes)
