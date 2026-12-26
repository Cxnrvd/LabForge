"""Cross-field topology validation (beyond per-field Pydantic checks)."""

from __future__ import annotations

import ipaddress

from labforge_schema import (
    LabConfig,
    NodeType,
    OsType,
    TopologyNode,
    ValidationFix,
    ValidationIssue,
    ValidationResult,
)

from labforge_core.services import subnets

_WINDOWS_OS = {
    OsType.WINDOWS_10,
    OsType.WINDOWS_11,
    OsType.WINDOWS_SERVER_2019,
    OsType.WINDOWS_SERVER_2022,
}


def validate_topology(topology: LabConfig) -> ValidationResult:
    issues: list[ValidationIssue] = []

    try:
        network = ipaddress.IPv4Network(topology.network_cidr, strict=False)
    except ValueError as exc:
        issues.append(
            ValidationIssue(
                field="network_cidr",
                message=f"Invalid CIDR: {exc}",
                severity="error",
            )
        )
        return ValidationResult(valid=False, issues=issues)

    issues.extend(_check_unique_ids(topology))
    issues.extend(_check_unique_hostnames(topology))
    issues.extend(_check_ips_in_network(topology, network))
    issues.extend(_check_edges_reference_valid_nodes(topology))
    issues.extend(_check_node_type_os_combo(topology))
    issues.extend(_check_domain_controller_roles(topology))
    issues.extend(_check_gateway_in_network(topology, network))
    issues.extend(_check_internet_perimeter(topology))
    issues.extend(_check_ics_protocol_endpoints(topology))
    issues.extend(_check_zone_geometry(topology))
    issues.extend(_check_subnets(topology))
    issues.extend(_check_packs(topology))
    issues.extend(_check_segmentation(topology))
    issues.extend(_check_start_order(topology))

    has_error = any(i.severity == "error" for i in issues)
    return ValidationResult(valid=not has_error, issues=issues)


def _check_gateway_in_network(
    topology: LabConfig, network: ipaddress.IPv4Network
) -> list[ValidationIssue]:
    """If a node sets a gateway, it must be inside the lab CIDR (otherwise
    Vagrant's `private_network` won't route)."""
    out: list[ValidationIssue] = []
    for node in topology.nodes:
        gw = node.config.gateway
        if gw is None or node.type == NodeType.INTERNET:
            continue
        try:
            addr = ipaddress.IPv4Address(gw)
        except ValueError:
            continue  # already flagged by Pydantic field validator
        if addr not in network:
            out.append(
                ValidationIssue(
                    node_id=node.id,
                    field="config.gateway",
                    message=(
                        f"Gateway {gw} is outside lab network {network}; "
                        "the private_network won't route through it"
                    ),
                    severity="warning",
                )
            )
    return out


def _check_internet_perimeter(topology: LabConfig) -> list[ValidationIssue]:
    """Warn when an internet node connects directly to an internal host
    without a router or firewall in between. Catches the common mistake
    of dragging an `attacker → DC` edge that bypasses the perimeter."""
    out: list[ValidationIssue] = []
    nodes_by_id = {n.id: n for n in topology.nodes}
    perimeter_types = {NodeType.ROUTER, NodeType.FIREWALL}
    for edge in topology.edges:
        src = nodes_by_id.get(edge.source)
        dst = nodes_by_id.get(edge.target)
        if src is None or dst is None:
            continue
        is_external = (
            src.type == NodeType.INTERNET or dst.type == NodeType.INTERNET
        )
        if not is_external:
            continue
        other = dst if src.type == NodeType.INTERNET else src
        if other.type in perimeter_types:
            continue
        out.append(
            ValidationIssue(
                edge_id=edge.id,
                message=(
                    f"Edge '{edge.id}' connects the internet directly to "
                    f"'{other.config.hostname}' ({other.type.value}) without "
                    "a firewall or router in between — your perimeter is open"
                ),
                severity="warning",
            )
        )
    return out


_ICS_PROTOCOL_NODES = {
    NodeType.ICS_PLC,
    NodeType.ICS_HMI,
}


def _check_ics_protocol_endpoints(topology: LabConfig) -> list[ValidationIssue]:
    """Modbus / DNP3 / OPC UA edges should terminate on a PLC/HMI (or an
    explicit ICS-flagged attacker for red-team paths). Otherwise the
    edge is most likely mislabelled."""
    from labforge_schema import Protocol  # local import to keep top-level tidy

    out: list[ValidationIssue] = []
    nodes_by_id = {n.id: n for n in topology.nodes}
    ics_protocols = {Protocol.MODBUS, Protocol.DNP3, Protocol.OPCUA}
    for edge in topology.edges:
        used = [p for p in (edge.protocol, *edge.extra_protocols) if p in ics_protocols]
        if not used:
            continue
        src = nodes_by_id.get(edge.source)
        dst = nodes_by_id.get(edge.target)
        if src is None or dst is None:
            continue
        endpoints_have_ics = (
            src.type in _ICS_PROTOCOL_NODES or dst.type in _ICS_PROTOCOL_NODES
        )
        if endpoints_have_ics or NodeType.ATTACKER in {src.type, dst.type}:
            continue
        out.append(
            ValidationIssue(
                edge_id=edge.id,
                message=(
                    f"Edge '{edge.id}' uses {used[0].value} but neither "
                    "endpoint is a PLC/HMI — protocol probably mislabelled"
                ),
                severity="warning",
            )
        )
    return out


def _check_zone_geometry(topology: LabConfig) -> list[ValidationIssue]:
    """Warn on absurdly small zones (which won't visually contain anything)
    and on zones that share the same id with a node."""
    out: list[ValidationIssue] = []
    node_ids = {n.id for n in topology.nodes}
    for zone in topology.zones:
        if zone.id in node_ids:
            out.append(
                ValidationIssue(
                    field=f"zones[{zone.id}].id",
                    message=f"Zone id '{zone.id}' collides with a node id",
                    severity="error",
                )
            )
        if zone.size.width < 80 or zone.size.height < 80:
            out.append(
                ValidationIssue(
                    field=f"zones[{zone.id}].size",
                    message=(
                        f"Zone '{zone.id}' is smaller than 80x80 — it won't "
                        "visually contain any nodes"
                    ),
                    severity="warning",
                )
            )
    return out


def _check_unique_ids(topology: LabConfig) -> list[ValidationIssue]:
    seen: dict[str, int] = {}
    out: list[ValidationIssue] = []
    for node in topology.nodes:
        seen[node.id] = seen.get(node.id, 0) + 1
    for node_id, count in seen.items():
        if count > 1:
            out.append(
                ValidationIssue(
                    node_id=node_id,
                    field="id",
                    message=f"Duplicate node id: {node_id}",
                    severity="error",
                )
            )
    edge_seen: dict[str, int] = {}
    for edge in topology.edges:
        edge_seen[edge.id] = edge_seen.get(edge.id, 0) + 1
    for edge_id, count in edge_seen.items():
        if count > 1:
            out.append(
                ValidationIssue(
                    edge_id=edge_id,
                    field="id",
                    message=f"Duplicate edge id: {edge_id}",
                    severity="error",
                )
            )
    return out


def _check_start_order(topology: LabConfig) -> list[ValidationIssue]:
    from labforge_core.services.startup_order import loop_message, waves

    issues: list[ValidationIssue] = []
    known = {n.config.hostname for n in topology.nodes}
    for n in topology.nodes:
        for dep in n.config.start_after:
            if dep == n.config.hostname:
                issues.append(ValidationIssue(field="start_after", node_id=n.id, severity="error", message=f"{dep} is set to wait for itself."))
            elif dep not in known:
                issues.append(ValidationIssue(field="start_after", node_id=n.id, severity="error", message=f"{n.config.hostname} waits for {dep}, which is not in this lab."))
    _, loop = waves(topology)
    if loop:
        first = next((n for n in topology.nodes if n.config.hostname == loop[0]), None)
        issues.append(ValidationIssue(field="start_after", node_id=first.id if first else None, severity="error", message=loop_message(loop)))
    return issues


def _check_unique_hostnames(topology: LabConfig) -> list[ValidationIssue]:
    by_hostname: dict[str, list[str]] = {}
    for node in topology.nodes:
        by_hostname.setdefault(node.config.hostname.lower(), []).append(node.id)
    out: list[ValidationIssue] = []
    for hostname, node_ids in by_hostname.items():
        if len(node_ids) > 1:
            for nid in node_ids:
                out.append(
                    ValidationIssue(
                        node_id=nid,
                        field="config.hostname",
                        message=f"Hostname '{hostname}' is reused across nodes: {node_ids}",
                        severity="error",
                    )
                )
    return out


def _check_ips_in_network(
    topology: LabConfig, network: ipaddress.IPv4Network
) -> list[ValidationIssue]:
    out: list[ValidationIssue] = []
    by_ip: dict[str, list[str]] = {}
    for node in topology.nodes:
        # Internet / cloud placeholders represent the outside world; their
        # IPs are deliberately public ranges and shouldn't be in-CIDR.
        if node.type == NodeType.INTERNET:
            continue
        try:
            addr = ipaddress.IPv4Address(node.config.ip)
        except ValueError:
            out.append(
                ValidationIssue(
                    node_id=node.id,
                    field="config.ip",
                    message=f"Invalid IPv4: {node.config.ip}",
                    severity="error",
                )
            )
            continue
        zone = subnets.zone_of(topology, node)
        in_zone = zone is not None and zone.cidr is not None and addr in ipaddress.IPv4Network(zone.cidr, strict=False)
        if addr not in network and not in_zone:
            out.append(
                ValidationIssue(
                    node_id=node.id,
                    field="config.ip",
                    message=f"IP {addr} is outside lab network {network}",
                    severity="warning",
                )
            )
        by_ip.setdefault(str(addr), []).append(node.id)
        for iface in node.config.interfaces:
            by_ip.setdefault(iface.ip, []).append(node.id)
    for ip, owners in by_ip.items():
        if len(owners) > 1:
            for nid in owners:
                out.append(
                    ValidationIssue(
                        node_id=nid,
                        field="config.ip",
                        message=f"IP {ip} is assigned to multiple nodes: {owners}",
                        severity="error",
                    )
                )
    return out


def _check_edges_reference_valid_nodes(topology: LabConfig) -> list[ValidationIssue]:
    node_ids = {n.id for n in topology.nodes}
    out: list[ValidationIssue] = []
    for edge in topology.edges:
        if edge.source not in node_ids:
            out.append(
                ValidationIssue(
                    edge_id=edge.id,
                    field="source",
                    message=f"Edge source '{edge.source}' references unknown node",
                    severity="error",
                )
            )
        if edge.target not in node_ids:
            out.append(
                ValidationIssue(
                    edge_id=edge.id,
                    field="target",
                    message=f"Edge target '{edge.target}' references unknown node",
                    severity="error",
                )
            )
        if edge.source == edge.target:
            out.append(
                ValidationIssue(
                    edge_id=edge.id,
                    message=f"Edge connects a node to itself: {edge.source}",
                    severity="warning",
                )
            )
    return out


_ATTACKER_OS = {
    OsType.KALI_ROLLING,
    OsType.PARROT_SECURITY,
    OsType.BLACKARCH_ROLLING,
    OsType.TAILS_6,
    OsType.WHONIX_17,
    OsType.UBUNTU_2204,
    OsType.UBUNTU_2404,
    OsType.DEBIAN_12,
    OsType.ARCH_ROLLING,
}

_ICS_PLC_OS = {
    OsType.SIEMENS_SIMATIC,
    OsType.SCHNEIDER_MODICON,
    OsType.VXWORKS_7,
    OsType.QNX_NEUTRINO,
    OsType.UBUNTU_2204,
    OsType.DEBIAN_12,
    OsType.RASPBIAN_12,
    OsType.ALPINE_LATEST,
}


def _check_node_type_os_combo(topology: LabConfig) -> list[ValidationIssue]:
    out: list[ValidationIssue] = []
    for node in topology.nodes:
        if node.type == NodeType.DOMAIN_CONTROLLER and node.config.os not in {
            OsType.WINDOWS_SERVER_2019,
            OsType.WINDOWS_SERVER_2022,
        }:
            out.append(
                ValidationIssue(
                    node_id=node.id,
                    field="config.os",
                    message="Domain controllers must run Windows Server 2019 or 2022",
                    severity="error",
                )
            )
        if node.type == NodeType.ATTACKER and node.config.os not in _ATTACKER_OS:
            out.append(
                ValidationIssue(
                    node_id=node.id,
                    field="config.os",
                    message="Attacker nodes should run Kali, Parrot, BlackArch, Tails, Whonix, or a supported Linux distro",
                    severity="warning",
                )
            )
        if node.type == NodeType.ICS_PLC and node.config.os not in _ICS_PLC_OS:
            out.append(
                ValidationIssue(
                    node_id=node.id,
                    field="config.os",
                    message="PLCs should run a vendor ICS firmware or a Linux base for OpenPLC/snap7 emulation",
                    severity="warning",
                )
            )
        if node.type == NodeType.CAMERA and node.config.os not in {
            OsType.IP_CAMERA_FIRMWARE,
            OsType.UBUNTU_2204,
            OsType.DEBIAN_12,
            OsType.RASPBIAN_12,
            OsType.ALPINE_LATEST,
        }:
            out.append(
                ValidationIssue(
                    node_id=node.id,
                    field="config.os",
                    message="Cameras should use the bundled firmware or a Linux base running MediaMTX/motion",
                    severity="warning",
                )
            )
    return out


def _check_domain_controller_roles(topology: LabConfig) -> list[ValidationIssue]:
    out: list[ValidationIssue] = []
    for node in topology.nodes:
        if node.type != NodeType.DOMAIN_CONTROLLER:
            continue
        if "AD-Domain-Services" not in node.config.roles:
            out.append(
                ValidationIssue(
                    node_id=node.id,
                    field="config.roles",
                    message="Domain controller is missing the 'AD-Domain-Services' role",
                    severity="warning",
                )
            )
    return out


def is_windows(node: TopologyNode) -> bool:
    return node.config.os in _WINDOWS_OS


def _check_segmentation(topology: LabConfig) -> list[ValidationIssue]:
    """With ``enforce_edges`` on, point out machines the firewall rules will cut off."""
    if not topology.enforce_edges:
        return []
    from labforge_core.services.segmentation import inbound_rules

    if topology.provider.value == "docker":
        return [ValidationIssue(
            field="enforce_edges", severity="warning",
            message="Edge rules are only enforced on VM labs for now; this Docker lab stays one flat network.",
        )]
    out: list[ValidationIssue] = []
    members = {n.config.hostname for n in topology.nodes
               if n.type == NodeType.WORKSTATION or "domain-joined" in n.config.roles}
    for node in topology.nodes:
        if node.type in (NodeType.INTERNET, NodeType.ATTACKER):
            continue
        rules = inbound_rules(topology, node)
        if node.type == NodeType.DOMAIN_CONTROLLER and any(
            r.action == "allow" and r.proto != "all" and r.peer_host in members for r in rules
        ):
            out.append(ValidationIssue(
                node_id=node.id, field="enforce_edges", severity="warning",
                message=f"{node.config.hostname}: domain members need many ports on a domain controller "
                        "(Kerberos, LDAP, SMB, RPC and its dynamic ports). Use protocol 'custom' with no port "
                        "on edges to it, or joining and logging on may fail",
            ))
        if not any(r.action == "allow" for r in rules):
            out.append(ValidationIssue(
                node_id=node.id, field="enforce_edges", severity="warning",
                message=f"{node.config.hostname}: no edge leads to it, so every lab machine will be blocked from it "
                        "(draw an edge to allow a connection)",
            ))
    return out


def _check_packs(topology: LabConfig) -> list[ValidationIssue]:
    """Vulnerability Packs: platform support, params, what they need elsewhere in the lab,
    port clashes, and whether an attacker can reach what they expose."""
    from collections import deque

    from labforge_core.packs.render import plan_topology

    out: list[ValidationIssue] = []
    plans = plan_topology(topology)
    roles_in_lab = {r.split("@", 1)[0] for n in topology.nodes for r in n.config.roles}
    types_in_lab = {n.type for n in topology.nodes}
    attackers = [n.id for n in topology.nodes if n.type == NodeType.ATTACKER]
    by_id = {n.id: n for n in topology.nodes}
    adjacency: dict[str, set[str]] = {n.id: set() for n in topology.nodes}
    for edge in topology.edges:
        if edge.rule == "deny" or edge.source not in adjacency or edge.target not in adjacency:
            continue
        adjacency[edge.source].add(edge.target)
        adjacency[edge.target].add(edge.source)

    def reachable_from_attacker(node_id: str) -> bool:
        seen = set(attackers)
        queue = deque(attackers)
        while queue:
            cur = queue.popleft()
            if cur == node_id:
                return True
            for nxt in adjacency[cur] - seen:
                seen.add(nxt)
                queue.append(nxt)
        return False

    for node in topology.nodes:
        plan = plans.get(node.id)
        if plan is None:
            continue
        for message in plan.errors:
            out.append(ValidationIssue(node_id=node.id, field="packs", message=message, severity="error"))
        for message in plan.warnings:
            out.append(ValidationIssue(node_id=node.id, field="packs", message=message, severity="warning"))
        host = node.config.hostname
        pack_ids = {u.pack.id for u in plan.uses}
        ports: dict[int, str] = {}
        for use in plan.uses:
            req = use.pack.spec.requires
            missing_roles = [r for r in req.roles_in_lab if r not in roles_in_lab]
            if missing_roles:
                out.append(ValidationIssue(
                    node_id=node.id, field="packs", severity="error",
                    message=f"{host}: pack {use.pack.id} needs a node with role(s) {', '.join(missing_roles)}",
                    fix=ValidationFix(kind="add_role", label="Add role", role=missing_roles[0]),
                ))
            missing_types = [t.value for t in req.node_types_in_lab if t not in types_in_lab]
            if missing_types:
                out.append(ValidationIssue(
                    node_id=node.id, field="packs", severity="error",
                    message=f"{host}: pack {use.pack.id} needs a {', '.join(missing_types)} node in the lab",
                ))
            missing_packs = [p for p in req.packs_on_node if p not in pack_ids]
            if missing_packs:
                out.append(ValidationIssue(
                    node_id=node.id, field="packs", severity="error",
                    message=f"{host}: pack {use.pack.id} needs pack(s) {', '.join(missing_packs)} on the same node",
                ))
            for exp in use.pack.spec.exposes:
                if exp.port in ports and ports[exp.port] != use.pack.id:
                    out.append(ValidationIssue(
                        node_id=node.id, field="packs", severity="warning",
                        message=f"{host}: packs {ports[exp.port]} and {use.pack.id} both use port {exp.port}",
                    ))
                ports.setdefault(exp.port, use.pack.id)
            if (
                req.reachable_from_attacker
                and use.pack.spec.exposes
                and topology.edges
                and attackers
                and node.id not in attackers
                and not reachable_from_attacker(node.id)
            ):
                out.append(ValidationIssue(
                    node_id=node.id, field="packs", severity="warning",
                    message=(
                        f"{host}: no attacker node can reach {use.pack.id} over the drawn links "
                        "(add an edge, or remove a deny rule)"
                    ),
                    fix=ValidationFix(
                        kind="add_edge",
                        label=f"Add edge from {by_id[attackers[0]].config.hostname}",
                        source=attackers[0],
                        target=node.id,
                        port=use.pack.spec.exposes[0].port,
                    ),
                ))
    return out


def _check_subnets(topology: LabConfig) -> list[ValidationIssue]:
    """Zones that are separate networks: CIDRs, addresses, routers."""
    out: list[ValidationIssue] = []
    wanted = [z for z in topology.zones if z.separate_network]
    if not wanted:
        return out
    nodes = {n.id: n for n in topology.nodes}
    zones_by_id = {z.id: z for z in topology.zones}

    def issue(severity: str, message: str, *, node_id: str | None = None, field: str) -> None:
        out.append(ValidationIssue(node_id=node_id, field=field, message=message, severity=severity))  # type: ignore[arg-type]

    if topology.provider.value == "docker":
        issue("warning", "Docker labs keep one network, so separate networks on zones are ignored.", field="zones")
        return out
    for z in wanted:
        name = z.label or z.id
        if not z.cidr:
            issue("error", f"Zone {name} is a separate network but has no CIDR.", field=f"zones[{z.id}].cidr")
    real = subnets.real_zones(topology)
    nets = {z.id: ipaddress.IPv4Network(z.cidr, strict=False) for z in real if z.cidr}
    lab = ipaddress.IPv4Network(topology.network_cidr, strict=False)
    for i, a in enumerate(real):
        for b in real[i + 1:]:
            if nets[a.id].overlaps(nets[b.id]):
                issue("error", f"Zones {a.label or a.id} ({a.cidr}) and {b.label or b.id} ({b.cidr}) overlap.",
                      field=f"zones[{b.id}].cidr")
        if nets[a.id].overlaps(lab):
            issue("warning", f"Zone {a.label or a.id} ({a.cidr}) overlaps the lab network {lab}.",
                  field=f"zones[{a.id}].cidr")
        if a.gateway and ipaddress.IPv4Address(a.gateway) not in nets[a.id]:
            issue("error", f"Gateway {a.gateway} is outside {a.label or a.id} ({a.cidr}).", field=f"zones[{a.id}].gateway")
    for n in topology.nodes:
        zone = subnets.zone_of(topology, n)
        if zone is not None and zone.cidr and n.type != NodeType.INTERNET:
            try:
                inside = ipaddress.IPv4Address(n.config.ip) in nets[zone.id]
            except ValueError:
                continue
            if not inside and not any(i.zone_id == zone.id for i in n.config.interfaces):
                issue("error", f"{n.config.hostname} is in {zone.label or zone.id} ({zone.cidr}) but its address is {n.config.ip}.",
                      node_id=n.id, field="config.ip")
        for iface in n.config.interfaces:
            z = zones_by_id.get(iface.zone_id)
            if z is None or z.id not in nets:
                issue("error", f"{n.config.hostname} has an interface in a zone that isn't a separate network.",
                      node_id=n.id, field="config.interfaces")
            elif ipaddress.IPv4Address(iface.ip) not in nets[z.id]:
                issue("error", f"{n.config.hostname}: {iface.ip} is outside {z.label or z.id} ({z.cidr}).",
                      node_id=n.id, field="config.interfaces")
    for z in real:
        if z.router_id:
            router = nodes.get(z.router_id)
            if router is None:
                issue("error", f"The router for {z.label or z.id} isn't on the canvas.", field=f"zones[{z.id}].router_id")
            elif subnets.leg_ip(topology, router, z) is None:
                issue("error", f"{router.config.hostname} is the router for {z.label or z.id} but has no address in {z.cidr}.",
                      node_id=router.id, field="config.interfaces")
        elif not z.gateway and len(real) > 1:
            issue("warning", f"Machines in {z.label or z.id} can't reach the other networks. Add a router.",
                  field=f"zones[{z.id}].router_id")
    return out
