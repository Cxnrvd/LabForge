"""Real networks for labs with several WAN routers, or with a firewall between zones.

Docker labs normally put every machine on one network. With two or more ``wan-router`` nodes that
would make the routers pointless, so each router gets its own branch network (the /24 around its
address), every drawn router-to-router line becomes a small link network, and the other machines
sit in the branch their address belongs to. Traffic between branches can then only go through
the routers.

A ``zone-firewall`` node does the same for zones: every /24 in the drawing becomes a network, the
firewall has the first address in each, and it lets through only the connections that are drawn
between machines of two zones.
"""

from __future__ import annotations

import hashlib
import ipaddress

from labforge_schema import LabConfig, NodeType

from labforge_core.services.docker_roles import parse_role

ROLE = "wan-router"
FIREWALL = "zone-firewall"
#: What a machine needs to change its own default route to the firewall.
ROUTE_CMD = 'ip route replace default via "$$LABFORGE_GATEWAY" && exec sleep infinity'
#: The container that lets a machine of your own into the lab (see lab_gateway).
GATEWAY = "labgw"
#: The network that other parts of LabForge attach to. It is the first router's branch.
MAIN = "labforge"


def _with_role(topology: LabConfig, role: str) -> list[str]:
    return [
        n.config.hostname
        for n in topology.nodes
        if any(parse_role(raw)[0] == role for raw in n.config.roles)
    ]


def routers(topology: LabConfig) -> list[str]:
    """Hostnames of the WAN routers, in drawing order."""
    return _with_role(topology, ROLE)


def firewall(topology: LabConfig) -> str | None:
    """Hostname of the firewall between zones, if the lab has one."""
    return next(iter(_with_role(topology, FIREWALL)), None)


def applies(topology: LabConfig) -> bool:
    return len(routers(topology)) >= 2 or firewall(topology) is not None


def _zone(ip: ipaddress.IPv4Address) -> ipaddress.IPv4Network:
    return ipaddress.IPv4Network(f"{ip}/24", strict=False)


def _split_zones(
    topology: LabConfig, host: str, services: dict[str, dict[str, object]],
    ip_of: dict[str, ipaddress.IPv4Address], labels: dict[str, str],
) -> tuple[dict[str, dict[str, object]], dict[str, dict[str, object]]]:
    """The zone networks, and which machine is on which. The firewall is on all of them."""
    main = _zone(ip_of[host])
    networks: dict[str, dict[str, object]] = {MAIN: _network(main, labels)}
    name_of = {main: MAIN}
    attached: dict[str, dict[str, object]] = {host: {MAIN: {"ipv4_address": str(ip_of[host])}}}
    for other in services:
        if other == host:
            continue
        if other not in ip_of:  # LabForge's own helpers, such as the lab DNS
            if other != GATEWAY:
                services[other]["networks"] = {MAIN: {}}
            continue
        zone = _zone(ip_of[other])
        if zone not in name_of:
            name_of[zone] = f"zone-{zone.network_address}".replace(".", "-")
            networks[name_of[zone]] = _network(zone, labels)
            attached[host][name_of[zone]] = {"ipv4_address": str(zone.network_address + 1)}
        attached[other] = {name_of[zone]: {"ipv4_address": str(ip_of[other])}}

    by_id = {n.id: n.config.hostname for n in topology.nodes}
    allowed = []
    for edge in topology.edges:
        a, b = by_id[edge.source], by_id[edge.target]
        if host in (a, b) or a not in attached or b not in attached or edge.port is None:
            continue
        if _zone(ip_of[a]) != _zone(ip_of[b]):
            allowed.append(f"{ip_of[a]}>{ip_of[b]}:{edge.port}")
    if GATEWAY in services:
        # Your own machine stands next to the lab's attacker, and the firewall treats it the same.
        attacker = next((n.config.hostname for n in topology.nodes if n.type == NodeType.ATTACKER and n.config.hostname in attached), None)
        zone = _zone(ip_of[attacker]) if attacker else main
        own = _place_gateway(topology, services[GATEWAY], name_of[zone], zone, zone.network_address + 1 if zone != main else ip_of[host])
        if attacker:
            mine, theirs = str(own), str(ip_of[attacker])
            for a, _, rest in [rule.partition(">") for rule in allowed]:
                b, _, port = rest.partition(":")
                if theirs in (a, b):
                    allowed.append(f"{mine if a == theirs else a}>{mine if b == theirs else b}:{port}")
    services[host]["environment"] = {"LABFORGE_FIREWALL_ALLOW": " ".join(allowed)}

    # A bare Linux machine has no start script of its own that could set the route.
    for other, service in services.items():
        if other in attached and service.get("command") == ["sleep", "infinity"]:
            service["command"] = ["sh", "-c", ROUTE_CMD]
            service["cap_add"] = ["NET_ADMIN"]
    return networks, attached


def _place_gateway(
    topology: LabConfig, service: dict[str, object], network: str, zone: ipaddress.IPv4Network, router: ipaddress.IPv4Address
) -> ipaddress.IPv4Address:
    """Give the gateway an address in ``zone`` and the way to the rest of the lab through ``router``."""
    used = {str(n.config.ip) for n in topology.nodes}
    # The last usable address belongs to this computer, see _network.
    own = next(ip for ip in (zone.broadcast_address - i for i in range(2, 254)) if str(ip) not in used)
    service["networks"] = {network: {"ipv4_address": str(own)}}
    service["cap_add"] = ["NET_ADMIN"]
    lab = ipaddress.IPv4Network(topology.network_cidr, strict=False)
    service["environment"] = {"LABFORGE_ROUTE": f"{lab} via {router}"}
    return own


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

    fw = firewall(topology)
    if fw is not None and fw in services:
        if names:
            warnings.append(f"{', '.join(names)}: WAN routers are ignored in a lab with a zone firewall")
        networks, attached = _split_zones(topology, fw, services, ip_of, labels)
        names = list(services)  # everything is attached already

    for host in names if fw is None else ():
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
    for edge in topology.edges if fw is None else ():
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
            if host == GATEWAY:
                if names:
                    _place_gateway(topology, services[host], MAIN, _zone(ip_of[names[0]]), ip_of[names[0]])
            else:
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
