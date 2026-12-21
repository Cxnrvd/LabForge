"""Zones as real subnets, joined by a router."""

from __future__ import annotations

import io
import zipfile

from fastapi import FastAPI
from fastapi.testclient import TestClient
from labforge_schema import LabConfig

from labforge_core.api.routers import topologies
from labforge_core.services import subnets
from labforge_core.services.generator import generate_zip
from labforge_core.services.validator import validate_topology


def _node(i: str, t: str, h: str, ip: str, x: float, y: float, **cfg) -> dict:
    return {"id": i, "type": t, "label": h, "position": {"x": x, "y": y},
            "config": {"os": "ubuntu_2204", "ip": ip, "hostname": h,
                       "credentials": {"username": "vagrant", "password": "vagrant"}, **cfg}}


def _zone(i: str, label: str, cidr: str, x: float, **over) -> dict:
    return {"id": i, "label": label, "shape": "rectangle", "position": {"x": x, "y": 0},
            "size": {"width": 300, "height": 300}, "cidr": cidr, "separate_network": True, **over}


def _topo(**over) -> LabConfig:
    data = {
        "name": "Subnets", "network_cidr": "10.10.0.0/16", "provider": "virtualbox",
        "nodes": [
            _node("web", "server", "web01", "10.10.1.10", 20, 20),
            _node("ws", "workstation", "ws01", "10.10.2.10", 420, 20),
            _node("r", "router", "gw01", "10.10.1.1", 20, 150,
                  interfaces=[{"zone_id": "z2", "ip": "10.10.2.1"}]),
        ],
        "zones": [_zone("z1", "Servers", "10.10.1.0/24", 0, router_id="r"),
                  _zone("z2", "Office", "10.10.2.0/24", 400, router_id="r")],
        "edges": [],
    }
    data.update(over)
    return LabConfig.model_validate(data)


def _by(topo: LabConfig, host: str):
    return next(n for n in topo.nodes if n.config.hostname == host)


def test_zone_membership_gateway_and_routes():
    topo = _topo()
    assert subnets.zone_of(topo, _by(topo, "web01")).id == "z1"  # type: ignore[union-attr]
    assert subnets.zone_of(topo, _by(topo, "ws01")).id == "z2"  # type: ignore[union-attr]
    assert subnets.routes(topo, _by(topo, "web01")) == [("10.10.2.0/24", "10.10.1.1")]
    assert subnets.routes(topo, _by(topo, "ws01")) == [("10.10.1.0/24", "10.10.2.1")]
    assert subnets.routes(topo, _by(topo, "gw01")) == []
    assert subnets.is_router(topo, _by(topo, "gw01"))


def test_next_free_ip_skips_taken_addresses_and_interfaces():
    topo = _topo()
    z2 = next(z for z in topo.zones if z.id == "z2")
    assert subnets.next_free_ip(topo, z2) == "10.10.2.2"
    assert subnets.next_free_ip(topo, z2, exclude="10.10.2.10") == "10.10.2.2"


def test_a_good_layout_validates_clean():
    result = validate_topology(_topo())
    assert [i.message for i in result.issues if i.severity == "error"] == []
    assert not [i for i in result.issues if "outside lab network" in i.message]


def test_validator_flags_overlap_wrong_address_and_missing_router():
    overlap = _topo(zones=[_zone("z1", "A", "10.10.1.0/24", 0, router_id="r"),
                           _zone("z2", "B", "10.10.1.128/25", 400, router_id="r")])
    assert any("overlap" in i.message for i in validate_topology(overlap).issues if i.severity == "error")

    wrong = _topo()
    _by(wrong, "ws01").config.ip = "10.10.1.99"
    assert any("ws01 is in Office" in i.message for i in validate_topology(wrong).issues if i.severity == "error")

    none = _topo(zones=[_zone("z1", "Servers", "10.10.1.0/24", 0), _zone("z2", "Office", "10.10.2.0/24", 400)])
    assert any("Add a router" in i.message for i in validate_topology(none).issues if i.severity == "warning")

    bad_router = _topo()
    _by(bad_router, "gw01").config.interfaces = []
    assert any("has no address in" in i.message for i in validate_topology(bad_router).issues if i.severity == "error")


def test_no_cidr_and_docker_notes():
    nocidr = _topo(zones=[_zone("z1", "A", "10.10.1.0/24", 0) | {"cidr": None}])
    assert any("has no CIDR" in i.message for i in validate_topology(nocidr).issues)
    docker = _topo(provider="docker")
    assert any("ignored" in i.message for i in validate_topology(docker).issues)


def test_vagrantfile_gets_netmasks_legs_and_provision_blocks():
    files = zipfile.ZipFile(io.BytesIO(generate_zip(_topo()))).read
    names = zipfile.ZipFile(io.BytesIO(generate_zip(_topo()))).namelist()
    vagrant = files("Vagrantfile").decode()
    assert 'ip: "10.10.1.10", netmask: "255.255.255.0"' in vagrant
    assert 'ip: "10.10.2.1", netmask: "255.255.255.0"' in vagrant  # the router's second leg
    scripts = {n: files(n).decode() for n in names if n.startswith("provision/")}
    router = next(s for n, s in scripts.items() if "gw01" in n)
    assert "net.ipv4.ip_forward=1" in router
    web = next(s for n, s in scripts.items() if "web01" in n)
    assert "ip route replace 10.10.2.0/24 via 10.10.1.1" in web


def test_endpoint_returns_free_addresses_and_membership():
    app = FastAPI()
    app.include_router(topologies.router, prefix="/api/v1")
    body = TestClient(app).post("/api/v1/topologies/subnets", json=_topo().model_dump(mode="json")).json()
    assert body["free"]["z1"] == "10.10.1.2"
    assert body["zone_of"]["ws"] == "z2"
    assert body["zones"][0]["router"] == "gw01"


def test_renumber_assigns_from_each_network_and_keeps_routers():
    topo = _topo()
    out = subnets.renumber(topo)
    assert "r" not in out  # routers keep their addresses
    assert out["web"].startswith("10.10.1.") and out["ws"].startswith("10.10.2.")
    assert len(set(out.values())) == len(out)
    assert subnets.lab_next_free(topo) is not None


def test_renumber_endpoint():
    app = FastAPI()
    app.include_router(topologies.router, prefix="/api/v1")
    body = TestClient(app).post("/api/v1/topologies/renumber", json=_topo().model_dump(mode="json")).json()
    assert set(body["addresses"]) == {"web", "ws"}
