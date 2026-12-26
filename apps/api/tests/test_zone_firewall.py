"""The factory lab: each zone is its own network and the firewall allows what the drawing shows."""

from __future__ import annotations

import ipaddress

import yaml

from labforge_core.services import compose_generator as cg
from labforge_core.services.template_loader import get_template


def _compose() -> dict:
    files, artifacts = cg.build_bundle(
        get_template("smart-factory"), project="lf-ot", include_readme=False, include_hosts_file=False
    )
    assert not artifacts.fallback_notes
    assert not [w for w in artifacts.warnings if "reserves" in w or "ignored" in w]
    return yaml.safe_load(files["docker-compose.yml"])


def test_only_the_firewall_joins_zones():
    doc = _compose()
    joined = {h: set(s["networks"]) for h, s in doc["services"].items()}
    assert {h for h, nets in joined.items() if len(nets) > 1} == {"fw-itot"}
    assert joined["fw-itot"] == set(doc["networks"]) and len(doc["networks"]) == 4
    assert joined["plc-boiler"] == joined["hmi01"] != joined["eng-ws01"]


def test_the_firewall_is_the_gateway_of_every_zone():
    doc = _compose()
    own = {n: v["ipv4_address"] for n, v in doc["services"]["fw-itot"]["networks"].items()}
    for name, net in doc["networks"].items():
        config = net["ipam"]["config"][0]
        first = ipaddress.ip_network(config["subnet"]).network_address + 1
        assert own[name] == str(first) != config["gateway"]
    for node in get_template("smart-factory").nodes:
        if node.config.hostname != "fw-itot":
            assert node.config.gateway in own.values()


def test_only_drawn_connections_between_zones_are_allowed():
    allow = _compose()["services"]["fw-itot"]["environment"]["LABFORGE_FIREWALL_ALLOW"].split()
    assert "10.50.0.100>10.50.10.20:22" in allow
    assert "10.50.10.20>10.50.20.40:502" in allow
    assert [r for r in allow if r.startswith("10.50.0.")] == ["10.50.0.100>10.50.10.20:22"]
    assert not [r for r in allow if r.startswith(("10.50.20.", "10.50.30."))]


def test_a_bare_machine_uses_the_firewall_as_its_gateway():
    kali = _compose()["services"]["redteam"]
    assert "ip route replace default" in kali["command"][-1]
    assert kali["cap_add"] == ["NET_ADMIN"]


def test_other_docker_labs_keep_their_plain_kali():
    files, _ = cg.build_bundle(get_template("llm-red-team-range"), project="lf-x")
    assert yaml.safe_load(files["docker-compose.yml"])["services"]["attacker"]["command"] == ["sleep", "infinity"]
