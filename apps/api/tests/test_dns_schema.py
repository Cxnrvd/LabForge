"""Lab DNS: zones, records and their checks in the shared schema."""

from __future__ import annotations

import pytest
from labforge_schema.topology import DnsConfig, DnsRecord, DnsZone
from pydantic import ValidationError

from tests.test_scenarios import FULL_LAB


def _zone(i="z1", domain="acme.lab", **kw):
    return {"id": i, "domain": domain, **kw}


def _rec(i="r1", zone="z1", name="www", type="A", value="10.0.0.5", **kw):
    return {"id": i, "zone_id": zone, "name": name, "type": type, "value": value, **kw}


def test_a_valid_config_loads_with_defaults():
    cfg = DnsConfig.model_validate({"zones": [_zone(kind="lookalike")], "records": [_rec(), _rec("r2", name="@", type="MX", value="mail.acme.lab")]})
    assert cfg.point_all_at_lab_dns is True and cfg.zones[0].kind.value == "lookalike" and cfg.zones[0].server is None


def test_bad_domains_names_and_values_are_refused():
    for domain in ("acme", "UPPER.lab", "-x.lab", "a b.lab", "x.l"):
        with pytest.raises(ValidationError):
            DnsZone.model_validate(_zone(domain=domain))
    for bad in (_rec(value="not-an-ip"), _rec(type="CNAME", value="10.0.0.1"), _rec(name="a.b"), _rec(type="TXT", value='say "hi"'), _rec(name="")):
        with pytest.raises(ValidationError):
            DnsRecord.model_validate(bad)
    assert DnsRecord.model_validate(_rec(type="TXT", value="v=spf1 -all")).value == "v=spf1 -all"


def test_links_and_duplicates_are_refused():
    with pytest.raises(ValidationError, match="does not exist"):
        DnsConfig.model_validate({"zones": [_zone()], "records": [_rec(zone="nope")]})
    with pytest.raises(ValidationError, match="only once"):
        DnsConfig.model_validate({"zones": [_zone(), _zone("z2")]})
    with pytest.raises(ValidationError, match="twice"):
        DnsConfig.model_validate({"zones": [_zone()], "records": [_rec(), _rec("r2")]})
    # Two A records with different addresses are fine (round robin).
    DnsConfig.model_validate({"zones": [_zone()], "records": [_rec(), _rec("r2", value="10.0.0.6")]})


def test_old_labs_without_dns_still_load():
    from labforge_schema.topology import LabConfig

    lab = LabConfig.model_validate(FULL_LAB)
    assert lab.dns.zones == [] and lab.dns.point_all_at_lab_dns is True
