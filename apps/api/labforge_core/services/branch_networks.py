"""Real networks for labs with several WAN routers.

Docker labs normally put every machine on one network. With two or more ``wan-router`` nodes that
would make the routers pointless, so each router gets its own branch network (the /24 around its
address), every drawn router-to-router line becomes a small link network, and the other machines
sit in the branch their address belongs to. Traffic between branches can then only go through
the routers.
"""

from __future__ import annotations

import hashlib
import ipaddress

from labforge_schema import LabConfig

from labforge_core.services.docker_roles import parse_role

ROLE = "wan-router"
#: The network that other parts of LabForge attach to. It is the first router's branch.
MAIN = "labforge"


def routers(topology: LabConfig) -> list[str]:
    """Hostnames of the WAN routers, in drawing order."""
    return [
        n.config.hostname
        for n in topology.nodes
        if any(parse_role(raw)[0] == ROLE for raw in n.config.roles)
    ]


def applies(topology: LabConfig) -> bool:
    return len(routers(topology)) >= 2


def _network(subnet: ipaddress.IPv4Network, labels: dict[str, str]) -> dict[str, object]:
    # Docker keeps one address of each network for this computer. Use the last one, so that the
    # router can have the first, as it would in an office.
    return {
        "driver": "bridge",
        "ipam": {"config": [{"subnet": str(subnet), "gateway": str(subnet.broadcast_address - 1)}]},
        "labels": dict(labels),
    }


def split(
    topology: LabConfig, services: dict[str, dict[str, object]], labels: dict[str, str]
) -> tuple[dict[str, dict[str, object]], list[str]]:
    """Move ``services`` onto branch and link networks. Returns the networks and warnings."""
    names = [h for h in routers(topology) if h in services]
    by_id = {n.id: n.config for n in topology.nodes}
    ip_of = {n.config.hostname: ipaddress.IPv4Address(str(n.config.ip)) for n in topology.nodes}
    warnings: list[str] = []
    networks: dict[str, dict[str, object]] = {}
    branch: dict[ipaddress.IPv4Network, str] = {}
    attached: dict[str, dict[str, object]] = {}

    for host in names:
        subnet = ipaddress.IPv4Network(f"{ip_of[host]}/24", strict=False)
        if subnet in branch:
            warnings.append(f"{host}: another router already has {subnet}, so both share that network")
        else:
            branch[subnet] = MAIN if not branch else f"branch-{host}"
            networks[branch[subnet]] = _network(subnet, labels)
        attached[host] = {branch[subnet]: {"ipv4_address": str(ip_of[host])}}

    # Link networks come from the last /24 of the lab's range, eight addresses each.
    last = ipaddress.IPv4Network(topology.network_cidr, strict=False).broadcast_address
    links = ipaddress.IPv4Network(f"{last}/24", strict=False).subnets(new_prefix=29)
    for edge in topology.edges:
        a, b = by_id[edge.source].hostname, by_id[edge.target].hostname
        name = f"link-{a}-{b}"
        if a not in names or b not in names or a == b or name in networks or f"link-{b}-{a}" in networks:
            continue
        subnet = next(links)
        networks[name] = _network(subnet, labels)
        attached[a][name] = {"ipv4_address": str(subnet.network_address + 1)}
        attached[b][name] = {"ipv4_address": str(subnet.network_address + 2)}

    for host in services:
        if host in names:
            continue
        if host not in ip_of:  # LabForge's own helpers, such as the lab DNS
            services[host]["networks"] = {MAIN: {}}
            continue
        subnet = ipaddress.IPv4Network(f"{ip_of[host]}/24", strict=False)
        if subnet not in branch:
            warnings.append(f"{host}: {ip_of[host]} is not in any router's branch, so it was put in the first one")
            attached[host] = {MAIN: {}}
        else:
            attached[host] = {branch[subnet]: {"ipv4_address": str(ip_of[host])}}

    # Docker drops packets for a container that show up on another network, even while they only
    # cross that network on the way to a router. Trust this lab's own networks and nothing else,
    # so other machines around this computer still cannot reach the lab directly.
    bridges = {
        name: "lf" + hashlib.sha256(f"{labels.get('labforge.project')}/{name}".encode()).hexdigest()[:12]
        for name in networks
    }
    for name, net in networks.items():
        net["driver_opts"] = {
            "com.docker.network.bridge.name": bridges[name],
            "com.docker.network.bridge.trusted_host_interfaces": ":".join(
                b for other, b in bridges.items() if other != name
            ),
        }

    # Docker only answers for names on a shared network, so give every machine the whole list.
    everyone = {h: str(ip_of[h]) for h in attached if h in ip_of}
    for host, nets in attached.items():
        services[host]["networks"] = nets
        services[host].pop("dns", None)
        services[host]["extra_hosts"] = {h: ip for h, ip in everyone.items() if h != host}
    return networks, warnings
