"""Lab DNS: the dnsmasq container that answers a lab's own domains.

The topology's ``dns`` section lists zones and records. This module turns it into a dnsmasq
configuration and one Compose service on the lab network. Every other machine can be pointed at it,
and anything it does not own is passed on to the resolver the lab already had.
"""

from __future__ import annotations

import ipaddress
from typing import Any

from labforge_schema import LabConfig
from labforge_schema.topology import DnsRecordType

SERVICE = "labdns"
BUILD_DIR = "labdns"
_DOCKERFILE = (
    "FROM debian:bookworm-slim\n"
    'LABEL org.opencontainers.image.title="labforge labdns"\n'
    "RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends dnsmasq "
    "&& rm -rf /var/lib/apt/lists/*\n"
    "COPY dnsmasq.conf /etc/labdns.conf\n"
    "EXPOSE 53/udp 53/tcp\n"
    'CMD ["dnsmasq", "--keep-in-foreground", "--conf-file=/etc/labdns.conf", "--log-queries", "--log-facility=-"]\n'
)


def wanted(topology: LabConfig) -> bool:
    return bool(topology.dns.zones)


def _fqdn(name: str, domain: str) -> str:
    return domain if name == "@" else f"{name}.{domain}"


def dnsmasq_conf(topology: LabConfig) -> str:
    """The configuration text. Values were checked by the schema, so none can break out of a line."""
    zones = {z.id: z for z in topology.dns.zones}
    lines = ["# Written by LabForge. Edit the lab's DNS settings instead of this file.", "domain-needed", "bogus-priv"]
    for z in topology.dns.zones:
        lines.append(f"local=/{z.domain}/")
    for r in topology.dns.records:
        z = zones[r.zone_id]
        name = _fqdn(r.name, z.domain)
        value = r.value.rstrip(".")
        if r.type == DnsRecordType.A:
            lines.append(f"host-record={name},{value}")
        elif r.type == DnsRecordType.CNAME:
            lines.append(f"cname={name},{value}")
        elif r.type == DnsRecordType.MX:
            lines.append(f"mx-host={name},{value},10")
        else:
            lines.append(f'txt-record={name},"{r.value}"')
    return "\n".join(lines) + "\n"


def pick_ip(topology: LabConfig) -> str | None:
    """A free address near the top of the lab network, away from the machines."""
    net = ipaddress.ip_network(topology.network_cidr, strict=False)
    used = {n.config.ip for n in topology.nodes}
    for host in reversed(list(net.hosts())[:253]):
        if str(host) not in used and host != next(net.hosts(), None):
            return str(host)
    return None


def service(topology: LabConfig, project: str) -> tuple[dict[str, Any], dict[str, bytes], list[str]] | None:
    """The Compose service, its build files and any warnings, or None when the lab has no zones."""
    if not wanted(topology):
        return None
    warnings: list[str] = []
    ip = pick_ip(topology)
    if ip is None:
        return None
    hosts = {n.config.hostname for n in topology.nodes}
    for z in topology.dns.zones:
        if z.server and z.server in hosts:
            warnings.append(f"Zone {z.domain} names {z.server} as its server, but only the lab DNS machine answers for lab domains for now")
    files = {f"build/{BUILD_DIR}/Dockerfile": _DOCKERFILE.encode(), f"build/{BUILD_DIR}/dnsmasq.conf": dnsmasq_conf(topology).encode()}
    svc: dict[str, Any] = {
        "build": {"context": f"./build/{BUILD_DIR}"},
        "hostname": SERVICE,
        "init": True,
        "restart": "on-failure:3",
        "mem_limit": "64m",
        "networks": {"labforge": {"ipv4_address": ip}},
        "labels": {"labforge.managed": "true", "labforge.project": project, "labforge.node": SERVICE},
    }
    return svc, files, warnings
