"""The WAN lab: branches are separate networks, so only the routers join them."""

from __future__ import annotations

import ipaddress
import json
from pathlib import Path

import yaml
from labforge_schema.topology import LabConfig

from labforge_core.services import compose_generator as cg

TEMPLATE = Path(__file__).parents[3] / "packages/schema/templates/wan-sim.json"


def _compose() -> dict:
    data = json.loads(TEMPLATE.read_text())
    data.pop("category", None)
    data.pop("difficulty", None)
    files, artifacts = cg.build_bundle(
        LabConfig.model_validate(data), project="lf-wan", include_readme=False, include_hosts_file=False
    )
    assert not [w for w in artifacts.warnings if "reserves" in w or "put in the first" in w]
    return yaml.safe_load(files["docker-compose.yml"])


def test_only_routers_join_two_networks():
    services = _compose()["services"]
    joined = {h: set(s["networks"]) for h, s in services.items()}
    assert {h for h, nets in joined.items() if len(nets) > 1} == {"rtr-hq", "rtr-east", "rtr-west"}
    assert not joined["wks-west"] & joined["srv-east"]
    assert not joined["rtr-west"] & joined["rtr-east"], "west and east must go through headquarters"


def test_networks_do_not_overlap_and_addresses_fit():
    doc = _compose()
    subnets = {n: ipaddress.ip_network(v["ipam"]["config"][0]["subnet"]) for n, v in doc["networks"].items()}
    values = list(subnets.values())
    assert not any(a.overlaps(b) for i, a in enumerate(values) for b in values[i + 1:])
    used = [ip["ipv4_address"] for s in doc["services"].values() for ip in s["networks"].values()]
    used += [v["ipam"]["config"][0]["gateway"] for v in doc["networks"].values()]
    assert len(used) == len(set(used))
    for service in doc["services"].values():
        for net, ip in service["networks"].items():
            assert ipaddress.ip_address(ip["ipv4_address"]) in subnets[net]


def test_docker_lets_the_labs_own_networks_through_and_no_others():
    opts = [v["driver_opts"] for v in _compose()["networks"].values()]
    names = {o["com.docker.network.bridge.name"] for o in opts}
    assert len(names) == len(opts) and all(len(n) <= 15 for n in names)
    for o in opts:
        trusted = set(o["com.docker.network.bridge.trusted_host_interfaces"].split(":"))
        assert trusted == names - {o["com.docker.network.bridge.name"]}


def test_every_machine_knows_the_others_by_name():
    services = _compose()["services"]
    for host, service in services.items():
        assert set(service["extra_hosts"]) == set(services) - {host}
