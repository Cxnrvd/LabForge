"""Edges as real firewall rules (``LabConfig.enforce_edges``).

Each edge ``source -> target`` lets the source reach the target on the edge's protocol and
port; ``bidirectional`` edges work both ways; ``rule: deny`` edges block instead. With
enforcement on, every VM drops lab traffic that no edge allows. The rules are inbound only and
only for addresses inside the lab network, so outbound traffic, the provider's management
network (Vagrant's NAT, used by ``vagrant ssh``) and this computer's own address on the lab
network keep working.

Linux machines get an iptables chain re-applied at every boot; Windows machines get Windows
Firewall rules. Docker labs are not enforced yet (the validator says so).
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from typing import Any, Literal

from labforge_schema import LabConfig, NodeType, Protocol, TopologyNode

L4 = Literal["tcp", "udp", "icmp", "all"]

# Well-known ports for the edge protocols. An explicit ``port`` on the edge replaces the
# port of the edge's main protocol.
PROTOCOL_PORTS: dict[Protocol, list[tuple[L4, int | None]]] = {
    Protocol.TCP: [("tcp", None)],
    Protocol.UDP: [("udp", None)],
    Protocol.ICMP: [("icmp", None)],
    Protocol.HTTP: [("tcp", 80)],
    Protocol.HTTPS: [("tcp", 443)],
    Protocol.SSH: [("tcp", 22)],
    Protocol.RDP: [("tcp", 3389)],
    Protocol.SMB: [("tcp", 445)],
    Protocol.LDAP: [("tcp", 389), ("tcp", 636)],
    Protocol.KERBEROS: [("tcp", 88), ("udp", 88)],
    Protocol.MODBUS: [("tcp", 502)],
    Protocol.DNP3: [("tcp", 20000)],
    Protocol.OPCUA: [("tcp", 4840)],
    Protocol.RTSP: [("tcp", 554)],
    Protocol.MQTT: [("tcp", 1883)],
    Protocol.MYSQL: [("tcp", 3306)],
    Protocol.SYSLOG: [("udp", 514), ("tcp", 514)],
    Protocol.DNS: [("udp", 53), ("tcp", 53)],
    Protocol.CUSTOM: [("all", None)],
}

_WINDOWS_PREFIXES = ("windows",)


@dataclass(frozen=True)
class InboundRule:
    peer_ip: str
    peer_host: str
    proto: L4
    port: int | None
    action: Literal["allow", "deny"]
    edge_id: str

    def describe(self) -> str:
        what = "everything" if self.proto == "all" else (
            self.proto if self.port is None or self.proto == "icmp" else f"{self.proto}/{self.port}")
        return f"{self.action} {what} from {self.peer_host} ({self.peer_ip})"


def _is_windows(node: TopologyNode) -> bool:
    return node.config.os.value.startswith(_WINDOWS_PREFIXES)


def _services(protocol: Protocol, extra: list[Protocol], port: int | None) -> list[tuple[L4, int | None]]:
    """The (transport, port) pairs an edge opens. An explicit port replaces the main protocol's port."""
    main = PROTOCOL_PORTS[protocol]
    out: list[tuple[L4, int | None]]
    if port is None or protocol == Protocol.ICMP:
        out = list(main)
    elif protocol == Protocol.CUSTOM:
        out = [("tcp", port), ("udp", port)]
    else:
        transports: list[L4] = list(dict.fromkeys(p for p, _ in main if p in ("tcp", "udp"))) or ["tcp"]
        out = [(p, port) for p in transports]
    for p in extra:
        out += PROTOCOL_PORTS[p]
    return list(dict.fromkeys(out))


def host_address(topology: LabConfig) -> str | None:
    """This computer's usual address on a host-only lab network (the first address), if no node uses it."""
    net = ipaddress.IPv4Network(topology.network_cidr, strict=False)
    if net.num_addresses < 4:
        return None
    first = str(net.network_address + 1)
    return None if any(n.config.ip == first for n in topology.nodes) else first


def inbound_rules(topology: LabConfig, node: TopologyNode) -> list[InboundRule]:
    """What this node accepts from other lab machines. Deny rules first, then allows."""
    by_id = {n.id: n for n in topology.nodes}
    rules: list[InboundRule] = []
    for edge in topology.edges:
        peers: list[TopologyNode] = []
        if edge.target == node.id and edge.source in by_id:
            peers.append(by_id[edge.source])
        if edge.bidirectional and edge.source == node.id and edge.target in by_id:
            peers.append(by_id[edge.target])
        for peer in peers:
            if peer.id == node.id or (peer.type == NodeType.INTERNET and not peer.own_machine):
                continue
            action: Literal["allow", "deny"] = "deny" if edge.rule == "deny" else "allow"
            for proto, port in _services(edge.protocol, list(edge.extra_protocols), edge.port):
                rules.append(InboundRule(peer.config.ip, peer.config.hostname, proto, port, action, edge.id))
    unique = list(dict.fromkeys(rules))
    return [r for r in unique if r.action == "deny"] + [r for r in unique if r.action == "allow"]


def applies_to(topology: LabConfig, node: TopologyNode) -> bool:
    """Attacker machines are left open, so reverse shells and callbacks still land."""
    return (topology.enforce_edges and topology.provider.value != "docker"
            and node.type not in (NodeType.INTERNET, NodeType.ATTACKER))


# ------------------------------------------------------------------ Linux


def _ipt(rule: InboundRule) -> str:
    parts = ["iptables -A LABFORGE-IN", f"-s {rule.peer_ip}/32"]
    if rule.proto != "all":
        parts.append(f"-p {rule.proto}")
    if rule.port is not None and rule.proto in ("tcp", "udp"):
        parts.append(f"--dport {rule.port}")
    parts.append("-j DROP" if rule.action == "deny" else "-j RETURN")
    return " ".join(parts) + f"  # edge {rule.edge_id}: {rule.describe()}"


def linux_script(topology: LabConfig, node: TopologyNode) -> str:
    rules = inbound_rules(topology, node)
    host = host_address(topology)
    lines = [
        "#!/bin/sh",
        "# LabForge lab segmentation for " + node.config.hostname + ", generated from the lab's edges.",
        "# Inbound lab traffic is allowed only where an edge allows it. Re-run to re-apply.",
        "iptables -N LABFORGE-IN 2>/dev/null || iptables -F LABFORGE-IN",
        "iptables -C INPUT -j LABFORGE-IN 2>/dev/null || iptables -I INPUT 1 -j LABFORGE-IN",
        "iptables -A LABFORGE-IN -i lo -j RETURN",
        "iptables -A LABFORGE-IN -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN",
    ]
    if host:
        lines.append(f"iptables -A LABFORGE-IN -s {host}/32 -j RETURN  # this computer on the lab network")
    lines += [_ipt(r) for r in rules]
    from labforge_core.services.subnets import real_zones

    for cidr in dict.fromkeys([topology.network_cidr, *[z.cidr for z in real_zones(topology) if z.cidr]]):
        lines.append(f"iptables -A LABFORGE-IN -s {cidr} -j DROP  # everything else from the lab")
    fw = "\n".join(lines) + "\n"
    return (
        "if ! command -v iptables >/dev/null 2>&1; then\n"
        "  if command -v apt-get >/dev/null 2>&1; then DEBIAN_FRONTEND=noninteractive apt-get install -y -q iptables >/dev/null\n"
        "  elif command -v dnf >/dev/null 2>&1; then dnf install -y -q iptables >/dev/null\n"
        "  elif command -v yum >/dev/null 2>&1; then yum install -y -q iptables >/dev/null\n"
        "  elif command -v apk >/dev/null 2>&1; then apk add --quiet iptables >/dev/null\n"
        "  elif command -v pacman >/dev/null 2>&1; then pacman -S --noconfirm --needed iptables >/dev/null\n"
        "  fi\n"
        "fi\n"
        "command -v iptables >/dev/null 2>&1 || { echo 'iptables is not available: edges are not enforced on this machine'; exit 1; }\n"
        "install -d /usr/local/sbin\n"
        "cat > /usr/local/sbin/labforge-firewall.sh <<'LFFW'\n" + fw + "LFFW\n"
        "chmod 755 /usr/local/sbin/labforge-firewall.sh\n"
        "/usr/local/sbin/labforge-firewall.sh\n"
        "if command -v systemctl >/dev/null 2>&1 && [ -d /etc/systemd/system ]; then\n"
        "  cat > /etc/systemd/system/labforge-firewall.service <<'LFUNIT'\n"
        "[Unit]\nDescription=LabForge lab segmentation (edges as firewall rules)\n"
        "After=network-pre.target\nWants=network-pre.target\n\n"
        "[Service]\nType=oneshot\nExecStart=/usr/local/sbin/labforge-firewall.sh\nRemainAfterExit=yes\n\n"
        "[Install]\nWantedBy=multi-user.target\nLFUNIT\n"
        "  systemctl daemon-reload && systemctl enable labforge-firewall.service >/dev/null 2>&1 || true\n"
        "fi\n"
        f"echo 'segmentation: {len(rules)} edge rule(s) on {node.config.hostname}, other lab traffic dropped'\n"
    )


# ------------------------------------------------------------------ Windows


def _ps(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def _outside(net: ipaddress.IPv4Network) -> list[ipaddress.IPv4Network]:
    return list(ipaddress.IPv4Network("0.0.0.0/0").address_exclude(net))


def _win_rule(name: str, action: str, remote: str, proto: L4, port: int | None) -> str:
    args = [f"-DisplayName {_ps(name)}", f"-Group {_ps(WINDOWS_GROUP)}",
            f"-Direction Inbound -Action {action} -Profile Any", f"-RemoteAddress {remote}"]
    if proto == "icmp":
        args.append("-Protocol ICMPv4")
    elif proto in ("tcp", "udp"):
        args.append(f"-Protocol {proto.upper()}")
        if port is not None:
            args.append(f"-LocalPort {port}")
    return "New-NetFirewallRule " + " ".join(args) + " | Out-Null"


WINDOWS_GROUP = "LabForge segmentation"


def _other_ports(ports: set[int]) -> list[str]:
    """Every port that is not in ``ports``, as ranges for a firewall rule."""
    out, start = [], 0
    for p in [*sorted(ports), 65536]:
        if p > start:
            out.append(str(start) if p - 1 == start else f"{start}-{p - 1}")
        start = p + 1
    return out


def _win_block_the_rest(rules: list[InboundRule]) -> list[str]:
    """A machine that is allowed on some ports only. Windows brings rules of its own that open other
    ports to everyone (a domain controller has dozens), so those are blocked for that machine."""
    out = []
    for ip in dict.fromkeys(r.peer_ip for r in rules if r.action == "allow"):
        mine = [r for r in rules if r.peer_ip == ip and r.action == "allow"]
        if any(r.proto == "all" for r in mine):
            continue
        name = f"LabForge: nothing else from {mine[0].peer_host}"
        for proto in ("tcp", "udp"):
            allowed = [r.port for r in mine if r.proto == proto]
            if None in allowed:
                continue
            ports = ", ".join(_ps(p) for p in _other_ports({p for p in allowed if p is not None}))
            out.append(f"New-NetFirewallRule -DisplayName {_ps(name)} -Group {_ps(WINDOWS_GROUP)} -Direction Inbound "
                       f"-Action Block -Profile Any -RemoteAddress {_ps(ip)} -Protocol {proto.upper()} "
                       f"-LocalPort @({ports}) | Out-Null")
        if not any(r.proto == "icmp" for r in mine):
            out.append(_win_rule(name, "Block", _ps(ip), "icmp", None))
    return out


def windows_script(topology: LabConfig, node: TopologyNode) -> str:
    """Windows Firewall with the same meaning as the Linux chain.

    Windows applies block rules before allow rules, whatever their order, so: lab addresses with
    no allowing edge are blocked as a whole; deny edges become narrow block rules; allowing
    edges become allow rules; and everything from outside the lab network (the provider's NAT,
    used by WinRM) plus this computer's lab address stays allowed. The firewall is switched on,
    since many Vagrant boxes ship with it off.
    """
    rules = inbound_rules(topology, node)
    net = ipaddress.IPv4Network(topology.network_cidr, strict=False)
    host = host_address(topology)
    trusted = {r.peer_ip for r in rules if r.action == "allow"}
    keep = trusted | {node.config.ip} | ({host} if host else set())
    blocked = [net]
    for ip in sorted(keep, key=lambda a: int(ipaddress.IPv4Address(a))):
        addr = ipaddress.IPv4Network(f"{ip}/32")
        nxt: list[ipaddress.IPv4Network] = []
        for b in blocked:
            nxt += list(b.address_exclude(addr)) if addr.subnet_of(b) else [b]
        blocked = nxt
    blocked = list(ipaddress.collapse_addresses(blocked))
    open_from = [str(n) for n in _outside(net)] + ([f"{host}/32"] if host else [])
    out = [
        f"Get-NetFirewallRule -Group {_ps(WINDOWS_GROUP)} -ErrorAction SilentlyContinue | Remove-NetFirewallRule",
        "Set-NetFirewallProfile -Profile Domain,Public,Private -Enabled True -DefaultInboundAction Block",
        _win_rule("LabForge: traffic from outside the lab and from this computer", "Allow",
                  "@(" + ", ".join(_ps(a) for a in open_from) + ")", "all", None),
    ]
    if blocked:
        out.append(_win_rule("LabForge: block lab machines without an edge", "Block",
                             "@(" + ", ".join(_ps(str(b)) for b in blocked) + ")", "all", None))
    out += _win_block_the_rest(rules)
    for r in rules:
        name = f"LabForge edge {r.edge_id}: {r.describe()}"
        out.append(_win_rule(name, "Block" if r.action == "deny" else "Allow", _ps(r.peer_ip), r.proto, r.port))
    out.append(f"Write-Host {_ps(f'segmentation: {len(rules)} edge rule(s) on {node.config.hostname}, other lab traffic blocked')}")
    return "\n".join(out) + "\n"


def install_block(topology: LabConfig, node: TopologyNode) -> dict[str, str]:
    body = windows_script(topology, node) if _is_windows(node) else linux_script(topology, node)
    return {
        "label": "segmentation",
        "version": "",
        "description": "edges as firewall rules",
        "body": body,
    }


def summary(topology: LabConfig) -> dict[str, list[str]]:
    """hostname -> human-readable rules, for the README and the canvas."""
    return {n.config.hostname: [r.describe() for r in inbound_rules(topology, n)]
            for n in topology.nodes if n.type != NodeType.INTERNET}


def _what(rule: InboundRule) -> str:
    if rule.proto == "all":
        return "everything"
    return rule.proto if rule.port is None or rule.proto == "icmp" else f"{rule.proto}/{rule.port}"


def rules_view(topology: LabConfig) -> dict[str, Any]:
    """What the canvas shows for firewall rules: one entry per machine, and one line per edge.

    ``state`` is "enforced" (the machine gets rules), "open" (an attacker machine, left open so
    callbacks land) or "off" (enforcement is off, or this provider can't enforce).
    """
    by_id = {n.id: n for n in topology.nodes}
    machines: list[dict[str, Any]] = []
    for node in topology.nodes:
        if node.type == NodeType.INTERNET:
            continue
        if applies_to(topology, node):
            state = "enforced"
        elif topology.enforce_edges and topology.provider.value != "docker" and node.type == NodeType.ATTACKER:
            state = "open"
        else:
            state = "off"
        allows: dict[str, list[str]] = {}
        denies: dict[str, list[str]] = {}
        for rule in inbound_rules(topology, node):
            bucket = denies if rule.action == "deny" else allows
            bucket.setdefault(_what(rule), []).append(rule.peer_host)
        machines.append({
            "id": node.id,
            "hostname": node.config.hostname,
            "state": state,
            "accepts": [{"what": w, "from": sorted(set(h))} for w, h in allows.items()],
            "blocks": [{"what": w, "from": sorted(set(h))} for w, h in denies.items()],
            "nothing_allowed": state == "enforced" and not allows,
        })
    edges: dict[str, str] = {}
    for edge in topology.edges:
        src, dst = by_id.get(edge.source), by_id.get(edge.target)
        if src is None or dst is None:
            continue
        what = ", ".join(dict.fromkeys(
            f"{p}/{pt}" if pt is not None else p for p, pt in _services(edge.protocol, list(edge.extra_protocols), edge.port)
        ))
        verb = "blocks" if edge.rule == "deny" else "accepts"
        edges[edge.id] = f"{dst.config.hostname} {verb} {what} from {src.config.hostname}"
    return {"enforce": topology.enforce_edges, "provider": topology.provider.value,
            "machines": machines, "edges": edges}
