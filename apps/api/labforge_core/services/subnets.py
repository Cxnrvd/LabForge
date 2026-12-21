"""Zones as real subnets (``Zone.separate_network``), joined by a router machine.

A real zone owns a CIDR. A machine drawn inside it takes its address from that CIDR and reaches
the other real zones through the zone's router: a machine with a leg (an interface) in each zone.
VM labs only. Docker labs ignore separate networks.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass

from labforge_schema import LabConfig, NodeType, TopologyNode, Zone

# The footprint of a machine on the canvas, used to find the zone it sits in.
NODE_W = 112
NODE_H = 100


def real_zones(topology: LabConfig) -> list[Zone]:
    """Zones that are separate networks and have a usable CIDR."""
    out = []
    for z in topology.zones:
        if z.separate_network and z.cidr:
            try:
                ipaddress.IPv4Network(z.cidr, strict=False)
            except ValueError:
                continue
            out.append(z)
    return out


def _net(zone: Zone) -> ipaddress.IPv4Network:
    assert zone.cidr
    return ipaddress.IPv4Network(zone.cidr, strict=False)


def zone_of(topology: LabConfig, node: TopologyNode) -> Zone | None:
    """The smallest real zone whose box holds the centre of the machine."""
    cx = node.position.x + NODE_W / 2
    cy = node.position.y + NODE_H / 2
    hits = [z for z in real_zones(topology)
            if z.position.x <= cx <= z.position.x + z.size.width and z.position.y <= cy <= z.position.y + z.size.height]
    return min(hits, key=lambda z: z.size.width * z.size.height) if hits else None


def is_router(topology: LabConfig, node: TopologyNode) -> bool:
    return any(z.router_id == node.id for z in real_zones(topology))


def leg_ip(topology: LabConfig, node: TopologyNode, zone: Zone) -> str | None:
    """The address this machine has in the zone: an interface for it, else its own address if that fits."""
    for iface in node.config.interfaces:
        if iface.zone_id == zone.id:
            return iface.ip
    try:
        if ipaddress.IPv4Address(node.config.ip) in _net(zone):
            return node.config.ip
    except ValueError:
        pass
    return None


def gateway_for(topology: LabConfig, zone: Zone) -> str | None:
    """Where machines in the zone send traffic for other zones: the zone's gateway, else its router's leg."""
    if zone.gateway:
        return zone.gateway
    router = next((n for n in topology.nodes if n.id == zone.router_id), None)
    return leg_ip(topology, router, zone) if router else None


def routes(topology: LabConfig, node: TopologyNode) -> list[tuple[str, str]]:
    """(destination CIDR, next hop) for a machine inside a real zone. A router needs none."""
    zone = zone_of(topology, node)
    if zone is None or is_router(topology, node):
        return []
    via = gateway_for(topology, zone)
    if via is None:
        return []
    return [(z.cidr, via) for z in real_zones(topology) if z.id != zone.id and z.cidr]


def used_ips(topology: LabConfig) -> set[str]:
    out: set[str] = set()
    for n in topology.nodes:
        out.add(n.config.ip)
        out.update(i.ip for i in n.config.interfaces)
    for z in topology.zones:
        if z.gateway:
            out.add(z.gateway)
    return out


def next_free_ip(topology: LabConfig, zone: Zone, exclude: str | None = None) -> str | None:
    """The first unused host address in the zone's CIDR, skipping the first one when a router will use it."""
    if not zone.cidr:
        return None
    taken = used_ips(topology)
    if exclude:
        taken.discard(exclude)
    for host in _net(zone).hosts():
        if str(host) not in taken:
            return str(host)
    return None


@dataclass(frozen=True)
class Leg:
    zone: Zone
    ip: str
    netmask: str


def legs(topology: LabConfig, node: TopologyNode) -> list[Leg]:
    """Every real-zone leg of a machine: its own address when it sits in a zone, then its interfaces."""
    out: list[Leg] = []
    seen: set[str] = set()
    own = zone_of(topology, node)
    if own is not None and leg_ip(topology, node, own) == node.config.ip:
        out.append(Leg(own, node.config.ip, str(_net(own).netmask)))
        seen.add(own.id)
    by_id = {z.id: z for z in real_zones(topology)}
    for iface in node.config.interfaces:
        zone = by_id.get(iface.zone_id)
        if zone is not None and zone.id not in seen:
            out.append(Leg(zone, iface.ip, str(_net(zone).netmask)))
            seen.add(zone.id)
    return out


def applies_to(topology: LabConfig, node: TopologyNode) -> bool:
    return (topology.provider.value != "docker" and node.type != NodeType.INTERNET
            and (is_router(topology, node) or bool(routes(topology, node))))


def linux_script(topology: LabConfig, node: TopologyNode) -> str:
    router = is_router(topology, node)
    lines = ["#!/bin/sh", f"# LabForge subnets for {node.config.hostname}, generated from the lab's zones."]
    if router:
        lines += ["sysctl -w net.ipv4.ip_forward=1 >/dev/null",
                  "echo 'net.ipv4.ip_forward=1' > /etc/sysctl.d/99-labforge-forward.conf"]
    for dest, via in routes(topology, node):
        lines.append(f"ip route replace {dest} via {via}")
    script = "\n".join(lines) + "\n"
    return (
        "install -d /usr/local/sbin\n"
        "cat > /usr/local/sbin/labforge-routes.sh <<'LFRT'\n" + script + "LFRT\n"
        "chmod 755 /usr/local/sbin/labforge-routes.sh\n"
        "/usr/local/sbin/labforge-routes.sh\n"
        "if command -v systemctl >/dev/null 2>&1 && [ -d /etc/systemd/system ]; then\n"
        "  cat > /etc/systemd/system/labforge-routes.service <<'LFUNIT'\n"
        "[Unit]\nDescription=LabForge subnet routes\nAfter=network-online.target\nWants=network-online.target\n\n"
        "[Service]\nType=oneshot\nExecStart=/usr/local/sbin/labforge-routes.sh\nRemainAfterExit=yes\n\n"
        "[Install]\nWantedBy=multi-user.target\nLFUNIT\n"
        "  systemctl daemon-reload && systemctl enable labforge-routes.service >/dev/null 2>&1 || true\n"
        "fi\n"
        f"echo 'subnets: {'router, forwarding on' if router else 'routes set'} on {node.config.hostname}'\n"
    )


def windows_script(topology: LabConfig, node: TopologyNode) -> str:
    lines = []
    if is_router(topology, node):
        lines.append("Get-NetIPInterface -AddressFamily IPv4 | Set-NetIPInterface -Forwarding Enabled")
    for dest, via in routes(topology, node):
        net = ipaddress.IPv4Network(dest, strict=False)
        lines.append(f"route -p add {net.network_address} mask {net.netmask} {via} | Out-Null")
    lines.append(f"Write-Output 'subnets: configured {node.config.hostname}'")
    return "\n".join(lines) + "\n"


def install_block(topology: LabConfig, node: TopologyNode) -> dict[str, str]:
    from labforge_core.services.segmentation import _is_windows

    body = windows_script(topology, node) if _is_windows(node) else linux_script(topology, node)
    return {"label": "subnets", "version": "", "description": "zones as separate networks", "body": body}


def summary(topology: LabConfig) -> list[dict[str, object]]:
    """For the canvas and the README: each real zone, its router and its gateway."""
    by_id = {n.id: n for n in topology.nodes}
    out: list[dict[str, object]] = []
    for z in real_zones(topology):
        router = by_id.get(z.router_id or "")
        out.append({"zone_id": z.id, "label": z.label, "cidr": z.cidr,
                    "router": router.config.hostname if router else None,
                    "gateway": gateway_for(topology, z)})
    return out


def lab_next_free(topology: LabConfig) -> str | None:
    """The next unused address on the lab network (not inside a separate zone)."""
    net = ipaddress.IPv4Network(topology.network_cidr, strict=False)
    taken = used_ips(topology)
    skip = {str(net.network_address + 1)}
    for host in list(net.hosts())[9:] or list(net.hosts()):
        if str(host) not in taken and str(host) not in skip:
            return str(host)
    return None


def renumber(topology: LabConfig) -> dict[str, str]:
    """New addresses for every machine, in canvas order, from the network each one sits in.

    Routers and machines with extra interfaces keep theirs, since other things point at them.
    Addresses start at .10 on a network big enough to hold them, so low ones stay free for gateways.
    """
    keep = {n.id for n in topology.nodes if is_router(topology, n) or n.config.interfaces}
    taken = {n.config.ip for n in topology.nodes if n.id in keep}
    taken.update(z.gateway for z in topology.zones if z.gateway)
    lab = ipaddress.IPv4Network(topology.network_cidr, strict=False)
    cursors: dict[str, list[ipaddress.IPv4Address]] = {}

    def pool(key: str, net: ipaddress.IPv4Network) -> list[ipaddress.IPv4Address]:
        if key not in cursors:
            hosts = list(net.hosts())
            cursors[key] = hosts[9:] if len(hosts) > 24 else hosts[1:]
        return cursors[key]

    out: dict[str, str] = {}
    for n in topology.nodes:
        if n.type == NodeType.INTERNET or n.id in keep:
            continue
        zone = zone_of(topology, n)
        key, net = (zone.id, _net(zone)) if zone is not None and zone.cidr else ("lab", lab)
        hosts = pool(key, net)
        while hosts and str(hosts[0]) in taken:
            hosts.pop(0)
        if not hosts:
            continue
        ip = str(hosts.pop(0))
        taken.add(ip)
        out[n.id] = ip
    return out
