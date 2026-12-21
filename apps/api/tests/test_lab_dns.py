"""Lab DNS in generated labs: the dnsmasq config, the Compose service and who is pointed at it."""

from __future__ import annotations

import yaml
from labforge_schema.topology import LabConfig

from labforge_core.services import compose_generator, lab_dns
from tests.test_scenarios import FULL_LAB


def _lab(zones=None, records=None, point=True):
    data = FULL_LAB.model_dump(mode="json")
    data["provider"] = "docker"
    data["dns"] = {"zones": zones or [], "records": records or [], "point_all_at_lab_dns": point}
    return LabConfig.model_validate(data)


ZONES = [{"id": "z1", "domain": "acme.lab"}, {"id": "z2", "domain": "login-acme-secure.com", "kind": "lookalike"}]
RECORDS = [
    {"id": "r1", "zone_id": "z1", "name": "www", "type": "A", "value": "10.0.0.9"},
    {"id": "r2", "zone_id": "z1", "name": "@", "type": "MX", "value": "mail.acme.lab"},
    {"id": "r3", "zone_id": "z1", "name": "wiki", "type": "CNAME", "value": "www.acme.lab"},
    {"id": "r4", "zone_id": "z2", "name": "@", "type": "TXT", "value": "v=spf1 -all"},
]


def test_config_lists_every_record_kind():
    conf = lab_dns.dnsmasq_conf(_lab(ZONES, RECORDS))
    for line in ("local=/acme.lab/", "local=/login-acme-secure.com/", "host-record=www.acme.lab,10.0.0.9", "mx-host=acme.lab,mail.acme.lab,10",
                 "cname=wiki.acme.lab,www.acme.lab", 'txt-record=login-acme-secure.com,"v=spf1 -all"'):
        assert line in conf.splitlines()


def test_no_zones_means_no_dns_service():
    doc = yaml.safe_load(compose_generator.render(_lab()).compose_yaml)
    assert lab_dns.SERVICE not in doc["services"]
    assert all("dns" not in s for s in doc["services"].values())


def test_zones_add_a_service_and_point_machines_at_it():
    art = compose_generator.render(_lab(ZONES, RECORDS))
    doc = yaml.safe_load(art.compose_yaml)
    svc = doc["services"][lab_dns.SERVICE]
    ip = svc["networks"]["labforge"]["ipv4_address"]
    used = {n.config.ip for n in FULL_LAB.nodes}
    assert ip not in used
    others = [s for n, s in doc["services"].items() if n != lab_dns.SERVICE]
    assert others and all(s.get("dns") == [ip] for s in others if "dns" in s) and any(s.get("dns") == [ip] for s in others)
    assert b"host-record=www.acme.lab" in art.extra_files[f"build/{lab_dns.BUILD_DIR}/dnsmasq.conf"]
    assert art.extra_files[f"build/{lab_dns.BUILD_DIR}/Dockerfile"].startswith(b"FROM ")


def test_the_switch_can_leave_machines_alone():
    doc = yaml.safe_load(compose_generator.render(_lab(ZONES, RECORDS, point=False)).compose_yaml)
    ip = doc["services"][lab_dns.SERVICE]["networks"]["labforge"]["ipv4_address"]
    assert not any(s.get("dns") == [ip] for n, s in doc["services"].items() if n != lab_dns.SERVICE)


def test_unknown_server_is_warned_about():
    zones = [{"id": "z1", "domain": "acme.lab", "server": FULL_LAB.nodes[0].config.hostname}]
    assert any("only the lab DNS machine" in w for w in compose_generator.render(_lab(zones)).warnings)
